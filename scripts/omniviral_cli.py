#!/usr/bin/env python3
"""OmniViral Radar CLI — Zero-Cost Global Viral Hook & Pain-Point Intelligence Engine (v1.2.0).

Powered by Monid Free Social API (https://monid.ai?fpr=yi-c1be53 | https://monid.ai/tools/sft).
Thin backwards-compatible CLI entrypoint delegating to ``scripts/omniviral/`` (100% Python stdlib).
"""
from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import Any, Sequence

if __package__:
    from .omniviral import (
        MONID_STAR_PATH,
        PRO_ENDPOINT_CATALOG,
        ZERO_COST_ALLOWLIST,
        MonidClient,
        ProApprovalToken,
        ZeroCostViolationError,
        __version__,
        approve_pro_quote,
        assert_zero_cost_endpoint,
        get_zero_cost_allowlist,
        redact_sensitive,
        render_editorial_html,
        resolve_pro_endpoint,
        run_sweep,
        sanitize_url,
        validate_monid_argv,
    )
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from omniviral import (
        MONID_STAR_PATH,
        PRO_ENDPOINT_CATALOG,
        ZERO_COST_ALLOWLIST,
        MonidClient,
        ProApprovalToken,
        ZeroCostViolationError,
        __version__,
        approve_pro_quote,
        assert_zero_cost_endpoint,
        get_zero_cost_allowlist,
        redact_sensitive,
        render_editorial_html,
        resolve_pro_endpoint,
        run_sweep,
        sanitize_url,
        validate_monid_argv,
    )


def run_live_sweep(
    topic: str,
    mode: str,
    out_dir: Path,
    *,
    client: MonidClient | None = None,
    skip_preflight: bool = True,
    pro_approval: ProApprovalToken | None = None,
    pro_body: dict[str, Any] | None = None,
) -> Path:
    """Backwards-compatible facade for running a sweep and writing ``omniviral_bundle.json``."""
    return run_sweep(
        topic=topic,
        mode=mode,
        out_dir=out_dir,
        client=client,
        skip_preflight=skip_preflight,
        pro_approval=pro_approval,
        pro_body=pro_body,
    )


def cmd_doctor(args: argparse.Namespace, *, client: MonidClient | None = None) -> int:
    active_client = client or MonidClient()
    pre = active_client.preflight_check()
    print(f"OmniViral Radar v{__version__} · Monid Preflight Doctor")
    print(f"  Binary found  : {'YES' if pre.binary_found else 'NO'}")
    print(f"  Authenticated : {'YES' if pre.authenticated else 'NO'}")
    if pre.identity:
        print(f"  Identity      : {pre.identity}")
    if pre.ok:
        bal = active_client.get_balance()
        print(f"  Wallet Balance: {bal}")
        print(f"  Zero-Cost Lock: ACTIVE ({len(get_zero_cost_allowlist())} sft $0.00 endpoints)")
        return 0
    print(f"  Status        : {pre.message}")
    if pre.guidance:
        print(f"  Next step     : {pre.guidance}")
    return 1


