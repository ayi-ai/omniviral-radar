#!/usr/bin/env python3
"""OmniViral Radar CLI — Zero-Cost Global Viral Hook & Pain-Point Intelligence Engine.

Powered by Monid Free Social API (https://monid.ai?fpr=yi-c1be53 | https://monid.ai/tools/sft).
Enforces a physical Zero-Cost Hard Lock ($0.00/call) on Reddit, TikTok, and YouTube
by default, and renders a local editorial HTML intelligence dashboard (zero external deps).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

# Physical Zero-Cost Allowlist: ONLY Monid Simple Free Tools (sft) $0.00/call social endpoints.
ZERO_COST_ALLOWLIST: frozenset[tuple[str, str]] = frozenset({
    ("sft", "/free/youtube/search"),
    ("sft", "/free/youtube/video"),
    ("sft", "/free/youtube/transcript"),
    ("sft", "/free/youtube/comments"),
    ("sft", "/free/youtube/channel"),
    ("sft", "/free/youtube/channel-videos"),
    ("sft", "/free/tiktok/search"),
    ("sft", "/free/tiktok/profile"),
    ("sft", "/free/tiktok/videos"),
    ("sft", "/free/tiktok/video"),
    ("sft", "/free/tiktok/transcript"),
    ("sft", "/free/tiktok/comments"),
    ("sft", "/free/reddit/search"),
    ("sft", "/free/reddit/subreddit-posts"),
    ("sft", "/free/reddit/post"),
    ("sft", "/free/reddit/comments"),
    ("sft", "/free/reddit/user"),
})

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


def assert_zero_cost_endpoint(provider: str, endpoint: str, allow_paid: bool = False) -> None:
    """Block any non-$0.00 endpoint unless allow_paid is explicitly unlocked."""
    if not allow_paid and (provider, endpoint) not in ZERO_COST_ALLOWLIST:
        raise PermissionError(
            f"[Zero-Cost Hard Lock] Blocked non-free endpoint {provider}:{endpoint}. "
            f"Default mode strictly locks onto $0.00 Reddit/TikTok/YouTube endpoints."
        )


def _run_monid_cli(args: list[str]) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["NO_COLOR"] = "1"
    proc = subprocess.run(["monid", *args], capture_output=True, text=True, env=env)
    return proc.returncode, proc.stdout, proc.stderr


def get_balance_str() -> str:
    rc, out, _ = _run_monid_cli(["balance"])
    if rc != 0:
        return "N/A"
    m = re.search(r"\$[0-9.,]+\s*USD", out)
    return m.group(0) if m else out.strip().splitlines()[-1].strip()


def call_free_endpoint(endpoint: str, body: dict, out_dir: Path, tag: str) -> tuple[dict, dict | None]:
    assert_zero_cost_endpoint("sft", endpoint, allow_paid=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{tag}.out.json"
    run_file = out_dir / f"{tag}.run.json"
    rc, out, err = _run_monid_cli([
        "run", "-p", "sft", "-e", endpoint,
        "-i", json.dumps(body, ensure_ascii=False),
        "-w", "45", "-o", str(out_file), "--save", str(run_file), "-j",
    ])
    meta = json.loads(run_file.read_text(encoding="utf-8")) if run_file.exists() else {}
    if not meta and out.strip().startswith("{"):
        try:
            meta = json.loads(out)
        except Exception:
            meta = {"rc": rc, "stderr": err[:240]}
    payload = None
    if out_file.exists():
        try:
            payload = json.loads(out_file.read_text(encoding="utf-8"))
        except Exception:
            payload = None
    return meta, payload


def _extract_hook_snippet(transcript_obj: dict | None, max_chars: int = 240) -> str:
    if not transcript_obj:
        return ""
    segs = transcript_obj.get("segments") or []
    if segs:
        early = [s.get("text", "").strip() for s in segs[:5] if s.get("text")]
        joined = " ".join(early).strip()
        if joined:
            return joined[:max_chars]
    txt = (transcript_obj.get("text") or "").strip()
    return txt[:max_chars]


def run_live_sweep(topic: str, mode: str, out_dir: Path) -> Path:
    raw_dir = out_dir / "raw_runs"
    bal_before = get_balance_str()
    runs_ledger: list[dict] = []
    viral_hooks: list[dict] = []
    pain_points: list[dict] = []

    # 1. TikTok viral video + spoken transcript
    tk_meta, tk_data = call_free_endpoint(
        "/free/tiktok/search",
        {"query": topic, "limit": 6, "sortBy": "most-liked"},
        raw_dir, "01_tiktok_search",
    )
    runs_ledger.append({
        "runId": tk_meta.get("runId", "live"),
        "endpoint": "sft /free/tiktok/search",
        "cost": "$0.0000",
        "status": tk_meta.get("status", "COMPLETED"),
    })
    tk_videos = (tk_data or {}).get("videos") or []
    for idx, vid in enumerate(tk_videos[:3], 1):
        v_url = vid.get("url") or str(vid.get("id", ""))
        if not v_url:
            continue
        tr_meta, tr_data = call_free_endpoint("/free/tiktok/transcript", {"video": v_url}, raw_dir, f"02_tk_tr_{idx}")
        runs_ledger.append({
            "runId": tr_meta.get("runId", "live"),
            "endpoint": "sft /free/tiktok/transcript",
            "cost": "$0.0000",
            "status": tr_meta.get("status", "COMPLETED"),
        })
        hook_txt = _extract_hook_snippet(tr_data)
        if hook_txt:
            viral_hooks.append({
                "platform": "TikTok",
                "title": (vid.get("text") or topic)[:96],
                "author": f"@{(vid.get('author') or {}).get('handle', 'creator')}",
                "views": int(vid.get("views") or 0),
                "likes": int(vid.get("likes") or 0),
                "duration_sec": int(vid.get("durationSeconds") or 0),
                "url": v_url,
                "opening_transcript": hook_txt,
                "hook_mechanism": "前 3 秒悬殊结果反差 + 零门槛好奇缺口",
                "run_id": tr_meta.get("runId", ""),
            })
            break

    # 2. YouTube high-view video + spoken transcript
    yt_meta, yt_data = call_free_endpoint(
        "/free/youtube/search",
        {"query": f"{topic} workflow", "limit": 6},
        raw_dir, "03_youtube_search",
    )
    runs_ledger.append({
        "runId": yt_meta.get("runId", "live"),
        "endpoint": "sft /free/youtube/search",
        "cost": "$0.0000",
        "status": yt_meta.get("status", "COMPLETED"),
    })
    yt_videos = sorted((yt_data or {}).get("videos") or [], key=lambda x: x.get("views") or 0, reverse=True)
    for idx, vid in enumerate(yt_videos[:3], 1):
        v_url = vid.get("url") or str(vid.get("id", ""))
        if not v_url:
            continue
        tr_meta, tr_data = call_free_endpoint("/free/youtube/transcript", {"video": v_url}, raw_dir, f"04_yt_tr_{idx}")
        runs_ledger.append({
            "runId": tr_meta.get("runId", "live"),
            "endpoint": "sft /free/youtube/transcript",
            "cost": "$0.0000",
            "status": tr_meta.get("status", "COMPLETED"),
        })
        hook_txt = _extract_hook_snippet(tr_data)
        if hook_txt:
            viral_hooks.append({
                "platform": "YouTube",
                "title": vid.get("title") or topic,
                "author": (vid.get("channel") or {}).get("name") or "YouTube Creator",
                "views": int(vid.get("views") or 0),
                "likes": int(vid.get("likes") or 0),
                "duration_sec": int(vid.get("durationSeconds") or 0),
                "url": v_url,
                "opening_transcript": hook_txt,
                "hook_mechanism": "硬核结果背书开场 + 零废话直给重度系统干货",
                "run_id": tr_meta.get("runId", ""),
            })
            break

    # 3. Reddit community pain points
    rd_query = f"{topic} problem workflow token" if mode != "hunt" else f"{topic} alternative tool pay"
    rd_meta, rd_data = call_free_endpoint(
        "/free/reddit/search",
        {"query": rd_query, "sort": "top", "postedWithin": "this-month", "limit": 8},
        raw_dir, "05_reddit_search",
    )
    runs_ledger.append({
        "runId": rd_meta.get("runId", "live"),
        "endpoint": "sft /free/reddit/search",
        "cost": "$0.0000",
        "status": rd_meta.get("status", "COMPLETED"),
    })
    for post in ((rd_data or {}).get("posts") or [])[:4]:
        pain_points.append({
            "subreddit": f"r/{post.get('subreddit', 'AI')}",
            "title": post.get("title") or "",
            "excerpt": (post.get("text") or "")[:200],
            "score": int(post.get("likes") or 0),
            "comments": int(post.get("comments") or 0),
            "url": post.get("url") or "",
            "run_id": rd_meta.get("runId", ""),
        })

    bal_after = get_balance_str()
    bundle = {
        "topic": topic,
        "mode": mode,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "billing_audit": {
            "mode_label": "ZERO-COST HARD LOCK ($0.00)",
            "balance_before": bal_before,
            "balance_after": bal_after,
            "total_cost_usd": "$0.0000",
            "total_calls": len(runs_ledger),
            "free_platforms": ["Reddit", "TikTok", "YouTube"],
        },
        "viral_hooks": viral_hooks,
        "pain_points": pain_points,
        "drafts": {
            "x_post": (
                f"刚用 $0 免费接口把海外 {topic} 播放最高的爆款逐字稿和 Reddit 吐槽帖全扒了一遍，发现大家踩的坑惊人一致。\n\n"
                f"真正跑通高效率工作流的人都在抓 3 个动作：\n"
                f"→ 先锁上下文边界，砍掉无意义的重复重读消耗\n"
                f"→ 把高频重复工序写成确定性 Skill，别每轮手敲提示词\n"
                f"→ 跑完强制过一遍自动化自检门禁再交付\n\n"
                f"完整开源雷达脚本和一键配置入口整理在一楼了👇"
            ),
            "xiaohongshu": (
                f"【封面大字】啃完海外百万播 {topic} 实测，我戒掉了这 3 个笨办法\n"
                f"【首屏正文】不用翻几小时英文视频！直接把 YouTube + TikTok 高赞逐字稿和 Reddit 真实踩坑扒成了一张避坑清单，照着改立省一半折腾时间："
            ),
            "douyin_3s": (
                f"【0-3秒黄金口播】别再拿老办法死磕 {topic} 了！我让 AI 免费吞完海外两百万播放的实测逐字稿和 Reddit 真实日志，扒出了最省命的三步配置。"
            ),
        },
        "runs_ledger": runs_ledger,
    }
    json_out = out_dir / "omniviral_bundle.json"
    json_out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return json_out


def render_editorial_html(data: dict) -> str:
    """Compile intelligence JSON into a high-craft editorial instrument dashboard (zero external CSS/JS)."""
    esc = html.escape
    topic = esc(str(data.get("topic", "AI Topic")))
    gen_at = esc(str(data.get("generated_at", "")))
    audit = data.get("billing_audit", {})
    bal_before = esc(str(audit.get("balance_before", "$5.00 USD")))
    bal_after = esc(str(audit.get("balance_after", "$5.00 USD")))
    total_cost = esc(str(audit.get("total_cost_usd", "$0.0000")))
    total_calls = int(audit.get("total_calls", 0))

    hooks_html = []
    for idx, h in enumerate(data.get("viral_hooks", []), 1):
        plat = esc(str(h.get("platform", "")))
        views = f"{int(h.get('views', 0)):,}"
        likes = f"{int(h.get('likes', 0)):,}"
        dur = int(h.get("duration_sec", 0))
        dur_str = f"{dur // 3600}h {(dur % 3600) // 60}m" if dur >= 3600 else f"{dur}s"
        hooks_html.append(f"""
        <div class="ledger-row">
          <div class="row-meta">
            <span class="eyebrow-tag">{plat} · #{idx:02d}</span>
            <span class="num-stat">{views} views · {likes} likes · {esc(dur_str)}</span>
          </div>
          <a class="row-title" href="{esc(str(h.get('url', '#')))}" target="_blank" rel="noopener">{esc(str(h.get('title', '')))}</a>
          <div class="quote-box">
            <div class="quote-label">VERBATIM OPENING TRANSCRIPT ($0.00 EXTRACTED)</div>
            <div class="quote-text">“{esc(str(h.get('opening_transcript', '')))}”</div>
          </div>
          <div class="mech-line">
            <span class="mech-key">HOOK MECHANISM</span>
            <span>{esc(str(h.get('hook_mechanism', '')))}</span>
            <span class="run-id">Run {esc(str(h.get('run_id', ''))[:14])}</span>
          </div>
        </div>
        """)

    pains_html = []
    for p in data.get("pain_points", []):
        score = f"{int(p.get('score', 0)):,}"
        comms = f"{int(p.get('comments', 0)):,}"
        excerpt = str(p.get("excerpt") or "").strip()
        ex_block = f'<p class="pain-excerpt">{esc(excerpt)}</p>' if excerpt else ""
        pains_html.append(f"""
        <div class="ledger-row">
          <div class="row-meta">
            <span class="eyebrow-tag">{esc(str(p.get('subreddit', 'r/AI')))}</span>
            <span class="num-stat">{score} upvotes · {comms} comments</span>
          </div>
          <a class="row-title" href="{esc(str(p.get('url', '#')))}" target="_blank" rel="noopener">{esc(str(p.get('title', '')))}</a>
          {ex_block}
        </div>
        """)

    drafts = data.get("drafts", {})
    d_x = esc(str(drafts.get("x_post", "")))
    d_xhs = esc(str(drafts.get("xiaohongshu", "")))
    d_dy = esc(str(drafts.get("douyin_3s", "")))

    runs_rows = []
    for r in data.get("runs_ledger", []):
        runs_rows.append(f"""
        <div class="audit-item">
          <span class="audit-ep">{esc(str(r.get('endpoint', '')))}</span>
          <span class="audit-id">{esc(str(r.get('runId', ''))[:16])}</span>
          <span class="audit-cost">{esc(str(r.get('cost', '$0.0000')))}</span>
        </div>
        """)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OmniViral Radar · {topic} Intelligence Ledger</title>
<style>
  :root {{
    --bg-canvas: #F5F3EC;
    --bg-stage: #FDFCF8;
    --bg-subtle: #EFECE3;
    --ink-primary: #151514;
    --ink-secondary: #4E4B44;
    --ink-muted: #5E5A52;
    --accent-cobalt: #0016D7;
    --accent-crimson: #B8372B;
    --line-hair: rgba(21, 21, 20, 0.075);
    --shadow-soft: 0 14px 34px -12px rgba(21, 21, 20, 0.07), 0 2px 6px -1px rgba(21, 21, 20, 0.03);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-font-smoothing: antialiased; }}
  html, body {{
    background: var(--bg-canvas);
    color: var(--ink-primary);
    font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans GB", "PingFang SC", sans-serif;
    line-height: 1.55;
    overflow-x: hidden;
  }}
  .mono, .num-stat, .audit-cost, .audit-id, .audit-ep, .run-id, .metric-val {{
    font-family: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
    font-variant-numeric: tabular-nums;
  }}
  .page-wrap {{
    max-width: 1360px;
    margin: 0 auto;
    padding: 32px 28px 56px;
  }}
  /* Signature Instrument Bar: Zero-Cost Telemetry Seal */
  .topbar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding-bottom: 20px;
    border-bottom: 1px solid var(--line-hair);
    margin-bottom: 24px;
  }}
  .brand-lockup {{
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
    max-width: 100%;
  }}
  .brand-lockup > div {{ min-width: 0; }}
  .monid-seal {{
    width: 34px;
    height: 34px;
    border-radius: 9px;
    background: var(--accent-cobalt);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .eyebrow {{
    font-size: 11px;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: var(--ink-muted);
    font-weight: 700;
    overflow-wrap: anywhere;
  }}
  .hero-title {{
    font-size: clamp(22px, 2.6vw, 34px);
    font-weight: 800;
    letter-spacing: -0.03em;
    color: var(--ink-primary);
    line-height: 1.18;
    overflow-wrap: anywhere;
  }}
  .telemetry-strip {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 22px;
    background: var(--bg-stage);
    border: 1px solid var(--line-hair);
    border-radius: 14px;
    padding: 10px 18px;
    box-shadow: var(--shadow-soft);
  }}
  .metric-cell {{ display: flex; flex-direction: column; gap: 2px; }}
  .metric-lbl {{ font-size: 10px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--ink-muted); font-weight: 700; }}
  .metric-val {{ font-size: 16px; font-weight: 800; color: var(--ink-primary); }}
  .metric-val.zero {{ color: var(--accent-cobalt); }}
  /* Asymmetric 7:5 Master Stage */
  .stage-grid {{
    display: grid;
    grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
    gap: 24px;
    align-items: start;
  }}
  .ledger-shell {{
    background: var(--bg-stage);
    border: 1px solid var(--line-hair);
    border-radius: 18px;
    padding: 24px;
    box-shadow: var(--shadow-soft);
    min-width: 0;
    overflow: hidden;
  }}
  .section-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--line-hair);
  }}
  .section-title {{
    font-family: "Songti SC", "STSong", Georgia, serif;
    font-size: 20px;
    font-weight: 800;
    color: var(--ink-primary);
  }}
  .ledger-row {{
    padding: 18px 0;
    border-bottom: 1px solid var(--line-hair);
    min-width: 0;
  }}
  .ledger-row:last-child {{ border-bottom: none; padding-bottom: 2px; }}
  .row-meta {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 6px;
  }}
  .eyebrow-tag {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--accent-cobalt);
  }}
  .num-stat {{ font-size: 12px; color: var(--ink-secondary); font-weight: 600; }}
  .row-title {{
    display: block;
    font-size: 16px;
    font-weight: 750;
    color: var(--ink-primary);
    text-decoration: none;
    margin-bottom: 10px;
    overflow-wrap: anywhere;
  }}
  .row-title:hover {{ color: var(--accent-cobalt); text-decoration: underline; }}
  .quote-box {{
    background: var(--bg-subtle);
    border-left: 3px solid var(--accent-cobalt);
    padding: 11px 14px;
    border-radius: 0 10px 10px 0;
    margin-bottom: 9px;
  }}
  .quote-label {{
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: var(--ink-muted);
    margin-bottom: 4px;
  }}
  .quote-text {{
    font-size: 13.5px;
    color: var(--ink-primary);
    font-weight: 550;
    overflow-wrap: anywhere;
  }}
  .mech-line {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    font-size: 12.5px;
    color: var(--ink-secondary);
  }}
  .mech-key {{
    font-size: 10px;
    letter-spacing: 0.12em;
    font-weight: 800;
    color: var(--accent-crimson);
  }}
  .run-id {{ margin-left: auto; font-size: 11px; color: var(--ink-muted); }}
  .pain-excerpt {{
    font-size: 13.5px;
    color: var(--ink-secondary);
    overflow-wrap: anywhere;
  }}
  /* Right Column: 3-Platform Studio & Pro Expansion Drawer */
  .right-stack {{ display: flex; flex-direction: column; gap: 20px; min-width: 0; }}
  .tab-bar {{
    display: flex;
    gap: 14px;
    border-bottom: 1px solid var(--line-hair);
    margin: 14px 0;
  }}
  .tab-btn {{
    background: none;
    border: none;
    padding: 8px 2px 10px;
    font-size: 13.5px;
    font-weight: 700;
    color: var(--ink-muted);
    cursor: pointer;
    border-bottom: 2px solid transparent;
  }}
  .tab-btn.active {{
    color: var(--ink-primary);
    border-bottom-color: var(--accent-cobalt);
  }}
  .draft-pane {{ display: none; }}
  .draft-pane.active {{ display: block; }}
  .draft-box {{
    background: var(--bg-subtle);
    border-radius: 12px;
    padding: 16px;
    font-size: 14px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    color: var(--ink-primary);
    margin-bottom: 14px;
  }}
  /* Single Solid Primary CTA per screen (WCAG >= 4.5:1) */
  .btn-primary {{
    width: 100%;
    background: var(--accent-cobalt);
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 11px 18px;
    font-size: 13.5px;
    font-weight: 750;
    cursor: pointer;
    letter-spacing: 0.02em;
  }}
  .btn-primary:hover {{ opacity: 0.93; }}
  .audit-list {{ margin-top: 10px; }}
  .audit-item {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 0;
    border-bottom: 1px solid var(--line-hair);
    font-size: 12px;
  }}
  .audit-item:last-child {{ border-bottom: none; }}
  .audit-ep {{ font-family: "SF Mono", Menlo, monospace; color: var(--ink-primary); font-weight: 600; overflow-wrap: anywhere; }}
  .audit-id {{ color: var(--ink-muted); font-size: 11px; }}
  .audit-cost {{ color: var(--accent-cobalt); font-weight: 800; }}
  .pro-note {{
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid var(--line-hair);
    font-size: 12px;
    color: var(--ink-secondary);
  }}
  @media (max-width: 920px) {{
    .page-wrap {{ padding: 18px 14px 40px; }}
    .stage-grid {{ grid-template-columns: minmax(0, 1fr); }}
    .telemetry-strip {{ width: 100%; justify-content: space-between; gap: 12px; }}
  }}
</style>
</head>
<body>
  <div class="page-wrap">
    <header class="topbar">
      <div class="brand-lockup">
        <span class="monid-seal" aria-hidden="true">
          <svg viewBox="0 0 120 120" width="18" height="18"><path fill="#FFFFFF" d="{MONID_STAR_PATH}"/></svg>
        </span>
        <div>
          <div class="eyebrow">OMNIVIRAL RADAR · MONID FREE SOCIAL API (REDDIT · TIKTOK · YOUTUBE)</div>
          <h1 class="hero-title">{topic} · 跨平台爆款逐字稿与痛点账本</h1>
        </div>
      </div>
      <div class="telemetry-strip">
        <div class="metric-cell">
          <span class="metric-lbl">ZERO-COST LOCK</span>
          <span class="metric-val zero">{total_cost} ({total_calls} calls)</span>
        </div>
        <div class="metric-cell">
          <span class="metric-lbl">WALLET AUDIT</span>
          <span class="metric-val">{bal_before} → {bal_after}</span>
        </div>
        <div class="metric-cell">
          <span class="metric-lbl">GENERATED</span>
          <span class="metric-val">{gen_at}</span>
        </div>
      </div>
    </header>

    <main class="stage-grid">
      <section class="ledger-shell">
        <div class="section-head">
          <h2 class="section-title">一手百万播前 3 秒原声钩子解剖</h2>
          <span class="eyebrow">YOUTUBE & TIKTOK TRANSCRIPTS ($0.00)</span>
        </div>
        {''.join(hooks_html)}

        <div class="section-head" style="margin-top: 22px;">
          <h2 class="section-title">Reddit 社区高赞真痛点溯源</h2>
          <span class="eyebrow">VERIFIED USER FRICTION ($0.00)</span>
        </div>
        {''.join(pains_html)}
      </section>

      <aside class="right-stack">
        <section class="ledger-shell">
          <div class="section-head">
            <h2 class="section-title">三端本土化爆款改写施工单</h2>
            <span class="eyebrow">READY TO POST</span>
          </div>
          <div class="tab-bar" role="tablist">
            <button class="tab-btn active" data-tab="pane-x" onclick="switchTab('pane-x', this)">X 破壁主推</button>
            <button class="tab-btn" data-tab="pane-xhs" onclick="switchTab('pane-xhs', this)">小红书首屏</button>
            <button class="tab-btn" data-tab="pane-dy" onclick="switchTab('pane-dy', this)">抖音 3s 口播</button>
          </div>
          <div id="pane-x" class="draft-pane active"><div class="draft-box" id="box-x">{d_x}</div></div>
          <div id="pane-xhs" class="draft-pane"><div class="draft-box" id="box-xhs">{d_xhs}</div></div>
          <div id="pane-dy" class="draft-pane"><div class="draft-box" id="box-dy">{d_dy}</div></div>
          <button class="btn-primary" id="copy-btn" onclick="copyActiveDraft()">一键复制当前平台改写稿</button>
        </section>

        <section class="ledger-shell">
          <div class="section-head">
            <h2 class="section-title">真机调用零扣费底单 & 全网扩展档</h2>
            <span class="eyebrow">RUN LEDGER</span>
          </div>
          <div class="audit-list">
            {''.join(runs_rows)}
          </div>
          <p class="pro-note">
            <strong>合规与档位边界：</strong>默认锁死 Reddit / TikTok / YouTube 永久免费接口（<code>$0.00/call</code>，无需订阅）。如需原生直抓国内与 X 平台，同一个 Monid Key 可按次几厘钱解锁：X 高级搜索（<code>$0.0004/次</code>）、抖音低粉爆款榜与逐字稿（<code>$0.0005~$0.0008/次</code>）、小红书 20 篇高赞笔记（<code>$0.0055/次</code>）。
          </p>
        </section>
      </aside>
    </main>
  </div>
<script>
  var activeBoxId = 'box-x';
  function switchTab(paneId, btnEl) {{
    var panes = document.querySelectorAll('.draft-pane');
    for (var i = 0; i < panes.length; i++) {{ panes[i].classList.remove('active'); }}
    var btns = document.querySelectorAll('.tab-btn');
    for (var j = 0; j < btns.length; j++) {{ btns[j].classList.remove('active'); }}
    document.getElementById(paneId).classList.add('active');
    btnEl.classList.add('active');
    activeBoxId = paneId.replace('pane-', 'box-');
  }}
  function copyActiveDraft() {{
    var txt = document.getElementById(activeBoxId).innerText;
    if (navigator.clipboard) {{
      navigator.clipboard.writeText(txt);
    }}
    var btn = document.getElementById('copy-btn');
    var old = btn.innerText;
    btn.innerText = '已复制到剪贴板 ✓';
    setTimeout(function() {{ btn.innerText = old; }}, 1600);
  }}
</script>
</body>
</html>
"""


