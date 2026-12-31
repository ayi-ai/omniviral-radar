"""End-to-end CLI integration tests with global subprocess.run blocker + repo/artifact hygiene scan."""
from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import omniviral_cli
from scripts.omniviral.client import MonidClient
from tests.fixtures import FakeMonidRunner

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_JSON = REPO_ROOT / "examples" / "claude_code_live_demo.json"


class TestCLIIntegrationAndHygiene(unittest.TestCase):
    def setUp(self) -> None:
        # Global guard asserting ZERO real subprocess.run invocations occur during any test
        self._subprocess_patcher = mock.patch.object(
            subprocess,
            "run",
            side_effect=AssertionError("FORBIDDEN: Real subprocess.run called during offline test suite!"),
        )
        self._subprocess_patcher.start()

    def tearDown(self) -> None:
        self._subprocess_patcher.stop()

    def test_self_test_and_render_report_subcommands(self) -> None:
        parser = omniviral_cli.build_parser()

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = omniviral_cli.cmd_self_test(parser.parse_args(["self-test"]))
        self.assertEqual(rc, 0)
        self.assertIn("[PASS]", buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            out_html = Path(tmp) / "rendered.html"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = omniviral_cli.cmd_render_report(
                    parser.parse_args(["render-report", "--data", str(DEMO_JSON), "--out", str(out_html)])
                )
            self.assertEqual(rc, 0)
            self.assertTrue(out_html.exists())
            content = out_html.read_text(encoding="utf-8")
            self.assertIn("Claude Code", content)
            self.assertIn("$0.0000", content)

            # P2: render-report handles missing / corrupt JSON cleanly with non-zero exit code
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_missing = omniviral_cli.cmd_render_report(
                    parser.parse_args(["render-report", "--data", str(Path(tmp) / "nope.json"), "--out", str(out_html)])
                )
            self.assertEqual(rc_missing, 1)
            self.assertIn("[ERROR]", err_buf.getvalue())

            bad_json = Path(tmp) / "corrupt.json"
            bad_json.write_text("{broken json", encoding="utf-8")
            err_buf2 = io.StringIO()
            with redirect_stderr(err_buf2):
                rc_corrupt = omniviral_cli.cmd_render_report(
                    parser.parse_args(["render-report", "--data", str(bad_json), "--out", str(out_html)])
                )
            self.assertEqual(rc_corrupt, 1)
            self.assertIn("[ERROR]", err_buf2.getvalue())

    def test_doctor_subcommand_ready_and_missing(self) -> None:
        parser = omniviral_cli.build_parser()
        args = parser.parse_args(["doctor"])

        runner_ok = FakeMonidRunner()
        client_ok = MonidClient(runner_fn=runner_ok, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_ok = omniviral_cli.cmd_doctor(args, client=client_ok)
        self.assertEqual(rc_ok, 0)
        self.assertIn("Binary found  : YES", buf.getvalue())
        self.assertIn("Authenticated : YES", buf.getvalue())

        client_missing = MonidClient(runner_fn=runner_ok, sleep_fn=lambda _: None, which_fn=lambda _: None)
        buf_err = io.StringIO()
        with redirect_stdout(buf_err):
            rc_missing = omniviral_cli.cmd_doctor(args, client=client_missing)
        self.assertEqual(rc_missing, 1)
        self.assertIn("Binary found  : NO", buf_err.getvalue())

    def test_sweep_end_to_end_and_open_uses_file_uri(self) -> None:
        parser = omniviral_cli.build_parser()
        runner = FakeMonidRunner(topic_hint="Astro Framework")
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            # Directory name with space to verify Path.as_uri() encoding
            out_dir = Path(tmp) / "output with space"
            args = parser.parse_args(
                ["sweep", "--topic", "Astro Framework", "--mode", "viral", "--out", str(out_dir), "--open"]
            )
            opened_uris: list[str] = []
            buf = io.StringIO()
            with mock.patch.object(omniviral_cli.webbrowser, "open", side_effect=lambda u: opened_uris.append(u)):
                with redirect_stdout(buf):
                    rc = omniviral_cli.cmd_sweep(args, client=client)

            self.assertEqual(rc, 0)
            self.assertEqual(len(opened_uris), 1)
            self.assertTrue(opened_uris[0].startswith("file://"))
            self.assertIn("output%20with%20space", opened_uris[0])

            bundle = json.loads((out_dir / "omniviral_bundle.json").read_text(encoding="utf-8"))
            report_html = (out_dir / "report.html").read_text(encoding="utf-8")
            self.assertEqual(bundle["topic"], "Astro Framework")
            self.assertEqual(bundle["billing_audit"]["total_cost_usd"], "$0.0000")
            self.assertIn("cache_summary", bundle)
            self.assertEqual(bundle["cache_summary"]["db_name"], "omniviral_cache.sqlite")
            self.assertTrue((out_dir / "omniviral_cache.sqlite").is_file())
            self.assertIn("Astro Framework", report_html)

            # Verify generated artifacts contain zero secrets or current user home paths
            self._assert_clean_text(json.dumps(bundle, ensure_ascii=False), "generated bundle")
            self._assert_clean_text(report_html, "generated report.html")

        # Verify --no-cache omits cache_summary and does not create omniviral_cache.sqlite
        runner_nc = FakeMonidRunner(topic_hint="Stateless Topic")
        client_nc = MonidClient(runner_fn=runner_nc, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp_nc:
            args_nc = parser.parse_args(
                ["sweep", "--topic", "Stateless Topic", "--mode", "viral", "--out", tmp_nc, "--no-cache", "--skip-preflight"]
            )
            buf_nc = io.StringIO()
            with redirect_stdout(buf_nc):
                rc_nc = omniviral_cli.cmd_sweep(args_nc, client=client_nc)
            self.assertEqual(rc_nc, 0)
            bundle_nc = json.loads((Path(tmp_nc) / "omniviral_bundle.json").read_text(encoding="utf-8"))
            self.assertNotIn("cache_summary", bundle_nc)
            self.assertFalse((Path(tmp_nc) / "omniviral_cache.sqlite").exists())

        # Also verify /truth and /hunt end-to-end CLI sweeps render mode-specific panels
        for mode_name, expected_id in (("truth", 'id="truth-panel"'), ("hunt", 'id="hunt-panel"')):
            mode_runner = FakeMonidRunner(topic_hint="Vector DB")
            mode_client = MonidClient(
                runner_fn=mode_runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid"
            )
            with tempfile.TemporaryDirectory() as tmp_m:
                args_m = parser.parse_args(
                    ["sweep", "--topic", "Vector DB", "--mode", mode_name, "--out", tmp_m, "--skip-preflight"]
                )
                buf_m = io.StringIO()
                with redirect_stdout(buf_m):
                    rc_m = omniviral_cli.cmd_sweep(args_m, client=mode_client)
                self.assertEqual(rc_m, 0)
                html_m = (Path(tmp_m) / "report.html").read_text(encoding="utf-8")
                self.assertIn(expected_id, html_m)
                self._assert_clean_text(html_m, f"generated {mode_name} report.html")

    def test_pro_dry_run_quote_only_and_confirmed_execution(self) -> None:
        parser = omniviral_cli.build_parser()

        # 1. Unconfirmed --pro runs read-only inspect ONLY (0 paid `monid run` calls)
        runner_dry = FakeMonidRunner(topic_hint="AI Coding")
        client_dry = MonidClient(runner_fn=runner_dry, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            args_dry = parser.parse_args(
                [
                    "sweep",
                    "--topic",
                    "AI Coding",
                    "--mode",
                    "viral",
                    "--out",
                    tmp,
                    "--pro",
                    "--pro-endpoint",
                    "anyapi:/twitter.search",
                    "--max-cost-usd",
                    "0.01",
                ]
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = omniviral_cli.cmd_sweep(args_dry, client=client_dry)
            self.assertEqual(rc, 0)
            self.assertIn("DRY-RUN COMPLETE", buf.getvalue())
            self.assertIn("0 paid", buf.getvalue())
            paid_runs = [c for c in runner_dry.calls if c["subcommand"] == "run" and c["provider"] != "sft"]
            self.assertEqual(len(paid_runs), 0)
            inspect_calls = [c for c in runner_dry.calls if c["subcommand"] == "inspect"]
            self.assertEqual(len(inspect_calls), 1)

        # 2. Over-budget --pro rejected with 0 paid runs
        runner_over = FakeMonidRunner(topic_hint="AI Coding")
        client_over = MonidClient(runner_fn=runner_over, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            args_over = parser.parse_args(
                [
                    "sweep",
                    "--topic",
                    "AI Coding",
                    "--out",
                    tmp,
                    "--pro",
                    "--pro-endpoint",
                    "xhs",
                    "--max-cost-usd",
                    "0.001",
                    "--confirm-paid",
                ]
            )
            out_buf, err_buf = io.StringIO(), io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc_over = omniviral_cli.cmd_sweep(args_over, client=client_over)
            self.assertEqual(rc_over, 2)
            self.assertIn("exceeds --max-cost-usd", err_buf.getvalue())
            paid_runs = [c for c in runner_over.calls if c["subcommand"] == "run" and c["provider"] != "sft"]
            self.assertEqual(len(paid_runs), 0)

        # 3. Unknown --pro-endpoint rejected before any subprocess call
        runner_bad = FakeMonidRunner()
        client_bad = MonidClient(runner_fn=runner_bad, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            args_bad = parser.parse_args(
                ["sweep", "--topic", "AI", "--out", tmp, "--pro", "--pro-endpoint", "evil:/paid", "--confirm-paid"]
            )
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_bad = omniviral_cli.cmd_sweep(args_bad, client=client_bad)
            self.assertEqual(rc_bad, 2)
            self.assertEqual(runner_bad.call_count, 0)

        # 4. Confirmed within-budget --pro succeeds and records real cost_usd
        runner_paid = FakeMonidRunner(topic_hint="AI Coding")
        client_paid = MonidClient(runner_fn=runner_paid, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")
        with tempfile.TemporaryDirectory() as tmp:
            args_paid = parser.parse_args(
                [
                    "sweep",
                    "--topic",
                    "AI Coding",
                    "--out",
                    tmp,
                    "--pro",
                    "--pro-endpoint",
                    "anyapi:/twitter.search",
                    "--max-cost-usd",
                    "0.01",
                    "--confirm-paid",
                ]
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_paid = omniviral_cli.cmd_sweep(args_paid, client=client_paid)
            self.assertEqual(rc_paid, 0)
            bundle = json.loads((Path(tmp) / "omniviral_bundle.json").read_text(encoding="utf-8"))
            self.assertTrue(bundle["billing_audit"]["pro_enabled"])
            self.assertEqual(bundle["billing_audit"]["total_cost_usd"], "$0.0007")
            self.assertEqual(bundle["mode_insights"]["pro_expansion"]["provider"], "anyapi")
            self.assertEqual(bundle["mode_insights"]["pro_expansion"]["cost"], "$0.0007")

        # 5. P0-2 CLI regression: unparseable/empty `monid inspect` fails closed even with --confirm-paid (0 paid runs)
        def _empty_inspect(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "inspect":
                return subprocess.CompletedProcess(cmd, 0, "{}", "")
            return None

        runner_fail_closed = FakeMonidRunner(custom_handler=_empty_inspect)
        client_fail_closed = MonidClient(
            runner_fn=runner_fail_closed, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid"
        )
        with tempfile.TemporaryDirectory() as tmp:
            args_fc = parser.parse_args(
                [
                    "sweep",
                    "--topic",
                    "AI Coding",
                    "--out",
                    tmp,
                    "--pro",
                    "--pro-endpoint",
                    "anyapi:/twitter.search",
                    "--max-cost-usd",
                    "0.01",
                    "--confirm-paid",
                ]
            )
            err_fc = io.StringIO()
            with redirect_stderr(err_fc):
                rc_fc = omniviral_cli.cmd_sweep(args_fc, client=client_fail_closed)
            self.assertEqual(rc_fc, 2)
            self.assertIn("[PRO QUOTE ERROR]", err_fc.getvalue())
            paid_runs = [c for c in runner_fail_closed.calls if c["subcommand"] == "run" and c["provider"] != "sft"]
            self.assertEqual(len(paid_runs), 0)

        # 6. P2 CLI regression: whitespace-only --topic exits 2 with 0 subprocess calls
        runner_empty_topic = FakeMonidRunner()
        client_empty_topic = MonidClient(
            runner_fn=runner_empty_topic, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid"
        )
        with tempfile.TemporaryDirectory() as tmp:
            err_et = io.StringIO()
            with redirect_stderr(err_et):
                rc_et = omniviral_cli.cmd_sweep(
                    parser.parse_args(["sweep", "--topic", "   ", "--out", tmp]),
                    client=client_empty_topic,
                )
            self.assertEqual(rc_et, 2)
            self.assertEqual(runner_empty_topic.call_count, 0)

    def _assert_clean_text(self, text: str, label: str) -> None:
        # Match actual literal tokens/paths (not regex character-class definitions like r"/Users/[^/")
        literal_patterns = (
            ("monid_key", re.compile(r"(?<![A-Za-z0-9_])monid_[A-Za-z0-9]{8,}")),
            ("sk_key", re.compile(r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9]{8,}")),
            (
                "bearer_token",
                re.compile(r"Bearer\s+(?:[A-Za-z0-9._~+/=-]{12,}|(?=[A-Za-z0-9._~+/=-]*[0-9._+/=-])[A-Za-z0-9._~+/=-]{8,})"),
            ),
            ("mac_user_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
            ("linux_user_path", re.compile(r"/home/[A-Za-z0-9._-]+/")),
            ("win_user_path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\")),
        )
        for name, pat in literal_patterns:
            match = pat.search(text)
            self.assertIsNone(match, f"Hygiene leak ({name}) found in {label}: {match.group(0) if match else ''}")

        # Also assert current machine home username path never appears
        home_str = str(Path.home())
        if len(home_str) > 5:
            self.assertNotIn(home_str, text, f"Local home directory leaked in {label}")

    def test_repository_source_hygiene_zero_secrets_or_personal_paths(self) -> None:
        scan_dirs = [REPO_ROOT / "scripts", REPO_ROOT / "tests"]
        checked_files = 0
        for root in scan_dirs:
            for py_file in sorted(root.rglob("*.py")):
                checked_files += 1
                rel = str(py_file.relative_to(REPO_ROOT))
                self._assert_clean_text(py_file.read_text(encoding="utf-8"), rel)
        self.assertGreaterEqual(checked_files, 12)


if __name__ == "__main__":
    unittest.main()
