"""Red-team security tests for the $0.00 Zero-Cost Hard Lock, canonicalizer, pre-exec argv guard, and --pro gate."""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import omniviral_cli
from scripts.omniviral import guard
from scripts.omniviral.client import MonidClient
from scripts.omniviral.guard import (
    PRO_ENDPOINT_CATALOG,
    ProApprovalToken,
    ProQuote,
    ZeroCostGuard,
    ZeroCostViolationError,
    approve_pro_quote,
    assert_zero_cost_endpoint,
    get_zero_cost_allowlist,
    resolve_contained_path,
    resolve_pro_endpoint,
    sanitize_tag,
    validate_monid_argv,
    verify_pro_approval_token,
)
from scripts.omniviral.modes import run_sweep
from tests.fixtures import FakeMonidRunner


class TestZeroCostHardLock(unittest.TestCase):
    def test_exact_17_free_endpoints_pass(self) -> None:
        allowlist = get_zero_cost_allowlist()
        self.assertEqual(len(allowlist), 17)
        for provider, endpoint in allowlist:
            self.assertEqual(provider, "sft")
            assert_zero_cost_endpoint(provider, endpoint, allow_paid=False)
            parsed = validate_monid_argv(["run", "-p", provider, "-e", endpoint, "-j"])
            self.assertEqual(parsed["subcommand"], "run")
            self.assertFalse(parsed["is_paid"])

    def test_paid_and_unknown_endpoints_blocked(self) -> None:
        blocked_pairs = [
            ("anyapi", "/twitter.search"),
            ("everyinfra", "/douyin/billboard_low_fan_explosion"),
            ("everyinfra", "/xiaohongshu/search"),
            ("everyinfra", "/bilibili/popular"),
            ("everyinfra", "/wechat_oa/article_search"),
            ("sft", "/free/twitter/search"),
            ("sft", "/paid/youtube/search"),
            ("unknown", "/free/youtube/search"),
        ]
        for provider, endpoint in blocked_pairs:
            with self.subTest(provider=provider, endpoint=endpoint):
                with self.assertRaises(ZeroCostViolationError):
                    assert_zero_cost_endpoint(provider, endpoint, allow_paid=False)
                # Backwards-compat: ZeroCostViolationError inherits from PermissionError
                with self.assertRaises(PermissionError):
                    assert_zero_cost_endpoint(provider, endpoint, allow_paid=False)

    def test_canonicalization_and_smuggling_attacks_rejected(self) -> None:
        attacks: list[tuple[object, object]] = [
            ("sft", "/free/youtube/../twitter"),
            ("sft", "/free/youtube/./search"),
            ("sft", "/free//youtube/search"),
            ("sft", "/free/youtube/search/"),
            ("sft", "/free/youtube/search?paid=1"),
            ("sft", "/free/youtube/search#frag"),
            ("sft", "/free/youtube/%2e%2e/paid"),
            ("sft", "/free/youtube%2fsearch"),
            ("sft", "/free/YouTube/search"),
            ("sft", "/FREE/youtube/search"),
            ("SFT", "/free/youtube/search"),
            ("sft ", "/free/youtube/search"),
            (" sft", "/free/youtube/search"),
            ("sft", " /free/youtube/search"),
            ("sft", "/free/youtube/search "),
            ("sft", "/free/youtube/search\n"),
            ("sft", "/free/youtube/search\t"),
            ("sft", "/free/youtube/search\x00"),
            ("sft", "/free/youtube/\x1bsearch"),
            ("sft", "/free\\youtube\\search"),
            ("sft", "/free/youtube/search\u200b"),
            ("sft", "/free/youtube\uff0fsearch"),
            ("sft", "free/youtube/search"),
            (None, "/free/youtube/search"),
            ("sft", None),
            (123, "/free/youtube/search"),
            ("sft", b"/free/youtube/search"),
            ("sft", ["/free/youtube/search"]),
            ("", "/free/youtube/search"),
            ("sft", ""),
        ]
        for provider, endpoint in attacks:
            with self.subTest(provider=provider, endpoint=endpoint):
                with self.assertRaises(ZeroCostViolationError):
                    assert_zero_cost_endpoint(provider, endpoint, allow_paid=False)  # type: ignore[arg-type]

    def test_pre_exec_argv_bypass_vectors_blocked_before_subprocess(self) -> None:
        runner = FakeMonidRunner()
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        malicious_argvs: list[list[str]] = [
            ["run", "-p", "anyapi", "-e", "/twitter.search"],
            ["run", "--provider", "anyapi", "--endpoint", "/twitter.search"],
            ["run", "--provider=anyapi", "--endpoint=/twitter.search"],
            ["run", "-panyapi", "-e/twitter.search"],
            ["run", "-p", "sft", "-p", "anyapi", "-e", "/free/youtube/search"],
            ["run", "-p", "sft", "--provider=anyapi", "-e", "/free/youtube/search"],
            ["run", "-p", "sft", "-panyapi", "-e", "/free/youtube/search"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "-e", "/twitter.search"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "--endpoint=/twitter.search"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "-e/twitter.search"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "--", "-p", "anyapi"],
            ["run", "-jp", "anyapi", "-e", "/twitter.search"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "--unknown-flag", "1"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "-o", "-p"],
            ["run", "-p", "sft", "-e", "/free/youtube/search", "extra-arg"],
            ["batch", "-f", "paid.json"],
            ["exec", "anyapi", "/twitter.search"],
            ["keys", "list"],
            ["keys", "add", "-l", "main"],
            ["login"],
            ["config", "set", "foo", "bar"],
            ["monid"],
            [],
            ["whoami", "--extra"],
            ["balance", "extra"],
            ["inspect", "-p", "evil", "-e", "/paid"],
            ["run", "-p", "sft", "-e", "/free/youtube/search\x00"],
        ]

        for argv in malicious_argvs:
            with self.subTest(argv=argv):
                with self.assertRaises(ZeroCostViolationError):
                    client._exec_monid(argv, timeout=5.0, allow_paid=False)

        # Physical pre-exec chokepoint guarantee: runner was NEVER invoked even once
        self.assertEqual(runner.call_count, 0)

    def test_tag_and_path_traversal_injection_rejected(self) -> None:
        bad_tags = [
            "../evil",
            "../../etc/passwd",
            "a/b",
            "a\\b",
            "-p",
            "--provider",
            ".hidden",
            "foo..bar",
            "tag with space",
            "tag;rm",
            "",
            "a" * 81,
        ]
        for bad in bad_tags:
            with self.subTest(tag=bad):
                with self.assertRaises(ValueError):
                    sanitize_tag(bad)

        self.assertEqual(sanitize_tag("01_tiktok_search"), "01_tiktok_search")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "out"
            base.mkdir()
            with self.assertRaises(ValueError):
                resolve_contained_path(base, "../escape.json")
            safe_p = resolve_contained_path(base, "01_ok.out.json")
            self.assertTrue(safe_p.is_relative_to(base.resolve()))

    def test_global_allowlist_rebinding_attack_cannot_unlock_paid_calls(self) -> None:
        orig_cli_alias = omniviral_cli.ZERO_COST_ALLOWLIST
        orig_guard_alias = guard.ZERO_COST_ALLOWLIST
        try:
            poisoned = frozenset({("anyapi", "/twitter.search"), ("everyinfra", "/xiaohongshu/search")})
            omniviral_cli.ZERO_COST_ALLOWLIST = poisoned
            guard.ZERO_COST_ALLOWLIST = poisoned

            # Still locked by closure-isolated vault
            with self.assertRaises(ZeroCostViolationError):
                omniviral_cli.assert_zero_cost_endpoint("anyapi", "/twitter.search")
            with self.assertRaises(ZeroCostViolationError):
                validate_monid_argv(["run", "-p", "anyapi", "-e", "/twitter.search"])

            # Descriptor rejects reassignment
            with self.assertRaises(AttributeError):
                ZeroCostGuard().allowlist = poisoned  # type: ignore[misc]
        finally:
            omniviral_cli.ZERO_COST_ALLOWLIST = orig_cli_alias
            guard.ZERO_COST_ALLOWLIST = orig_guard_alias

    def test_pro_quote_approval_gate_and_token_integrity(self) -> None:
        runner = FakeMonidRunner(topic_hint="AI Agents")
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        # 1. Phase 1 quote runs read-only inspect (0 paid run calls)
        quote = client.quote_pro_endpoint("anyapi", "/twitter.search", max_cost_usd=0.005)
        self.assertIsInstance(quote, ProQuote)
        self.assertTrue(quote.within_budget)
        self.assertAlmostEqual(quote.estimated_cost_usd, 0.0007, places=6)
        self.assertEqual([c["subcommand"] for c in runner.calls], ["inspect"])

        # 2. Unconfirmed approval rejected
        with self.assertRaises(ZeroCostViolationError):
            approve_pro_quote(quote, confirmed=False)
        with self.assertRaises(ZeroCostViolationError):
            approve_pro_quote(quote, confirmed="yes")  # type: ignore[arg-type]

        # 3. Budget exceeded rejected
        tight_quote = client.quote_pro_endpoint("everyinfra", "/xiaohongshu/search", max_cost_usd=0.001)
        self.assertFalse(tight_quote.within_budget)
        with self.assertRaises(ZeroCostViolationError):
            approve_pro_quote(tight_quote, confirmed=True)

        # 4. Unguarded allow_paid=True without token, or plain dict, or forged token rejected
        with self.assertRaises(ZeroCostViolationError):
            assert_zero_cost_endpoint("anyapi", "/twitter.search", allow_paid=True, approval_token=None)
        with self.assertRaises(ZeroCostViolationError):
            verify_pro_approval_token({"provider": "anyapi", "endpoint": "/twitter.search"}, "anyapi", "/twitter.search")
        forged = ProApprovalToken(
            provider="anyapi",
            endpoint="/twitter.search",
            estimated_cost_usd=0.0007,
            max_cost_usd=0.005,
            nonce="forged_nonce",
            signature="0" * 64,
        )
        with self.assertRaises(ZeroCostViolationError):
            verify_pro_approval_token(forged, "anyapi", "/twitter.search")
        with self.assertRaises(ZeroCostViolationError):
            validate_monid_argv(
                ["run", "-p", "anyapi", "-e", "/twitter.search"],
                allow_paid=True,
                approval_token=forged,
            )

        # 5. Valid token for twitter CANNOT be reused for xiaohongshu or with allow_paid=False
        token = approve_pro_quote(quote, confirmed=True)
        with self.assertRaises(ZeroCostViolationError):
            verify_pro_approval_token(token, "everyinfra", "/xiaohongshu/search")
        with self.assertRaises(ZeroCostViolationError):
            validate_monid_argv(
                ["run", "-p", "anyapi", "-e", "/twitter.search"],
                allow_paid=False,
                approval_token=token,
            )

        # 6. Valid token succeeds and records real cost_usd
        with tempfile.TemporaryDirectory() as tmp:
            res = client.call_pro_endpoint(
                "anyapi",
                "/twitter.search",
                {"query": "AI Agents"},
                Path(tmp),
                "pro_x_test",
                approval_token=token,
            )
            self.assertEqual(res.status, "COMPLETED")
            self.assertAlmostEqual(res.cost_usd or 0.0, 0.0007, places=6)
            self.assertEqual(res.cost_display, "$0.0007")

        # 7. Catalog resolution rejects unknown paid endpoints
        self.assertEqual(resolve_pro_endpoint("x"), ("anyapi", "/twitter.search"))
        self.assertIn(("everyinfra", "/xiaohongshu/search"), PRO_ENDPOINT_CATALOG)
        with self.assertRaises(ZeroCostViolationError):
            resolve_pro_endpoint("evil:/paid")

    def test_cost_anomaly_detected_on_nonzero_cost_or_balance_drift(self) -> None:
        def anomaly_handler(cmd, subcmd, provider, endpoint, body, out_path, save_path, call_num):
            if subcmd == "run" and endpoint == "/free/reddit/search":
                meta = {"runId": "01ANOMALY", "status": "COMPLETED", "costUsd": 0.0042}
                if out_path:
                    out_path.write_text(json.dumps({"posts": []}), encoding="utf-8")
                if save_path:
                    save_path.write_text(json.dumps(meta), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(meta), "")
            return None

        runner = FakeMonidRunner(
            topic_hint="Rust CLI",
            balance_sequence=["$5.00 USD", "$4.99 USD"],
            custom_handler=anomaly_handler,
        )
        client = MonidClient(runner_fn=runner, sleep_fn=lambda _: None, which_fn=lambda _: "/usr/bin/monid")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = run_sweep("Rust CLI", "viral", Path(tmp), client=client, skip_preflight=True)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertTrue(bundle["billing_audit"]["cost_anomaly"])
            self.assertNotEqual(bundle["billing_audit"]["total_cost_usd"], "$0.0000")
            anomaly_warnings = [w for w in bundle["warnings"] if "COST_ANOMALY" in w]
            self.assertGreaterEqual(len(anomaly_warnings), 2)


if __name__ == "__main__":
    unittest.main()
