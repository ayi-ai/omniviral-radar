"""High-craft local editorial HTML intelligence dashboard compiler (zero external CSS/JS).

Preserves full backwards compatibility with v1.0 JSON bundles while adding strict
URL-scheme sanitization, safe numeric formatting, warning/empty states, and /truth + /hunt panels.
"""
from __future__ import annotations

import html
from typing import Any

from .client import safe_int
from .guard import redact_sensitive, sanitize_url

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


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _safe_href(url: object) -> str:
    return _esc(sanitize_url(url))


def _format_duration(seconds: int) -> str:
    dur = max(0, seconds)
    if dur >= 3600:
        return f"{dur // 3600}h {(dur % 3600) // 60}m"
    if dur >= 60:
        return f"{dur // 60}m {dur % 60}s" if dur >= 180 else f"{dur}s"
    return f"{dur}s"


def _render_warnings_banner(
    warnings: list[Any],
    failures: list[Any],
    cost_anomaly: bool,
) -> str:
    items: list[str] = []
    if cost_anomaly:
        items.append("<strong>COST ANOMALY:</strong> 检测到免费模式出现异常计费或余额波动，请立即核对右侧调用底单。")
    for w in warnings[:6]:
        txt = redact_sensitive(w).strip()
        if txt:
            items.append(_esc(txt))
    if not items and failures:
        items.append(f"本轮共有 {len(failures)} 次上游子调用降级或失败，已自动保留其余可用一手数据。")
    if not items:
        return ""
    lis = "".join(f"<li>{item}</li>" for item in items)
    cls = "notice-banner anomaly" if cost_anomaly else "notice-banner"
    eyebrow = "BILLING ANOMALY ALERT" if cost_anomaly else "RESILIENCE & DEGRADATION NOTICE"
    return f"""
    <section class="{cls}" role="status">
      <div class="notice-head">{eyebrow}</div>
      <ul class="notice-list">{lis}</ul>
    </section>
    """


def _render_truth_panel(truth_matrix: dict[str, Any]) -> str:
    blue_claims = truth_matrix.get("blue_claims") if isinstance(truth_matrix.get("blue_claims"), list) else []
    red_friction = truth_matrix.get("red_friction") if isinstance(truth_matrix.get("red_friction"), list) else []
    verdict = str(truth_matrix.get("verdict_summary") or "").strip()
    rec_for = truth_matrix.get("recommended_for") if isinstance(truth_matrix.get("recommended_for"), list) else []
    avoid_if = truth_matrix.get("avoid_if") if isinstance(truth_matrix.get("avoid_if"), list) else []

    blue_rows = []
    for item in blue_claims:
        if not isinstance(item, dict):
            continue
        views_str = f"{max(0, safe_int(item.get('views'))):,}"
        blue_rows.append(
            f"""
            <div class="matrix-card blue">
              <div class="row-meta">
                <span class="eyebrow-tag">BLUE · {_esc(item.get('author', 'YouTube'))}</span>
                <span class="num-stat">{views_str} views</span>
              </div>
              <a class="row-title" href="{_safe_href(item.get('source_url'))}" target="_blank" rel="noopener noreferrer">{_esc(item.get('source_title', ''))}</a>
              <p class="pain-excerpt">{_esc(item.get('claim', ''))}</p>
            </div>
            """
        )

    red_rows = []
    for item in red_friction:
        if not isinstance(item, dict):
            continue
        score_str = f"{max(0, safe_int(item.get('score'))):,}"
        red_rows.append(
            f"""
            <div class="matrix-card red">
              <div class="row-meta">
                <span class="eyebrow-tag crimson">RED · {_esc(item.get('subreddit', 'Reddit'))}</span>
                <span class="num-stat">{score_str} score</span>
              </div>
              <a class="row-title" href="{_safe_href(item.get('source_url'))}" target="_blank" rel="noopener noreferrer">{_esc(item.get('source_title', ''))}</a>
              <p class="pain-excerpt">{_esc(item.get('friction', ''))}</p>
            </div>
            """
        )

    blue_html = "".join(blue_rows) or '<div class="empty-state">暂未获取到蓝方 YouTube 评测逐字稿。</div>'
    red_html = "".join(red_rows) or '<div class="empty-state">暂未获取到红方 Reddit 社区负面反馈。</div>'
    rec_lis = "".join(f"<li>{_esc(x)}</li>" for x in rec_for if x)
    avoid_lis = "".join(f"<li>{_esc(x)}</li>" for x in avoid_if if x)

    return f"""
    <section class="mode-panel" id="truth-panel">
      <div class="section-head">
        <h2 class="section-title">红蓝交叉打假矩阵（YouTube 评测 vs Reddit 真实暗坑）</h2>
        <span class="eyebrow">TRUTH VERIFICATION MATRIX</span>
      </div>
      {f'<div class="verdict-box"><div class="quote-label">ONE-PAGE VERDICT</div><div class="quote-text">{_esc(verdict)}</div></div>' if verdict else ''}
      <div class="matrix-grid">
        <div class="matrix-col">
          <div class="col-subhead">蓝方 · 博主核心卖点</div>
          {blue_html}
        </div>
        <div class="matrix-col">
          <div class="col-subhead crimson">红方 · 真实暗坑边界</div>
          {red_html}
        </div>
      </div>
      <div class="matrix-grid" style="margin-top: 14px;">
        <div class="decision-box">
          <div class="quote-label">适用人群建议（RECOMMENDED FOR）</div>
          <ul class="decision-list">{rec_lis or '<li>建议先做小范围验证测试</li>'}</ul>
        </div>
        <div class="decision-box">
          <div class="quote-label crimson">劝退边界（AVOID IF）</div>
          <ul class="decision-list">{avoid_lis or '<li>需警惕未经验证的高频吐槽点</li>'}</ul>
        </div>
      </div>
    </section>
    """