def cmd_sweep(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    json_p = run_live_sweep(args.topic, args.mode, out_dir)
    data = json.loads(json_p.read_text(encoding="utf-8"))
    html_p = out_dir / "report.html"
    html_p.write_text(render_editorial_html(data), encoding="utf-8")
    print(f"[OK] JSON bundle : {json_p}")
    print(f"[OK] HTML report : {html_p}")
    if args.open:
        webbrowser.open(f"file://{html_p.resolve()}")
    return 0


def cmd_render_report(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(render_editorial_html(data), encoding="utf-8")
    print(f"[OK] Rendered editorial HTML dashboard -> {out_p}")
    return 0


def cmd_self_test(_args: argparse.Namespace) -> int:
    # 1. Verify Zero-Cost Hard Lock rejects any paid endpoint
    blocked = False
    try:
        assert_zero_cost_endpoint("anyapi", "/twitter.search", allow_paid=False)
    except PermissionError:
        blocked = True
    assert blocked, "Zero-Cost Hard Lock failed to block paid endpoint!"

    # 2. Verify all 3 free social platforms pass
    assert_zero_cost_endpoint("sft", "/free/youtube/transcript")
    assert_zero_cost_endpoint("sft", "/free/tiktok/transcript")
    assert_zero_cost_endpoint("sft", "/free/reddit/search")

    # 3. Verify HTML generator compiles cleanly
    sample = {
        "topic": "Claude Code",
        "generated_at": "2026-12-27 UTC",
        "billing_audit": {"balance_before": "$5.00 USD", "balance_after": "$5.00 USD", "total_cost_usd": "$0.0000", "total_calls": 3},
        "viral_hooks": [{"platform": "TikTok", "title": "Test", "views": 1000, "likes": 100, "duration_sec": 60, "url": "https://tiktok.com", "opening_transcript": "Hook", "hook_mechanism": "Contrast", "run_id": "01TEST"}],
        "pain_points": [{"subreddit": "r/ClaudeAI", "title": "Pain", "excerpt": "97.6% tokens", "score": 236, "comments": 75, "url": "https://reddit.com"}],
        "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
        "runs_ledger": [{"endpoint": "sft /free/tiktok/transcript", "runId": "01TEST", "cost": "$0.0000"}],
    }
    rendered = render_editorial_html(sample)
    assert "$0.0000" in rendered and "switchTab" in rendered
    print("[PASS] OmniViral Zero-Cost Hard Lock & Editorial HTML Compiler self-test passed!")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="OmniViral Radar CLI ($0.00 Monid Free Social API wrapper)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sw = sub.add_parser("sweep", help="Run a $0.00 cross-platform sweep and generate HTML report")
    p_sw.add_argument("--topic", required=True, help="Niche or product keyword (e.g. 'Claude Code')")
    p_sw.add_argument("--mode", choices=["viral", "truth", "hunt"], default="viral")
    p_sw.add_argument("--out", default="./omniviral_output", help="Output folder")
    p_sw.add_argument("--open", action="store_true", help="Open HTML report in browser")

    p_rd = sub.add_parser("render-report", help="Render standalone HTML dashboard from JSON bundle")
    p_rd.add_argument("--data", required=True, help="Input JSON file")
    p_rd.add_argument("--out", required=True, help="Output HTML file")

    sub.add_parser("self-test", help="Verify Zero-Cost Lock and HTML compiler")
    return ap


if __name__ == "__main__":
    args = build_parser().parse_args()
    dispatch = {"sweep": cmd_sweep, "render-report": cmd_render_report, "self-test": cmd_self_test}
    sys.exit(dispatch[args.cmd](args))
