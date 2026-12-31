"""Dedicated /viral, /truth, and /hunt sweep pipelines with bounded concurrency and full v1.0 schema compatibility.

100% Python stdlib — zero external dependencies.
"""
from __future__ import annotations

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cache import DEFAULT_CACHE_TTL_HOURS, OmniViralCache, canonical_item_id
from .client import (
    MonidClient,
    format_cost_usd,
    parse_balance_usd,
    safe_int,
)
from .guard import ProApprovalToken, redact_sensitive, sanitize_url
from .synthesis import (
    classify_hook_mechanism,
    classify_pain_category,
    synthesize_drafts,
    synthesize_opportunities,
    synthesize_truth_matrix,
    truncate_clean,
)

SCHEMA_VERSION = "1.3.0"
_NOISE_TAG_RE = re.compile(
    r"\[(?:music|applause|laughter|silence|cheering|inaudible|sound|noise|bgm)\]|"
    r"\((?:music|applause|laughter|silence)\)|♪|♫",
    re.IGNORECASE,
)


def _clean_speech_text(raw: str) -> str:
    cleaned = _NOISE_TAG_RE.sub(" ", str(raw or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _has_meaningful_speech(text: str) -> bool:
    cleaned = _clean_speech_text(text)
    alnum_or_cjk = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]", cleaned)
    return len(alnum_or_cjk) >= 6


_SENTENCE_SPLIT_RE = re.compile(r"(?:[.!?。！？]|\.{3}|…)\s+")
_ASCII_WORD_CHAR_RE = re.compile(r"[A-Za-z0-9'’]")


def _split_opening_and_skeleton(
    full_text: str,
    *,
    segments_texts: list[str] | None = None,
    opening_chars: int = 240,
    skeleton_chars: int = 360,
    full_chars: int = 4000,
) -> tuple[str, str, str]:
    """Split transcript into (opening, skeleton, full) strictly on sentence/word boundaries (zero severed words)."""
    clean_full = truncate_clean(full_text, full_chars)
    if not clean_full:
        return "", "", ""

    # 1. If explicit segments exist, prefer whole-segment boundary that fits opening_chars while leaving tail for skeleton
    if segments_texts and len(segments_texts) >= 2:
        acc: list[str] = []
        acc_len = 0
        for idx, seg in enumerate(segments_texts):
            if idx >= len(segments_texts) - 1 and acc:
                break  # keep at least 1 segment for skeleton
            cand_len = acc_len + (1 if acc else 0) + len(seg)
            if cand_len <= opening_chars:
                acc.append(seg)
                acc_len = cand_len
            else:
                break
        if acc and len(acc) < len(segments_texts) and acc_len >= min(70, opening_chars // 2):
            opening = " ".join(acc).strip()
            tail = " ".join(segments_texts[len(acc) :]).strip()
            skeleton = truncate_clean(tail, skeleton_chars)
            return opening, skeleton, clean_full

    # 2. If full_text already fits opening_chars, split on internal sentence boundary if available
    if len(clean_full) <= opening_chars:
        matches = list(_SENTENCE_SPLIT_RE.finditer(clean_full))
        if matches and len(clean_full) >= 90:
            mid = len(clean_full) // 2
            best = min(matches, key=lambda m: abs(m.end() - mid))
            tail = clean_full[best.end() :].strip()
            if tail and best.end() >= 30:
                opening = clean_full[: best.end()].strip()
                return opening, truncate_clean(tail, skeleton_chars), clean_full
        return clean_full, truncate_clean(clean_full, skeleton_chars), clean_full

    # 3. Full text exceeds opening_chars: prefer rightmost sentence boundary within opening_chars
    sentence_boundaries = [
        m.end() for m in _SENTENCE_SPLIT_RE.finditer(clean_full) if m.end() <= opening_chars
    ]
    good_sent = [pos for pos in sentence_boundaries if pos >= max(60, opening_chars // 3)]
    if good_sent:
        split_pos = good_sent[-1]
        opening = clean_full[:split_pos].strip()
        tail = clean_full[split_pos:].strip()
        skeleton = truncate_clean(tail, skeleton_chars) if tail else truncate_clean(opening, skeleton_chars)
        return opening, skeleton, clean_full

    # 4. No sentence boundary in range: split cleanly on whitespace/word boundary (NEVER mid-word!)
    budget = max(1, opening_chars - 1)  # reserve 1 char for ellipsis
    split_pos = budget
    if split_pos < len(clean_full) and _ASCII_WORD_CHAR_RE.match(clean_full[split_pos - 1]) and _ASCII_WORD_CHAR_RE.match(clean_full[split_pos]):
        i = split_pos
        while i > 0 and _ASCII_WORD_CHAR_RE.match(clean_full[i - 1]):
            i -= 1
        if i > 0:
            split_pos = i

    head = clean_full[:split_pos].rstrip(" \t\r\n,;:-—–/([{\"'\u2018\u201c.")
    if not head:
        head = clean_full[:budget].rstrip()
    opening = f"{head}…"

    # Advance skeleton start cleanly past whitespace so skeleton NEVER starts mid-word
    tail = clean_full[split_pos:].lstrip(" \t\r\n,;:-—–")
    skeleton = truncate_clean(tail, skeleton_chars) if tail else truncate_clean(opening, skeleton_chars)
    return opening, skeleton, clean_full


def extract_transcript_parts(
    transcript_obj: Any,
    *,
    opening_chars: int = 240,
    skeleton_chars: int = 360,
    full_chars: int = 4000,
) -> tuple[str, str, str]:
    """Extract ``(opening_transcript, core_skeleton, full_transcript)``, filtering noise-only transcripts."""
    if not transcript_obj:
        return "", "", ""

    segments_texts: list[str] = []
    if isinstance(transcript_obj, dict):
        raw_segs = transcript_obj.get("segments")
        if isinstance(raw_segs, list):
            for seg in raw_segs:
                if isinstance(seg, dict):
                    seg_txt = _clean_speech_text(seg.get("text") or seg.get("content") or "")
                    if seg_txt:
                        segments_texts.append(seg_txt)
                elif isinstance(seg, str):
                    seg_txt = _clean_speech_text(seg)
                    if seg_txt:
                        segments_texts.append(seg_txt)

        if segments_texts:
            full_text = " ".join(segments_texts).strip()
            if not _has_meaningful_speech(full_text):
                return "", "", ""
            return _split_opening_and_skeleton(
                full_text,
                segments_texts=segments_texts,
                opening_chars=opening_chars,
                skeleton_chars=skeleton_chars,
                full_chars=full_chars,
            )

        # Alternate flat transcript keys
        for key in ("text", "transcript", "caption", "subtitles", "content"):
            val = transcript_obj.get(key)
            if isinstance(val, str) and _has_meaningful_speech(val):
                full_text = _clean_speech_text(val)
                return _split_opening_and_skeleton(
                    full_text,
                    opening_chars=opening_chars,
                    skeleton_chars=skeleton_chars,
                    full_chars=full_chars,
                )
            if isinstance(val, list):
                joined = _clean_speech_text(
                    " ".join(
                        (item.get("text") or "") if isinstance(item, dict) else str(item)
                        for item in val
                    )
                )
                if _has_meaningful_speech(joined):
                    return _split_opening_and_skeleton(
                        joined,
                        opening_chars=opening_chars,
                        skeleton_chars=skeleton_chars,
                        full_chars=full_chars,
                    )
    elif isinstance(transcript_obj, str) and _has_meaningful_speech(transcript_obj):
        full_text = _clean_speech_text(transcript_obj)
        return _split_opening_and_skeleton(
            full_text,
            opening_chars=opening_chars,
            skeleton_chars=skeleton_chars,
            full_chars=full_chars,
        )

    return "", "", ""


def _extract_dict_list(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    for key in keys:
        val = payload.get(key)
        if isinstance(val, list):
            return [item for item in val if isinstance(item, dict)]
    return []


def _extract_videos(payload: Any) -> list[dict[str, Any]]:
    return _extract_dict_list(payload, ("videos", "items", "results", "data"))


def _extract_posts(payload: Any) -> list[dict[str, Any]]:
    return _extract_dict_list(payload, ("posts", "items", "results", "data"))


def _extract_comments(payload: Any) -> list[dict[str, Any]]:
    return _extract_dict_list(payload, ("comments", "items", "results", "data"))


def _normalize_reddit_url(url_val: object, permalink_val: object = None) -> str:
    candidate = url_val if isinstance(url_val, str) and url_val.strip() else permalink_val
    if not isinstance(candidate, str):
        return "#"
    raw = candidate.strip()
    if raw.startswith("/r/"):
        raw = f"https://www.reddit.com{raw}"
    return sanitize_url(raw)


def _redact_nested_text(obj: Any) -> Any:
    """Recursively redact secrets and local personal paths from persisted JSON structures."""
    if isinstance(obj, str):
        return redact_sensitive(obj)
    if isinstance(obj, list):
        return [_redact_nested_text(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _redact_nested_text(v) for k, v in obj.items()}
    return obj


def _build_reddit_pain_points(posts: list[dict[str, Any]], run_id: str, limit: int = 5) -> list[dict[str, Any]]:
    pains: list[dict[str, Any]] = []
    for post in posts[:limit]:
        sub_raw = str(post.get("subreddit") or "AI").strip() or "AI"
        subreddit = sub_raw if sub_raw.startswith("r/") else f"r/{sub_raw}"
        title = truncate_clean(post.get("title") or "", 180)
        excerpt = truncate_clean(post.get("text") or post.get("selftext") or post.get("body") or "", 240)
        pains.append(
            {
                "subreddit": subreddit,
                "pain_category": classify_pain_category(title, excerpt, subreddit),
                "title": title,
                "excerpt": excerpt,
                "score": safe_int(post.get("likes") if post.get("likes") is not None else post.get("score")),
                "comments": safe_int(
                    post.get("comments") if post.get("comments") is not None else post.get("numComments")
                ),
                "url": _normalize_reddit_url(post.get("url"), post.get("permalink")),
                "run_id": run_id,
            }
        )
    return pains


def _normalize_comment_records(
    raw_comments: list[dict[str, Any]],
    *,
    platform: str,
    source_title: str,
    source_url: str,
    run_id: str,
    limit: int = 8,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    clean_url = _normalize_reddit_url(source_url) if platform == "Reddit" else sanitize_url(source_url)
    for comm in raw_comments[:limit]:
        text = str(comm.get("text") or comm.get("body") or comm.get("content") or "").strip()
        if not text:
            continue
        author_raw = comm.get("author")
        if isinstance(author_raw, dict):
            author_val = author_raw.get("handle") or author_raw.get("name")
            author = str(author_val or "user").strip() or "user"
        else:
            author = str(author_raw or "user").strip() or "user"
        items.append(
            {
                "platform": platform,
                "author": author,
                "text": truncate_clean(text, 360),
                "likes": safe_int(comm.get("likes") if comm.get("likes") is not None else comm.get("score")),
                "source_title": truncate_clean(source_title, 160),
                "source_url": clean_url,
                "run_id": run_id,
            }
        )
    return items


@dataclass
class ModeSweepData:
    """Normalized results returned by a mode pipeline."""

    viral_hooks: list[dict[str, Any]] = field(default_factory=list)
    pain_points: list[dict[str, Any]] = field(default_factory=list)
    comments_evidence: list[dict[str, Any]] = field(default_factory=list)
    mode_insights: dict[str, Any] = field(default_factory=dict)
    free_platforms: list[str] = field(default_factory=lambda: ["Reddit", "TikTok", "YouTube"])
    comments_by_source: dict[str, dict[str, Any]] = field(default_factory=dict)


def _fetch_tiktok_hooks(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    max_hooks: int = 2,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
) -> list[dict[str, Any]]:
    hooks: list[dict[str, Any]] = []
    search_res = client.call_free_endpoint(
        "/free/tiktok/search",
        {"query": topic, "limit": 6, "sortBy": "most-liked"},
        raw_dir,
        "01_tiktok_search",
    )
    if search_res.status != "COMPLETED":
        client.add_warning(f"TikTok search degraded ({search_res.status}); continuing with remaining platforms.")
        return hooks

    videos = _extract_videos(search_res.payload)
    for idx, vid in enumerate(videos[:4], 1):
        if len(hooks) >= max_hooks or client.quota_tripped:
            break
        v_url = str(vid.get("url") or vid.get("id") or "").strip()
        if not v_url:
            continue

        cached_tr = (
            cache.get_fresh_transcript("TikTok", v_url, ttl_hours=cache_ttl_hours, refresh=refresh_cache)
            if cache is not None
            else None
        )
        if cached_tr is not None:
            client.record_cache_hit(provider="sft", endpoint="/free/tiktok/transcript")
            opening = cached_tr["opening_transcript"]
            skeleton = cached_tr["core_skeleton"]
            full_txt = cached_tr["full_transcript"]
            run_id = cached_tr.get("last_run_id") or "cache-hit"
            from_cache = True
        else:
            tr_res = client.call_free_endpoint(
                "/free/tiktok/transcript",
                {"video": v_url},
                raw_dir,
                f"02_tk_tr_{idx}",
            )
            if tr_res.status == "NOT_FOUND_404":
                client.add_warning(f"TikTok candidate #{idx} returned 404 ($0.0000); skipped to next candidate.")
                continue
            if tr_res.status != "COMPLETED":
                continue
            opening, skeleton, full_txt = extract_transcript_parts(tr_res.payload)
            if not opening:
                client.add_warning(f"TikTok candidate #{idx} had empty or music-only transcript; skipped.")
                continue
            run_id = tr_res.run_id
            from_cache = False

        title = truncate_clean(vid.get("text") or vid.get("title") or topic, 160)
        author_obj = vid.get("author")
        handle_raw = author_obj.get("handle") if isinstance(author_obj, dict) else author_obj
        handle = str(handle_raw or "creator").strip() or "creator"
        views = safe_int(vid.get("views"))
        likes = safe_int(vid.get("likes"))
        dur = safe_int(vid.get("durationSeconds") if vid.get("durationSeconds") is not None else vid.get("duration"))
        hook_type, hook_mech = classify_hook_mechanism(opening, title=title, views=views, duration_sec=dur)
        hook_item: dict[str, Any] = {
            "platform": "TikTok",
            "title": title,
            "author": handle if handle.startswith("@") else f"@{handle}",
            "views": views,
            "likes": likes,
            "duration_sec": dur,
            "url": sanitize_url(v_url),
            "opening_transcript": opening,
            "core_skeleton": skeleton,
            "full_transcript": full_txt,
            "hook_type": hook_type,
            "hook_mechanism": hook_mech,
            "run_id": run_id,
        }
        if cache is not None:
            hook_item["cache_hit"] = from_cache
        hooks.append(hook_item)
    return hooks


def _fetch_youtube_hooks(
    client: MonidClient,
    query: str,
    topic: str,
    raw_dir: Path,
    *,
    search_tag: str,
    tr_tag_prefix: str,
    max_hooks: int = 2,
    max_candidates: int = 4,
    team: str | None = None,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
) -> list[dict[str, Any]]:
    hooks: list[dict[str, Any]] = []
    search_res = client.call_free_endpoint(
        "/free/youtube/search",
        {"query": query, "limit": 6},
        raw_dir,
        search_tag,
    )
    if search_res.status != "COMPLETED":
        client.add_warning(f"YouTube search degraded ({search_res.status}); continuing with remaining platforms.")
        return hooks

    videos = sorted(_extract_videos(search_res.payload), key=lambda x: safe_int(x.get("views")), reverse=True)
    for idx, vid in enumerate(videos[:max_candidates], 1):
        if len(hooks) >= max_hooks or client.quota_tripped:
            break
        v_url = str(vid.get("url") or vid.get("id") or "").strip()
        if not v_url:
            continue

        cached_tr = (
            cache.get_fresh_transcript("YouTube", v_url, ttl_hours=cache_ttl_hours, refresh=refresh_cache)
            if cache is not None
            else None
        )
        if cached_tr is not None:
            client.record_cache_hit(provider="sft", endpoint="/free/youtube/transcript")
            opening = cached_tr["opening_transcript"]
            skeleton = cached_tr["core_skeleton"]
            full_txt = cached_tr["full_transcript"]
            run_id = cached_tr.get("last_run_id") or "cache-hit"
            from_cache = True
        else:
            tr_res = client.call_free_endpoint(
                "/free/youtube/transcript",
                {"video": v_url},
                raw_dir,
                f"{tr_tag_prefix}_{idx}",
            )
            if tr_res.status == "NOT_FOUND_404":
                client.add_warning(f"YouTube candidate #{idx} returned 404 ($0.0000); skipped to next candidate.")
                continue
            if tr_res.status != "COMPLETED":
                continue
            opening, skeleton, full_txt = extract_transcript_parts(tr_res.payload)
            if not opening:
                client.add_warning(f"YouTube candidate #{idx} had empty or music-only transcript; skipped.")
                continue
            run_id = tr_res.run_id
            from_cache = False

        title = truncate_clean(vid.get("title") or topic, 160)
        chan_obj = vid.get("channel")
        author_raw = chan_obj.get("name") if isinstance(chan_obj, dict) else chan_obj
        author = str(author_raw or "YouTube Creator").strip() or "YouTube Creator"
        views = safe_int(vid.get("views"))
        likes = safe_int(vid.get("likes"))
        dur = safe_int(vid.get("durationSeconds") if vid.get("durationSeconds") is not None else vid.get("duration"))
        hook_type, hook_mech = classify_hook_mechanism(opening, title=title, views=views, duration_sec=dur)
        hook_item: dict[str, Any] = {
            "platform": "YouTube",
            "title": title,
            "author": author,
            "views": views,
            "likes": likes,
            "duration_sec": dur,
            "url": sanitize_url(v_url),
            "opening_transcript": opening,
            "core_skeleton": skeleton,
            "full_transcript": full_txt,
            "hook_type": hook_type,
            "hook_mechanism": hook_mech,
            "run_id": run_id,
        }
        if team:
            hook_item["team"] = team
        if cache is not None:
            hook_item["cache_hit"] = from_cache
        hooks.append(hook_item)
    return hooks


def _fetch_reddit_pains(
    client: MonidClient,
    query: str,
    raw_dir: Path,
    *,
    tag: str,
    limit: int = 8,
    max_posts: int = 5,
    fetch_top_comments: int = 0,
    comment_tag_prefix: str = "rd_comments",
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
    comments_by_source_out: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rd_res = client.call_free_endpoint(
        "/free/reddit/search",
        {"query": query, "sort": "top", "postedWithin": "this-month", "limit": limit},
        raw_dir,
        tag,
    )
    if rd_res.status != "COMPLETED":
        client.add_warning(f"Reddit search degraded ({rd_res.status}); continuing with remaining platforms.")
        return [], []

    posts = _extract_posts(rd_res.payload)
    pains = _build_reddit_pain_points(posts, rd_res.run_id, limit=max_posts)
    comments_out: list[dict[str, Any]] = []

    if fetch_top_comments > 0:
        for idx, post in enumerate(posts[:fetch_top_comments], 1):
            if client.quota_tripped:
                break
            p_url_raw = str(post.get("url") or post.get("permalink") or post.get("id") or "").strip()
            if not p_url_raw:
                continue
            p_url = f"https://www.reddit.com{p_url_raw}" if p_url_raw.startswith("/r/") else p_url_raw
            cid = canonical_item_id("Reddit", p_url) if cache is not None else ""
            cached_comms = (
                cache.get_fresh_comments("Reddit", p_url, ttl_hours=cache_ttl_hours, refresh=refresh_cache)
                if cache is not None
                else None
            )
            if cached_comms is not None:
                client.record_cache_hit(provider="sft", endpoint="/free/reddit/comments")
                comments_out.extend(cached_comms[:6])
                if comments_by_source_out is not None and cid:
                    comments_by_source_out[cid] = {
                        "platform": "Reddit",
                        "url": p_url,
                        "title": str(post.get("title") or ""),
                        "comments": cached_comms[:6],
                        "from_cache": True,
                        "run_id": "cache-hit",
                    }
                continue

            c_res = client.call_free_endpoint(
                "/free/reddit/comments",
                {"post": p_url, "limit": 10},
                raw_dir,
                f"{comment_tag_prefix}_{idx}",
            )
            if c_res.status == "COMPLETED":
                raw_comms = _extract_comments(c_res.payload)
                norm_comms = _normalize_comment_records(
                    raw_comms,
                    platform="Reddit",
                    source_title=str(post.get("title") or ""),
                    source_url=p_url,
                    run_id=c_res.run_id,
                    limit=6,
                )
                comments_out.extend(norm_comms)
                if comments_by_source_out is not None and cid and norm_comms:
                    comments_by_source_out[cid] = {
                        "platform": "Reddit",
                        "url": p_url,
                        "title": str(post.get("title") or ""),
                        "comments": norm_comms,
                        "from_cache": False,
                        "run_id": c_res.run_id,
                    }
    return pains, comments_out


def run_viral_mode(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
) -> ModeSweepData:
    """``/viral`` pipeline: bounded parallel TikTok + YouTube (up to 2 transcripts each) + Reddit top pains."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_tk = pool.submit(
            _fetch_tiktok_hooks,
            client,
            topic,
            raw_dir,
            max_hooks=2,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
        fut_yt = pool.submit(
            _fetch_youtube_hooks,
            client,
            topic,  # Neutral query (no hardcoded 'workflow' bias)
            topic,
            raw_dir,
            search_tag="03_youtube_search",
            tr_tag_prefix="04_yt_tr",
            max_hooks=2,
            max_candidates=4,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
        fut_rd = pool.submit(
            _fetch_reddit_pains,
            client,
            topic,
            raw_dir,
            tag="05_reddit_search",
            limit=8,
            max_posts=5,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
        tk_hooks = fut_tk.result()
        yt_hooks = fut_yt.result()
        rd_pains, _ = fut_rd.result()

    return ModeSweepData(
        viral_hooks=tk_hooks + yt_hooks,
        pain_points=rd_pains,
        comments_evidence=[],
        mode_insights={},
        free_platforms=["Reddit", "TikTok", "YouTube"],
    )


def run_truth_mode(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
) -> ModeSweepData:
    """``/truth`` pipeline: Blue (2–3 YouTube review transcripts) vs Red (Reddit critique + top comments). Skips TikTok."""
    rd_comments_map: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_blue = pool.submit(
            _fetch_youtube_hooks,
            client,
            f"{topic} review",
            topic,
            raw_dir,
            search_tag="01_truth_yt_search",
            tr_tag_prefix="02_truth_yt_tr",
            max_hooks=3,
            max_candidates=5,
            team="blue",
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
        fut_red = pool.submit(
            _fetch_reddit_pains,
            client,
            f"{topic} problem issue token alternative",
            raw_dir,
            tag="03_truth_rd_search",
            limit=8,
            max_posts=5,
            fetch_top_comments=2,
            comment_tag_prefix="04_truth_rd_comments",
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
            comments_by_source_out=rd_comments_map,
        )
        blue_hooks = fut_blue.result()
        red_pains, red_comments = fut_red.result()

    truth_matrix = synthesize_truth_matrix(topic, blue_hooks, red_pains, red_comments)
    return ModeSweepData(
        viral_hooks=blue_hooks,
        pain_points=red_pains,
        comments_evidence=red_comments,
        mode_insights={"truth_matrix": truth_matrix},
        free_platforms=["YouTube", "Reddit"],
        comments_by_source=rd_comments_map,
    )


def _fetch_youtube_comments_lane(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
    comments_by_source_out: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    search_res = client.call_free_endpoint(
        "/free/youtube/search",
        {"query": f"{topic} tool alternative", "limit": 5},
        raw_dir,
        "02_hunt_yt_search",
    )
    if search_res.status != "COMPLETED":
        client.add_warning(f"YouTube search degraded in /hunt ({search_res.status}).")
        return comments

    videos = sorted(_extract_videos(search_res.payload), key=lambda x: safe_int(x.get("views")), reverse=True)
    for idx, vid in enumerate(videos[:2], 1):
        if client.quota_tripped:
            break
        v_url = str(vid.get("url") or vid.get("id") or "").strip()
        if not v_url:
            continue
        cid = canonical_item_id("YouTube", v_url) if cache is not None else ""
        cached_comms = (
            cache.get_fresh_comments("YouTube", v_url, ttl_hours=cache_ttl_hours, refresh=refresh_cache)
            if cache is not None
            else None
        )
        if cached_comms is not None:
            client.record_cache_hit(provider="sft", endpoint="/free/youtube/comments")
            comments.extend(cached_comms[:8])
            if comments_by_source_out is not None and cid:
                comments_by_source_out[cid] = {
                    "platform": "YouTube",
                    "url": v_url,
                    "title": str(vid.get("title") or topic),
                    "comments": cached_comms[:8],
                    "from_cache": True,
                    "run_id": "cache-hit",
                }
            continue

        c_res = client.call_free_endpoint(
            "/free/youtube/comments",
            {"video": v_url, "limit": 12},
            raw_dir,
            f"03_hunt_yt_comments_{idx}",
        )
        if c_res.status == "COMPLETED":
            norm_comms = _normalize_comment_records(
                _extract_comments(c_res.payload),
                platform="YouTube",
                source_title=str(vid.get("title") or topic),
                source_url=v_url,
                run_id=c_res.run_id,
                limit=8,
            )
            comments.extend(norm_comms)
            if comments_by_source_out is not None and cid and norm_comms:
                comments_by_source_out[cid] = {
                    "platform": "YouTube",
                    "url": v_url,
                    "title": str(vid.get("title") or topic),
                    "comments": norm_comms,
                    "from_cache": False,
                    "run_id": c_res.run_id,
                }
    return comments


def _fetch_tiktok_comments_lane(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
    comments_by_source_out: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    search_res = client.call_free_endpoint(
        "/free/tiktok/search",
        {"query": f"{topic} tool", "limit": 5, "sortBy": "most-liked"},
        raw_dir,
        "04_hunt_tk_search",
    )
    if search_res.status != "COMPLETED":
        client.add_warning(f"TikTok search degraded in /hunt ({search_res.status}).")
        return comments

    videos = _extract_videos(search_res.payload)
    for idx, vid in enumerate(videos[:2], 1):
        if client.quota_tripped:
            break
        v_url = str(vid.get("url") or vid.get("id") or "").strip()
        if not v_url:
            continue
        cid = canonical_item_id("TikTok", v_url) if cache is not None else ""
        cached_comms = (
            cache.get_fresh_comments("TikTok", v_url, ttl_hours=cache_ttl_hours, refresh=refresh_cache)
            if cache is not None
            else None
        )
        if cached_comms is not None:
            client.record_cache_hit(provider="sft", endpoint="/free/tiktok/comments")
            comments.extend(cached_comms[:8])
            if comments_by_source_out is not None and cid:
                comments_by_source_out[cid] = {
                    "platform": "TikTok",
                    "url": v_url,
                    "title": str(vid.get("text") or vid.get("title") or topic),
                    "comments": cached_comms[:8],
                    "from_cache": True,
                    "run_id": "cache-hit",
                }
            continue

        c_res = client.call_free_endpoint(
            "/free/tiktok/comments",
            {"video": v_url, "limit": 12},
            raw_dir,
            f"05_hunt_tk_comments_{idx}",
        )
        if c_res.status == "COMPLETED":
            norm_comms = _normalize_comment_records(
                _extract_comments(c_res.payload),
                platform="TikTok",
                source_title=str(vid.get("text") or vid.get("title") or topic),
                source_url=v_url,
                run_id=c_res.run_id,
                limit=8,
            )
            comments.extend(norm_comms)
            if comments_by_source_out is not None and cid and norm_comms:
                comments_by_source_out[cid] = {
                    "platform": "TikTok",
                    "url": v_url,
                    "title": str(vid.get("text") or vid.get("title") or topic),
                    "comments": norm_comms,
                    "from_cache": False,
                    "run_id": c_res.run_id,
                }
    return comments


def run_hunt_mode(
    client: MonidClient,
    topic: str,
    raw_dir: Path,
    *,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
) -> ModeSweepData:
    """``/hunt`` pipeline: Reddit buying-intent search + YouTube & TikTok comments (skips video transcripts)."""
    yt_comments_map: dict[str, dict[str, Any]] = {}
    tk_comments_map: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_rd = pool.submit(
            _fetch_reddit_pains,
            client,
            f"{topic} willing to pay alternative manual workflow any tool",
            raw_dir,
            tag="01_hunt_rd_search",
            limit=10,
            max_posts=6,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
        fut_yt = pool.submit(
            _fetch_youtube_comments_lane,
            client,
            topic,
            raw_dir,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
            comments_by_source_out=yt_comments_map,
        )
        fut_tk = pool.submit(
            _fetch_tiktok_comments_lane,
            client,
            topic,
            raw_dir,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
            comments_by_source_out=tk_comments_map,
        )

        rd_pains, _ = fut_rd.result()
        yt_comments = fut_yt.result()
        tk_comments = fut_tk.result()

    all_comments = yt_comments + tk_comments
    merged_comments_map: dict[str, dict[str, Any]] = {}
    merged_comments_map.update(yt_comments_map)
    merged_comments_map.update(tk_comments_map)
    opportunities = synthesize_opportunities(topic, rd_pains, all_comments)
    return ModeSweepData(
        viral_hooks=[],
        pain_points=rd_pains,
        comments_evidence=all_comments,
        mode_insights={"opportunities": opportunities},
        free_platforms=["Reddit", "YouTube", "TikTok"],
        comments_by_source=merged_comments_map,
    )


def run_sweep(
    topic: str,
    mode: str,
    out_dir: Path,
    *,
    client: MonidClient | None = None,
    skip_preflight: bool = False,
    pro_approval: ProApprovalToken | None = None,
    pro_body: dict[str, Any] | None = None,
    cache: OmniViralCache | None = None,
    cache_ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
    refresh_cache: bool = False,
    is_demo: bool = False,
) -> Path:
    """Run a complete OmniViral sweep, perform billing audit, synthesize drafts, and persist JSON bundle."""
    clean_topic = redact_sensitive(str(topic or "").strip()).strip()
    if not clean_topic:
        raise ValueError("Topic must be a non-empty string.")
    if mode not in ("viral", "truth", "hunt"):
        raise ValueError(f"Unsupported mode {mode!r}; expected one of: viral, truth, hunt.")
    if (
        not isinstance(cache_ttl_hours, (int, float))
        or isinstance(cache_ttl_hours, bool)
        or not math.isfinite(cache_ttl_hours)
        or cache_ttl_hours < 0.0
    ):
        raise ValueError("cache_ttl_hours must be a non-negative finite number.")

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    active_client = client or MonidClient()
    if not skip_preflight:
        pre = active_client.preflight_check()
        if not pre.ok:
            raise RuntimeError(f"Monid preflight failed: {pre.message} {pre.guidance}".strip())

    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_dir / "raw_runs"
    bal_before = active_client.get_balance()

    if mode == "viral":
        sweep_data = run_viral_mode(
            active_client,
            clean_topic,
            raw_dir,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
    elif mode == "truth":
        sweep_data = run_truth_mode(
            active_client,
            clean_topic,
            raw_dir,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )
    else:
        sweep_data = run_hunt_mode(
            active_client,
            clean_topic,
            raw_dir,
            cache=cache,
            cache_ttl_hours=cache_ttl_hours,
            refresh_cache=refresh_cache,
        )

    pro_used = False
    if pro_approval is not None:
        body = pro_body if pro_body is not None else {"query": clean_topic, "limit": 10}
        pro_res = active_client.call_pro_endpoint(
            pro_approval.provider,
            pro_approval.endpoint,
            body,
            raw_dir,
            "90_pro_expansion",
            approval_token=pro_approval,
        )
        pro_used = True
        sweep_data.mode_insights["pro_expansion"] = {
            "provider": pro_approval.provider,
            "endpoint": pro_approval.endpoint,
            "status": pro_res.status,
            "run_id": pro_res.run_id,
            "cost": pro_res.cost_display,
            "cost_usd": pro_res.cost_usd,
            "has_payload": pro_res.payload is not None,
        }

    bal_after = active_client.get_balance()
    ledger = active_client.get_ledger()

    # Honest real cost computation from ledger entries (never hide UNKNOWN behind exact "$0.0000")
    known_costs = [
        entry["cost_usd"]
        for entry in ledger
        if isinstance(entry.get("cost_usd"), (int, float)) and not isinstance(entry.get("cost_usd"), bool)
    ]
    unknown_cost_exists = any(
        entry.get("status") != "CIRCUIT_OPEN" and "cost_usd" not in entry
        for entry in ledger
    )
    if unknown_cost_exists:
        total_cost_float = sum(known_costs) if known_costs else None
        total_cost_display = (
            f"{format_cost_usd(total_cost_float)}+ (UNKNOWN)"
            if total_cost_float is not None
            else "UNKNOWN"
        )
        active_client.add_warning(
            "One or more calls had unknown billing status (timeout/error); total cost cannot be certified exact."
        )
    else:
        total_cost_float = sum(known_costs) if known_costs else 0.0
        total_cost_display = format_cost_usd(total_cost_float)

    bal_before_num = parse_balance_usd(bal_before)
    bal_after_num = parse_balance_usd(bal_after)
    cost_anomaly = any(bool(entry.get("cost_anomaly")) for entry in ledger)

    if not pro_used:
        if total_cost_float is not None and abs(total_cost_float) > 1e-9:
            cost_anomaly = True
            active_client.add_warning(
                f"COST_ANOMALY: Zero-Cost sweep accumulated non-zero cost {format_cost_usd(total_cost_float)}."
            )
        if (
            bal_before_num is not None
            and bal_after_num is not None
            and abs(bal_before_num - bal_after_num) > 1e-9
        ):
            cost_anomaly = True
            active_client.add_warning(
                f"COST_ANOMALY: Wallet balance drifted during Zero-Cost sweep ({bal_before} -> {bal_after})."
            )
    elif pro_approval is not None:
        if bal_before_num is not None and bal_after_num is not None:
            wallet_spend = bal_before_num - bal_after_num
            if wallet_spend > pro_approval.max_cost_usd + 1e-9:
                cost_anomaly = True
                active_client.add_warning(
                    f"COST_ANOMALY: Pro sweep wallet balance drop {format_cost_usd(wallet_spend)} exceeded "
                    f"approved budget cap ${pro_approval.max_cost_usd:.4f} ({bal_before} -> {bal_after})."
                )

    # Redact collected signal payloads before draft synthesis and bundle persistence
    sweep_data.viral_hooks = _redact_nested_text(sweep_data.viral_hooks)
    sweep_data.pain_points = _redact_nested_text(sweep_data.pain_points)
    sweep_data.comments_evidence = _redact_nested_text(sweep_data.comments_evidence)
    sweep_data.mode_insights = _redact_nested_text(sweep_data.mode_insights)

    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cache_summary: dict[str, Any] | None = None
    if cache is not None:
        cache_summary = cache.commit_sweep(
            topic=clean_topic,
            mode=mode,
            started_at=started_at,
            finished_at=finished_at,
            viral_hooks=sweep_data.viral_hooks,
            pain_points=sweep_data.pain_points,
            ledger=ledger,
            total_cost_usd=total_cost_float,
            total_cost_display=total_cost_display,
            balance_before=bal_before,
            balance_after=bal_after,
            pro_enabled=pro_used,
            cost_anomaly=cost_anomaly,
            is_demo=is_demo,
            ttl_hours=float(cache_ttl_hours),
            refresh_cache=refresh_cache,
            comments_by_source=sweep_data.comments_by_source,
        )

    drafts = _redact_nested_text(
        synthesize_drafts(
            topic=clean_topic,
            mode=mode,
            viral_hooks=sweep_data.viral_hooks,
            pain_points=sweep_data.pain_points,
            mode_insights=sweep_data.mode_insights,
            comments_evidence=sweep_data.comments_evidence,
        )
    )

    mode_label = (
        f"PRO EXPANSION APPROVED ({pro_approval.provider} {pro_approval.endpoint})"
        if pro_used and pro_approval is not None
        else "ZERO-COST HARD LOCK ($0.00)"
    )

    bundle: dict[str, Any] = _redact_nested_text(
        {
            "schema_version": SCHEMA_VERSION,
            "topic": clean_topic,
            "mode": mode,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "billing_audit": {
                "mode_label": mode_label,
                "balance_before": bal_before,
                "balance_after": bal_after,
                "total_cost_usd": total_cost_display,
                "total_calls": len(ledger),
                "free_platforms": sweep_data.free_platforms,
                "cost_anomaly": cost_anomaly,
                "pro_enabled": pro_used,
            },
            "viral_hooks": sweep_data.viral_hooks,
            "pain_points": sweep_data.pain_points,
            "comments_evidence": sweep_data.comments_evidence,
            "mode_insights": sweep_data.mode_insights,
            "drafts": drafts,
            "runs_ledger": ledger,
            "warnings": [redact_sensitive(w) for w in active_client.get_warnings()],
            "failures": active_client.get_failures(),
        }
    )
    if cache_summary is not None:
        bundle["cache_summary"] = _redact_nested_text(cache_summary)

    json_out = out_dir / "omniviral_bundle.json"
    json_out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return json_out
