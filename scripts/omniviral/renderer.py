"""High-craft local editorial HTML intelligence dashboard compiler v2 (zero external CSS/JS/CDN).

Newsroom Broadsheet (Light) & Midnight Wire Desk (Dark) design system with 100% Zero-XSS
pure safe DOM architecture, 4-axis interactive filtering, collapsible spoken transcripts,
Double-Bezel 3-platform Draft Studio, viewport-fixed FloatingToast, additive SQLite cache &
trend-delta telemetry badges (v1.3.0), and full v1.0/v1.2 legacy JSON backwards compatibility.
"""
from __future__ import annotations

import html
import json
import math
import re
from typing import Any

from .client import safe_int
from .guard import redact_sensitive, sanitize_url
from .synthesis import classify_hook_mechanism, classify_pain_category

MONID_STAR_PATH = (
    "M68 44.6777L70 0.824707C66.7578 0.282227 63.4268 0 60.0303 0"
    "C56.6123 0 53.2617 0.285645 50 0.834473L52 44.6816L10.0078 20.8594"
    "C5.7666 25.9844 2.36133 31.8257 0 38.1753L45.001 60L0 83"
    "C2.36133 89.3496 5.7666 95.1909 10.0078 100.316L52 75.3184L50 119.166"
    "C53.2617 119.714 56.6123 120 60.0303 120C63.4268 120 66.7578 119.718 70 119.175"
    "L68 75.3228L109.982 100.509C111.691 98.4463 113.265 96.2671 114.689 93.9854"
    "L116.758 90.4019C117.22 89.5332 117.661 88.6514 118.082 87.7578"
    "C118.781 86.2705 119.422 84.75 120 83.1992L75 60L120 37.3101"
    "C119.104 34.9062 118.06 32.5757 116.876 30.3291L114.556 26.3101"
    "C113.167 24.106 111.638 21.9985 109.982 20L68 44.6777Z"
)

_HOOK_TYPE_LABELS: dict[str, str] = {
    "numeric_contrast": "极端量化反差",
    "outcome_proof": "结果背书立威",
    "contrarian_myth": "反共识纠偏",
    "cost_speed_collapse": "成本/效率坍缩",
    "curiosity_gap": "悬念追问",
    "live_demo": "实操对话代入",
    "direct_value": "痛点直给",
}

_VALID_DEDUP_STATUSES: frozenset[str] = frozenset({"new", "updated", "cached"})
_SAFE_DB_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _normalize_dedup_status(value: object) -> str:
    """Strictly normalize dedup_status to the allowed whitelist; ignore unknown/hostile values."""
    if not isinstance(value, str):
        return ""
    cleaned = value.strip().lower()
    return cleaned if cleaned in _VALID_DEDUP_STATUSES else ""


def _sanitize_db_name(value: object) -> str:
    """Return a safe, redacted filename-only SQLite DB name (never exposing local paths or HTML)."""
    if not isinstance(value, str):
        return "omniviral_cache.sqlite"
    redacted = _clean_text(value)
    if not redacted or "[REDACTED" in redacted:
        return "omniviral_cache.sqlite"
    if any(ch in redacted for ch in ("<", ">", '"', "'", "=", ";", "`", "\n", "\r", "\t")):
        return "omniviral_cache.sqlite"
    parts = [seg for seg in re.split(r"[/\\]+", redacted) if seg and seg not in (".", "..")]
    if not parts:
        return "omniviral_cache.sqlite"
    basename = parts[-1].strip()
    if not _SAFE_DB_NAME_RE.fullmatch(basename):
        return "omniviral_cache.sqlite"
    return basename