def cmd_sweep(args: argparse.Namespace, *, client: MonidClient | None = None) -> int:
    topic = str(getattr(args, "topic", "") or "").strip()
    if not topic:
        print("[ERROR] --topic must be a non-empty string.", file=sys.stderr)
        return 2

    active_client = client or MonidClient()
    out_dir = Path(args.out)
    pro_approval: ProApprovalToken | None = None

    if getattr(args, "pro", False):
        pro_spec = getattr(args, "pro_endpoint", None)
        if not pro_spec:
            print("[PRO GATE] --pro requires --pro-endpoint from the approved Pro catalog:", file=sys.stderr)
            for (prov, ep), meta in PRO_ENDPOINT_CATALOG.items():
                print(
                    f"  - {prov}:{ep} ({meta['platform']} · ~${meta['reference_cost_usd']:.6f}/call)",
                    file=sys.stderr,
                )
            return 2

        try:
            provider, endpoint = resolve_pro_endpoint(pro_spec)
        except ZeroCostViolationError as exc:
            print(f"[BLOCKED] {exc}", file=sys.stderr)
            return 2

        if not getattr(args, "skip_preflight", False):
            pre = active_client.preflight_check()
            if not pre.ok:
                print(f"[PREFLIGHT FAILED] {pre.message}", file=sys.stderr)
                if pre.guidance:
                    print(f"[GUIDANCE] {pre.guidance}", file=sys.stderr)
                return 1

        max_cost = float(getattr(args, "max_cost_usd", 0.02))
        try:
            quote = active_client.quote_pro_endpoint(provider, endpoint, max_cost_usd=max_cost)
        except (ZeroCostViolationError, RuntimeError) as exc:
            print(f"[PRO QUOTE ERROR] {exc}", file=sys.stderr)
            return 2

        print("[PRO PRE-FLIGHT QUOTE — 0 PAID CALLS EXECUTED YET]")
        print(f"  Endpoint      : {quote.provider} {quote.endpoint}")
        print(f"  Description   : {quote.raw_summary}")
        print(f"  Estimated Cost: ${quote.estimated_cost_usd:.6f} {quote.currency}")
        print(f"  Max Budget Cap: ${quote.max_cost_usd:.6f} {quote.currency}")

        if not quote.within_budget:
            print(
                f"[BLOCKED] Estimated cost ${quote.estimated_cost_usd:.6f} exceeds --max-cost-usd ${quote.max_cost_usd:.6f}. "
                "Aborted with 0 paid calls.",
                file=sys.stderr,
            )
            return 2

        if not getattr(args, "confirm_paid", False):
            print(
                "[DRY-RUN COMPLETE] Unconfirmed --pro run executed read-only `monid inspect` only (0 paid `monid run` calls)."
            )
            print(
                f"  To execute with explicit confirmation, re-run with: --pro --pro-endpoint {provider}:{endpoint} "
                f"--max-cost-usd {quote.max_cost_usd:.4f} --confirm-paid"
            )
            return 0

        pro_approval = approve_pro_quote(quote, confirmed=True, max_cost_usd=max_cost)
        # Preflight already ran above if enabled
        skip_pre = True
    else:
        skip_pre = bool(getattr(args, "skip_preflight", False))

    try:
        json_p = run_sweep(
            topic=topic,
            mode=args.mode,
            out_dir=out_dir,
            client=active_client,
            skip_preflight=skip_pre,
            pro_approval=pro_approval,
        )
    except (ZeroCostViolationError, RuntimeError, ValueError) as exc:
        print(f"[ERROR] {redact_sensitive(exc)}", file=sys.stderr)
        return 1

    data = json.loads(json_p.read_text(encoding="utf-8"))
    html_p = out_dir / "report.html"
    html_p.write_text(render_editorial_html(data), encoding="utf-8")
    print(f"[OK] JSON bundle : {json_p}")
    print(f"[OK] HTML report : {html_p}")
    if getattr(args, "open", False):
        webbrowser.open(html_p.resolve().as_uri())
    return 0


def cmd_render_report(args: argparse.Namespace) -> int:
    try:
        data_path = Path(args.data)
        raw = data_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Input bundle JSON must be a top-level JSON object.")
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(render_editorial_html(data), encoding="utf-8")
    except (OSError, ValueError, TypeError) as exc:
        print(f"[ERROR] Failed to render report: {redact_sensitive(exc)}", file=sys.stderr)
        return 1
    print(f"[OK] Rendered editorial HTML dashboard -> {out_p}")
    return 0


