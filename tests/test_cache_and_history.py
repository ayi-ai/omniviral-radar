"""Offline unit tests for SQLite WAL cache, canonical_item_id, cross-run dedup, deltas, and history exports."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import omniviral_cli
from scripts.omniviral.cache import (
    CACHE_SCHEMA_VERSION,
    OmniViralCache,
    canonical_item_id,
    export_history_csv,
    export_history_json,
    export_history_markdown,
    neutralize_csv_cell,
)
from scripts.omniviral.client import MonidClient
from scripts.omniviral.modes import run_sweep
from tests.fixtures import FakeMonidRunner


class TestCacheAndHistory(unittest.TestCase):
    def setUp(self) -> None:
        self._subprocess_patcher = mock.patch.object(
            subprocess,
            "run",
            side_effect=AssertionError("FORBIDDEN: Real subprocess.run called during cache/history tests!"),
        )
        self._subprocess_patcher.start()

    def tearDown(self) -> None:
        self._subprocess_patcher.stop()

    def test_sqlite_pragmas_wal_memory_and_schema_version_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cache.sqlite"
            with OmniViralCache(db_path) as cache:
                pragmas = cache.get_pragmas()
                self.assertEqual(pragmas["journal_mode"], "wal")
                self.assertEqual(pragmas["synchronous"], 1)  # NORMAL
                self.assertEqual(pragmas["busy_timeout"], 5000)
                self.assertEqual(pragmas["foreign_keys"], 1)
                self.assertEqual(pragmas["user_version"], CACHE_SCHEMA_VERSION)
                self.assertEqual(cache.db_name, "cache.sqlite")

            # Future schema version MUST fail closed with ValueError
            future_db = Path(tmp) / "future.sqlite"
            conn = sqlite3.connect(str(future_db))
            conn.execute(f"PRAGMA user_version = {CACHE_SCHEMA_VERSION + 5}")
            conn.close()
            with self.assertRaises(ValueError):
                OmniViralCache(future_db)

            # Missing DB with must_exist=True MUST raise FileNotFoundError and NEVER auto-create file
            missing_db = Path(tmp) / "does_not_exist.sqlite"
            with self.assertRaises(FileNotFoundError):
                OmniViralCache(missing_db, must_exist=True)
            self.assertFalse(missing_db.exists())

        # In-memory DB skips WAL cleanly while keeping foreign_keys & user_version
        with OmniViralCache(":memory:") as mem:
            pragmas = mem.get_pragmas()
            self.assertEqual(pragmas["foreign_keys"], 1)
            self.assertEqual(pragmas["user_version"], CACHE_SCHEMA_VERSION)
            self.assertEqual(mem.db_name, ":memory:")

    def test_canonical_item_id_all_platforms_variants_and_safety(self) -> None:
        # Empty / "#" / unsafe / malformed inputs MUST return "" (never collide)
        for bad in (
            "",
            "   ",
            "#",
            None,
            "javascript:alert(1)",
            "data:text/html,<script>1</script>",
            "https://[invalid-ipv6",
            "https://example.com/a?k=" + "monid" + "_" + "secretLeak123456",
        ):
            self.assertEqual(canonical_item_id("YouTube", bad), "", f"Expected '' for {bad!r}")

        # YouTube (case-sensitive ID across all URL forms + bare 11-char ID)
        yt_variants = [
            "https://youtu.be/UPtmKh1vMN8?si=tracking123",
            "https://www.youtube.com/watch?v=UPtmKh1vMN8&t=120s&feature=share",
            "https://m.youtube.com/shorts/UPtmKh1vMN8?si=xyz",
            "https://www.youtube.com/embed/UPtmKh1vMN8",
            "https://www.youtube.com/live/UPtmKh1vMN8?si=1",
            "UPtmKh1vMN8",
        ]
        for v in yt_variants:
            self.assertEqual(canonical_item_id("YouTube", v), "youtube:UPtmKh1vMN8", f"Failed YT variant {v}")
        self.assertEqual(canonical_item_id("YouTube", "demoVid0001"), "youtube:demoVid0001")
        # Case sensitivity preserved
        self.assertNotEqual(
            canonical_item_id("YouTube", "AbCdEfGhIjK"),
            canonical_item_id("YouTube", "abcdefghijk"),
        )

        # TikTok variants + short links
        tk_variants = [
            "https://www.tiktok.com/@whatif.sim/video/7701790220236131597?is_from_webapp=1&sender_device=pc",
            "https://www.tiktok.com/video/7701790220236131597",
            "https://www.tiktok.com/@user/photo/7701790220236131597?utm_source=x",
            "https://m.tiktok.com/v/7701790220236131597.html",
            "7701790220236131597",
        ]
        for v in tk_variants:
            self.assertEqual(canonical_item_id("TikTok", v), "tiktok:7701790220236131597", f"Failed TK variant {v}")
        self.assertEqual(canonical_item_id("TikTok", "https://vm.tiktok.com/ZM8abcXYZ/"), "tiktok:short:ZM8abcXYZ")
        self.assertEqual(canonical_item_id("TikTok", "https://vt.tiktok.com/ZS9xyz123/?k=1"), "tiktok:short:ZS9xyz123")

        # Reddit (lowercase base36 ID across hosts/slugs/relative paths)
        rd_variants = [
            "https://www.reddit.com/r/ClaudeAI/comments/1YLA5GI/some_post_slug/?utm_source=share",
            "https://old.reddit.com/r/ClaudeAI/comments/1yla5gi/",
            "https://redd.it/1YLA5GI",
            "https://www.reddit.com/comments/1yla5gi?ref=top",
            "/r/ClaudeAI/comments/1yla5gi/slug/",
            "/comments/1YLA5GI",
        ]
        for v in rd_variants:
            self.assertEqual(canonical_item_id("Reddit", v), "reddit:1yla5gi", f"Failed Reddit variant {v}")

        # Fallback generic URL normalization (strips fragment, trailing slash, tracking params, case)
        fb1 = canonical_item_id("Blog", "HTTPS://Example.COM/posts/launch/?utm_source=x&fbclid=123&si=abc&ref=tw&id=7#top")
        fb2 = canonical_item_id("Blog", "https://example.com/posts/launch?id=7")
        self.assertEqual(fb1, fb2)
        self.assertTrue(fb1.startswith("blog:sha256:"))
        self.assertEqual(len(fb1.split(":")[-1]), 24)

    def test_cross_run_dedup_skips_api_calls_computes_deltas_and_preserves_zero_billing(self) -> None:
        # Dynamic handler returning higher engagement on pass #2 for specific items and unchanged for others
        state = {"pass": 1}

        def _delta_handler(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/tiktok/search" and state["pass"] == 2:
                data = {
                    "videos": [
                        {
                            "id": "tk-1",
                            "url": "https://www.tiktok.com/@creator1/video/1001?is_from_webapp=1",
                            "text": "How CacheTopic took our channel from 12 views to 1.8M views",
                            "author": {"handle": "creator1"},
                            "views": 1_960_000,  # +120,000 delta
                            "likes": 150_500,    # +8,000 delta
                            "durationSeconds": 58,
                        },
                        {
                            "id": "tk-2",
                            "url": "https://www.tiktok.com/@creator2/video/1002",
                            "text": "Stop wasting 4 hours every week on CacheTopic manual setup",
                            "author": {"handle": "creator2"},
                            "views": 620_000,    # 0 delta -> CACHED
                            "likes": 48_200,
                            "durationSeconds": 45,
                        },
                    ]
                }
                meta = {"runId": "01PASS2TK", "status": "COMPLETED", "costUsd": 0.0}
                if out_path:
                    out_path.write_text(json.dumps(data), encoding="utf-8")
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(meta), "")
            if subcmd == "run" and endpoint == "/free/reddit/search" and state["pass"] == 2:
                data = {
                    "posts": [
                        {
                            "subreddit": "enthusiasts",
                            "title": "Logged 6 weeks of CacheTopic usage: 73% of failures came from poor default settings",
                            "text": "Updated post excerpt.",
                            "likes": 668,        # +50 delta
                            "comments": 155,     # +13 delta
                            "url": "https://old.reddit.com/r/enthusiasts/comments/PAIN001/",
                        },
                        {
                            "subreddit": "reviews",
                            "title": "Honest CacheTopic issue: hidden maintenance costs and flaky sync after update",
                            "text": "Unchanged post.",
                            "likes": 292,        # -12 negative delta!
                            "comments": 88,
                            "url": "https://www.reddit.com/r/reviews/comments/pain002/",
                        },
                    ]
                }
                meta = {"runId": "01PASS2RD", "status": "COMPLETED", "costUsd": 0.0}
                if out_path:
                    out_path.write_text(json.dumps(data), encoding="utf-8")
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(meta), "")
            return None

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "omniviral_cache.sqlite"
            with OmniViralCache(db_path) as cache:
                # Pass #1 (baseline)
                r1 = FakeMonidRunner(topic_hint="CacheTopic", custom_handler=_delta_handler)
                c1 = MonidClient(runner_fn=r1, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                b1_path = run_sweep("CacheTopic", "viral", tmp_path, client=c1, skip_preflight=True, cache=cache)
                b1 = json.loads(b1_path.read_text(encoding="utf-8"))

                # Backdate Pass #1 transcript_cached_at by 1 hour to confirm Pass #2 hit preserves original TTL timestamp
                p1_ts = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
                with cache._lock:
                    with cache._conn:
                        cache._conn.execute("UPDATE seen_items SET transcript_cached_at = ?", (p1_ts,))

                p1_tr_calls = [c for c in r1.calls if "transcript" in (c["endpoint"] or "")]
                self.assertEqual(len(p1_tr_calls), 4)  # 2 TikTok + 2 YouTube transcripts fetched live
                cs1 = b1["cache_summary"]
                expected_keys = {
                    "enabled",
                    "db_name",
                    "ttl_hours",
                    "cache_hits",
                    "live_calls",
                    "api_calls_saved",
                    "new_items",
                    "cached_items",
                    "updated_items",
                    "run_number",
                }
                self.assertEqual(set(cs1.keys()), expected_keys)
                self.assertTrue(cs1["enabled"])
                self.assertEqual(cs1["db_name"], "omniviral_cache.sqlite")
                self.assertEqual(cs1["run_number"], 1)
                self.assertEqual(cs1["cache_hits"], 0)
                self.assertEqual(cs1["new_items"], 6)  # 4 hooks + 2 pains

                # Pass #2 (hits cache for all 4 transcripts, computes deltas)
                state["pass"] = 2
                r2 = FakeMonidRunner(topic_hint="CacheTopic", custom_handler=_delta_handler)
                c2 = MonidClient(runner_fn=r2, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                b2_path = run_sweep("CacheTopic", "viral", tmp_path, client=c2, skip_preflight=True, cache=cache)
                b2 = json.loads(b2_path.read_text(encoding="utf-8"))

                # ZERO live transcript calls executed on Pass #2!
                p2_tr_calls = [c for c in r2.calls if "transcript" in (c["endpoint"] or "")]
                self.assertEqual(len(p2_tr_calls), 0)

                # Cache hit MUST preserve original transcript_cached_at (no silent TTL sliding)
                with cache._lock:
                    row_ts = cache._conn.execute(
                        "SELECT transcript_cached_at FROM seen_items WHERE canonical_id = ?",
                        ("tiktok:1001",),
                    ).fetchone()
                self.assertEqual(row_ts["transcript_cached_at"], p1_ts)

                # Ledger records 4 CACHE_HIT entries with cost_usd == 0.0 and exact "$0.0000" total
                cache_entries = [e for e in b2["runs_ledger"] if e.get("status") == "CACHE_HIT"]
                self.assertEqual(len(cache_entries), 4)
                for ce in cache_entries:
                    self.assertEqual(ce["cost"], "$0.0000")
                    self.assertEqual(ce["cost_usd"], 0.0)
                    self.assertTrue(ce["cache_hit"])
                self.assertEqual(b2["billing_audit"]["total_cost_usd"], "$0.0000")
                self.assertFalse(b2["billing_audit"]["cost_anomaly"])

                cs2 = b2["cache_summary"]
                self.assertEqual(cs2["run_number"], 2)
                self.assertEqual(cs2["cache_hits"], 4)
                self.assertEqual(cs2["api_calls_saved"], 4)
                self.assertEqual(cs2["live_calls"], 3)  # 3 search calls only

                # Verify per-item dedup_status, seen_count, and positive/negative/zero deltas
                hooks_by_cid = {h["canonical_id"]: h for h in b2["viral_hooks"]}
                self.assertEqual(hooks_by_cid["tiktok:1001"]["dedup_status"], "updated")
                self.assertEqual(hooks_by_cid["tiktok:1001"]["seen_count"], 2)
                self.assertEqual(hooks_by_cid["tiktok:1001"]["views_delta"], 120_000)
                self.assertEqual(hooks_by_cid["tiktok:1001"]["likes_delta"], 8_000)
                self.assertTrue(hooks_by_cid["tiktok:1001"]["cache_hit"])

                self.assertEqual(hooks_by_cid["tiktok:1002"]["dedup_status"], "cached")
                self.assertEqual(hooks_by_cid["tiktok:1002"]["seen_count"], 2)
                self.assertEqual(hooks_by_cid["tiktok:1002"]["views_delta"], 0)

                pains_by_cid = {p["canonical_id"]: p for p in b2["pain_points"]}
                self.assertEqual(pains_by_cid["reddit:pain001"]["dedup_status"], "updated")
                self.assertEqual(pains_by_cid["reddit:pain001"]["score_delta"], 50)
                self.assertEqual(pains_by_cid["reddit:pain001"]["comments_delta"], 13)
                self.assertEqual(pains_by_cid["reddit:pain002"]["dedup_status"], "updated")
                self.assertEqual(pains_by_cid["reddit:pain002"]["score_delta"], -12)

    def test_truth_and_hunt_modes_cache_comments_and_skip_redundant_calls(self) -> None:
        for mode_name, comment_ep in (("truth", "/free/reddit/comments"), ("hunt", "/free/youtube/comments")):
            with self.subTest(mode=mode_name):
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_p = Path(tmp)
                    with OmniViralCache(tmp_p / "cache.sqlite") as cache:
                        r1 = FakeMonidRunner(topic_hint="ModeCache")
                        c1 = MonidClient(runner_fn=r1, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                        run_sweep("ModeCache", mode_name, tmp_p, client=c1, skip_preflight=True, cache=cache)
                        self.assertGreaterEqual(sum(1 for c in r1.calls if c["endpoint"] == comment_ep), 1)

                        r2 = FakeMonidRunner(topic_hint="ModeCache")
                        c2 = MonidClient(runner_fn=r2, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                        b2_p = run_sweep("ModeCache", mode_name, tmp_p, client=c2, skip_preflight=True, cache=cache)
                        b2 = json.loads(b2_p.read_text(encoding="utf-8"))
                        self.assertEqual(sum(1 for c in r2.calls if c["endpoint"] == comment_ep), 0)
                        self.assertGreaterEqual(b2["cache_summary"]["cache_hits"], 2)
                        self.assertEqual(b2["billing_audit"]["total_cost_usd"], "$0.0000")

    def test_no_cache_refresh_cache_and_ttl_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            # 1. cache=None -> no cache_summary and no dedup fields (100% backwards compat)
            r0 = FakeMonidRunner(topic_hint="NoCacheTopic")
            c0 = MonidClient(runner_fn=r0, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
            b0 = json.loads(run_sweep("NoCacheTopic", "viral", tmp_p, client=c0, skip_preflight=True, cache=None).read_text(encoding="utf-8"))
            self.assertNotIn("cache_summary", b0)
            self.assertNotIn("dedup_status", b0["viral_hooks"][0])

            # 2. Populate cache then test refresh_cache=True bypasses cache
            db_p = tmp_p / "ttl.sqlite"
            with OmniViralCache(db_p) as cache:
                r1 = FakeMonidRunner(topic_hint="RefreshTopic")
                c1 = MonidClient(runner_fn=r1, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                run_sweep("RefreshTopic", "viral", tmp_p, client=c1, skip_preflight=True, cache=cache)

                r2 = FakeMonidRunner(topic_hint="RefreshTopic")
                c2 = MonidClient(runner_fn=r2, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                b2 = json.loads(
                    run_sweep(
                        "RefreshTopic",
                        "viral",
                        tmp_p,
                        client=c2,
                        skip_preflight=True,
                        cache=cache,
                        refresh_cache=True,
                    ).read_text(encoding="utf-8")
                )
                self.assertEqual(b2["cache_summary"]["cache_hits"], 0)
                self.assertEqual(sum(1 for c in r2.calls if "transcript" in (c["endpoint"] or "")), 4)
                self.assertTrue(all(h["dedup_status"] == "updated" for h in b2["viral_hooks"]))

                # 3. Backdate transcript_cached_at by 200 hours -> TTL=168h expires and re-fetches live
                stale_ts = (datetime.now(timezone.utc) - timedelta(hours=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
                with cache._lock:
                    with cache._conn:
                        cache._conn.execute("UPDATE seen_items SET transcript_cached_at = ?", (stale_ts,))

                r3 = FakeMonidRunner(topic_hint="RefreshTopic")
                c3 = MonidClient(runner_fn=r3, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
                b3 = json.loads(
                    run_sweep(
                        "RefreshTopic",
                        "viral",
                        tmp_p,
                        client=c3,
                        skip_preflight=True,
                        cache=cache,
                        cache_ttl_hours=168.0,
                    ).read_text(encoding="utf-8")
                )
                self.assertEqual(b3["cache_summary"]["cache_hits"], 0)
                self.assertEqual(sum(1 for c in r3.calls if "transcript" in (c["endpoint"] or "")), 4)

    def test_history_cli_missing_db_and_json_csv_md_exports_with_formula_neutralization(self) -> None:
        parser = omniviral_cli.build_parser()

        # Verify neutralize_csv_cell on all dangerous prefixes while preserving negative numeric deltas
        for payload in ("=CMD|' /C calc'!A0", "+SUM(A1:A2)", "-1+1", "@SUM(1+1)", "\t=1+1", "\r=1+1", "  =HYPERLINK()"):
            res = neutralize_csv_cell(payload)
            self.assertTrue(isinstance(res, str) and res.startswith("'"), f"Failed to neutralize {payload!r} -> {res!r}")
        self.assertEqual(neutralize_csv_cell(-42), -42)
        self.assertEqual(neutralize_csv_cell(120000), 120000)
        self.assertEqual(neutralize_csv_cell("Clean editorial title"), "Clean editorial title")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # 1. Missing DB exits 1 cleanly and NEVER creates an empty DB file
            missing_db = tmp_p / "absent.sqlite"
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_missing = omniviral_cli.cmd_history(parser.parse_args(["history", "--db", str(missing_db)]))
            self.assertEqual(rc_missing, 1)
            self.assertFalse(missing_db.exists())
            self.assertIn("[ERROR]", err_buf.getvalue())

            # 2. Populate DB with formula-injection title + negative delta + synthetic secret redaction
            fake_secret = "monid" + "_" + "cacheLeakTest987654"
            db_p = tmp_p / "trend.sqlite"
            with OmniViralCache(db_p) as cache:
                hooks_p1 = [
                    {
                        "platform": "TikTok",
                        "title": f"=HYPERLINK(\"http://evil\") {fake_secret}",
                        "author": "@formula",
                        "views": 1000,
                        "likes": 100,
                        "duration_sec": 30,
                        "url": "https://www.tiktok.com/@formula/video/999001",
                        "opening_transcript": "Test hook",
                        "core_skeleton": "Skeleton",
                        "full_transcript": "Full",
                        "hook_type": "direct_value",
                        "hook_mechanism": "Direct",
                        "run_id": "01R1",
                    }
                ]
                cache.commit_sweep(
                    topic="FormulaTopic",
                    mode="viral",
                    started_at="2026-12-30T10:00:00Z",
                    finished_at="2026-12-30T10:00:05Z",
                    viral_hooks=hooks_p1,
                    pain_points=[],
                    ledger=[{"runId": "01R1", "endpoint": "sft /free/tiktok/search", "cost": "$0.0000", "cost_usd": 0.0, "status": "COMPLETED"}],
                    total_cost_usd=0.0,
                    total_cost_display="$0.0000",
                    balance_before="$5.00 USD",
                    balance_after="$5.00 USD",
                )
                hooks_p2 = [dict(hooks_p1[0], views=950, likes=95, cache_hit=True)]  # -50 negative views_delta
                cache.commit_sweep(
                    topic="FormulaTopic",
                    mode="viral",
                    started_at="2026-12-31T10:00:00Z",
                    finished_at="2026-12-31T10:00:05Z",
                    viral_hooks=hooks_p2,
                    pain_points=[],
                    ledger=[{"runId": "cache-hit", "endpoint": "sft /free/tiktok/transcript", "cost": "$0.0000", "cost_usd": 0.0, "status": "CACHE_HIT", "cache_hit": True}],
                    total_cost_usd=0.0,
                    total_cost_display="$0.0000",
                    balance_before="$5.00 USD",
                    balance_after="$5.00 USD",
                )

            out_json = tmp_p / "out.json"
            out_csv = tmp_p / "out.csv"
            out_md = tmp_p / "out.md"
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc_ok = omniviral_cli.cmd_history(
                    parser.parse_args(
                        [
                            "history",
                            "--db",
                            str(db_p),
                            "--topic",
                            "FormulaTopic",
                            "--export-json",
                            str(out_json),
                            "--export-csv",
                            str(out_csv),
                            "--export-md",
                            str(out_md),
                        ]
                    )
                )
            self.assertEqual(rc_ok, 0)
            self.assertTrue(out_json.is_file() and out_csv.is_file() and out_md.is_file())

            # Verify JSON export
            jdata = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(jdata["total_runs"], 2)
            self.assertEqual(jdata["total_api_calls_saved"], 1)
            self.assertEqual(jdata["cumulative_cost_display"], "$0.0000")
            self.assertNotIn(fake_secret, out_json.read_text(encoding="utf-8"))

            # Verify CSV export: text formula neutralized with leading ', numeric negative delta preserved as '-50'
            with out_csv.open("r", encoding="utf-8", newline="") as fh:
                csv_rows = list(csv.DictReader(fh))
            self.assertEqual(len(csv_rows), 2)
            self.assertTrue(csv_rows[0]["title"].startswith("'="))
            self.assertNotIn(fake_secret, csv_rows[0]["title"])
            self.assertEqual(csv_rows[0]["views_delta"], "-50")

            # Verify Markdown export
            md_txt = out_md.read_text(encoding="utf-8")
            self.assertIn("trend.sqlite", md_txt)
            self.assertIn("$0.0000", md_txt)
            self.assertNotIn(fake_secret, md_txt)
            self.assertNotIn(str(tmp_p), md_txt)


if __name__ == "__main__":
    unittest.main()