def _safe_ttl_hours(value: object, default: int = 168) -> int | float:
    """Safely parse a non-negative finite TTL in hours."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0:
            return default
        return int(value) if value.is_integer() else round(value, 2)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return default
        try:
            fval = float(cleaned)
        except ValueError:
            return default
        if not math.isfinite(fval) or fval < 0:
            return default
        return int(fval) if fval.is_integer() else round(fval, 2)
    return default


def _format_signed_delta(delta: int, unit: str) -> str:
    sign = "+" if delta > 0 else "-"
    return f"{sign}{abs(delta):,} {unit}"


def _render_crest_cache_note(cs: dict[str, Any] | None) -> str:
    """Render the compact archival SQLite cache telemetry strip inside .artifact-crest when enabled."""
    if not cs or not cs.get("enabled"):
        return ""
    saved = cs["api_calls_saved"]
    saved_label = f"{saved:,} API {'CALL' if saved == 1 else 'CALLS'} SAVED"
    parts: list[str] = ["SQLITE CACHE"]
    if cs["run_number"] > 0:
        parts.append(f"RUN #{cs['run_number']:,}")
    parts.append(saved_label)
    parts.append(f"{cs['new_items']:,} NEW")
    parts.append(f"{cs['updated_items']:,} UPDATED")
    parts.append(f"{cs['cached_items']:,} CACHED")
    summary_text = " · ".join(parts)
    title_attr = _esc(f"{cs['db_name']} · TTL {cs['ttl_hours']}h")
    return (
        f'<div class="crest-cache-note num" id="crest-cache-note" title="{title_attr}">'
        f'<span class="cache-note-dot" aria-hidden="true"></span>'
        f'<span class="cache-note-text">{_esc(summary_text)}</span>'
        f"</div>"
    )


def _render_trend_badges_html(
    *,
    dedup_status: str,
    seen_count: int,
    primary_delta: int,
    primary_unit: str,
    secondary_delta: int = 0,
    secondary_unit: str = "",
) -> str:
    """Render archival dedup & non-zero engagement delta micro-badges for SSR parity."""
    badges: list[str] = []
    if dedup_status == "new":
        badges.append('<span class="trend-chip is-new num">NEW</span>')
    elif dedup_status == "updated":
        label = f"UPDATED · {seen_count:,}×" if seen_count > 1 else "UPDATED"
        badges.append(f'<span class="trend-chip is-updated num">{_esc(label)}</span>')
    elif dedup_status == "cached":
        label = f"CACHED · {seen_count:,}×" if seen_count > 1 else "CACHED"
        badges.append(f'<span class="trend-chip is-cached num">{_esc(label)}</span>')

    delta_val = 0
    delta_unit = ""
    if primary_delta != 0:
        delta_val = primary_delta
        delta_unit = primary_unit
    elif secondary_delta != 0 and secondary_unit:
        delta_val = secondary_delta
        delta_unit = secondary_unit

    if delta_val != 0:
        cls = "delta-chip num" if delta_val > 0 else "delta-chip is-neg num"
        text = _format_signed_delta(delta_val, delta_unit)
        title_attr = ""
        if primary_delta != 0 and secondary_delta != 0 and secondary_unit:
            sec_text = _format_signed_delta(secondary_delta, secondary_unit)
            title_attr = f' title="{_esc(text)} · {_esc(sec_text)}"'
        badges.append(f'<span class="{cls}"{title_attr}>{_esc(text)}</span>')

    return "".join(badges)


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    return redact_sensitive(str(value)).strip()


def _clean_multiline(value: object) -> str:
    if value is None:
        return ""
    return redact_sensitive(str(value))


def _safe_href_attrs(url: object) -> str:
    """Return escaped href plus target/rel ONLY for verified http(s) URLs."""
    clean = sanitize_url(url)
    if clean == "#":
        return 'href="#"'
    return f'href="{_esc(clean)}" target="_blank" rel="noopener noreferrer"'


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside a <script type="application/json"> tag."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _format_duration(seconds: int) -> str:
    dur = max(0, seconds)
    if dur >= 3600:
        return f"{dur // 3600}h {(dur % 3600) // 60}m"
    if dur >= 60:
        return f"{dur // 60}m {dur % 60}s" if dur >= 180 else f"{dur}s"
    return f"{dur}s"


def _infer_platform_key(platform_text: str) -> str:
    lower = str(platform_text or "").strip().lower()
    if "tiktok" in lower:
        return "tiktok"
    if "youtube" in lower or lower == "yt":
        return "youtube"
    if "reddit" in lower or lower.startswith("r/"):
        return "reddit"
    return lower or "other"


def _normalize_dashboard_data(data: Any) -> dict[str, Any]:
    """Normalize and redact any v1.0/v1.1/v1.2 intelligence JSON into a strict safe model."""
    safe_data = data if isinstance(data, dict) else {}
    topic = _clean_text(safe_data.get("topic") or "AI Topic") or "AI Topic"
    mode = str(safe_data.get("mode") or "viral").strip().lower()
    if mode not in ("viral", "truth", "hunt"):
        mode = "viral"
    generated_at = _clean_text(safe_data.get("generated_at") or "")

    audit_raw = safe_data.get("billing_audit") if isinstance(safe_data.get("billing_audit"), dict) else {}
    pro_enabled = bool(audit_raw.get("pro_enabled", False))
    cost_anomaly = bool(audit_raw.get("cost_anomaly", False))
    billing_audit = {
        "mode_label": _clean_text(audit_raw.get("mode_label") or ("PRO EXPANSION" if pro_enabled else "ZERO-COST LOCK")),
        "lock_label": "PRO EXPANSION" if pro_enabled else "ZERO-COST LOCK",
        "balance_before": _clean_text(audit_raw.get("balance_before") or "$5.00 USD") or "$5.00 USD",
        "balance_after": _clean_text(audit_raw.get("balance_after") or "$5.00 USD") or "$5.00 USD",
        "total_cost_usd": _clean_text(audit_raw.get("total_cost_usd") or "$0.0000") or "$0.0000",
        "total_calls": max(0, safe_int(audit_raw.get("total_calls", 0))),
        "cost_anomaly": cost_anomaly,
        "pro_enabled": pro_enabled,
    }

    cache_raw = safe_data.get("cache_summary")
    cache_summary: dict[str, Any] | None = None
    if isinstance(cache_raw, dict) and bool(cache_raw.get("enabled", False)):
        cache_hits = max(0, safe_int(cache_raw.get("cache_hits", 0)))
        live_calls = max(0, safe_int(cache_raw.get("live_calls", 0)))
        api_calls_saved = max(0, safe_int(cache_raw.get("api_calls_saved", cache_hits)))
        cache_summary = {
            "enabled": True,
            "db_name": _sanitize_db_name(cache_raw.get("db_name")),
            "ttl_hours": _safe_ttl_hours(cache_raw.get("ttl_hours", 168)),
            "cache_hits": cache_hits,
            "live_calls": live_calls,
            "api_calls_saved": api_calls_saved,
            "new_items": max(0, safe_int(cache_raw.get("new_items", 0))),
            "cached_items": max(0, safe_int(cache_raw.get("cached_items", 0))),
            "updated_items": max(0, safe_int(cache_raw.get("updated_items", 0))),
            "run_number": max(0, safe_int(cache_raw.get("run_number", 0))),
        }

    raw_hooks = safe_data.get("viral_hooks") if isinstance(safe_data.get("viral_hooks"), list) else []
    viral_hooks: list[dict[str, Any]] = []
    for idx, h in enumerate(raw_hooks, 1):
        if not isinstance(h, dict):
            continue
        platform = _clean_text(h.get("platform") or "Video") or "Video"
        title = _clean_text(h.get("title") or "")
        author = _clean_text(h.get("author") or "")
        views = max(0, safe_int(h.get("views", 0)))
        likes = max(0, safe_int(h.get("likes", 0)))
        duration_sec = max(0, safe_int(h.get("duration_sec", 0)))
        opening = _clean_text(h.get("opening_transcript") or "")
        skeleton = _clean_text(h.get("core_skeleton") or "")
        full_tr = _clean_multiline(h.get("full_transcript") or "").strip()
        hook_type = _clean_text(h.get("hook_type") or "")
        hook_mech = _clean_text(h.get("hook_mechanism") or "")
        if not hook_type or not hook_mech:
            inferred_type, inferred_mech = classify_hook_mechanism(
                opening, title=title, views=views, duration_sec=duration_sec
            )
            if not hook_type:
                hook_type = inferred_type
            if not hook_mech:
                hook_mech = inferred_mech
        run_id = _clean_text(h.get("run_id") or "")
        canonical_id = _clean_text(h.get("canonical_id") or "")[:120]
        dedup_status = _normalize_dedup_status(h.get("dedup_status"))
        seen_count = max(1, safe_int(h.get("seen_count", 1), default=1))
        cache_hit = bool(h.get("cache_hit", False))
        views_delta = safe_int(h.get("views_delta", 0))
        likes_delta = safe_int(h.get("likes_delta", 0))
        viral_hooks.append(
            {
                "id": f"hook-{idx}",
                "index": idx,
                "platform": platform,
                "platform_key": _infer_platform_key(platform),
                "title": title,
                "author": author,
                "views": views,
                "likes": likes,
                "duration_sec": duration_sec,
                "duration_str": _format_duration(duration_sec),
                "url": sanitize_url(h.get("url")),
                "opening_transcript": opening,
                "core_skeleton": skeleton,
                "full_transcript": full_tr,
                "hook_type": hook_type,
                "hook_mechanism": hook_mech,
                "run_id": run_id,
                "canonical_id": canonical_id,
                "dedup_status": dedup_status,
                "seen_count": seen_count,
                "cache_hit": cache_hit,
                "views_delta": views_delta,
                "likes_delta": likes_delta,
            }
        )

    raw_pains = safe_data.get("pain_points") if isinstance(safe_data.get("pain_points"), list) else []
    pain_points: list[dict[str, Any]] = []
    for idx, p in enumerate(raw_pains, 1):
        if not isinstance(p, dict):
            continue
        subreddit = _clean_text(p.get("subreddit") or "r/AI") or "r/AI"
        title = _clean_text(p.get("title") or "")
        excerpt = _clean_text(p.get("excerpt") or "")
        pain_category = _clean_text(p.get("pain_category") or "") or classify_pain_category(title, excerpt, subreddit)
        canonical_id = _clean_text(p.get("canonical_id") or "")[:120]
        dedup_status = _normalize_dedup_status(p.get("dedup_status"))
        seen_count = max(1, safe_int(p.get("seen_count", 1), default=1))
        cache_hit = bool(p.get("cache_hit", False))
        score_delta = safe_int(p.get("score_delta", 0))
        comments_delta = safe_int(p.get("comments_delta", 0))
        pain_points.append(
            {
                "id": f"pain-{idx}",
                "index": idx,
                "platform": "Reddit",
                "platform_key": "reddit",
                "subreddit": subreddit,
                "pain_category": pain_category,
                "title": title,
                "excerpt": excerpt,
                "score": max(0, safe_int(p.get("score", 0))),
                "comments": max(0, safe_int(p.get("comments", 0))),
                "url": sanitize_url(p.get("url")),
                "run_id": _clean_text(p.get("run_id") or ""),
                "canonical_id": canonical_id,
                "dedup_status": dedup_status,
                "seen_count": seen_count,
                "cache_hit": cache_hit,
                "score_delta": score_delta,
                "comments_delta": comments_delta,
            }
        )

    mode_insights_raw = safe_data.get("mode_insights") if isinstance(safe_data.get("mode_insights"), dict) else {}
    truth_matrix: dict[str, Any] | None = None
    opportunities: list[dict[str, Any]] | None = None

    if mode == "truth" or isinstance(mode_insights_raw.get("truth_matrix"), dict):
        tm_raw = mode_insights_raw.get("truth_matrix")
        if isinstance(tm_raw, dict):
            hook_type_by_url: dict[str, str] = {}
            hook_type_by_title: dict[str, str] = {}
            for h in viral_hooks:
                if h["url"] != "#":
                    hook_type_by_url[h["url"]] = h["hook_type"]
                if h["title"]:
                    hook_type_by_title[h["title"].lower()] = h["hook_type"]
            blue_claims: list[dict[str, Any]] = []
            for item in tm_raw.get("blue_claims") if isinstance(tm_raw.get("blue_claims"), list) else []:
                if not isinstance(item, dict):
                    continue
                src_url = sanitize_url(item.get("source_url"))
                src_title = _clean_text(item.get("source_title") or "")
                claim_txt = _clean_text(item.get("claim") or "")
                views_val = max(0, safe_int(item.get("views", 0)))
                ht = _clean_text(item.get("hook_type") or "")
                if not ht and src_url != "#":
                    ht = hook_type_by_url.get(src_url, "")
                if not ht and src_title:
                    ht = hook_type_by_title.get(src_title.lower(), "")
                if not ht:
                    ht = classify_hook_mechanism(claim_txt, title=src_title, views=views_val)[0]
                blue_claims.append(
                    {
                        "author": _clean_text(item.get("author") or "YouTube") or "YouTube",
                        "views": views_val,
                        "source_title": src_title,
                        "source_url": src_url,
                        "claim": claim_txt,
                        "hook_type": ht,
                        "platform_key": "youtube",
                    }
                )
            red_friction: list[dict[str, Any]] = []
            for item in tm_raw.get("red_friction") if isinstance(tm_raw.get("red_friction"), list) else []:
                if not isinstance(item, dict):
                    continue
                sub = _clean_text(item.get("subreddit") or "Reddit") or "Reddit"
                src_title = _clean_text(item.get("source_title") or "")
                fric = _clean_text(item.get("friction") or "")
                red_friction.append(
                    {
                        "subreddit": sub,
                        "pain_category": _clean_text(item.get("pain_category") or "")
                        or classify_pain_category(src_title, fric, sub),
                        "score": max(0, safe_int(item.get("score", 0))),
                        "source_title": src_title,
                        "source_url": sanitize_url(item.get("source_url")),
                        "friction": fric,
                        "platform_key": "reddit",
                    }
                )
            truth_matrix = {
                "verdict_summary": _clean_text(tm_raw.get("verdict_summary") or ""),
                "blue_claims": blue_claims,
                "red_friction": red_friction,
                "recommended_for": [
                    _clean_text(x) for x in (tm_raw.get("recommended_for") or []) if isinstance(x, str) and x.strip()
                ]
                if isinstance(tm_raw.get("recommended_for"), list)
                else [],
                "avoid_if": [
                    _clean_text(x) for x in (tm_raw.get("avoid_if") or []) if isinstance(x, str) and x.strip()
                ]
                if isinstance(tm_raw.get("avoid_if"), list)
                else [],
            }
    elif mode == "hunt" or isinstance(mode_insights_raw.get("opportunities"), list):
        opps_raw = mode_insights_raw.get("opportunities")
        if isinstance(opps_raw, list):
            opportunities = []
            for idx, opp in enumerate(opps_raw, 1):
                if not isinstance(opp, dict):
                    continue
                plat_txt = _clean_text(opp.get("platform") or "")
                pain_quote = _clean_text(opp.get("pain_quote") or "")
                existing_flaw = _clean_text(opp.get("existing_flaw") or "")
                sub = _clean_text(opp.get("subreddit") or "")
                if not sub:
                    m_sub = re.search(r"\br/[A-Za-z0-9_]+", plat_txt)
                    if m_sub:
                        sub = m_sub.group(0)
                pain_cat = _clean_text(opp.get("pain_category") or "") or classify_pain_category(
                    pain_quote, existing_flaw, sub or plat_txt
                )
                opportunities.append(
                    {
                        "index": idx,
                        "platform": plat_txt,
                        "platform_key": _infer_platform_key(plat_txt),
                        "subreddit": sub,
                        "pain_category": pain_cat,
                        "signal_strength": _clean_text(opp.get("signal_strength") or ""),
                        "pain_quote": pain_quote,
                        "source_url": sanitize_url(opp.get("source_url")),
                        "existing_flaw": existing_flaw,
                        "mvp_angle": _clean_text(opp.get("mvp_angle") or ""),
                        "engagement": max(0, safe_int(opp.get("engagement", 0))),
                    }
                )

    drafts_raw = safe_data.get("drafts") if isinstance(safe_data.get("drafts"), dict) else {}
    drafts = {
        "x_post": _clean_multiline(drafts_raw.get("x_post") or ""),
        "xiaohongshu": _clean_multiline(drafts_raw.get("xiaohongshu") or ""),
        "douyin_3s": _clean_multiline(drafts_raw.get("douyin_3s") or ""),
    }

    runs_raw = safe_data.get("runs_ledger") if isinstance(safe_data.get("runs_ledger"), list) else []
    runs_ledger: list[dict[str, Any]] = []
    for r in runs_raw:
        if not isinstance(r, dict):
            continue
        cost_str = _clean_text(r.get("cost") or "UNKNOWN") or "UNKNOWN"
        status_str = _clean_text(r.get("status") or "")
        is_cache_hit = bool(r.get("cache_hit", False)) or (status_str.upper() == "CACHE_HIT")
        if is_cache_hit:
            status_str = "CACHE_HIT"
        runs_ledger.append(
            {
                "endpoint": _clean_text(r.get("endpoint") or ""),
                "runId": _clean_text(r.get("runId") or r.get("run_id") or ""),
                "cost": cost_str,
                "status": status_str,
                "cache_hit": is_cache_hit,
                "cost_anomaly": bool(r.get("cost_anomaly", False)),
            }
        )

    warnings_raw = safe_data.get("warnings") if isinstance(safe_data.get("warnings"), list) else []
    warnings = [_clean_text(w) for w in warnings_raw[:8] if _clean_text(w)]

    failures_raw = safe_data.get("failures") if isinstance(safe_data.get("failures"), list) else []
    failures: list[dict[str, Any]] = []
    for f in failures_raw:
        if isinstance(f, dict):
            failures.append(
                {
                    "endpoint": _clean_text(f.get("endpoint") or ""),
                    "status": _clean_text(f.get("status") or ""),
                    "detail": _clean_text(f.get("detail") or ""),
                    "run_id": _clean_text(f.get("run_id") or ""),
                }
            )
        elif f is not None and _clean_text(f):
            failures.append({"endpoint": "", "status": "ERROR", "detail": _clean_text(f), "run_id": ""})

    return {
        "schema_version": _clean_text(safe_data.get("schema_version") or "1.3.0"),
        "topic": topic,
        "mode": mode,
        "generated_at": generated_at,
        "billing_audit": billing_audit,
        "cache_summary": cache_summary,
        "viral_hooks": viral_hooks,
        "pain_points": pain_points,
        "truth_matrix": truth_matrix,
        "opportunities": opportunities,
        "drafts": drafts,
        "runs_ledger": runs_ledger,
        "warnings": warnings,
        "failures": failures,
    }


def _compute_initial_counts(model: dict[str, Any]) -> dict[str, Any]:
    """Compute initial signal counts and facet chips deterministically in Python for SSR."""
    hooks = model["viral_hooks"]
    pains = model["pain_points"]
    tm = model["truth_matrix"]
    opps = model["opportunities"]

    plat_counts: dict[str, int] = {"all": 0, "tiktok": 0, "youtube": 0, "reddit": 0}
    for h in hooks:
        plat_counts["all"] += 1
        pk = h["platform_key"]
        if pk in plat_counts:
            plat_counts[pk] += 1
    for _ in pains:
        plat_counts["all"] += 1
        plat_counts["reddit"] += 1
    if tm is not None:
        for _ in tm["blue_claims"]:
            plat_counts["all"] += 1
            plat_counts["youtube"] += 1
        for _ in tm["red_friction"]:
            plat_counts["all"] += 1
            plat_counts["reddit"] += 1
    if opps is not None:
        for o in opps:
            plat_counts["all"] += 1
            pk = o["platform_key"]
            if pk in plat_counts:
                plat_counts[pk] += 1

    cat_counts: dict[str, int] = {}
    sub_counts: dict[str, int] = {}
    friction_sources: list[dict[str, Any]] = list(pains)
    if tm is not None:
        friction_sources.extend(tm["red_friction"])
    if opps is not None:
        friction_sources.extend(opps)
    for item in friction_sources:
        cat = str(item.get("pain_category") or "").strip()
        if cat:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
        sub = str(item.get("subreddit") or "").strip()
        if sub:
            sub_counts[sub] = sub_counts.get(sub, 0) + 1

    hook_type_counts: dict[str, int] = {}
    for h in hooks:
        ht = str(h.get("hook_type") or "").strip()
        if ht:
            hook_type_counts[ht] = hook_type_counts.get(ht, 0) + 1
    if tm is not None:
        for b in tm["blue_claims"]:
            ht = str(b.get("hook_type") or "").strip()
            if ht:
                hook_type_counts[ht] = hook_type_counts.get(ht, 0) + 1

    return {
        "platforms": plat_counts,
        "categories": cat_counts,
        "subreddits": sub_counts,
        "hook_types": hook_type_counts,
    }


def _render_warnings_banner(warnings: list[str], failures: list[dict[str, Any]], cost_anomaly: bool) -> str:
    items: list[str] = []
    if cost_anomaly:
        items.append("<strong>COST ANOMALY:</strong> 检测到免费模式出现异常计费或余额波动，请立即核对右侧调用底单。")
    for w in warnings[:6]:
        if w:
            items.append(_esc(w))
    if not items and failures:
        items.append(f"本轮共有 {len(failures)} 次上游子调用降级或失败，已自动保留其余可用一手数据。")
    if not items:
        return ""
    lis = "".join(f"<li>{item}</li>" for item in items)
    cls = "notice-banner anomaly" if cost_anomaly else "notice-banner"
    eyebrow = "BILLING ANOMALY ALERT" if cost_anomaly else "RESILIENCE & DEGRADATION NOTICE"
    return f"""
    <section class="{cls}" role="status" aria-live="polite">
      <div class="notice-head">{eyebrow}</div>
      <ul class="notice-list">{lis}</ul>
    </section>
    """


def _render_truth_panel(truth_matrix: dict[str, Any]) -> str:
    blue_claims = truth_matrix["blue_claims"]
    red_friction = truth_matrix["red_friction"]
    verdict = truth_matrix["verdict_summary"]
    rec_for = truth_matrix["recommended_for"]
    avoid_if = truth_matrix["avoid_if"]

    blue_rows = []
    for item in blue_claims:
        views_str = f"{item['views']:,}"
        blue_rows.append(
            f"""
            <article class="matrix-card blue">
              <div class="row-meta">
                <div class="meta-left">
                  <span class="eyebrow-tag blue-truth">BLUE · {_esc(item['author'])}</span>
                  <span class="meta-pill num">{_esc(item['hook_type'])}</span>
                </div>
                <span class="num-stat num">{views_str} views</span>
              </div>
              <a class="row-title" {_safe_href_attrs(item['source_url'])}>{_esc(item['source_title'])}</a>
              <p class="pain-excerpt">{_esc(item['claim'])}</p>
            </article>
            """
        )

    red_rows = []
    for item in red_friction:
        score_str = f"{item['score']:,}"
        red_rows.append(
            f"""
            <article class="matrix-card red">
              <div class="row-meta">
                <span class="eyebrow-tag signal">RED · {_esc(item['subreddit'])}</span>
                <span class="num-stat num">{score_str} score</span>
              </div>
              <a class="row-title" {_safe_href_attrs(item['source_url'])}>{_esc(item['source_title'])}</a>
              <p class="pain-excerpt">{_esc(item['friction'])}</p>
            </article>
            """
        )

    blue_html = "".join(blue_rows) or '<div class="empty-state">暂未获取到蓝方 YouTube 评测逐字稿。</div>'
    red_html = "".join(red_rows) or '<div class="empty-state">暂未获取到红方 Reddit 社区负面反馈。</div>'
    rec_lis = "".join(f"<li>{_esc(x)}</li>" for x in rec_for)
    avoid_lis = "".join(f"<li>{_esc(x)}</li>" for x in avoid_if)

    verdict_html = (
        f'<div class="verdict-box"><div class="quote-label">ONE-PAGE VERDICT</div><div class="quote-text">{_esc(verdict)}</div></div>'
        if verdict
        else ""
    )

    return f"""
    <section class="mode-panel" id="truth-panel">
      <div class="section-head">
        <h2 class="section-title">红蓝交叉打假矩阵（YouTube 评测 vs Reddit 真实暗坑）</h2>
        <span class="eyebrow">TRUTH VERIFICATION MATRIX</span>
      </div>
      {verdict_html}
      <div class="matrix-grid">
        <div class="matrix-col" id="truth-blue-col">
          <div class="col-subhead blue-truth">蓝方 · 博主核心卖点 <span class="num" id="truth-blue-count">({len(blue_claims)})</span></div>
          <div id="truth-blue-list">{blue_html}</div>
        </div>
        <div class="matrix-col" id="truth-red-col">
          <div class="col-subhead signal">红方 · 真实暗坑边界 <span class="num" id="truth-red-count">({len(red_friction)})</span></div>
          <div id="truth-red-list">{red_html}</div>
        </div>
      </div>
      <div class="matrix-grid decision-grid">
        <div class="decision-box">
          <div class="quote-label">适用人群建议（RECOMMENDED FOR）</div>
          <ul class="decision-list">{rec_lis or '<li>建议先做小范围验证测试</li>'}</ul>
        </div>
        <div class="decision-box">
          <div class="quote-label signal">劝退边界（AVOID IF）</div>
          <ul class="decision-list">{avoid_lis or '<li>需警惕未经验证的高频吐槽点</li>'}</ul>
        </div>
      </div>
    </section>
    """


def _render_hunt_panel(opportunities: list[dict[str, Any]]) -> str:
    rows = []
    for opp in opportunities:
        rows.append(
            f"""
            <tr>
              <td class="opp-idx" data-label="来源与信号">
                <div class="opp-idx-inner">
                  <span class="opp-num num">#{opp['index']:02d}</span>
                  <span class="opp-plat">{_esc(opp['platform'])}</span>
                  <span class="opp-sig">{_esc(opp['signal_strength'])}</span>
                </div>
              </td>
              <td data-label="痛点原话 &amp; 可核验链接">
                <div class="opp-quote">“{_esc(opp['pain_quote'])}”</div>
                <a class="opp-link" {_safe_href_attrs(opp['source_url'])}>核验原帖 / 原评 ↗</a>
              </td>
              <td data-label="现有方案槽点">{_esc(opp['existing_flaw'])}</td>
              <td class="opp-mvp" data-label="轻量 MVP 切入建议">{_esc(opp['mvp_angle'])}</td>
            </tr>
            """
        )

    body = (
        f"""
        <div class="table-wrap" id="hunt-table-wrap">
          <table class="opp-table">
            <thead>
              <tr>
                <th>来源与信号</th>
                <th>痛点原话 &amp; 可核验链接</th>
                <th>现有方案槽点</th>
                <th>轻量 MVP 切入建议</th>
              </tr>
            </thead>
            <tbody id="hunt-tbody">{''.join(rows)}</tbody>
          </table>
        </div>
        """
        if rows
        else '<div class="empty-state" id="hunt-empty">暂未筛出高付费意愿买单信号，建议换用更具体的任务动词（如导出、替代品、批量处理）重新扫描。</div>'
    )

    return f"""
    <section class="mode-panel" id="hunt-panel">
      <div class="section-head">
        <h2 class="section-title">海外高付费意愿买单信号立项表</h2>
        <span class="eyebrow">BUYING-INTENT OPPORTUNITIES · <span class="num" id="hunt-count">{len(opportunities)}</span></span>
      </div>
      {body}
    </section>
    """


def _render_hook_card(h: dict[str, Any]) -> str:
    views = f"{h['views']:,}"
    likes = f"{h['likes']:,}"
    detail_id = f"tr-detail-{h['index']}"
    full_text = h["full_transcript"] or h["opening_transcript"] or "（当前样本未附带完整逐字稿文本）"
    skeleton_html = (
        f"""
        <div class="drawer-block">
          <div class="drawer-label">CORE SKELETON</div>
          <p class="drawer-copy">{_esc(h['core_skeleton'])}</p>
        </div>
        """
        if h["core_skeleton"]
        else ""
    )
    run_id_short = h["run_id"][:16] if h["run_id"] else "n/a"
    ht_label = _HOOK_TYPE_LABELS.get(h["hook_type"], h["hook_type"])
    trend_badges = _render_trend_badges_html(
        dedup_status=h["dedup_status"],
        seen_count=h["seen_count"],
        primary_delta=h["views_delta"],
        primary_unit="views",
        secondary_delta=h["likes_delta"],
        secondary_unit="likes",
    )
    dedup_attr = f' data-dedup-status="{_esc(h["dedup_status"])}"' if h["dedup_status"] else ""
    return f"""
    <article class="ledger-row signal-card" data-signal-type="hook" data-platform="{_esc(h['platform_key'])}" data-hook-type="{_esc(h['hook_type'])}"{dedup_attr}>
      <div class="row-meta">
        <div class="meta-left">
          <span class="eyebrow-tag">{_esc(h['platform'])} · <span class="num">#{h['index']:02d}</span></span>
          <span class="meta-pill num" title="{_esc(ht_label)}">{_esc(h['hook_type'])}</span>{trend_badges}
        </div>
        <span class="num-stat num">{views} views · {likes} likes · {_esc(h['duration_str'])}</span>
      </div>
      <a class="row-title" {_safe_href_attrs(h['url'])}>{_esc(h['title'])}</a>
      <div class="quote-box">
        <div class="quote-label">VERBATIM OPENING TRANSCRIPT (0–8S · $0.00)</div>
        <div class="quote-text">“{_esc(h['opening_transcript'])}”</div>
      </div>
      <div class="card-footer">
        <div class="mech-summary">
          <span class="mech-key">HOOK MECHANISM</span>
          <span class="mech-text">{_esc(h['hook_mechanism'])}</span>
        </div>
        <button type="button" class="btn-quiet transcript-toggle" aria-expanded="false" aria-controls="{detail_id}" data-hook-id="{_esc(h['id'])}">展开逐字稿与拆解</button>
      </div>
      <div id="{detail_id}" class="detail-drawer" hidden>
        {skeleton_html}
        <div class="drawer-block">
          <div class="drawer-label">FULL TRANSCRIPT EXCERPT</div>
          <div class="transcript-full">{_esc(full_text)}</div>
        </div>
        <div class="anatomy-grid">
          <div class="anatomy-cell">
            <span class="drawer-label">HOOK TYPE</span>
            <span class="anatomy-val num">{_esc(h['hook_type'])}</span>
          </div>
          <div class="anatomy-cell">
            <span class="drawer-label">MECHANISM</span>
            <span class="anatomy-val">{_esc(h['hook_mechanism'])}</span>
          </div>
          <div class="anatomy-cell">
            <span class="drawer-label">RUN ID</span>
            <span class="anatomy-val num">{_esc(run_id_short)}</span>
          </div>
        </div>
      </div>
    </article>
    """


def _render_pain_card(p: dict[str, Any]) -> str:
    score = f"{p['score']:,}"
    comms = f"{p['comments']:,}"
    ex_block = f'<p class="pain-excerpt">{_esc(p["excerpt"])}</p>' if p["excerpt"] else ""
    run_foot = (
        f'<div class="pain-foot"><span class="run-id num">Run {_esc(p["run_id"][:16])}</span></div>'
        if p["run_id"]
        else ""
    )
    trend_badges = _render_trend_badges_html(
        dedup_status=p["dedup_status"],
        seen_count=p["seen_count"],
        primary_delta=p["score_delta"],
        primary_unit="upvotes",
        secondary_delta=p["comments_delta"],
        secondary_unit="comments",
    )
    dedup_attr = f' data-dedup-status="{_esc(p["dedup_status"])}"' if p["dedup_status"] else ""
    return f"""
    <article class="ledger-row signal-card" data-signal-type="pain" data-platform="reddit" data-subreddit="{_esc(p['subreddit'])}" data-category="{_esc(p['pain_category'])}"{dedup_attr}>
      <div class="row-meta">
        <div class="meta-left">
          <span class="eyebrow-tag">{_esc(p['subreddit'])}</span>
          <span class="meta-pill">{_esc(p['pain_category'])}</span>{trend_badges}
        </div>
        <span class="num-stat num">{score} upvotes · {comms} comments</span>
      </div>
      <a class="row-title" {_safe_href_attrs(p['url'])}>{_esc(p['title'])}</a>
      {ex_block}
      {run_foot}
    </article>
    """


def _render_filter_facets(counts: dict[str, Any]) -> str:
    cat_chips: list[str] = []
    for cat, cnt in counts["categories"].items():
        cat_chips.append(
            f'<button type="button" class="chip" data-filter-group="category" data-filter-value="{_esc(cat)}" aria-pressed="false">'
            f'<span>{_esc(cat)}</span><span class="chip-count num">{cnt}</span></button>'
        )
    for sub, cnt in counts["subreddits"].items():
        cat_chips.append(
            f'<button type="button" class="chip chip-mono" data-filter-group="subreddit" data-filter-value="{_esc(sub)}" aria-pressed="false">'
            f'<span>{_esc(sub)}</span><span class="chip-count num">{cnt}</span></button>'
        )

    ht_chips: list[str] = []
    for ht, cnt in counts["hook_types"].items():
        title_hint = _HOOK_TYPE_LABELS.get(ht, ht)
        ht_chips.append(
            f'<button type="button" class="chip chip-mono" data-filter-group="hook_type" data-filter-value="{_esc(ht)}" title="{_esc(title_hint)}" aria-pressed="false">'
            f'<span>{_esc(ht)}</span><span class="chip-count num">{cnt}</span></button>'
        )

    if not cat_chips and not ht_chips:
        return ""

    groups: list[str] = []
    if cat_chips:
        groups.append(
            f'<div class="facet-group"><span class="facet-label">FRICTION / SUB</span>{"".join(cat_chips)}</div>'
        )
    if ht_chips:
        groups.append(
            f'<div class="facet-group"><span class="facet-label">HOOK TYPE</span>{"".join(ht_chips)}</div>'
        )
    return f'<div class="filter-row-facets" id="filter-facets">{"".join(groups)}</div>'


def render_editorial_html(data: dict[str, Any]) -> str:
    """Compile intelligence JSON into a high-craft Zero-XSS editorial HTML dashboard (zero external CSS/JS)."""
    model = _normalize_dashboard_data(data)
    counts = _compute_initial_counts(model)
    p_counts = counts["platforms"]
    total_signals = p_counts["all"]

    topic_esc = _esc(model["topic"])
    mode = model["mode"]
    audit = model["billing_audit"]
    cost_anomaly = audit["cost_anomaly"]
    gen_at_esc = _esc(model["generated_at"] or "Live Session")

    mode_subtitle = {
        "truth": "红蓝交叉打假与评测验真账本",
        "hunt": "海外高付费意愿需求与痛点立项账本",
    }.get(mode, "跨平台爆款逐字稿与痛点账本")

    banner_html = _render_warnings_banner(model["warnings"], model["failures"], cost_anomaly)

    mode_panel_html = ""
    if model["truth_matrix"] is not None:
        mode_panel_html = _render_truth_panel(model["truth_matrix"])
    elif model["opportunities"] is not None:
        mode_panel_html = _render_hunt_panel(model["opportunities"])

    hooks = model["viral_hooks"]
    hooks_cards = "".join(_render_hook_card(h) for h in hooks)
    hooks_section_html = ""
    if mode != "hunt" or hooks:
        hooks_inner = hooks_cards or '<div class="empty-state">本轮暂未获取到有效视频逐字稿（可能受上游 404 / 限流 / 无字幕影响）。</div>'
        hooks_section_html = f"""
        <section class="signal-section" id="hooks-section">
          <div class="section-head">
            <h2 class="section-title">一手百万播前 3 秒原声钩子解剖</h2>
            <span class="eyebrow">SPOKEN TRANSCRIPTS · <span class="num" id="hooks-count">{len(hooks)}</span></span>
          </div>
          <div id="hooks-list">{hooks_inner}</div>
        </section>
        """

    pains = model["pain_points"]
    pains_cards = "".join(_render_pain_card(p) for p in pains)
    pains_inner = pains_cards or '<div class="empty-state">本轮暂未获取到符合条件的社区痛点原帖。</div>'

    drafts = model["drafts"]
    d_x = _esc(drafts["x_post"])
    d_xhs = _esc(drafts["xiaohongshu"])
    d_dy = _esc(drafts["douyin_3s"])
    init_char_count = len(drafts["x_post"])

    runs_rows: list[str] = []
    for r in model["runs_ledger"]:
        st = r["status"]
        if r["cache_hit"]:
            st_badge = '<span class="audit-status cache-hit">CACHE_HIT</span>'
        elif st and st != "COMPLETED":
            st_badge = f'<span class="audit-status">{_esc(st)}</span>'
        else:
            st_badge = ""
        cost_cls = "audit-cost num signal" if (r["cost_anomaly"] or (r["cost"] not in ("$0.0000", "$0.00"))) else "audit-cost num"
        runs_rows.append(
            f"""
            <div class="audit-item">
              <span class="audit-ep num">{_esc(r['endpoint'])}</span>
              <span class="audit-id num">{_esc(r['runId'][:16])}</span>
              <span class="audit-right">{st_badge}<span class="{cost_cls}">{_esc(r['cost'])}</span></span>
            </div>
            """
        )
    runs_inner = "".join(runs_rows) or '<div class="empty-state">暂无接口调用记录。</div>'

    cache_note_html = _render_crest_cache_note(model["cache_summary"])
    facets_html = _render_filter_facets(counts)
    data_island_json = _safe_json_for_script(model)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OmniViral Radar · {topic_esc} Intelligence Ledger</title>
<style>
  :root {{
    --bg: #F4F1EA;
    --sidebar: #F8F6F0;
    --surface: #FCFBF8;
    --surface-hover: #F7F5EF;
    --bg-sunk: #EBE7DD;
    --bg-tray: rgba(218, 213, 200, 0.50);
    --line: rgba(21, 23, 22, 0.072);
    --line-strong: rgba(21, 23, 22, 0.115);
    --ink: #151716;
    --ink-2: #464946;
    --ink-3: #5C605C;
    --accent: #0E5A46;
    --accent-ink: #FCFBF8;
    --accent-soft: rgba(14, 90, 70, 0.08);
    --signal: #9E2A22;
    --signal-soft: rgba(158, 42, 34, 0.085);
    --blue-truth: #165970;
    --blue-truth-soft: rgba(22, 89, 112, 0.085);
    --crest-tint: rgba(14, 90, 70, 0.085);
    --crest-highlight: rgba(255, 255, 255, 0.80);
    --banner-warn-bg: #FBF5EA;
    --banner-anomaly-bg: #FBECEB;
    --toast-bg: #151716;
    --toast-ink: #FCFBF8;
    --shadow-soft: 0 12px 28px -14px rgba(21, 23, 22, 0.07), 0 2px 6px -1px rgba(21, 23, 22, 0.03);
    --shadow-seg: 0 1px 2px rgba(21, 23, 22, 0.08);
    --font-serif: "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, "Times New Roman", serif;
    --font-sans: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", system-ui, sans-serif;
    --font-mono: "JetBrains Mono", "SF Mono", ui-monospace, Menlo, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #0E1110;
    --sidebar: #131716;
    --surface: #181D1B;
    --surface-hover: #1E2522;
    --bg-sunk: #0A0D0C;
    --bg-tray: rgba(255, 255, 255, 0.036);
    --line: rgba(238, 241, 237, 0.075);
    --line-strong: rgba(238, 241, 237, 0.115);
    --ink: #EEF1ED;
    --ink-2: #B4BDB8;
    --ink-3: #929D97;
    --accent: #4AC9A5;
    --accent-ink: #0A1411;
    --accent-soft: rgba(74, 201, 165, 0.14);
    --signal: #EE7867;
    --signal-soft: rgba(238, 120, 103, 0.14);
    --blue-truth: #6CC5DF;
    --blue-truth-soft: rgba(108, 197, 223, 0.14);
    --crest-tint: rgba(74, 201, 165, 0.10);
    --crest-highlight: rgba(255, 255, 255, 0.08);
    --banner-warn-bg: #251E19;
    --banner-anomaly-bg: #2B1716;
    --toast-bg: #EEF1ED;
    --toast-ink: #0E1110;
    --shadow-soft: 0 16px 34px -16px rgba(0, 0, 0, 0.55), 0 2px 6px -1px rgba(0, 0, 0, 0.30);
    --shadow-seg: 0 1px 3px rgba(0, 0, 0, 0.42);
  }}
  *, *::before, *::after {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
    -webkit-font-smoothing: antialiased;
  }}
  html, body {{
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font-sans);
    line-height: 1.58;
    max-width: 100%;
    overflow-x: clip;
    transition: background-color 0.18s ease, color 0.18s ease;
  }}
  button, input {{
    font-family: inherit;
    color: inherit;
  }}
  button:focus-visible, input:focus-visible, a:focus-visible {{
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }}
  .num {{
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
  }}
  .signal {{ color: var(--signal); }}
  .blue-truth {{ color: var(--blue-truth); }}
  .page-wrap {{
    max-width: 1380px;
    margin: 0 auto;
    padding: 20px 28px 56px;
    min-width: 0;
  }}

  /* Masthead & Zero-Cost Telemetry Seal (.artifact-crest) */
  .topbar {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: start;
    gap: 20px;
    padding-bottom: 16px;
    border-bottom: 1px solid var(--line);
    margin-bottom: 14px;
  }}
  .brand-lockup {{
    display: flex;
    align-items: flex-start;
    gap: 14px;
    min-width: 0;
  }}
  .brand-copy {{ min-width: 0; flex: 1; }}
  .monid-seal {{
    width: 36px;
    height: 36px;
    border-radius: 9px;
    background: var(--ink);
    color: var(--surface);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    margin-top: 2px;
  }}
  .eyebrow {{
    font-size: 11px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--ink-3);
    font-weight: 700;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }}
  .hero-title {{
    font-family: var(--font-serif);
    font-size: clamp(29px, 2.6vw, 34px);
    font-weight: 800;
    letter-spacing: -0.025em;
    color: var(--ink);
    line-height: 1.18;
    margin-top: 4px;
    overflow-wrap: anywhere;
  }}
  .artifact-crest {{
    background: linear-gradient(155deg, var(--crest-tint) 0%, transparent 62%), var(--surface);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 10px 16px;
    box-shadow: inset 0 1px 0 var(--crest-highlight), var(--shadow-soft);
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }}
  .crest-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .lock-badge {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 11px;
    font-weight: 750;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    padding: 3px 9px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
  }}
  .lock-badge.alert {{
    background: var(--signal-soft);
    color: var(--signal);
  }}
  .status-dot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    flex-shrink: 0;
  }}
  .crest-metrics {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, auto));
    gap: 16px;
    padding-top: 7px;
    border-top: 1px solid var(--line);
  }}
  .metric-cell {{
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }}
  .metric-lbl {{
    font-size: 10px;
    letter-spacing: 0.13em;
    text-transform: uppercase;
    color: var(--ink-3);
    font-weight: 700;
  }}
  .metric-val {{
    font-size: 13.5px;
    font-weight: 700;
    color: var(--ink);
    overflow-wrap: anywhere;
  }}
  .metric-val.zero {{ color: var(--accent); }}
  .metric-val.alert {{ color: var(--signal); }}
  .crest-cache-note {{
    display: flex;
    align-items: flex-start;
    gap: 7px;
    padding-top: 7px;
    border-top: 1px solid var(--line);
    font-size: 10.5px;
    font-weight: 650;
    letter-spacing: 0.08em;
    color: var(--ink-3);
    line-height: 1.45;
    min-width: 0;
  }}
  .cache-note-dot {{
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--accent);
    flex-shrink: 0;
    margin-top: 4.5px;
  }}
  .cache-note-text {{
    min-width: 0;
    flex: 1;
    overflow-wrap: anywhere;
  }}

  /* Buttons & Segmented Controls */
  .btn-primary {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    min-height: 42px;
    background: var(--accent);
    color: var(--accent-ink);
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 18px;
    font-size: 13.5px;
    font-weight: 700;
    letter-spacing: 0.01em;
    cursor: pointer;
    transition: opacity 0.15s ease, transform 0.1s ease;
  }}
  .btn-primary:hover {{ opacity: 0.92; }}
  .btn-primary:active {{ transform: translateY(1px); }}
  .btn-quiet {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 34px;
    background: var(--surface);
    color: var(--ink-2);
    border: 1px solid var(--line);
    border-radius: 9px;
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
  }}
  .btn-quiet:hover {{
    background: var(--surface-hover);
    border-color: var(--line-strong);
    color: var(--ink);
  }}
  .btn-full {{
    width: 100%;
    min-height: 38px;
  }}
  .theme-toggle {{
    min-height: 30px;
    padding: 4px 10px;
    font-size: 12px;
  }}
  .seg {{
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 3px;
    background: var(--bg-sunk);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 3px;
    max-width: 100%;
  }}
  .seg-item {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 32px;
    background: transparent;
    color: var(--ink-2);
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 12.5px;
    font-weight: 650;
    cursor: pointer;
    transition: background-color 0.15s ease, color 0.15s ease;
  }}
  .seg-item:hover {{ color: var(--ink); }}
  .seg-item-active {{
    background: var(--surface);
    color: var(--ink);
    border-color: var(--line);
    box-shadow: var(--shadow-seg);
  }}
  .seg-count {{
    font-size: 11px;
    color: var(--ink-3);
  }}
  .seg-item-active .seg-count {{
    color: var(--ink-2);
  }}

  /* Wire-Desk Interactive Filter Ribbon */
  .filter-ribbon {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 10px 14px;
    margin-bottom: 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }}
  .filter-row-main {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }}
  .search-wrap {{
    flex: 1 1 240px;
    min-width: 0;
    position: relative;
  }}
  .search-input {{
    width: 100%;
    min-height: 38px;
    background: var(--bg-sunk);
    color: var(--ink);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 7px 12px;
    font-size: 13px;
    transition: border-color 0.15s ease, background-color 0.15s ease;
  }}
  .search-input::placeholder {{
    color: var(--ink-3);
    opacity: 1;
  }}
  .search-input:focus {{
    border-color: var(--line-strong);
    background: var(--surface);
  }}
  .filter-meta {{
    display: flex;
    align-items: center;
    gap: 10px;
    margin-left: auto;
    flex-wrap: wrap;
  }}
  .filter-count {{
    font-size: 12px;
    font-weight: 650;
    color: var(--ink-3);
    white-space: nowrap;
  }}
  .filter-row-facets {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 16px;
    padding-top: 8px;
    border-top: 1px solid var(--line);
    min-width: 0;
  }}
  .facet-group {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }}
  .facet-label {{
    font-size: 10px;
    font-weight: 750;
    letter-spacing: 0.12em;
    color: var(--ink-3);
    text-transform: uppercase;
    margin-right: 2px;
  }}
  .chip {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-height: 30px;
    background: var(--surface);
    color: var(--ink-2);
    border: 1px solid var(--line);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    max-width: 100%;
    overflow-wrap: anywhere;
    transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
  }}
  .chip-mono {{
    font-family: var(--font-mono);
    font-size: 11.5px;
  }}
  .chip:hover {{
    background: var(--surface-hover);
    border-color: var(--line-strong);
    color: var(--ink);
  }}
  .chip-active {{
    background: var(--accent-soft);
    color: var(--accent);
    border-color: var(--line-strong);
  }}
  .chip-count {{
    font-size: 10.5px;
    color: var(--ink-3);
  }}
  .chip-active .chip-count {{
    color: var(--accent);
  }}
  .noscript-note {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 10px 14px;
    margin-bottom: 16px;
    font-size: 12.5px;
    color: var(--ink-2);
  }}

  /* Notice / Anomaly Banner (Resting outer border <= 0.08 + 3px left rule) */
  .notice-banner {{
    background: var(--banner-warn-bg);
    border: 1px solid var(--line);
    border-left: 3px solid var(--signal);
    border-radius: 12px;
    padding: 13px 16px;
    margin-bottom: 20px;
  }}
  .notice-banner.anomaly {{ background: var(--banner-anomaly-bg); }}
  .notice-head {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.13em;
    color: var(--signal);
    margin-bottom: 6px;
  }}
  .notice-list {{ padding-left: 18px; font-size: 13px; color: var(--ink); }}
  .notice-list li {{ margin-bottom: 3px; overflow-wrap: anywhere; }}

  /* 7fr : 5fr Editorial Stage Grid */
  .stage-grid {{
    display: grid;
    grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
    gap: 24px;
    align-items: start;
  }}
  .ledger-shell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 16px;
    padding: 22px 24px;
    box-shadow: var(--shadow-soft);
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }}
  .signal-section + .signal-section {{
    margin-top: 24px;
  }}
  .section-head {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px 12px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--line);
  }}
  .section-title {{
    font-family: var(--font-serif);
    font-size: 19px;
    font-weight: 800;
    letter-spacing: -0.015em;
    color: var(--ink);
  }}
  .ledger-row {{
    padding: 18px 0;
    border-bottom: 1px solid var(--line);
    min-width: 0;
  }}
  .ledger-row:last-child {{ border-bottom: none; padding-bottom: 2px; }}
  .row-meta {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 10px;
    margin-bottom: 7px;
  }}
  .meta-left {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }}
  .eyebrow-tag {{
    font-size: 11px;
    font-weight: 750;
    letter-spacing: 0.11em;
    text-transform: uppercase;
    color: var(--ink-3);
  }}
  .eyebrow-tag.signal {{ color: var(--signal); }}
  .eyebrow-tag.blue-truth {{ color: var(--blue-truth); }}
  .meta-pill {{
    font-size: 11px;
    font-weight: 600;
    color: var(--ink-2);
    background: var(--bg-sunk);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 1px 7px;
    max-width: 100%;
    overflow-wrap: anywhere;
  }}
  .trend-chip, .delta-chip {{
    display: inline-flex;
    align-items: center;
    font-size: 10.5px;
    font-weight: 700;
    line-height: 1.35;
    padding: 2px 7px;
    border-radius: 6px;
    max-width: 100%;
    overflow-wrap: anywhere;
  }}
  .trend-chip {{
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }}
  .trend-chip.is-new {{
    color: var(--accent);
    background: var(--accent-soft);
  }}
  .trend-chip.is-updated {{
    color: var(--blue-truth);
    background: var(--blue-truth-soft);
  }}
  .trend-chip.is-cached {{
    color: var(--ink-2);
    background: var(--bg-sunk);
    border: 1px solid var(--line);
  }}
  .delta-chip {{
    letter-spacing: 0.01em;
    color: var(--accent);
    background: var(--accent-soft);
  }}
  .delta-chip.is-neg {{
    color: var(--ink-2);
    background: var(--bg-sunk);
    border: 1px solid var(--line);
  }}
  .num-stat {{
    font-size: 12px;
    color: var(--ink-3);
    font-weight: 600;
  }}
  .row-title {{
    display: block;
    font-size: 16px;
    font-weight: 700;
    color: var(--ink);
    text-decoration: none;
    line-height: 1.42;
    margin-bottom: 10px;
    overflow-wrap: anywhere;
  }}
  .row-title:hover {{
    color: var(--accent);
    text-decoration: underline;
    text-underline-offset: 3px;
  }}
  .quote-box, .verdict-box {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-left: 3px solid var(--accent);
    padding: 11px 14px;
    border-radius: 0 10px 10px 0;
    margin-bottom: 10px;
  }}
  .verdict-box {{ margin-top: 14px; }}
  .quote-label {{
    font-size: 10px;
    font-weight: 750;
    letter-spacing: 0.13em;
    color: var(--ink-3);
    margin-bottom: 4px;
    text-transform: uppercase;
  }}
  .quote-text {{
    font-size: 13.5px;
    color: var(--ink);
    font-weight: 500;
    line-height: 1.58;
    overflow-wrap: anywhere;
  }}
  .card-footer {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 14px;
    margin-top: 8px;
  }}
  .mech-summary {{
    display: block;
    font-size: 12.5px;
    line-height: 1.55;
    color: var(--ink-2);
    flex: 1 1 260px;
    min-width: 0;
  }}
  .mech-key {{
    font-size: 10px;
    letter-spacing: 0.11em;
    font-weight: 800;
    color: var(--signal);
    white-space: nowrap;
    margin-right: 8px;
  }}
  .mech-text {{ overflow-wrap: anywhere; }}
  .detail-drawer {{
    margin-top: 12px;
    padding: 14px;
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 12px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .detail-drawer[hidden] {{ display: none; }}
  .drawer-block {{ min-width: 0; }}
  .drawer-label {{
    display: block;
    font-size: 10px;
    font-weight: 750;
    letter-spacing: 0.12em;
    color: var(--ink-3);
    text-transform: uppercase;
    margin-bottom: 4px;
  }}
  .drawer-copy {{
    font-size: 13px;
    color: var(--ink);
    line-height: 1.55;
    overflow-wrap: anywhere;
  }}
  .transcript-full {{
    max-height: 240px;
    overflow-y: auto;
    padding: 10px 12px;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 8px;
    font-size: 12.5px;
    line-height: 1.62;
    color: var(--ink-2);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }}
  .anatomy-grid {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
  }}
  .anatomy-cell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 8px;
    padding: 8px 10px;
    min-width: 0;
  }}
  .anatomy-val {{
    font-size: 12px;
    color: var(--ink);
    font-weight: 600;
    overflow-wrap: anywhere;
  }}
  .pain-excerpt {{
    font-size: 13.5px;
    color: var(--ink-2);
    line-height: 1.58;
    overflow-wrap: anywhere;
  }}
  .pain-foot {{
    margin-top: 8px;
    display: flex;
    justify-content: flex-end;
  }}
  .run-id {{
    font-size: 11px;
    color: var(--ink-3);
  }}
  .empty-state, .empty-filter-state {{
    padding: 20px 16px;
    margin-top: 10px;
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 12px;
    font-size: 13px;
    color: var(--ink-2);
  }}
  .empty-filter-state {{
    margin-top: 0;
    margin-bottom: 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .empty-filter-state[hidden] {{ display: none; }}

  /* /truth Red-vs-Blue Panel */
  .mode-panel {{ margin-bottom: 24px; }}
  .matrix-grid {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    margin-top: 14px;
  }}
  .decision-grid {{ margin-top: 12px; }}
  .col-subhead {{
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.06em;
    margin-bottom: 10px;
  }}
  .matrix-card {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-left: 3px solid var(--blue-truth);
    border-radius: 0 11px 11px 0;
    padding: 12px 14px;
    margin-bottom: 10px;
    min-width: 0;
  }}
  .matrix-card.red {{ border-left-color: var(--signal); }}
  .decision-box {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 11px;
    padding: 12px 14px;
    min-width: 0;
  }}
  .decision-list {{ padding-left: 16px; font-size: 13px; color: var(--ink); }}
  .decision-list li {{ margin-bottom: 4px; overflow-wrap: anywhere; }}

  /* /hunt Buying-Intent Opportunity Table (Desktop Table -> <720px Stacked Cards) */
  .table-wrap {{ width: 100%; margin-top: 12px; min-width: 0; }}
  .opp-table {{ width: 100%; border-collapse: collapse; font-size: 13px; table-layout: fixed; }}
  .opp-table th {{
    text-align: left;
    font-size: 10.5px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--ink-3);
    padding: 10px 10px;
    border-bottom: 1px solid var(--line);
  }}
  .opp-table th:nth-child(1) {{ width: 18%; }}
  .opp-table th:nth-child(2) {{ width: 34%; }}
  .opp-table th:nth-child(3) {{ width: 24%; }}
  .opp-table th:nth-child(4) {{ width: 24%; }}
  .opp-table td {{
    padding: 12px 10px;
    border-bottom: 1px solid var(--line);
    vertical-align: top;
    overflow-wrap: anywhere;
    color: var(--ink-2);
  }}
  .opp-idx-inner {{
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .opp-num {{ font-weight: 750; color: var(--ink); }}
  .opp-plat {{ font-size: 11.5px; color: var(--ink-2); font-weight: 650; }}
  .opp-sig {{ font-size: 11px; color: var(--signal); font-weight: 750; }}
  .opp-quote {{ font-weight: 600; color: var(--ink); margin-bottom: 5px; }}
  .opp-link {{
    display: inline-flex;
    align-items: center;
    min-height: 32px;
    padding: 4px 0;
    font-size: 12px;
    color: var(--accent);
    text-decoration: none;
    font-weight: 650;
  }}
  .opp-link:hover {{ text-decoration: underline; }}
  .opp-mvp {{ color: var(--ink); font-weight: 550; }}

  /* Right Column: Double-Bezel Draft Studio + Audit Ledger */
  .right-stack {{
    display: flex;
    flex-direction: column;
    gap: 20px;
    min-width: 0;
  }}
  .stage-tray {{
    background: var(--bg-tray);
    border: 1px solid var(--line);
    border-radius: 20px;
    padding: 7px;
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }}
  .stage-core {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 16px 18px;
    box-shadow: var(--shadow-soft);
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }}
  .draft-seg {{
    width: 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    margin: 10px 0 10px;
  }}
  .draft-pane {{ display: none; }}
  .draft-pane.active {{ display: block; }}
  .draft-box {{
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 11px;
    padding: 12px 14px;
    font-size: 13.5px;
    line-height: 1.56;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    color: var(--ink);
    margin-bottom: 10px;
    min-height: 120px;
  }}
  .draft-actions {{
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}

  /* Audit Ledger (Aligned 3-Column Grid) */
  .audit-list {{ margin-top: 10px; }}
  .audit-item {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    align-items: center;
    gap: 10px;
    padding: 8px 4px;
    border-bottom: 1px solid var(--line);
    font-size: 12px;
    border-radius: 6px;
    transition: background-color 0.12s ease;
  }}
  .audit-item:hover {{ background: var(--surface-hover); }}
  .audit-item:last-child {{ border-bottom: none; }}
  .audit-ep {{
    color: var(--ink);
    font-weight: 600;
    overflow-wrap: anywhere;
    min-width: 0;
  }}
  .audit-id {{
    color: var(--ink-3);
    font-size: 11px;
    white-space: nowrap;
  }}
  .audit-right {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    justify-content: flex-end;
    white-space: nowrap;
  }}
  .audit-status {{
    font-size: 10px;
    font-weight: 700;
    color: var(--signal);
    background: var(--signal-soft);
    padding: 2px 6px;
    border-radius: 6px;
  }}
  .audit-status.cache-hit {{
    color: var(--accent);
    background: var(--accent-soft);
  }}
  .audit-cost {{
    color: var(--ink-2);
    font-weight: 700;
  }}
  .audit-cost.signal {{ color: var(--signal); }}
  .pro-note {{
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid var(--line);
    font-size: 12px;
    color: var(--ink-2);
    line-height: 1.6;
    overflow-wrap: anywhere;
  }}
  .pro-note code {{
    font-family: var(--font-mono);
    font-size: 11px;
    background: var(--bg-sunk);
    padding: 1px 5px;
    border-radius: 5px;
    overflow-wrap: anywhere;
  }}

  /* Viewport-Fixed FloatingToast */
  .floating-toast {{
    position: fixed;
    right: 20px;
    bottom: 20px;
    z-index: 9999;
    max-width: 360px;
    background: var(--toast-bg);
    color: var(--toast-ink);
    padding: 11px 16px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 600;
    box-shadow: 0 14px 30px rgba(0, 0, 0, 0.24);
    border: 1px solid var(--line);
    pointer-events: none;
    opacity: 0;
    transform: translateY(8px);
    transition: opacity 0.16s ease, transform 0.16s ease;
  }}
  .floating-toast.visible {{
    opacity: 1;
    transform: translateY(0);
  }}
  .floating-toast[hidden] {{
    display: none;
  }}

  /* Responsive Breakpoints (1040px, 960px, 720px, 640px) */
  @media (max-width: 1040px) {{
    .topbar {{
      grid-template-columns: minmax(0, 1fr);
    }}
  }}
  @media (max-width: 960px) {{
    .stage-grid, .matrix-grid {{
      grid-template-columns: minmax(0, 1fr);
    }}
  }}
  @media (max-width: 720px) {{
    .opp-table, .opp-table tbody, .opp-table tr, .opp-table td {{
      display: block;
      width: 100%;
    }}
    .opp-table thead {{
      display: none;
    }}
    .opp-table tr {{
      background: var(--sidebar);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 12px;
      margin-bottom: 10px;
    }}
    .opp-table td {{
      border-bottom: 1px solid var(--line);
      padding: 8px 0;
    }}
    .opp-table td:last-child {{
      border-bottom: none;
      padding-bottom: 0;
    }}
    .opp-table td::before {{
      content: attr(data-label);
      display: block;
      font-size: 10px;
      font-weight: 750;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ink-3);
      margin-bottom: 4px;
    }}
    .opp-idx-inner {{
      flex-direction: row;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .opp-link {{
      min-height: 36px;
    }}
  }}
  @media (max-width: 640px) {{
    .page-wrap {{ padding: 16px 14px 52px; }}
    .ledger-shell {{ padding: 16px 14px; border-radius: 14px; }}
    .stage-tray {{ padding: 6px; border-radius: 16px; }}
    .stage-core {{ padding: 15px 14px; border-radius: 12px; }}
    .crest-metrics {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px 12px;
    }}
    .crest-metrics .metric-val {{
      font-size: 12.5px;
    }}
    .crest-metrics .metric-cell-wide {{
      grid-column: 1 / -1;
      order: 3;
      padding-top: 8px;
      border-top: 1px solid var(--line);
    }}
    .anatomy-grid {{
      grid-template-columns: minmax(0, 1fr);
    }}
    .filter-meta {{
      margin-left: 0;
      width: 100%;
      justify-content: space-between;
    }}
    .seg-item {{
      padding: 5px 8px;
      font-size: 12px;
    }}
    .audit-item {{
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 4px 8px;
    }}
    .audit-id {{
      grid-column: 1 / -1;
      order: 3;
    }}
    .floating-toast {{
      left: 16px;
      right: 16px;
      bottom: 16px;
      max-width: none;
    }}
  }}
</style>
</head>
<body>
  <div class="page-wrap">
    <header class="topbar">
      <div class="brand-lockup">
        <span class="monid-seal" aria-hidden="true">
          <svg viewBox="0 0 120 120" width="18" height="18"><path fill="currentColor" d="{MONID_STAR_PATH}"/></svg>
        </span>
        <div class="brand-copy">
          <div class="eyebrow">OMNIVIRAL RADAR · MONID FREE SOCIAL API (REDDIT · TIKTOK · YOUTUBE)</div>
          <h1 class="hero-title">{topic_esc} · {mode_subtitle}</h1>
        </div>
      </div>

      <section class="artifact-crest" aria-label="Zero-Cost Telemetry Seal">
        <div class="crest-head">
          <span class="lock-badge {'alert' if cost_anomaly else ''}">
            <span class="status-dot" aria-hidden="true"></span>
            <span>{_esc(audit['lock_label'])}</span>
          </span>
          <button type="button" id="theme-toggle" class="btn-quiet theme-toggle" aria-pressed="false" aria-label="Toggle Light and Dark Theme">Wire Desk</button>
        </div>
        <div class="crest-metrics">
          <div class="metric-cell">
            <span class="metric-lbl">NET COST</span>
            <span class="metric-val num {'alert' if cost_anomaly else 'zero'}">{_esc(audit['total_cost_usd'])} ({audit['total_calls']} calls)</span>
          </div>
          <div class="metric-cell metric-cell-wide">
            <span class="metric-lbl">WALLET AUDIT</span>
            <span class="metric-val num">{_esc(audit['balance_before'])} → {_esc(audit['balance_after'])}</span>
          </div>
          <div class="metric-cell">
            <span class="metric-lbl">GENERATED</span>
            <span class="metric-val num">{gen_at_esc}</span>
          </div>
        </div>
        {cache_note_html}
      </section>
    </header>

    {banner_html}

    <section class="filter-ribbon" id="filter-ribbon" aria-label="Wire-Desk Signal Filters">
      <div class="filter-row-main">
        <div class="seg" role="group" aria-label="Platform filter" id="platform-seg">
          <button type="button" class="seg-item seg-item-active" data-platform="all" aria-pressed="true">All <span class="seg-count num">{p_counts['all']}</span></button>
          <button type="button" class="seg-item" data-platform="tiktok" aria-pressed="false">TikTok <span class="seg-count num">{p_counts['tiktok']}</span></button>
          <button type="button" class="seg-item" data-platform="youtube" aria-pressed="false">YouTube <span class="seg-count num">{p_counts['youtube']}</span></button>
          <button type="button" class="seg-item" data-platform="reddit" aria-pressed="false">Reddit <span class="seg-count num">{p_counts['reddit']}</span></button>
        </div>
        <div class="search-wrap">
          <input id="wire-search" class="search-input" type="search" placeholder="筛选关键词、原声台词、痛点、子版块或 Run ID…" aria-label="Filter signals by keyword">
        </div>
        <div class="filter-meta">
          <span id="filter-count" class="filter-count num">{total_signals} / {total_signals} signals</span>
          <button type="button" id="filter-reset" class="btn-quiet">Reset</button>
        </div>
      </div>
      {facets_html}
    </section>

    <noscript>
      <div class="noscript-note">当前浏览器未启用 JavaScript，已呈现完整离线静态账本；启用 JS 后可使用 4 维实时筛选、逐字稿折叠展开与一键复制功能。</div>
    </noscript>

    <main class="stage-grid">
      <section class="ledger-shell" id="signals-ledger">
        <div class="empty-filter-state" id="empty-filter-state" hidden>
          <span>当前筛选条件下暂无匹配信号，可清除筛选恢复全部一手情报。</span>
          <button type="button" class="btn-quiet" id="empty-filter-reset">Reset 全部筛选</button>
        </div>

        {mode_panel_html}
        {hooks_section_html}

        <section class="signal-section" id="pains-section">
          <div class="section-head">
            <h2 class="section-title">Reddit 社区高赞真痛点溯源</h2>
            <span class="eyebrow">VERIFIED USER FRICTION · <span class="num" id="pains-count">{len(pains)}</span></span>
          </div>
          <div id="pains-list">{pains_inner}</div>
        </section>
      </section>

      <aside class="right-stack">
        <div class="stage-tray">
          <section class="stage-core" aria-label="3-Platform Draft Studio">
            <div class="section-head">
              <h2 class="section-title">三端本土化爆款改写施工单</h2>
              <span class="eyebrow num" id="draft-char-count">{init_char_count} chars</span>
            </div>
            <div class="seg draft-seg" role="tablist" aria-label="Target platform draft" id="draft-tablist">
              <button type="button" role="tab" id="tab-x" class="seg-item seg-item-active" data-tab="pane-x" aria-selected="true" aria-controls="pane-x">X 主推</button>
              <button type="button" role="tab" id="tab-xhs" class="seg-item" data-tab="pane-xhs" aria-selected="false" aria-controls="pane-xhs">小红书首屏</button>
              <button type="button" role="tab" id="tab-dy" class="seg-item" data-tab="pane-dy" aria-selected="false" aria-controls="pane-dy">抖音 3s 口播</button>
            </div>
            <div id="pane-x" class="draft-pane active" role="tabpanel" aria-labelledby="tab-x"><div class="draft-box" id="box-x">{d_x}</div></div>
            <div id="pane-xhs" class="draft-pane" role="tabpanel" aria-labelledby="tab-xhs"><div class="draft-box" id="box-xhs">{d_xhs}</div></div>
            <div id="pane-dy" class="draft-pane" role="tabpanel" aria-labelledby="tab-dy"><div class="draft-box" id="box-dy">{d_dy}</div></div>
            <div class="draft-actions">
              <button type="button" class="btn-primary" id="copy-btn">一键复制当前平台改写稿</button>
              <button type="button" class="btn-quiet btn-full" id="copy-all-md-btn">复制完整 Markdown 情报简报</button>
            </div>
          </section>
        </div>

        <section class="ledger-shell" aria-label="Zero-Cost Audit Run Ledger">
          <div class="section-head">
            <h2 class="section-title">真机调用零扣费底单 &amp; 全网扩展档</h2>
            <span class="eyebrow">RUN LEDGER · <span class="num">{len(model['runs_ledger'])}</span></span>
          </div>
          <div class="audit-list">
            {runs_inner}
          </div>
          <p class="pro-note">
            <strong>合规与档位边界：</strong>默认锁死 Reddit / TikTok / YouTube 永久免费接口（<code>$0.00/call</code>，无需订阅）。如需原生直抓国内与 X 平台，同一个 Monid Key 可按次几厘钱解锁：X 高级搜索（<code>$0.0004/次</code>）、抖音低粉爆款榜与逐字稿（<code>$0.0005~$0.0008/次</code>）、小红书 20 篇高赞笔记（<code>$0.0055/次</code>）。
          </p>
        </section>
      </aside>
    </main>
  </div>

  <div id="floating-toast" class="floating-toast" role="status" aria-live="polite" aria-atomic="true" hidden></div>
  <script id="omniviral-data" type="application/json">{data_island_json}</script>
  <script>
  (function () {{
    'use strict';

    var activePaneId = 'pane-x';
    var toastTimer = null;
    var state = {{
      platform: 'all',
      category: 'all',
      subreddit: 'all',
      hookType: 'all',
      query: ''
    }};
    var expandedHooks = Object.create(null);

    function parseDataIsland() {{
      var el = document.getElementById('omniviral-data');
      if (!el) return null;
      try {{
        return JSON.parse(el.textContent || '{{}}');
      }} catch (e) {{
        return null;
      }}
    }}

    var MODEL = parseDataIsland() || {{
      topic: 'AI Topic',
      mode: 'viral',
      generated_at: '',
      billing_audit: {{}},
      cache_summary: null,
      viral_hooks: [],
      pain_points: [],
      truth_matrix: null,
      opportunities: null,
      drafts: {{ x_post: '', xiaohongshu: '', douyin_3s: '' }},
      runs_ledger: []
    }};

    function safeHttpUrl(raw) {{
      if (typeof raw !== 'string') return '#';
      var s = raw.trim();
      if (!s) return '#';
      for (var i = 0; i < s.length; i++) {{
        var code = s.charCodeAt(i);
        if (code < 32 || code === 127) return '#';
      }}
      try {{
        var u = new URL(s);
        if (u.protocol !== 'http:' && u.protocol !== 'https:') return '#';
        if (!u.hostname || /\\s/.test(u.host)) return '#';
        return u.href;
      }} catch (e) {{
        return '#';
      }}
    }}

    function el(tag, className, text) {{
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    }}

    function makeSafeLink(text, rawUrl, className) {{
      var a = el('a', className, text);
      var href = safeHttpUrl(rawUrl);
      a.setAttribute('href', href);
      if (href !== '#') {{
        a.setAttribute('target', '_blank');
        a.setAttribute('rel', 'noopener noreferrer');
      }}
      return a;
    }}

    function formatNum(n) {{
      var v = Number(n);
      if (!isFinite(v) || v < 0) v = 0;
      return Math.floor(v).toLocaleString('en-US');
    }}

    function formatSignedDelta(delta, unit) {{
      var v = Number(delta);
      if (!isFinite(v) || v === 0) return '';
      var mag = Math.floor(Math.abs(v));
      if (mag === 0) return '';
      var sign = v > 0 ? '+' : '-';
      return sign + mag.toLocaleString('en-US') + ' ' + unit;
    }}

    function appendTrendBadges(container, item, primaryKey, primaryUnit, secondaryKey, secondaryUnit) {{
      var st = typeof item.dedup_status === 'string' ? item.dedup_status : '';
      var seen = Number(item.seen_count);
      if (!isFinite(seen) || seen < 1) seen = 1;
      seen = Math.floor(seen);

      if (st === 'new') {{
        container.appendChild(el('span', 'trend-chip is-new num', 'NEW'));
      }} else if (st === 'updated') {{
        var uLbl = seen > 1 ? ('UPDATED · ' + formatNum(seen) + '×') : 'UPDATED';
        container.appendChild(el('span', 'trend-chip is-updated num', uLbl));
      }} else if (st === 'cached') {{
        var cLbl = seen > 1 ? ('CACHED · ' + formatNum(seen) + '×') : 'CACHED';
        container.appendChild(el('span', 'trend-chip is-cached num', cLbl));
      }}

      var pRaw = Number(item[primaryKey]);
      var pDelta = isFinite(pRaw) ? (pRaw < 0 ? Math.ceil(pRaw) : Math.floor(pRaw)) : 0;
      var sRaw = secondaryKey ? Number(item[secondaryKey]) : 0;
      var sDelta = isFinite(sRaw) ? (sRaw < 0 ? Math.ceil(sRaw) : Math.floor(sRaw)) : 0;

      var dVal = 0;
      var dUnit = '';
      if (pDelta !== 0) {{
        dVal = pDelta;
        dUnit = primaryUnit;
      }} else if (sDelta !== 0 && secondaryUnit) {{
        dVal = sDelta;
        dUnit = secondaryUnit;
      }}

      if (dVal !== 0) {{
        var dCls = dVal > 0 ? 'delta-chip num' : 'delta-chip is-neg num';
        var dText = formatSignedDelta(dVal, dUnit);
        if (dText) {{
          var dNode = el('span', dCls, dText);
          if (pDelta !== 0 && sDelta !== 0 && secondaryUnit) {{
            var secText = formatSignedDelta(sDelta, secondaryUnit);
            if (secText) dNode.setAttribute('title', dText + ' · ' + secText);
          }}
          container.appendChild(dNode);
        }}
      }}
    }}

    function pad2(n) {{
      return n < 10 ? '0' + String(n) : String(n);
    }}

    function showToast(msg) {{
      var toast = document.getElementById('floating-toast');
      if (!toast) return;
      toast.textContent = String(msg || '');
      toast.hidden = false;
      toast.classList.add('visible');
      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(function () {{
        toast.classList.remove('visible');
        toast.hidden = true;
      }}, 2200);
    }}

    function fallbackCopy(text) {{
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0';
      document.body.appendChild(ta);
      ta.select();
      try {{
        document.execCommand('copy');
      }} catch (e) {{
        // ignore
      }}
      document.body.removeChild(ta);
    }}

    function copyTextSafe(text, successMsg) {{
      var str = String(text || '');
      if (window.location.protocol !== 'file:' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function' && window.isSecureContext) {{
        navigator.clipboard.writeText(str).catch(function () {{
          fallbackCopy(str);
        }});
      }} else {{
        fallbackCopy(str);
      }}
      showToast(successMsg);
    }}

    function updateDraftCharCount() {{
      var boxId = activePaneId.replace('pane-', 'box-');
      var box = document.getElementById(boxId);
      var counter = document.getElementById('draft-char-count');
      if (box && counter) {{
        var len = (box.textContent || '').length;
        counter.textContent = String(len) + ' chars';
      }}
    }}

    function switchTab(paneId, btnEl) {{
      var panes = document.querySelectorAll('.draft-pane');
      for (var i = 0; i < panes.length; i++) {{
        panes[i].classList.remove('active');
      }}
      var btns = document.querySelectorAll('#draft-tablist .seg-item');
      for (var j = 0; j < btns.length; j++) {{
        btns[j].classList.remove('seg-item-active');
        btns[j].setAttribute('aria-selected', 'false');
      }}
      var targetPane = document.getElementById(paneId);
      if (targetPane) targetPane.classList.add('active');
      var targetBtn = btnEl || document.querySelector('#draft-tablist [data-tab="' + paneId + '"]');
      if (targetBtn) {{
        targetBtn.classList.add('seg-item-active');
        targetBtn.setAttribute('aria-selected', 'true');
      }}
      activePaneId = paneId;
      updateDraftCharCount();
    }}

    function copyActiveDraft() {{
      var boxId = activePaneId.replace('pane-', 'box-');
      var box = document.getElementById(boxId);
      var txt = box ? (box.textContent || '') : '';
      copyTextSafe(txt, '已复制当前平台改写稿 ✓');
    }}

    function buildMarkdownBrief() {{
      var lines = [];
      var audit = MODEL.billing_audit || {{}};
      lines.push('# OmniViral Radar · ' + (MODEL.topic || 'AI Topic') + ' (' + (MODEL.mode || 'viral') + ')');
      lines.push('');
      lines.push('- **Net Cost**: ' + (audit.total_cost_usd || '$0.0000') + ' (' + String(audit.total_calls || 0) + ' calls)');
      lines.push('- **Wallet Audit**: ' + (audit.balance_before || '$5.00 USD') + ' -> ' + (audit.balance_after || '$5.00 USD'));
      if (MODEL.generated_at) lines.push('- **Generated**: ' + MODEL.generated_at);
      if (MODEL.cache_summary && MODEL.cache_summary.enabled) {{
        var cs = MODEL.cache_summary;
        var csParts = [];
        if (cs.run_number > 0) csParts.push('Run #' + formatNum(cs.run_number));
        csParts.push(formatNum(cs.api_calls_saved) + ' API ' + (cs.api_calls_saved === 1 ? 'call' : 'calls') + ' saved');
        csParts.push(formatNum(cs.new_items) + ' new / ' + formatNum(cs.updated_items) + ' updated / ' + formatNum(cs.cached_items) + ' cached');
        if (cs.db_name) csParts.push(cs.db_name);
        lines.push('- **SQLite Cache**: ' + csParts.join(' · '));
      }}
      lines.push('');

      if (MODEL.truth_matrix) {{
        var tm = MODEL.truth_matrix;
        lines.push('## Truth Verification Matrix');
        if (tm.verdict_summary) lines.push('> ' + tm.verdict_summary);
        lines.push('');
        var blues = tm.blue_claims || [];
        for (var b = 0; b < blues.length; b++) {{
          lines.push('- [BLUE · ' + blues[b].author + '] ' + blues[b].source_title + ' — ' + blues[b].claim + ' (' + safeHttpUrl(blues[b].source_url) + ')');
        }}
        var reds = tm.red_friction || [];
        for (var r = 0; r < reds.length; r++) {{
          lines.push('- [RED · ' + reds[r].subreddit + '] ' + reds[r].source_title + ' — ' + reds[r].friction + ' (' + safeHttpUrl(reds[r].source_url) + ')');
        }}
        lines.push('');
      }}

      if (Array.isArray(MODEL.opportunities) && MODEL.opportunities.length > 0) {{
        lines.push('## Buying-Intent Opportunities');
        for (var o = 0; o < MODEL.opportunities.length; o++) {{
          var opp = MODEL.opportunities[o];
          lines.push(String(o + 1) + '. [' + opp.platform + ' · ' + opp.signal_strength + '] "' + opp.pain_quote + '" | MVP: ' + opp.mvp_angle + ' (' + safeHttpUrl(opp.source_url) + ')');
        }}
        lines.push('');
      }}

      var hooks = MODEL.viral_hooks || [];
      if (hooks.length > 0) {{
        lines.push('## Spoken Viral Hooks ($0.00)');
        for (var h = 0; h < hooks.length; h++) {{
          var hk = hooks[h];
          var hkTrend = [];
          if (hk.dedup_status) {{
            var hkSt = hk.dedup_status.toUpperCase();
            if (hk.dedup_status !== 'new' && hk.seen_count > 1) hkSt += ' ' + formatNum(hk.seen_count) + '×';
            hkTrend.push(hkSt);
          }}
          if (hk.views_delta) hkTrend.push(formatSignedDelta(hk.views_delta, 'views'));
          if (hk.likes_delta) hkTrend.push(formatSignedDelta(hk.likes_delta, 'likes'));
          var hkStats = formatNum(hk.views) + ' views · ' + formatNum(hk.likes) + ' likes · ' + (hk.duration_str || '0s');
          if (hkTrend.length > 0) hkStats += ' [' + hkTrend.join(' · ') + ']';
          lines.push('### ' + String(h + 1) + '. [' + hk.platform + ' · ' + hk.hook_type + '] ' + hk.title);
          lines.push('- Stats: ' + hkStats);
          lines.push('- Source: ' + safeHttpUrl(hk.url));
          lines.push('- Opening Transcript: "' + (hk.opening_transcript || '') + '"');
          if (hk.core_skeleton) lines.push('- Core Skeleton: ' + hk.core_skeleton);
          lines.push('- Hook Mechanism: ' + (hk.hook_mechanism || ''));
          lines.push('');
        }}
      }}

      var pains = MODEL.pain_points || [];
      if (pains.length > 0) {{
        lines.push('## Verified Reddit Pain Points ($0.00)');
        for (var p = 0; p < pains.length; p++) {{
          var pn = pains[p];
          var pnTrend = [];
          if (pn.dedup_status) {{
            var pnSt = pn.dedup_status.toUpperCase();
            if (pn.dedup_status !== 'new' && pn.seen_count > 1) pnSt += ' ' + formatNum(pn.seen_count) + '×';
            pnTrend.push(pnSt);
          }}
          if (pn.score_delta) pnTrend.push(formatSignedDelta(pn.score_delta, 'upvotes'));
          if (pn.comments_delta) pnTrend.push(formatSignedDelta(pn.comments_delta, 'comments'));
          var pnSuffix = pnTrend.length > 0 ? ' [' + pnTrend.join(' · ') + ']' : '';
          lines.push('- [' + pn.subreddit + ' · ' + pn.pain_category + '] **' + pn.title + '** (' + formatNum(pn.score) + ' upvotes, ' + formatNum(pn.comments) + ' comments)' + pnSuffix);
          if (pn.excerpt) lines.push('  - ' + pn.excerpt);
          lines.push('  - Source: ' + safeHttpUrl(pn.url));
        }}
        lines.push('');
      }}

      var dr = MODEL.drafts || {{}};
      lines.push('## 3-Platform Localized Drafts');
      lines.push('### X 主推');
      lines.push(dr.x_post || '');
      lines.push('');
      lines.push('### 小红书首屏');
      lines.push(dr.xiaohongshu || '');
      lines.push('');
      lines.push('### 抖音 3s 口播');
      lines.push(dr.douyin_3s || '');
      return lines.join('\\n');
    }}

    function matchesQuery(parts, q) {{
      if (!q) return true;
      var hay = parts.join(' ').toLowerCase();
      return hay.indexOf(q) !== -1;
    }}

    function hookMatches(h) {{
      if (state.platform !== 'all' && h.platform_key !== state.platform) return false;
      if (state.category !== 'all' || state.subreddit !== 'all') return false;
      if (state.hookType !== 'all' && h.hook_type !== state.hookType) return false;
      return matchesQuery([
        h.platform, h.title, h.author, h.opening_transcript, h.core_skeleton,
        h.full_transcript, h.hook_type, h.hook_mechanism, h.run_id,
        h.dedup_status, h.canonical_id
      ], state.query);
    }}

    function painMatches(p) {{
      if (state.platform !== 'all' && state.platform !== 'reddit') return false;
      if (state.hookType !== 'all') return false;
      if (state.category !== 'all' && p.pain_category !== state.category) return false;
      if (state.subreddit !== 'all' && p.subreddit !== state.subreddit) return false;
      return matchesQuery([
        p.subreddit, p.pain_category, p.title, p.excerpt, p.run_id,
        p.dedup_status, p.canonical_id
      ], state.query);
    }}

    function blueMatches(b) {{
      if (state.platform !== 'all' && state.platform !== 'youtube') return false;
      if (state.category !== 'all' || state.subreddit !== 'all') return false;
      if (state.hookType !== 'all' && b.hook_type !== state.hookType) return false;
      return matchesQuery([b.author, b.source_title, b.claim, b.hook_type], state.query);
    }}

    function redMatches(r) {{
      if (state.platform !== 'all' && state.platform !== 'reddit') return false;
      if (state.hookType !== 'all') return false;
      if (state.category !== 'all' && r.pain_category !== state.category) return false;
      if (state.subreddit !== 'all' && r.subreddit !== state.subreddit) return false;
      return matchesQuery([r.subreddit, r.pain_category, r.source_title, r.friction], state.query);
    }}

    function oppMatches(o) {{
      if (state.platform !== 'all' && o.platform_key !== state.platform) return false;
      if (state.hookType !== 'all') return false;
      if (state.category !== 'all' && o.pain_category !== state.category && o.subreddit !== state.category) return false;
      if (state.subreddit !== 'all' && o.subreddit !== state.subreddit && (o.platform || '').indexOf(state.subreddit) === -1) return false;
      return matchesQuery([
        o.platform, o.subreddit, o.pain_category, o.signal_strength, o.pain_quote, o.existing_flaw, o.mvp_angle
      ], state.query);
    }}

    function buildHookCardNode(h, idx) {{
      var card = el('article', 'ledger-row signal-card');
      card.setAttribute('data-signal-type', 'hook');
      card.setAttribute('data-platform', h.platform_key || '');
      card.setAttribute('data-hook-type', h.hook_type || '');
      if (h.dedup_status) card.setAttribute('data-dedup-status', h.dedup_status);

      var meta = el('div', 'row-meta');
      var metaLeft = el('div', 'meta-left');
      var tag = el('span', 'eyebrow-tag');
      tag.appendChild(document.createTextNode((h.platform || 'Video') + ' · '));
      tag.appendChild(el('span', 'num', '#' + pad2(h.index || (idx + 1))));
      metaLeft.appendChild(tag);
      metaLeft.appendChild(el('span', 'meta-pill num', h.hook_type || 'direct_value'));
      appendTrendBadges(metaLeft, h, 'views_delta', 'views', 'likes_delta', 'likes');
      meta.appendChild(metaLeft);

      var stats = formatNum(h.views) + ' views · ' + formatNum(h.likes) + ' likes · ' + (h.duration_str || '0s');
      meta.appendChild(el('span', 'num-stat num', stats));
      card.appendChild(meta);

      card.appendChild(makeSafeLink(h.title || '', h.url, 'row-title'));

      var qbox = el('div', 'quote-box');
      qbox.appendChild(el('div', 'quote-label', 'VERBATIM OPENING TRANSCRIPT (0–8S · $0.00)'));
      qbox.appendChild(el('div', 'quote-text', '“' + (h.opening_transcript || '') + '”'));
      card.appendChild(qbox);

      var detailId = 'tr-detail-' + String(h.index || (idx + 1));
      var isOpen = Boolean(expandedHooks[h.id || detailId]);

      var footer = el('div', 'card-footer');
      var mechWrap = el('div', 'mech-summary');
      mechWrap.appendChild(el('span', 'mech-key', 'HOOK MECHANISM'));
      mechWrap.appendChild(el('span', 'mech-text', h.hook_mechanism || ''));
      footer.appendChild(mechWrap);

      var toggleBtn = el('button', 'btn-quiet transcript-toggle', isOpen ? '收起逐字稿与拆解' : '展开逐字稿与拆解');
      toggleBtn.setAttribute('type', 'button');
      toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      toggleBtn.setAttribute('aria-controls', detailId);
      toggleBtn.setAttribute('data-hook-id', h.id || detailId);
      footer.appendChild(toggleBtn);
      card.appendChild(footer);

      var drawer = el('div', 'detail-drawer');
      drawer.id = detailId;
      drawer.hidden = !isOpen;

      if (h.core_skeleton) {{
        var skBlock = el('div', 'drawer-block');
        skBlock.appendChild(el('div', 'drawer-label', 'CORE SKELETON'));
        skBlock.appendChild(el('p', 'drawer-copy', h.core_skeleton));
        drawer.appendChild(skBlock);
      }}

      var trBlock = el('div', 'drawer-block');
      trBlock.appendChild(el('div', 'drawer-label', 'FULL TRANSCRIPT EXCERPT'));
      trBlock.appendChild(el('div', 'transcript-full', h.full_transcript || h.opening_transcript || '（当前样本未附带完整逐字稿文本）'));
      drawer.appendChild(trBlock);

      var grid = el('div', 'anatomy-grid');
      var c1 = el('div', 'anatomy-cell');
      c1.appendChild(el('span', 'drawer-label', 'HOOK TYPE'));
      c1.appendChild(el('span', 'anatomy-val num', h.hook_type || 'direct_value'));
      grid.appendChild(c1);

      var c2 = el('div', 'anatomy-cell');
      c2.appendChild(el('span', 'drawer-label', 'MECHANISM'));
      c2.appendChild(el('span', 'anatomy-val', h.hook_mechanism || ''));
      grid.appendChild(c2);

      var c3 = el('div', 'anatomy-cell');
      c3.appendChild(el('span', 'drawer-label', 'RUN ID'));
      c3.appendChild(el('span', 'anatomy-val num', (h.run_id || 'n/a').slice(0, 16)));
      grid.appendChild(c3);

      drawer.appendChild(grid);
      card.appendChild(drawer);
      return card;
    }}

    function buildPainCardNode(p) {{
      var card = el('article', 'ledger-row signal-card');
      card.setAttribute('data-signal-type', 'pain');
      card.setAttribute('data-platform', 'reddit');
      card.setAttribute('data-subreddit', p.subreddit || '');
      card.setAttribute('data-category', p.pain_category || '');
      if (p.dedup_status) card.setAttribute('data-dedup-status', p.dedup_status);

      var meta = el('div', 'row-meta');
      var metaLeft = el('div', 'meta-left');
      metaLeft.appendChild(el('span', 'eyebrow-tag', p.subreddit || 'r/AI'));
      metaLeft.appendChild(el('span', 'meta-pill', p.pain_category || 'Community Friction'));
      appendTrendBadges(metaLeft, p, 'score_delta', 'upvotes', 'comments_delta', 'comments');
      meta.appendChild(metaLeft);
      meta.appendChild(el('span', 'num-stat num', formatNum(p.score) + ' upvotes · ' + formatNum(p.comments) + ' comments'));
      card.appendChild(meta);

      card.appendChild(makeSafeLink(p.title || '', p.url, 'row-title'));
      if (p.excerpt) {{
        card.appendChild(el('p', 'pain-excerpt', p.excerpt));
      }}
      if (p.run_id) {{
        var foot = el('div', 'pain-foot');
        foot.appendChild(el('span', 'run-id num', 'Run ' + String(p.run_id).slice(0, 16)));
        card.appendChild(foot);
      }}
      return card;
    }}

    function isAnyFilterActive() {{
      return state.platform !== 'all' || state.category !== 'all' || state.subreddit !== 'all' || state.hookType !== 'all' || state.query !== '';
    }}

    function syncFilterControlsUI() {{
      var platBtns = document.querySelectorAll('#platform-seg .seg-item');
      for (var i = 0; i < platBtns.length; i++) {{
        var p = platBtns[i].getAttribute('data-platform');
        var active = p === state.platform;
        platBtns[i].classList.toggle('seg-item-active', active);
        platBtns[i].setAttribute('aria-pressed', active ? 'true' : 'false');
      }}
      var chips = document.querySelectorAll('#filter-facets .chip');
      for (var j = 0; j < chips.length; j++) {{
        var grp = chips[j].getAttribute('data-filter-group');
        var val = chips[j].getAttribute('data-filter-value');
        var isActive = (grp === 'category' && state.category === val) ||
          (grp === 'subreddit' && state.subreddit === val) ||
          (grp === 'hook_type' && state.hookType === val);
        chips[j].classList.toggle('chip-active', isActive);
        chips[j].setAttribute('aria-pressed', isActive ? 'true' : 'false');
      }}
    }}

    function applyFilters() {{
      syncFilterControlsUI();
      var hooks = MODEL.viral_hooks || [];
      var pains = MODEL.pain_points || [];
      var tm = MODEL.truth_matrix;
      var opps = MODEL.opportunities;
      var filtering = isAnyFilterActive();

      var matchedHooks = [];
      for (var i = 0; i < hooks.length; i++) {{
        if (hookMatches(hooks[i])) matchedHooks.push(hooks[i]);
      }}
      var matchedPains = [];
      for (var j = 0; j < pains.length; j++) {{
        if (painMatches(pains[j])) matchedPains.push(pains[j]);
      }}

      var hooksSection = document.getElementById('hooks-section');
      var hooksList = document.getElementById('hooks-list');
      var hooksCountEl = document.getElementById('hooks-count');
      if (hooksList) {{
        var hNodes = [];
        for (var hi = 0; hi < matchedHooks.length; hi++) {{
          hNodes.push(buildHookCardNode(matchedHooks[hi], hi));
        }}
        if (hNodes.length === 0 && !filtering) {{
          hNodes.push(el('div', 'empty-state', '本轮暂未获取到有效视频逐字稿（可能受上游 404 / 限流 / 无字幕影响）。'));
        }}
        hooksList.replaceChildren.apply(hooksList, hNodes);
        if (hooksCountEl) hooksCountEl.textContent = String(matchedHooks.length);
        if (hooksSection) hooksSection.hidden = filtering && matchedHooks.length === 0;
      }}

      var painsSection = document.getElementById('pains-section');
      var painsList = document.getElementById('pains-list');
      var painsCountEl = document.getElementById('pains-count');
      if (painsList) {{
        var pNodes = [];
        for (var pi = 0; pi < matchedPains.length; pi++) {{
          pNodes.push(buildPainCardNode(matchedPains[pi]));
        }}
        if (pNodes.length === 0 && !filtering) {{
          pNodes.push(el('div', 'empty-state', '本轮暂未获取到符合条件的社区痛点原帖。'));
        }}
        painsList.replaceChildren.apply(painsList, pNodes);
        if (painsCountEl) painsCountEl.textContent = String(matchedPains.length);
        if (painsSection) painsSection.hidden = filtering && matchedPains.length === 0;
      }}

      var matchedBlueCount = 0;
      var matchedRedCount = 0;
      if (tm) {{
        var blueList = document.getElementById('truth-blue-list');
        var redList = document.getElementById('truth-red-list');
        var blueCountEl = document.getElementById('truth-blue-count');
        var redCountEl = document.getElementById('truth-red-count');
        var bNodes = [];
        var blues = tm.blue_claims || [];
        for (var bi = 0; bi < blues.length; bi++) {{
          if (!blueMatches(blues[bi])) continue;
          matchedBlueCount++;
          var bc = el('article', 'matrix-card blue');
          var bm = el('div', 'row-meta');
          var bLeft = el('div', 'meta-left');
          bLeft.appendChild(el('span', 'eyebrow-tag blue-truth', 'BLUE · ' + (blues[bi].author || 'YouTube')));
          if (blues[bi].hook_type) bLeft.appendChild(el('span', 'meta-pill num', blues[bi].hook_type));
          bm.appendChild(bLeft);
          bm.appendChild(el('span', 'num-stat num', formatNum(blues[bi].views) + ' views'));
          bc.appendChild(bm);
          bc.appendChild(makeSafeLink(blues[bi].source_title || '', blues[bi].source_url, 'row-title'));
          bc.appendChild(el('p', 'pain-excerpt', blues[bi].claim || ''));
          bNodes.push(bc);
        }}
        if (bNodes.length === 0) bNodes.push(el('div', 'empty-state', '当前筛选条件下无蓝方评测记录。'));
        if (blueList) blueList.replaceChildren.apply(blueList, bNodes);
        if (blueCountEl) blueCountEl.textContent = '(' + String(matchedBlueCount) + ')';

        var rNodes = [];
        var reds = tm.red_friction || [];
        for (var ri = 0; ri < reds.length; ri++) {{
          if (!redMatches(reds[ri])) continue;
          matchedRedCount++;
          var rc = el('article', 'matrix-card red');
          var rm = el('div', 'row-meta');
          rm.appendChild(el('span', 'eyebrow-tag signal', 'RED · ' + (reds[ri].subreddit || 'Reddit')));
          rm.appendChild(el('span', 'num-stat num', formatNum(reds[ri].score) + ' score'));
          rc.appendChild(rm);
          rc.appendChild(makeSafeLink(reds[ri].source_title || '', reds[ri].source_url, 'row-title'));
          rc.appendChild(el('p', 'pain-excerpt', reds[ri].friction || ''));
          rNodes.push(rc);
        }}
        if (rNodes.length === 0) rNodes.push(el('div', 'empty-state', '当前筛选条件下无红方暗坑记录。'));
        if (redList) redList.replaceChildren.apply(redList, rNodes);
        if (redCountEl) redCountEl.textContent = '(' + String(matchedRedCount) + ')';
        var truthPanel = document.getElementById('truth-panel');
        if (truthPanel) truthPanel.hidden = filtering && matchedBlueCount === 0 && matchedRedCount === 0;
      }}

      var matchedOppsCount = 0;
      if (Array.isArray(opps)) {{
        var tbody = document.getElementById('hunt-tbody');
        var huntCountEl = document.getElementById('hunt-count');
        var huntPanel = document.getElementById('hunt-panel');
        var oNodes = [];
        for (var oi = 0; oi < opps.length; oi++) {{
          if (!oppMatches(opps[oi])) continue;
          matchedOppsCount++;
          var opp = opps[oi];
          var tr = el('tr');
          var td1 = el('td', 'opp-idx');
          td1.setAttribute('data-label', '来源与信号');
          var idxInner = el('div', 'opp-idx-inner');
          idxInner.appendChild(el('span', 'opp-num num', '#' + pad2(opp.index || matchedOppsCount)));
          idxInner.appendChild(el('span', 'opp-plat', opp.platform || ''));
          idxInner.appendChild(el('span', 'opp-sig', opp.signal_strength || ''));
          td1.appendChild(idxInner);
          tr.appendChild(td1);

          var td2 = el('td');
          td2.setAttribute('data-label', '痛点原话 & 可核验链接');
          td2.appendChild(el('div', 'opp-quote', '“' + (opp.pain_quote || '') + '”'));
          td2.appendChild(makeSafeLink('核验原帖 / 原评 ↗', opp.source_url, 'opp-link'));
          tr.appendChild(td2);

          var td3 = el('td', '', opp.existing_flaw || '');
          td3.setAttribute('data-label', '现有方案槽点');
          tr.appendChild(td3);

          var td4 = el('td', 'opp-mvp', opp.mvp_angle || '');
          td4.setAttribute('data-label', '轻量 MVP 切入建议');
          tr.appendChild(td4);

          oNodes.push(tr);
        }}
        if (tbody) tbody.replaceChildren.apply(tbody, oNodes);
        if (huntCountEl) huntCountEl.textContent = String(matchedOppsCount);
        if (huntPanel) huntPanel.hidden = filtering && matchedOppsCount === 0;
      }}

      var totalAll = hooks.length + pains.length +
        (tm ? ((tm.blue_claims || []).length + (tm.red_friction || []).length) : 0) +
        (Array.isArray(opps) ? opps.length : 0);
      var visibleCount = matchedHooks.length + matchedPains.length +
        (tm ? (matchedBlueCount + matchedRedCount) : 0) +
        (Array.isArray(opps) ? matchedOppsCount : 0);

      var countEl = document.getElementById('filter-count');
      if (countEl) {{
        countEl.textContent = String(visibleCount) + ' / ' + String(totalAll) + ' signals';
      }}

      var emptyFilter = document.getElementById('empty-filter-state');
      if (emptyFilter) {{
        emptyFilter.hidden = !(filtering && totalAll > 0 && visibleCount === 0);
      }}
    }}

    function resetAllFilters() {{
      state.platform = 'all';
      state.category = 'all';
      state.subreddit = 'all';
      state.hookType = 'all';
      state.query = '';
      var search = document.getElementById('wire-search');
      if (search) search.value = '';
      applyFilters();
    }}

    function applyTheme(theme) {{
      var isDark = theme === 'dark';
      if (isDark) {{
        document.documentElement.setAttribute('data-theme', 'dark');
      }} else {{
        document.documentElement.removeAttribute('data-theme');
      }}
      var btn = document.getElementById('theme-toggle');
      if (btn) {{
        btn.textContent = isDark ? 'Newsroom' : 'Wire Desk';
        btn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
      }}
    }}

    function initTheme() {{
      var saved = null;
      try {{
        saved = window.localStorage.getItem('omniviral-theme');
      }} catch (e) {{
        saved = null;
      }}
      if (saved === 'dark') {{
        applyTheme('dark');
      }} else {{
        applyTheme('light');
      }}
      var toggleBtn = document.getElementById('theme-toggle');
      if (toggleBtn) {{
        toggleBtn.addEventListener('click', function () {{
          var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
          applyTheme(next);
          try {{
            window.localStorage.setItem('omniviral-theme', next);
          }} catch (e) {{
            // file:// or restricted storage
          }}
        }});
      }}
    }}

    function bindEvents() {{
      var platSeg = document.getElementById('platform-seg');
      if (platSeg) {{
        platSeg.addEventListener('click', function (ev) {{
          var btn = ev.target.closest ? ev.target.closest('[data-platform]') : null;
          if (!btn) return;
          var plat = btn.getAttribute('data-platform') || 'all';
          state.platform = plat;
          if (plat === 'tiktok' || plat === 'youtube') {{
            state.category = 'all';
            state.subreddit = 'all';
          }} else if (plat === 'reddit') {{
            state.hookType = 'all';
          }}
          applyFilters();
        }});
      }}

      var facets = document.getElementById('filter-facets');
      if (facets) {{
        facets.addEventListener('click', function (ev) {{
          var btn = ev.target.closest ? ev.target.closest('.chip') : null;
          if (!btn) return;
          var grp = btn.getAttribute('data-filter-group');
          var val = btn.getAttribute('data-filter-value');
          if (grp === 'category') {{
            state.category = (state.category === val) ? 'all' : val;
            if (state.category !== 'all') {{
              state.hookType = 'all';
              if (state.platform === 'tiktok' || state.platform === 'youtube') state.platform = 'all';
            }}
          }} else if (grp === 'subreddit') {{
            state.subreddit = (state.subreddit === val) ? 'all' : val;
            if (state.subreddit !== 'all') {{
              state.hookType = 'all';
              if (state.platform === 'tiktok' || state.platform === 'youtube') state.platform = 'all';
            }}
          }} else if (grp === 'hook_type') {{
            state.hookType = (state.hookType === val) ? 'all' : val;
            if (state.hookType !== 'all') {{
              state.category = 'all';
              state.subreddit = 'all';
              if (state.platform === 'reddit') state.platform = 'all';
            }}
          }}
          applyFilters();
        }});
      }}

      var search = document.getElementById('wire-search');
      if (search) {{
        search.addEventListener('input', function () {{
          state.query = (search.value || '').trim().toLowerCase();
          applyFilters();
        }});
      }}

      var resetBtn = document.getElementById('filter-reset');
      if (resetBtn) resetBtn.addEventListener('click', resetAllFilters);

      var emptyResetBtn = document.getElementById('empty-filter-reset');
      if (emptyResetBtn) emptyResetBtn.addEventListener('click', resetAllFilters);

      var ledger = document.getElementById('signals-ledger');
      if (ledger) {{
        ledger.addEventListener('click', function (ev) {{
          var btn = ev.target.closest ? ev.target.closest('.transcript-toggle') : null;
          if (!btn) return;
          var targetId = btn.getAttribute('aria-controls');
          var drawer = targetId ? document.getElementById(targetId) : null;
          if (!drawer) return;
          var nextOpen = drawer.hidden;
          drawer.hidden = !nextOpen;
          btn.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
          btn.textContent = nextOpen ? '收起逐字稿与拆解' : '展开逐字稿与拆解';
          var hkId = btn.getAttribute('data-hook-id') || targetId;
          if (hkId) expandedHooks[hkId] = nextOpen;
        }});
      }}

      var tablist = document.getElementById('draft-tablist');
      if (tablist) {{
        tablist.addEventListener('click', function (ev) {{
          var btn = ev.target.closest ? ev.target.closest('[data-tab]') : null;
          if (!btn) return;
          switchTab(btn.getAttribute('data-tab'), btn);
        }});
        tablist.addEventListener('keydown', function (ev) {{
          var tabs = Array.prototype.slice.call(tablist.querySelectorAll('[role="tab"]'));
          var idx = tabs.indexOf(document.activeElement);
          if (idx === -1) return;
          var nextIdx = idx;
          if (ev.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
          else if (ev.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
          else if (ev.key === 'Home') nextIdx = 0;
          else if (ev.key === 'End') nextIdx = tabs.length - 1;
          else return;
          ev.preventDefault();
          tabs[nextIdx].focus();
          switchTab(tabs[nextIdx].getAttribute('data-tab'), tabs[nextIdx]);
        }});
      }}

      var copyBtn = document.getElementById('copy-btn');
      if (copyBtn) copyBtn.addEventListener('click', copyActiveDraft);

      var copyMdBtn = document.getElementById('copy-all-md-btn');
      if (copyMdBtn) {{
        copyMdBtn.addEventListener('click', function () {{
          copyTextSafe(buildMarkdownBrief(), '已复制完整 Markdown 情报简报 ✓');
        }});
      }}
    }}

    window.switchTab = switchTab;
    window.copyActiveDraft = copyActiveDraft;

    initTheme();
    bindEvents();
    updateDraftCharCount();
  }})();
  </script>
</body>
</html>
"""