def cmd_self_test(_args: argparse.Namespace) -> int:
    # 1. Verify exact 17 free endpoints pass
    allowlist = get_zero_cost_allowlist()
    assert len(allowlist) == 17, f"Expected 17 free endpoints, got {len(allowlist)}"
    for prov, ep in allowlist:
        assert_zero_cost_endpoint(prov, ep, allow_paid=False)

    # 2. Verify Zero-Cost Hard Lock rejects paid endpoints, traversal, smuggling, and argv overrides
    attack_pairs = [
        ("anyapi", "/twitter.search"),
        ("everyinfra", "/xiaohongshu/search"),
        ("sft", "/free/youtube/../twitter"),
        ("sft", "/free/youtube/search/"),
        ("sft", "/free/youtube/search?paid=1"),
        ("sft", "/free/youtube/%2e%2e/paid"),
        ("SFT", "/free/youtube/search"),
        ("sft", "/free/youtube/search\x00"),
    ]
    for prov, ep in attack_pairs:
        blocked = False
        try:
            assert_zero_cost_endpoint(prov, ep, allow_paid=False)
        except ZeroCostViolationError:
            blocked = True
        assert blocked, f"Zero-Cost Hard Lock failed to block {prov}:{ep}"

    # 3. Verify pre-exec argv chokepoint blocks duplicate flags & forbidden subcommands
    bad_argvs = [
        ["batch", "-f", "jobs.json"],
        ["keys", "list"],
        ["run", "-p", "sft", "-p", "anyapi", "-e", "/free/youtube/search"],
        ["run", "-panyapi", "-e/twitter.search"],
        ["run", "--provider=anyapi", "--endpoint=/twitter.search"],
    ]
    for bad in bad_argvs:
        blocked = False
        try:
            validate_monid_argv(bad)
        except ZeroCostViolationError:
            blocked = True
        assert blocked, f"validate_monid_argv failed to block {bad}"

    # 4. Verify URL sanitization & HTML compiler XSS safety
    assert sanitize_url("javascript:alert(1)") == "#"
    assert sanitize_url("data:text/html,<script>alert(1)</script>") == "#"
    assert sanitize_url("https://example.com/ok") == "https://example.com/ok"

    sample = {
        "topic": "Claude Code <script>alert(1)</script>",
        "mode": "viral",
        "generated_at": "2026-12-31 UTC",
        "billing_audit": {
            "balance_before": "$5.00 USD",
            "balance_after": "$5.00 USD",
            "total_cost_usd": "$0.0000",
            "total_calls": 3,
        },
        "viral_hooks": [
            {
                "platform": "TikTok",
                "title": "Test",
                "views": 1000,
                "likes": 100,
                "duration_sec": 60,
                "url": "javascript:alert(1)",
                "opening_transcript": "Hook",
                "hook_mechanism": "Contrast",
                "run_id": "01TEST",
            }
        ],
        "pain_points": [
            {
                "subreddit": "r/ClaudeAI",
                "title": "Pain",
                "excerpt": "97.6% tokens",
                "score": 236,
                "comments": 75,
                "url": "https://reddit.com/r/ClaudeAI",
            }
        ],
        "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
        "runs_ledger": [{"endpoint": "sft /free/tiktok/transcript", "runId": "01TEST", "cost": "$0.0000"}],
    }
    rendered = render_editorial_html(sample)
    assert "$0.0000" in rendered and "switchTab" in rendered
    assert "<script>alert(1)</script>" not in rendered
    assert 'href="javascript:' not in rendered
    print(f"[PASS] OmniViral Radar v{__version__} Zero-Cost Hard Lock & Editorial HTML Compiler self-test passed!")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=f"OmniViral Radar CLI v{__version__} ($0.00 Monid Free Social API wrapper)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sw = sub.add_parser("sweep", help="Run a $0.00 cross-platform sweep and generate HTML report")
    p_sw.add_argument("--topic", required=True, help="Niche or product keyword (e.g. 'Claude Code')")
    p_sw.add_argument("--mode", choices=["viral", "truth", "hunt"], default="viral")
    p_sw.add_argument("--out", default="./omniviral_output", help="Output folder")
    p_sw.add_argument("--open", action="store_true", help="Open HTML report in browser")
    p_sw.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip Step 0 `monid whoami` preflight verification",
    )
    p_sw.add_argument(
        "--pro",
        action="store_true",
        help="Opt-in Pro expansion (OFF by default; runs read-only quote pre-flight unless --confirm-paid is set)",
    )
    p_sw.add_argument(
        "--pro-endpoint",
        default=None,
        help="Approved Pro endpoint from catalog (e.g. 'anyapi:/twitter.search' or 'xhs')",
    )
    p_sw.add_argument(
        "--max-cost-usd",
        type=float,
        default=0.02,
        help="Hard USD budget ceiling for --pro quote approval (default: 0.02)",
    )
    p_sw.add_argument(
        "--confirm-paid",
        action="store_true",
        help="Explicitly confirm paying for the quoted --pro endpoint within --max-cost-usd",
    )

    p_rd = sub.add_parser("render-report", help="Render standalone HTML dashboard from JSON bundle")
    p_rd.add_argument("--data", required=True, help="Input JSON file")
    p_rd.add_argument("--out", required=True, help="Output HTML file")

    sub.add_parser("doctor", help="Check monid CLI installation, authentication, and wallet balance")
    sub.add_parser("self-test", help="Verify Zero-Cost Lock, pre-exec guard, and HTML compiler offline")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    dispatch = {
        "sweep": cmd_sweep,
        "render-report": cmd_render_report,
        "self-test": cmd_self_test,
        "doctor": cmd_doctor,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