def _render_hunt_panel(opportunities: list[Any]) -> str:
    rows = []
    for idx, opp in enumerate(opportunities, 1):
        if not isinstance(opp, dict):
            continue
        rows.append(
            f"""
            <tr>
              <td class="opp-idx">#{idx:02d}<br><span class="opp-plat">{_esc(opp.get('platform', ''))}</span><br><span class="opp-sig">{_esc(opp.get('signal_strength', ''))}</span></td>
              <td>
                <div class="opp-quote">“{_esc(opp.get('pain_quote', ''))}”</div>
                <a class="opp-link" href="{_safe_href(opp.get('source_url'))}" target="_blank" rel="noopener noreferrer">核验原帖 / 原评 ↗</a>
              </td>
              <td>{_esc(opp.get('existing_flaw', ''))}</td>
              <td class="opp-mvp">{_esc(opp.get('mvp_angle', ''))}</td>
            </tr>
            """
        )

    body = (
        f"""
        <div class="table-wrap">
          <table class="opp-table">
            <thead>
              <tr>
                <th>来源与信号</th>
                <th>痛点原话 &amp; 可核验链接</th>
                <th>现有方案槽点</th>
                <th>轻量 MVP 切入建议</th>
              </tr>
            </thead>
            <tbody>{''.join(rows)}</tbody>
          </table>
        </div>
        """
        if rows
        else '<div class="empty-state">暂未筛出高付费意愿买单信号，建议换用更具体的任务动词（如导出、替代品、批量处理）重新扫描。</div>'
    )

    return f"""
    <section class="mode-panel" id="hunt-panel">
      <div class="section-head">
        <h2 class="section-title">海外高付费意愿买单信号立项表</h2>
        <span class="eyebrow">BUYING-INTENT OPPORTUNITIES ($0.00)</span>
      </div>
      {body}
    </section>
    """


