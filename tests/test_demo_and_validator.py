"""Offline tests for `demo`, `sweep --demo`, and the 7-gate `scripts/validate_repo.py` release validator."""
from __future__ import annotations

import io
import json
import socket
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import omniviral_cli, validate_repo
from scripts.omniviral.demo import run_offline_demo

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestOfflineDemoAndValidator(unittest.TestCase):
    def test_offline_demo_all_three_modes_zero_subprocess_and_zero_network(self) -> None:
        with (
            mock.patch.object(
                subprocess,
                "run",
                side_effect=AssertionError("FORBIDDEN: subprocess.run called during offline demo!"),
            ),
            mock.patch.object(
                socket,
                "create_connection",
                side_effect=AssertionError("FORBIDDEN: network socket opened during offline demo!"),
            ),
            mock.patch.object(
                socket.socket,
                "connect",
                side_effect=AssertionError("FORBIDDEN: socket.connect called during offline demo!"),
            ),
        ):
            for mode in ("viral", "truth", "hunt"):
                with self.subTest(mode=mode):
                    with tempfile.TemporaryDirectory() as tmp:
                        out_dir = Path(tmp) / f"demo_{mode}"
                        res = run_offline_demo(out_dir=out_dir, mode=mode)

                        self.assertEqual(res["mode"], mode)
                        self.assertEqual(res["topic"], "Claude Code")
                        self.assertTrue(Path(res["bundle_path"]).is_file())
                        self.assertTrue(Path(res["report_path"]).is_file())
                        self.assertTrue(Path(res["cache_db_path"]).is_file())
                        self.assertTrue(Path(res["history_md_path"]).is_file())

                        bundle = json.loads(Path(res["bundle_path"]).read_text(encoding="utf-8"))
                        cs = bundle["cache_summary"]
                        self.assertTrue(cs["enabled"])
                        self.assertEqual(cs["db_name"], "omniviral_cache.sqlite")
                        self.assertEqual(cs["run_number"], 2)
                        self.assertGreaterEqual(cs["cache_hits"], 2)
                        self.assertEqual(cs["api_calls_saved"], cs["cache_hits"])
                        self.assertGreaterEqual(cs["new_items"], 1)
                        self.assertGreaterEqual(cs["updated_items"], 1)
                        self.assertGreaterEqual(cs["cached_items"], 1)
                        self.assertEqual(bundle["billing_audit"]["total_cost_usd"], "$0.0000")
                        self.assertFalse(bundle["billing_audit"]["cost_anomaly"])

                        # Re-running into the SAME folder resets DB cleanly (idempotent run_number == 2)
                        res2 = run_offline_demo(out_dir=out_dir, mode=mode)
                        self.assertEqual(res2["cache_summary"]["run_number"], 2)

                        # HTML passes static Zero-XSS / palette / single-CTA checks
                        html_txt = Path(res["report_path"]).read_text(encoding="utf-8")
                        self.assertEqual(validate_repo.check_html_static_security(html_txt, f"demo_{mode}"), [])

            # Custom topic isolates content cleanly without hardcoded Claude Code leakage
            with tempfile.TemporaryDirectory() as tmp:
                res_custom = run_offline_demo(out_dir=Path(tmp), mode="viral", topic="Astro Framework")
                bundle_c = json.loads(Path(res_custom["bundle_path"]).read_text(encoding="utf-8"))
                self.assertEqual(bundle_c["topic"], "Astro Framework")
                for draft_txt in bundle_c["drafts"].values():
                    self.assertIn("Astro Framework", draft_txt)
                    self.assertNotIn("Claude Code", draft_txt)

    def test_cli_demo_and_sweep_demo_flags_and_required_topic_guard(self) -> None:
        parser = omniviral_cli.build_parser()
        with (
            mock.patch.object(
                subprocess,
                "run",
                side_effect=AssertionError("FORBIDDEN: subprocess.run called during CLI demo!"),
            ),
            tempfile.TemporaryDirectory() as tmp,
        ):
            tmp_p = Path(tmp)

            # 1. `demo --out <dir> --open` opens file:// URI cleanly
            opened: list[str] = []
            buf1 = io.StringIO()
            with (
                mock.patch.object(omniviral_cli.webbrowser, "open", side_effect=lambda u: opened.append(u)),
                redirect_stdout(buf1),
            ):
                rc1 = omniviral_cli.cmd_demo(parser.parse_args(["demo", "--out", str(tmp_p / "d1"), "--open"]))
            self.assertEqual(rc1, 0)
            self.assertEqual(len(opened), 1)
            self.assertTrue(opened[0].startswith("file://"))
            self.assertIn("Offline 2-Pass Demo Complete", buf1.getvalue())

            # 2. `sweep --demo` makes --topic optional and defaults topic to Claude Code
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = omniviral_cli.cmd_sweep(
                    parser.parse_args(["sweep", "--demo", "--mode", "truth", "--out", str(tmp_p / "d2")])
                )
            self.assertEqual(rc2, 0)
            b2 = json.loads((tmp_p / "d2" / "omniviral_bundle.json").read_text(encoding="utf-8"))
            self.assertEqual(b2["topic"], "Claude Code")
            self.assertEqual(b2["mode"], "truth")

            # 3. `sweep` WITHOUT --demo and WITHOUT --topic exits 2 cleanly
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc3 = omniviral_cli.cmd_sweep(parser.parse_args(["sweep", "--out", str(tmp_p / "d3")]))
            self.assertEqual(rc3, 2)
            self.assertIn("--topic", err_buf.getvalue())

    def test_validate_repo_gates_positive_on_repo_and_negative_on_synthetic_violations(self) -> None:
        # Positive gates on real repository
        g1 = validate_repo.gate_hygiene(REPO_ROOT)
        self.assertTrue(g1.passed, f"Gate 1 failed: {g1.details}")

        g2 = validate_repo.gate_endpoint_parity(REPO_ROOT)
        self.assertTrue(g2.passed, f"Gate 2 failed: {g2.details}")

        g3 = validate_repo.gate_version_parity(REPO_ROOT)
        self.assertTrue(g3.passed, f"Gate 3 failed: {g3.details}")

        g6 = validate_repo.gate_html_static_security(REPO_ROOT)
        self.assertTrue(g6.passed, f"Gate 6 failed: {g6.details}")

        g7 = validate_repo.gate_stdlib_only(REPO_ROOT)
        self.assertTrue(g7.passed, f"Gate 7 failed: {g7.details}")

        # Negative Gate 1: catches secrets & personal paths dynamically constructed
        bad_secret = "monid" + "_" + "syntheticSecret123456"
        bad_ghp = "ghp" + "_" + "0123456789abcdefghijkl"
        bad_path = "/" + "Users" + "/alice_demo/repo"
        self.assertTrue(validate_repo.scan_text_for_hygiene(f"leak {bad_secret}", "f.txt"))
        self.assertTrue(validate_repo.scan_text_for_hygiene(f"leak {bad_ghp}", "f.txt"))
        self.assertTrue(validate_repo.scan_text_for_hygiene(f"path {bad_path}", "f.txt"))

        # Negative Gate 2 & 3 & 7 on synthetic broken temp repo
        with tempfile.TemporaryDirectory() as tmp:
            bad_repo = Path(tmp)
            (bad_repo / "SKILL.md").write_text('version: "0.0.1"\n/free/youtube/search\n/free/twitter/search\n', encoding="utf-8")
            (bad_repo / "README.md").write_text("# Wrong\n", encoding="utf-8")
            (bad_repo / "README_EN.md").write_text("# Wrong EN\n", encoding="utf-8")
            (bad_repo / "scripts").mkdir()
            (bad_repo / "scripts" / "bad_mod.py").write_text("import requests\n", encoding="utf-8")

            self.assertFalse(validate_repo.gate_endpoint_parity(bad_repo).passed)
            self.assertFalse(validate_repo.gate_version_parity(bad_repo).passed)
            self.assertFalse(validate_repo.gate_stdlib_only(bad_repo).passed)

        # Negative Gate 6: catches XSS sink, inline handler, external script, forbidden hex, >1 btn-primary
        hostile_html = (
            '<html><head><style>.a{color:#2563eb;}</style></head>'
            '<body><button class="btn-primary" onclick="x()">1</button><button class="btn-primary">2</button>'
            '<script src="https://evil.example/x.js"></script>'
            '<script>el.innerHTML = "bad";</script></body></html>'
        )
        issues = validate_repo.check_html_static_security(hostile_html, "hostile.html")
        self.assertGreaterEqual(len(issues), 5)


if __name__ == "__main__":
    unittest.main()
