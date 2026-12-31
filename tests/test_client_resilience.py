"""Fault-injection and resilience tests for MonidClient and sweep pipelines (100% offline)."""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.omniviral.client import MonidClient, safe_int, safe_json_loads
from scripts.omniviral.guard import redact_sensitive
from scripts.omniviral.modes import extract_transcript_parts, run_sweep
from tests.fixtures import FakeMonidRunner


class TestClientResilience(unittest.TestCase):
    def test_missing_binary_and_unauthenticated_whoami_guidance(self) -> None:
        runner = FakeMonidRunner()
        client_missing = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: None)
        pre = client_missing.preflight_check()
        self.assertFalse(pre.ok)
        self.assertFalse(pre.binary_found)
        self.assertIn("npm install -g @monid-ai/cli", pre.guidance)
        self.assertEqual(runner.call_count, 0)

        def raise_fnf(cmd, *, timeout, env):
            raise FileNotFoundError("monid not found")

        client_fnf = MonidClient(runner_fn=raise_fnf, sleep_fn=lambda _: None, which_fn=lambda _: "/fake/monid")
        pre_fnf = client_fnf.preflight_check()
        self.assertFalse(pre_fnf.ok)
        self.assertFalse(pre_fnf.binary_found)

        runner_unauth = FakeMonidRunner(whoami_rc=1, whoami_stdout="", whoami_stderr="No active API key found")
        client_unauth = MonidClient(
            runner_fn=runner_unauth, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid"
        )
        pre_unauth = client_unauth.preflight_check()
        self.assertFalse(pre_unauth.ok)
        self.assertTrue(pre_unauth.binary_found)
        self.assertFalse(pre_unauth.authenticated)
        self.assertIn("monid keys add -l main", pre_unauth.guidance)

    def test_timeout_on_run_and_balance_caught_cleanly(self) -> None:
        def timeout_runner(cmd, *, timeout, env):
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout)

        client = MonidClient(
            runner_fn=timeout_runner,
            sleep_fn=lambda _: None,
            which_fn=lambda _: "/usr/bin/monid",
            short_timeout_sec=15.0,
            run_timeout_sec=65.0,
        )
        self.assertEqual(client.get_balance(), "N/A")
        with tempfile.TemporaryDirectory() as tmp:
            res = client.call_free_endpoint("/free/youtube/search", {"query": "test"}, Path(tmp), "t_timeout")
            self.assertEqual(res.status, "TIMEOUT")
            self.assertEqual(res.cost_display, "UNKNOWN")
            self.assertIsNone(res.payload)

        def os_error_runner(cmd, *, timeout, env):
            raise OSError("Permission denied executing binary")

        client_os = MonidClient(runner_fn=os_error_runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            res_os = client_os.call_free_endpoint("/free/youtube/search", {"query": "test"}, Path(tmp), "t_oserr")
            self.assertEqual(res_os.status, "ERROR")
            self.assertIn("OS error", res_os.error)

    def test_transient_429_retries_with_mocked_sleep_and_succeeds(self) -> None:
        attempts = {"count": 0}
        slept: list[float] = []

        def flaky_429(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/reddit/search":
                attempts["count"] += 1
                if attempts["count"] <= 2:
                    meta = {"runId": f"01RETRY{attempts['count']}", "status": "RATE_LIMITED", "statusCode": 429}
                    if save_path:
                        save_path.write_text(json.dumps(meta), encoding="utf-8")
                    return subprocess.CompletedProcess(cmd, 1, json.dumps(meta), "HTTP 429 Too Many Requests")
            return None

        runner = FakeMonidRunner(topic_hint="Obsidian", custom_handler=flaky_429)
        client = MonidClient(
            runner_fn=runner,
            sleep_fn=lambda s: slept.append(s),
            which_fn=lambda _: "/usr/bin/monid",
            max_retries=2,
            base_backoff_sec=0.5,
            max_backoff_sec=2.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = client.call_free_endpoint("/free/reddit/search", {"query": "Obsidian"}, Path(tmp), "rd_retry")
            self.assertEqual(res.status, "COMPLETED")
            self.assertEqual(res.attempts, 3)
            self.assertEqual(slept, [0.5, 1.0])
            self.assertIsInstance(res.payload, dict)

    def test_quota_exhaustion_trips_circuit_breaker_and_preserves_partial_data(self) -> None:
        def quota_handler(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/tiktok/search":
                meta = {
                    "runId": "01QUOTA",
                    "status": "FAILED",
                    "error": "Free daily limit 200/day quota exceeded",
                }
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 1, json.dumps(meta), "Quota exceeded 200/day")
            return None

        runner = FakeMonidRunner(topic_hint="Docker", custom_handler=quota_handler)
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            r1 = client.call_free_endpoint("/free/tiktok/search", {"query": "Docker"}, Path(tmp), "q1")
            self.assertEqual(r1.status, "QUOTA_EXCEEDED")
            self.assertTrue(client.quota_tripped)
            calls_after_trip = runner.call_count

            # Subsequent call is short-circuited without spawning subprocess
            r2 = client.call_free_endpoint("/free/youtube/search", {"query": "Docker"}, Path(tmp), "q2")
            self.assertEqual(r2.status, "CIRCUIT_OPEN")
            self.assertEqual(runner.call_count, calls_after_trip)
            self.assertTrue(any("circuit breaker" in w.lower() for w in client.get_warnings()))

    def test_404_candidate_falls_through_cleanly_at_zero_cost(self) -> None:
        def not_found_first(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/tiktok/transcript" and "1001" in str(body.get("video", "")):
                meta = {"runId": "01NF404", "status": "NOT_FOUND", "statusCode": 404, "costUsd": 0.0}
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 1, json.dumps(meta), "404 Video not found")
            return None

        runner = FakeMonidRunner(topic_hint="SQLite", custom_handler=not_found_first)
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("SQLite", "viral", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

            tk_hooks = [h for h in bundle["viral_hooks"] if h["platform"] == "TikTok"]
            self.assertGreaterEqual(len(tk_hooks), 1)
            self.assertNotIn("1001", tk_hooks[0]["url"])

            nf_entries = [e for e in bundle["runs_ledger"] if e["status"] == "NOT_FOUND_404"]
            self.assertEqual(len(nf_entries), 1)
            self.assertEqual(nf_entries[0]["cost"], "$0.0000")

    def test_malformed_json_non_dict_payload_empty_balance_and_ulid_429_no_false_positive(self) -> None:
        # Helpers
        self.assertIsNone(safe_json_loads("{truncated"))
        self.assertEqual(safe_int("1,234"), 1234)
        self.assertEqual(safe_int("2.5K"), 2500)
        self.assertEqual(safe_int("invalid", default=7), 7)
        self.assertEqual(safe_int(True, default=0), 0)

        def weird_handler(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "balance":
                return subprocess.CompletedProcess(cmd, 0, "   \n\n  ", "")
            if subcmd == "run" and endpoint == "/free/tiktok/search":
                # Truncated run.json + invalid out.json
                if save_path:
                    save_path.write_text('{"runId": "01TRUNC', encoding="utf-8")
                if out_path:
                    out_path.write_text("not valid json {{{", encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, "not json", "")
            if subcmd == "run" and endpoint == "/free/youtube/search":
                # Non-dict JSON list payload
                if save_path:
                    save_path.write_text(json.dumps({"runId": "01LIST", "status": "COMPLETED", "costUsd": 0}), encoding="utf-8")
                if out_path:
                    out_path.write_text('["unexpected", "list"]', encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if subcmd == "run" and endpoint == "/free/reddit/search":
                # ULID literally containing 429 and 404 must NOT false-positive
                meta = {"runId": "01MAW429404OK", "status": "COMPLETED", "costUsd": 0}
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                if out_path:
                    out_path.write_text(json.dumps({"posts": []}), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(meta), "")
            return None

        runner = FakeMonidRunner(topic_hint="EdgeCase", custom_handler=weird_handler)
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        self.assertEqual(client.get_balance(), "N/A")
        with tempfile.TemporaryDirectory() as tmp:
            r_trunc = client.call_free_endpoint("/free/tiktok/search", {"query": "x"}, Path(tmp), "trunc")
            self.assertEqual(r_trunc.status, "ERROR")
            self.assertIsNone(r_trunc.payload)

            r_list = client.call_free_endpoint("/free/youtube/search", {"query": "x"}, Path(tmp), "non_dict")
            self.assertEqual(r_list.payload, ["unexpected", "list"])

            r_ulid = client.call_free_endpoint("/free/reddit/search", {"query": "x"}, Path(tmp), "ulid_ok")
            self.assertEqual(r_ulid.status, "COMPLETED")
            self.assertEqual(r_ulid.run_id, "01MAW429404OK")

    def test_stale_output_files_deleted_before_run(self) -> None:
        def failing_runner(cmd, *, timeout, env):
            return subprocess.CompletedProcess(cmd, 1, "", "upstream 500 error")

        client = MonidClient(runner_fn=failing_runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            stale_out = out_dir / "stale_tag.out.json"
            stale_run = out_dir / "stale_tag.run.json"
            stale_out.write_text(json.dumps({"videos": [{"title": "STALE CACHE"}]}), encoding="utf-8")
            stale_run.write_text(json.dumps({"runId": "STALE_RUN", "status": "COMPLETED"}), encoding="utf-8")

            res = client.call_free_endpoint("/free/tiktok/search", {"query": "x"}, out_dir, "stale_tag")
            self.assertEqual(res.status, "ERROR")
            self.assertIsNone(res.payload)
            self.assertNotEqual(res.run_id, "STALE_RUN")
            self.assertFalse(stale_out.exists())
            self.assertFalse(stale_run.exists())

    def test_music_only_transcript_degrades_gracefully_and_partial_platform_failure_survives(self) -> None:
        self.assertEqual(extract_transcript_parts({"segments": [{"text": "[Music]"}, {"text": "♪"}]}), ("", "", ""))
        self.assertEqual(extract_transcript_parts({"text": "[Applause] (music)   "}), ("", "", ""))
        self.assertEqual(extract_transcript_parts(None), ("", "", ""))

        def partial_handler(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/tiktok/search":
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=65.0)
            if subcmd == "run" and endpoint == "/free/youtube/transcript" and "demoVid0001" in str(body.get("video", "")):
                meta = {"runId": "01MUSIC", "status": "COMPLETED", "costUsd": 0}
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                if out_path:
                    out_path.write_text(json.dumps({"segments": [{"text": "[Music]"}]}), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(meta), "")
            return None

        runner = FakeMonidRunner(topic_hint="Markdown Notes", custom_handler=partial_handler)
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("Markdown Notes", "viral", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(bundle["viral_hooks"]), 1)
            self.assertGreaterEqual(len(bundle["pain_points"]), 1)
            self.assertTrue(len(bundle["warnings"]) >= 2)
            self.assertTrue(len(bundle["failures"]) >= 1)

    def test_secret_and_home_path_redaction(self) -> None:
        # Build synthetic strings dynamically so test source itself holds zero literal secrets/paths
        fake_monid = "monid" + "_" + "syntheticKey998877"
        fake_sk = "sk" + "-" + "syntheticOpenAI123456"
        fake_bearer = "Bear" + "er " + "eyJhbGciOiJIUzI1NiJ9.syntheticPayload"
        fake_mac = "/" + "Users" + "/alice_demo/private/token.env"
        fake_linux = "/" + "home" + "/bob_demo/.monid/config.json"
        fake_win = "C:\\" + "Users" + "\\carol_demo\\AppData\\key.txt"

        raw_err = (
            f"Auth failed for {fake_monid} and {fake_sk} with header {fake_bearer} "
            f"reading {fake_mac}, {fake_linux}, and {fake_win}"
        )
        redacted = redact_sensitive(raw_err)
        for sensitive in (fake_monid, fake_sk, "eyJhbGciOiJIUzI1NiJ9", "alice_demo", "bob_demo", "carol_demo"):
            self.assertNotIn(sensitive, redacted)
        self.assertIn("[REDACTED_MONID_KEY]", redacted)
        self.assertIn("[REDACTED_API_KEY]", redacted)
        self.assertIn("[REDACTED_TOKEN]", redacted)
        self.assertIn("[REDACTED_PATH]", redacted)

        # Verify persisted bundle redacts errors coming from stderr
        def leaky_stderr(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/tiktok/search":
                return subprocess.CompletedProcess(cmd, 1, "", raw_err)
            return None

        runner = FakeMonidRunner(topic_hint="RedactionTest", custom_handler=leaky_stderr)
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("RedactionTest", "viral", Path(tmp), client=client, skip_preflight=True)
            persisted = bundle_path.read_text(encoding="utf-8")
            for sensitive in (fake_monid, fake_sk, "eyJhbGciOiJIUzI1NiJ9", "alice_demo", "bob_demo", "carol_demo"):
                self.assertNotIn(sensitive, persisted)


if __name__ == "__main__":
    unittest.main()