def render_editorial_html(data: dict[str, Any]) -> str:
    """Compile intelligence JSON into a high-craft editorial instrument dashboard (zero external CSS/JS)."""
    safe_data = data if isinstance(data, dict) else {}
    topic = _esc(safe_data.get("topic", "AI Topic"))
    mode = str(safe_data.get("mode", "viral") or "viral").strip().lower()
    gen_at = _esc(safe_data.get("generated_at", ""))

    audit = safe_data.get("billing_audit") if isinstance(safe_data.get("billing_audit"), dict) else {}
    bal_before = _esc(audit.get("balance_before", "$5.00 USD"))
    bal_after = _esc(audit.get("balance_after", "$5.00 USD"))
    total_cost = _esc(audit.get("total_cost_usd", "$0.0000"))
    total_calls = max(0, safe_int(audit.get("total_calls", 0)))
    cost_anomaly = bool(audit.get("cost_anomaly", False))
    lock_label = "PRO EXPANSION" if audit.get("pro_enabled") else "ZERO-COST LOCK"

    raw_hooks = safe_data.get("viral_hooks") if isinstance(safe_data.get("viral_hooks"), list) else []
    hooks_html: list[str] = []
    for idx, h in enumerate(raw_hooks, 1):
        if not isinstance(h, dict):
            continue
        plat = _esc(h.get("platform", ""))
        views = f"{max(0, safe_int(h.get('views', 0))):,}"
        likes = f"{max(0, safe_int(h.get('likes', 0))):,}"
        dur_str = _format_duration(safe_int(h.get("duration_sec", 0)))
        opening = str(h.get("opening_transcript") or "")
        skeleton = str(h.get("core_skeleton") or "").strip()
        skeleton_block = ""
        if skeleton and skeleton != opening:
            skeleton_block = f"""
            <div class="skeleton-box">
              <span class="skeleton-key">CORE SKELETON</span>
              <span>{_esc(skeleton)}</span>
            </div>
            """
        hooks_html.append(
            f"""
        <div class="ledger-row">
          <div class="row-meta">
            <span class="eyebrow-tag">{plat} · #{idx:02d}</span>
            <span class="num-stat">{views} views · {likes} likes · {_esc(dur_str)}</span>
          </div>
          <a class="row-title" href="{_safe_href(h.get('url'))}" target="_blank" rel="noopener noreferrer">{_esc(h.get('title', ''))}</a>
          <div class="quote-box">
            <div class="quote-label">VERBATIM OPENING TRANSCRIPT ($0.00 EXTRACTED)</div>
            <div class="quote-text">“{_esc(opening)}”</div>
          </div>
          {skeleton_block}
          <div class="mech-line">
            <span class="mech-key">HOOK MECHANISM</span>
            <span>{_esc(h.get('hook_mechanism', ''))}</span>
            <span class="run-id">Run {_esc(str(h.get('run_id', ''))[:14])}</span>
          </div>
        </div>
        """
        )

    raw_pains = safe_data.get("pain_points") if isinstance(safe_data.get("pain_points"), list) else []
    pains_html: list[str] = []
    for p in raw_pains:
        if not isinstance(p, dict):
            continue
        score = f"{max(0, safe_int(p.get('score', 0))):,}"
        comms = f"{max(0, safe_int(p.get('comments', 0))):,}"
        excerpt = str(p.get("excerpt") or "").strip()
        ex_block = f'<p class="pain-excerpt">{_esc(excerpt)}</p>' if excerpt else ""
        pains_html.append(
            f"""
        <div class="ledger-row">
          <div class="row-meta">
            <span class="eyebrow-tag">{_esc(p.get('subreddit', 'r/AI'))}</span>
            <span class="num-stat">{score} upvotes · {comms} comments</span>
          </div>
          <a class="row-title" href="{_safe_href(p.get('url'))}" target="_blank" rel="noopener noreferrer">{_esc(p.get('title', ''))}</a>
          {ex_block}
        </div>
        """
        )

    drafts = safe_data.get("drafts") if isinstance(safe_data.get("drafts"), dict) else {}
    d_x = _esc(drafts.get("x_post", ""))
    d_xhs = _esc(drafts.get("xiaohongshu", ""))
    d_dy = _esc(drafts.get("douyin_3s", ""))

    raw_runs = safe_data.get("runs_ledger") if isinstance(safe_data.get("runs_ledger"), list) else []
    runs_rows: list[str] = []
    for r in raw_runs:
        if not isinstance(r, dict):
            continue
        st = str(r.get("status") or "").strip()
        st_badge = f'<span class="audit-status">{_esc(st)}</span>' if st and st != "COMPLETED" else ""
        runs_rows.append(
            f"""
        <div class="audit-item">
          <span class="audit-ep">{_esc(r.get('endpoint', ''))}</span>
          <span class="audit-id">{_esc(str(r.get('runId', ''))[:16])}</span>
          {st_badge}
          <span class="audit-cost">{_esc(r.get('cost', 'UNKNOWN'))}</span>
        </div>
        """
        )

    mode_insights = safe_data.get("mode_insights") if isinstance(safe_data.get("mode_insights"), dict) else {}
    mode_panel_html = ""
    if mode == "truth" or isinstance(mode_insights.get("truth_matrix"), dict):
        tm = mode_insights.get("truth_matrix")
        if isinstance(tm, dict):
            mode_panel_html = _render_truth_panel(tm)
    elif mode == "hunt" or isinstance(mode_insights.get("opportunities"), list):
        opps = mode_insights.get("opportunities")
        if isinstance(opps, list):
            mode_panel_html = _render_hunt_panel(opps)

    warnings = safe_data.get("warnings") if isinstance(safe_data.get("warnings"), list) else []
    failures = safe_data.get("failures") if isinstance(safe_data.get("failures"), list) else []
    banner_html = _render_warnings_banner(warnings, failures, cost_anomaly)

    hooks_section_html = ""
    if mode != "hunt" or hooks_html:
        hooks_inner = "".join(hooks_html) or '<div class="empty-state">本轮暂未获取到有效视频逐字稿（可能受上游 404 / 限流 / 无字幕影响）。</div>'
        hooks_section_html = f"""
        <div class="section-head" style="margin-top: {'22px' if mode_panel_html else '0'};">
          <h2 class="section-title">一手百万播前 3 秒原声钩子解剖</h2>
          <span class="eyebrow">YOUTUBE &amp; TIKTOK TRANSCRIPTS ($0.00)</span>
        </div>
        {hooks_inner}
        """

    pains_inner = "".join(pains_html) or '<div class="empty-state">本轮暂未获取到符合条件的社区痛点原帖。</div>'
    runs_inner = "".join(runs_rows) or '<div class="empty-state">暂无接口调用记录。</div>'

    mode_subtitle = {
        "truth": "红蓝交叉打假与评测验真账本",
        "hunt": "海外高付费意愿需求与痛点立项账本",
    }.get(mode, "跨平台爆款逐字稿与痛点账本")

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
  .mono, .num-stat, .audit-cost, .audit-id, .audit-ep, .audit-status, .run-id, .metric-val {{
    font-family: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
    font-variant-numeric: tabular-nums;
  }}
  .page-wrap {{
    max-width: 1360px;
    margin: 0 auto;
    padding: 32px 28px 56px;
  }}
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
  .metric-val.alert {{ color: var(--accent-crimson); }}
  .notice-banner {{
    background: #FBF6E9;
    border: 1px solid rgba(184, 55, 43, 0.25);
    border-left: 4px solid var(--accent-crimson);
    border-radius: 12px;
    padding: 14px 18px;
    margin-bottom: 20px;
  }}
  .notice-banner.anomaly {{ background: #FDECEB; }}
  .notice-head {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: var(--accent-crimson);
    margin-bottom: 6px;
  }}
  .notice-list {{ padding-left: 18px; font-size: 13px; color: var(--ink-primary); }}
  .notice-list li {{ margin-bottom: 3px; overflow-wrap: anywhere; }}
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
  .eyebrow-tag.crimson, .crimson {{ color: var(--accent-crimson); }}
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
  .quote-box, .verdict-box {{
    background: var(--bg-subtle);
    border-left: 3px solid var(--accent-cobalt);
    padding: 11px 14px;
    border-radius: 0 10px 10px 0;
    margin-bottom: 9px;
  }}
  .verdict-box {{ margin-top: 14px; }}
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
  .skeleton-box {{
    font-size: 12.5px;
    color: var(--ink-secondary);
    padding: 7px 12px;
    background: rgba(239, 236, 227, 0.55);
    border-radius: 8px;
    margin-bottom: 9px;
    overflow-wrap: anywhere;
  }}
  .skeleton-key {{
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.12em;
    color: var(--ink-muted);
    margin-right: 8px;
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
  .empty-state {{
    padding: 18px 14px;
    margin-top: 10px;
    background: var(--bg-subtle);
    border-radius: 10px;
    font-size: 13px;
    color: var(--ink-secondary);
  }}
  .mode-panel {{ margin-bottom: 18px; }}
  .matrix-grid {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    margin-top: 14px;
  }}
  .col-subhead {{
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.08em;
    color: var(--accent-cobalt);
    margin-bottom: 10px;
  }}
  .matrix-card {{
    background: var(--bg-subtle);
    border-radius: 12px;
    padding: 12px 14px;
    margin-bottom: 10px;
    border-left: 3px solid var(--accent-cobalt);
  }}
  .matrix-card.red {{ border-left-color: var(--accent-crimson); }}
  .decision-box {{
    background: var(--bg-subtle);
    border-radius: 12px;
    padding: 12px 14px;
  }}
  .decision-list {{ padding-left: 16px; font-size: 13px; color: var(--ink-primary); }}
  .decision-list li {{ margin-bottom: 4px; overflow-wrap: anywhere; }}
  .table-wrap {{ width: 100%; overflow-x: auto; margin-top: 12px; }}
  .opp-table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  .opp-table th {{
    text-align: left;
    font-size: 11px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ink-muted);
    padding: 10px 10px;
    border-bottom: 1px solid var(--line-hair);
  }}
  .opp-table td {{
    padding: 12px 10px;
    border-bottom: 1px solid var(--line-hair);
    vertical-align: top;
    overflow-wrap: anywhere;
  }}
  .opp-idx {{ font-weight: 700; white-space: nowrap; color: var(--ink-primary); }}
  .opp-plat {{ font-size: 11px; color: var(--accent-cobalt); font-weight: 700; }}
  .opp-sig {{ font-size: 11px; color: var(--accent-crimson); font-weight: 700; }}
  .opp-quote {{ font-weight: 600; color: var(--ink-primary); margin-bottom: 5px; }}
  .opp-link {{ font-size: 12px; color: var(--accent-cobalt); text-decoration: none; font-weight: 600; }}
  .opp-link:hover {{ text-decoration: underline; }}
  .opp-mvp {{ color: var(--ink-primary); font-weight: 550; }}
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
  .audit-status {{
    font-size: 10px;
    font-weight: 700;
    color: var(--accent-crimson);
    background: rgba(184, 55, 43, 0.1);
    padding: 2px 6px;
    border-radius: 6px;
  }}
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
    .stage-grid, .matrix-grid {{ grid-template-columns: minmax(0, 1fr); }}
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
          <h1 class="hero-title">{topic} · {mode_subtitle}</h1>
        </div>
      </div>
      <div class="telemetry-strip">
        <div class="metric-cell">
          <span class="metric-lbl">{lock_label}</span>
          <span class="metric-val {'alert' if cost_anomaly else 'zero'}">{total_cost} ({total_calls} calls)</span>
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

    {banner_html}

    <main class="stage-grid">
      <section class="ledger-shell">
        {mode_panel_html}
        {hooks_section_html}

        <div class="section-head" style="margin-top: 22px;">
          <h2 class="section-title">Reddit 社区高赞真痛点溯源</h2>
          <span class="eyebrow">VERIFIED USER FRICTION ($0.00)</span>
        </div>
        {pains_inner}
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
            <h2 class="section-title">真机调用零扣费底单 &amp; 全网扩展档</h2>
            <span class="eyebrow">RUN LEDGER</span>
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
