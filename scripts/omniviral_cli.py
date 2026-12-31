#!/usr/bin/env python3
"""OmniViral Radar CLI — Zero-Cost Global Viral Hook & Pain-Point Intelligence Engine (v1.3.0).

Powered by Monid Free Social API (https://monid.ai?fpr=yi-c1be53 | https://monid.ai/tools/sft).
Thin backwards-compatible CLI entrypoint delegating to ``scripts/omniviral/`` (100% Python stdlib).
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
import webbrowser
from pathlib import Path
from typing import Any, Sequence

if __package__:
    from .omniviral import (
        DEFAULT_CACHE_TTL_HOURS,
        DEFAULT_DEMO_TOPIC,
        MONID_STAR_PATH,
        PRO_ENDPOINT_CATALOG,
        ZERO_COST_ALLOWLIST,
        MonidClient,
        OmniViralCache,
        ProApprovalToken,
        ZeroCostViolationError,
        __version__,
        approve_pro_quote,
        assert_zero_cost_endpoint,
        canonical_item_id,
        export_history_csv,
        export_history_json,
        export_history_markdown,
        get_zero_cost_allowlist,
        redact_sensitive,
        render_editorial_html,
        resolve_pro_endpoint,
        run_offline_demo,
        run_sweep,
        sanitize_url,
        validate_monid_argv,
    )
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from omniviral import (
        DEFAULT_CACHE_TTL_HOURS,
        DEFAULT_DEMO_TOPIC,
        MONID_STAR_PATH,
        PRO_ENDPOINT_CATALOG,
        ZERO_COST_ALLOWLIST,
        MonidClient,
        OmniViralCache,
        ProApprovalToken,
        ZeroCostViolationError,
        __version__,
        approve_pro_quote,
        assert_zero_cost_endpoint,
        canonical_item_id,
        export_history_csv,
        export_history_json,
        export_history_markdown,
        get_zero_cost_allowlist,
        redact_sensitive,
        render_editorial_html,
        resolve_pro_endpoint,
        run_offline_demo,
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
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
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
        cache=cache,
        cache_ttl_hours=cache_ttl_hours,
        refresh_cache=refresh_cache,
    )


def _print_demo_summary(result: dict[str, Any]) -> None:
    cs = result.get("cache_summary") or {}
    ba = result.get("billing_audit") or {}
    print(f"OmniViral Radar v{__version__} · Offline 2-Pass Demo Complete ($0.0000 · Zero Network)")
    print(f"  Topic / Mode   : {result['topic']} (/{result['mode']})")
    print(f"  Billing Audit  : {ba.get('total_cost_usd', '$0.0000')} ({ba.get('balance_before', '$5.00 USD')} -> {ba.get('balance_after', '$5.00 USD')})")
    print(
        "  SQLite Cache   : "
        f"Run #{cs.get('run_number', 2)} · {cs.get('api_calls_saved', 0)} API calls saved (CACHE_HIT) · "
        f"{cs.get('new_items', 0)} NEW · {cs.get('updated_items', 0)} UPDATED · {cs.get('cached_items', 0)} CACHED"
    )
    print(f"[OK] JSON bundle : {result['bundle_path']}")
    print(f"[OK] HTML report : {result['report_path']}")
    print(f"[OK] SQLite DB   : {result['cache_db_path']}")
    print(f"[OK] Trend MD    : {result['history_md_path']}")
    print("Next steps:")
    print(f"  1) Inspect trend history: python3 scripts/omniviral_cli.py history --db {result['cache_db_path']}")
    print("  2) Ready for live $0.00 sweeps? Run: python3 scripts/omniviral_cli.py doctor")


def cmd_demo(args: argparse.Namespace) -> int:
    out_dir = Path(getattr(args, "out", None) or "./omniviral_demo")
    mode = str(getattr(args, "mode", "viral") or "viral")
    topic = getattr(args, "topic", None) or DEFAULT_DEMO_TOPIC
    try:
        result = run_offline_demo(out_dir=out_dir, mode=mode, topic=topic)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"[ERROR] Offline demo failed: {redact_sensitive(exc)}", file=sys.stderr)
        return 1

    _print_demo_summary(result)
    if getattr(args, "open", False):
        webbrowser.open(Path(result["report_path"]).resolve().as_uri())
    return 0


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
    if getattr(args, "demo", False):
        if (
            getattr(args, "pro", False)
            or getattr(args, "confirm_paid", False)
            or getattr(args, "pro_endpoint", None) is not None
        ):
            print(
                "[ERROR] --demo cannot be combined with --pro, --pro-endpoint, or --confirm-paid.",
                file=sys.stderr,
            )
            return 2
        demo_out = Path(args.out) if getattr(args, "out", None) is not None else Path("./omniviral_demo")
        demo_topic = str(getattr(args, "topic", None) or "").strip() or DEFAULT_DEMO_TOPIC
        try:
            result = run_offline_demo(out_dir=demo_out, mode=args.mode, topic=demo_topic)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            print(f"[ERROR] Offline demo failed: {redact_sensitive(exc)}", file=sys.stderr)
            return 1
        _print_demo_summary(result)
        if getattr(args, "open", False):
            webbrowser.open(Path(result["report_path"]).resolve().as_uri())
        return 0

    topic = str(getattr(args, "topic", None) or "").strip()
    if not topic:
        print("[ERROR] --topic must be a non-empty string (or pass --demo for offline demo).", file=sys.stderr)
        return 2

    cache_ttl = float(getattr(args, "cache_ttl_hours", DEFAULT_CACHE_TTL_HOURS))
    if not math.isfinite(cache_ttl) or cache_ttl < 0.0:
        print("[ERROR] --cache-ttl-hours must be a non-negative finite number.", file=sys.stderr)
        return 2

    active_client = client or MonidClient()
    out_dir = Path(args.out) if getattr(args, "out", None) is not None else Path("./omniviral_output")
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
        skip_pre = True
    else:
        skip_pre = bool(getattr(args, "skip_preflight", False))

    no_cache = bool(getattr(args, "no_cache", False))
    refresh_cache = bool(getattr(args, "refresh_cache", False))
    cache_db_arg = getattr(args, "cache_db", None)
    cache_path = Path(cache_db_arg) if cache_db_arg else (out_dir / "omniviral_cache.sqlite")

    try:
        if no_cache:
            json_p = run_sweep(
                topic=topic,
                mode=args.mode,
                out_dir=out_dir,
                client=active_client,
                skip_preflight=skip_pre,
                pro_approval=pro_approval,
                cache=None,
            )
        else:
            with OmniViralCache(cache_path) as cache:
                json_p = run_sweep(
                    topic=topic,
                    mode=args.mode,
                    out_dir=out_dir,
                    client=active_client,
                    skip_preflight=skip_pre,
                    pro_approval=pro_approval,
                    cache=cache,
                    cache_ttl_hours=cache_ttl,
                    refresh_cache=refresh_cache,
                )
    except (ZeroCostViolationError, RuntimeError, ValueError, OSError, sqlite3.Error) as exc:
        print(f"[ERROR] {redact_sensitive(exc)}", file=sys.stderr)
        return 1

    data = json.loads(json_p.read_text(encoding="utf-8"))
    html_p = out_dir / "report.html"
    html_p.write_text(render_editorial_html(data), encoding="utf-8")
    print(f"[OK] JSON bundle : {json_p}")
    print(f"[OK] HTML report : {html_p}")
    if not no_cache:
        cs = data.get("cache_summary") or {}
        print(
            f"[OK] SQLite cache: {cache_path.name} "
            f"(Run #{cs.get('run_number', 1)} · {cs.get('api_calls_saved', 0)} saved · "
            f"{cs.get('new_items', 0)} new · {cs.get('updated_items', 0)} updated · {cs.get('cached_items', 0)} cached)"
        )
    if getattr(args, "open", False):
        webbrowser.open(html_p.resolve().as_uri())
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"[ERROR] Cache database not found: {redact_sensitive(db_path.name)}", file=sys.stderr)
        return 1

    limit = int(getattr(args, "limit", 20))
    if limit <= 0:
        print("[ERROR] --limit must be a positive integer.", file=sys.stderr)
        return 2

    try:
        with OmniViralCache(db_path, must_exist=True) as cache:
            history = cache.query_history(topic=getattr(args, "topic", None), limit=limit)
    except (FileNotFoundError, ValueError, OSError, sqlite3.Error) as exc:
        print(f"[ERROR] Failed to inspect history: {redact_sensitive(exc)}", file=sys.stderr)
        return 1

    print(f"OmniViral Radar v{__version__} · SQLite Trend History ({history['db_name']})")
    if history["topic_filter"]:
        print(f"  Topic Filter  : {history['topic_filter']}")
    print(f"  Sweep Runs    : {history['total_runs']}")
    print(
        f"  API Savings   : {history['total_api_calls_saved']} CACHE_HIT saved "
        f"(vs {history['total_live_calls']} live calls)"
    )
    print(
        f"  Signals       : {history['total_new_items']} NEW · "
        f"{history['total_updated_items']} UPDATED · {history['total_cached_items']} CACHED"
    )
    print(
        f"  Spend Audit   : {history['cumulative_cost_display']} "
        f"(Anomalies: {history['cost_anomalies']})"
    )
    for run in history["runs"]:
        print(
            f"  - Run #{run['id']} [{run['finished_at']}] {run['topic']} (/{run['mode']}) · "
            f"{run['live_calls']} live / {run['cache_hits']} cached · "
            f"{run['new_items']}N/{run['updated_items']}U/{run['cached_items']}C · {run['total_cost_display']}"
        )

    try:
        if getattr(args, "export_json", None):
            out_j = export_history_json(history, Path(args.export_json))
            print(f"[OK] Exported JSON : {out_j}")
        if getattr(args, "export_csv", None):
            out_c = export_history_csv(history, Path(args.export_csv))
            print(f"[OK] Exported CSV  : {out_c}")
        if getattr(args, "export_md", None):
            out_m = export_history_markdown(history, Path(args.export_md))
            print(f"[OK] Exported MD   : {out_m}")
    except OSError as exc:
        print(f"[ERROR] Failed to write history export: {redact_sensitive(exc)}", file=sys.stderr)
        return 1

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

    # 4. Verify canonical item ID normalization & in-memory SQLite cache schema
    assert canonical_item_id("YouTube", "https://youtu.be/UPtmKh1vMN8?si=abc") == "youtube:UPtmKh1vMN8"
    assert canonical_item_id("TikTok", "https://www.tiktok.com/@a/video/7701790220236131597?is_from_webapp=1") == "tiktok:7701790220236131597"
    assert canonical_item_id("Reddit", "https://old.reddit.com/r/ClaudeAI/comments/1YLA5GI/slug/") == "reddit:1yla5gi"
    assert canonical_item_id("YouTube", "#") == ""
    with OmniViralCache(":memory:") as mem_cache:
        assert mem_cache.get_pragmas()["user_version"] == 1

    # 5. Verify URL sanitization & HTML compiler XSS safety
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
    print(f"[PASS] OmniViral Radar v{__version__} Zero-Cost Hard Lock, SQLite Cache & Editorial HTML Compiler self-test passed!")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=f"OmniViral Radar CLI v{__version__} ($0.00 Monid Free Social API wrapper)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("demo", help="Run 100%% offline 2-pass demo (zero API key, zero network)")
    p_demo.add_argument("--out", default="./omniviral_demo", help="Output folder (default: ./omniviral_demo)")
    p_demo.add_argument("--mode", choices=["viral", "truth", "hunt"], default="viral")
    p_demo.add_argument("--topic", default=DEFAULT_DEMO_TOPIC, help="Demo topic (default: 'Claude Code')")
    p_demo.add_argument("--open", action="store_true", help="Open generated HTML report in browser")

    p_sw = sub.add_parser("sweep", help="Run a $0.00 cross-platform sweep and generate HTML report")
    p_sw.add_argument("--topic", required=False, default=None, help="Niche or product keyword (e.g. 'Claude Code')")
    p_sw.add_argument("--mode", choices=["viral", "truth", "hunt"], default="viral")
    p_sw.add_argument("--out", default=None, help="Output folder (default: ./omniviral_output, or ./omniviral_demo with --demo)")
    p_sw.add_argument("--open", action="store_true", help="Open HTML report in browser")
    p_sw.add_argument(
        "--demo",
        action="store_true",
        help="Run 100%% offline 2-pass demo (makes --topic optional; zero API key, zero network)",
    )
    p_sw.add_argument(
        "--cache-db",
        default=None,
        help="SQLite incremental dedup cache path (default: <out>/omniviral_cache.sqlite)",
    )
    p_sw.add_argument(
        "--cache-ttl-hours",
        type=float,
        default=DEFAULT_CACHE_TTL_HOURS,
        help="Cache freshness TTL in hours (default: 168)",
    )
    p_sw.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable local SQLite dedup cache for this sweep",
    )
    p_sw.add_argument(
        "--refresh-cache",
        action="store_true",
        help="Bypass cached transcripts/comments and fetch fresh data while still updating history",
    )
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

    p_hist = sub.add_parser("history", help="Query local SQLite sweep history, cache savings, and engagement deltas")
    p_hist.add_argument("--db", required=True, help="Path to existing omniviral_cache.sqlite database")
    p_hist.add_argument("--topic", default=None, help="Filter by topic (case-insensitive)")
    p_hist.add_argument("--limit", type=int, default=20, help="Max sweep runs to display (default: 20)")
    p_hist.add_argument("--export-json", default=None, help="Export history trend JSON to path")
    p_hist.add_argument("--export-csv", default=None, help="Export engagement delta CSV to path")
    p_hist.add_argument("--export-md", default=None, help="Export Markdown trend summary to path")

    p_rd = sub.add_parser("render-report", help="Render standalone HTML dashboard from JSON bundle")
    p_rd.add_argument("--data", required=True, help="Input JSON file")
    p_rd.add_argument("--out", required=True, help="Output HTML file")

    sub.add_parser("doctor", help="Check monid CLI installation, authentication, and wallet balance")
    sub.add_parser("self-test", help="Verify Zero-Cost Lock, SQLite cache, pre-exec guard, and HTML compiler offline")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    dispatch = {
        "demo": cmd_demo,
        "sweep": cmd_sweep,
        "history": cmd_history,
        "render-report": cmd_render_report,
        "self-test": cmd_self_test,
        "doctor": cmd_doctor,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
