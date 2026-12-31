"""Tests for /viral, /truth, /hunt mode parity, dynamic hook classification, and topic-isolated synthesis."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.omniviral.client import MonidClient
from scripts.omniviral.modes import SCHEMA_VERSION, run_sweep
from scripts.omniviral.synthesis import (
    BANNED_AI_CLICHES,
    classify_hook_mechanism,
    contains_banned_cliche,
    synthesize_drafts,
)
from tests.fixtures import FakeMonidRunner


class TestModesAndSynthesis(unittest.TestCase):
    def test_viral_mode_parallel_two_transcripts_per_platform_and_neutral_query(self) -> None:
        runner = FakeMonidRunner(topic_hint="Espresso Grinder")
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("Espresso Grinder", "viral", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        self.assertEqual(bundle["schema_version"], SCHEMA_VERSION)
        self.assertEqual(bundle["mode"], "viral")
        self.assertEqual(bundle["billing_audit"]["total_cost_usd"], "$0.0000")

        # Verify YouTube query is neutral (not hardcoded "workflow")
        yt_search_calls = [c for c in runner.calls if c["endpoint"] == "/free/youtube/search"]
        self.assertEqual(len(yt_search_calls), 1)
        self.assertEqual(yt_search_calls[0]["body"]["query"], "Espresso Grinder")

        # Verify up to 2 TikTok + 2 YouTube transcripts extracted with opening + skeleton + full
        tk_hooks = [h for h in bundle["viral_hooks"] if h["platform"] == "TikTok"]
        yt_hooks = [h for h in bundle["viral_hooks"] if h["platform"] == "YouTube"]
        self.assertEqual(len(tk_hooks), 2)
        self.assertEqual(len(yt_hooks), 2)
        for h in bundle["viral_hooks"]:
            self.assertTrue(h["opening_transcript"])
            self.assertTrue(h["core_skeleton"])
            self.assertTrue(h["full_transcript"])
            self.assertTrue(h["hook_type"])
            self.assertTrue(h["hook_mechanism"])

        # Dynamic hook_mechanism differs across distinct hooks
        mechanisms = {h["hook_mechanism"] for h in bundle["viral_hooks"]}
        self.assertGreaterEqual(len(mechanisms), 2)

        # Reddit pain points present with classified pain_category
        self.assertGreaterEqual(len(bundle["pain_points"]), 2)
        for p in bundle["pain_points"]:
            self.assertTrue(p.get("pain_category"))

        # Verify all drafts pass banned cliché guard
        for text in bundle["drafts"].values():
            self.assertEqual(contains_banned_cliche(text), [])

    def test_truth_mode_skips_tiktok_fetches_yt_reviews_and_reddit_comments_builds_matrix(self) -> None:
        runner = FakeMonidRunner(topic_hint="Notion Calendar")
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("Notion Calendar", "truth", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        endpoints_called = [c["endpoint"] for c in runner.calls if c["subcommand"] == "run"]
        # Must NOT call any TikTok endpoint in /truth mode
        self.assertFalse(any("tiktok" in (ep or "") for ep in endpoints_called))
        self.assertIn("/free/youtube/search", endpoints_called)
        self.assertIn("/free/youtube/transcript", endpoints_called)
        self.assertIn("/free/reddit/search", endpoints_called)
        self.assertIn("/free/reddit/comments", endpoints_called)

        # 2-3 YouTube review transcripts collected
        yt_hooks = [h for h in bundle["viral_hooks"] if h["platform"] == "YouTube"]
        self.assertGreaterEqual(len(yt_hooks), 2)
        self.assertLessEqual(len(yt_hooks), 3)

        # Red-vs-Blue truth_matrix populated with hook_type & pain_category linkage
        matrix = bundle["mode_insights"]["truth_matrix"]
        self.assertGreaterEqual(len(matrix["blue_claims"]), 2)
        self.assertGreaterEqual(len(matrix["red_friction"]), 2)
        for bc in matrix["blue_claims"]:
            self.assertTrue(bc.get("hook_type"))
        for rf in matrix["red_friction"]:
            self.assertTrue(rf.get("pain_category"))
        self.assertTrue(matrix["verdict_summary"])
        self.assertTrue(matrix["recommended_for"])
        self.assertTrue(matrix["avoid_if"])
        self.assertGreaterEqual(len(bundle["comments_evidence"]), 2)

        for text in bundle["drafts"].values():
            self.assertIn("Notion Calendar", text)
            self.assertEqual(contains_banned_cliche(text), [])

    def test_hunt_mode_skips_transcripts_fetches_comments_and_builds_opportunities(self) -> None:
        runner = FakeMonidRunner(topic_hint="PDF Invoice")
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("PDF Invoice", "hunt", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        endpoints_called = [c["endpoint"] for c in runner.calls if c["subcommand"] == "run"]
        # Must NOT waste calls on video transcripts in /hunt mode
        self.assertFalse(any("transcript" in (ep or "") for ep in endpoints_called))
        self.assertIn("/free/reddit/search", endpoints_called)
        self.assertIn("/free/youtube/comments", endpoints_called)
        self.assertIn("/free/tiktok/comments", endpoints_called)

        opps = bundle["mode_insights"]["opportunities"]
        self.assertGreaterEqual(len(opps), 3)
        required_keys = {"pain_quote", "source_url", "platform", "pain_category", "existing_flaw", "mvp_angle"}
        for opp in opps:
            self.assertTrue(required_keys.issubset(opp.keys()))
            self.assertTrue(opp["pain_quote"])
            self.assertTrue(opp["pain_category"])
            self.assertTrue(opp["source_url"].startswith("https://"))
            self.assertTrue(opp["mvp_angle"])

        for text in bundle["drafts"].values():
            self.assertIn("PDF Invoice", text)
            self.assertEqual(contains_banned_cliche(text), [])

    def test_topic_isolation_and_no_hardcoded_claude_mcp_boilerplate(self) -> None:
        topics = ("Espresso Grinder", "Linear Issue Tracker")
        bundles: list[dict] = []
        for topic in topics:
            runner = FakeMonidRunner(topic_hint=topic)
            client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
            with tempfile.TemporaryDirectory() as tmp:
                p = run_sweep(topic, "viral", Path(tmp), client=client, skip_preflight=True)
                bundles.append(json.loads(p.read_text(encoding="utf-8")))

        d0 = bundles[0]["drafts"]
        d1 = bundles[1]["drafts"]
        for key in ("x_post", "xiaohongshu", "douyin_3s"):
            self.assertNotEqual(d0[key], d1[key])
            self.assertIn("Espresso Grinder", d0[key])
            self.assertIn("Linear Issue Tracker", d1[key])
            # Zero hardcoded Claude Code / MCP / CLAUDE.md leakage
            for leaked in ("Claude Code", "CLAUDE.md", "MCP", "确定性 Skill", "自检门禁"):
                self.assertNotIn(leaked, d0[key])
                self.assertNotIn(leaked, d1[key])

    def test_hook_classifier_and_partial_empty_draft_graceful_templates(self) -> None:
        ht1, hm1 = classify_hook_mechanism("My last clip got 6 views. This one hit 2.6 million views.")
        ht2, hm2 = classify_hook_mechanism("Stop making this huge mistake every morning.", title="Morning routine")
        ht3, hm3 = classify_hook_mechanism("How to automate weekly reports in 30 seconds for $0?", title="Automation")
        self.assertEqual(ht1, "numeric_contrast")
        self.assertEqual(ht2, "contrarian_myth")
        self.assertIn(ht3, ("cost_speed_collapse", "curiosity_gap"))
        self.assertEqual(len({hm1, hm2, hm3}), 3)

        # Partial data: hooks only, pains only, all empty
        for hooks, pains in (
            ([{"platform": "YouTube", "views": 50000, "title": "Demo", "opening_transcript": "Look at this 10x result", "hook_mechanism": "Contrast"}], []),
            ([], [{"subreddit": "r/test", "score": 99, "title": "Manual export takes 3 hours", "excerpt": "Too slow"}]),
            ([], []),
        ):
            drafts = synthesize_drafts(
                topic="SVG Optimizer",
                mode="viral",
                viral_hooks=hooks,
                pain_points=pains,
            )
            for key in ("x_post", "xiaohongshu", "douyin_3s"):
                self.assertIn("SVG Optimizer", drafts[key])
                for cliche in BANNED_AI_CLICHES:
                    self.assertNotIn(cliche, drafts[key])


if __name__ == "__main__":
    unittest.main()
