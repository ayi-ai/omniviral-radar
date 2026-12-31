"""Dynamic hook mechanism classifier, mode insight builders, and evidence-grounded 3-platform draft synthesizer.

100% Python stdlib — zero external dependencies.
"""
from __future__ import annotations

import re
from typing import Any

from .client import safe_int
from .guard import sanitize_url

BANNED_AI_CLICHES: tuple[str, ...] = (
    "随着AI发展",
    "随着 AI 发展",
    "随着人工智能的发展",
    "总而言之",
    "综上所述",
    "赋能",
    "抓手",
    "闭环思维",
    "组合拳",
    "颠覆性变革",
    "在这个时代",
    "众所周知",
    "不言而喻",
    "让我们拭目以待",
)

_NUMBER_TOKEN_RE = re.compile(
    r"(?:\$[0-9][0-9.,]*\s*(?:k|m|b|million|billion|thousand)?|"
    r"[0-9][0-9.,]*\s*(?:%|x|k|m|b|million|billion|thousand|hours?|hrs?|mins?|minutes?|secs?|seconds?|days?|weeks?|views?))",
    re.IGNORECASE,
)

_COST_SPEED_KW = (
    "$0",
    "free",
    "cheaper",
    "save ",
    "cut ",
    "seconds",
    "minutes",
    "faster",
    "instant",
    "zero cost",
    "no subscription",
)
_CONTRARIAN_KW = (
    "stop ",
    "don't ",
    "do not ",
    "wrong",
    "mistake",
    "waste",
    "burning",
    "nobody",
    "lie",
    "myth",
    "broken",
    "actually",
    "truth",
    "quit ",
)
_CURIOSITY_KW = ("how to", "secret", "why ", "what if", "show me", "here's why", "ever wonder")
_PROOF_KW = ("million", "revenue", "profit", "definitive", "full course", "years", "built", "shipped", "business")
_DEMO_KW = ("wait,", "watch ", "look at", "let me show", "step one", "step 1", "hey,")

_BUYING_INTENT_HIGH = ("willing to pay", "would pay", "shut up and take", "pay for", "budget", "paid tool")
_BUYING_INTENT_ALT = ("alternative", "replace", "switching from", "better than", "instead of", "too expensive", "overpriced")
_BUYING_INTENT_MANUAL = ("manual", "tedious", "hours", "every day", "repetitive", "any tool", "looking for", "wish there was", "automate")

_PAIN_CAT_MCP_KW = (
    "mcp",
    "tool definition",
    "tool definitions",
    "tool call",
    "tool overhead",
    "plugin",
    "extension",
    "connector",
    "integration",
    "sdk",
)
_PAIN_CAT_TOKEN_KW = (
    "token",
    "context window",
    "context bloat",
    "re-reading",
    "chat history",
    "compaction",
    "rate limit",
    "quota",
    "usage limit",
    "context length",
)
_PAIN_CAT_PRICING_KW = (
    "expensive",
    "overpriced",
    "pricing",
    "subscription",
    "billing",
    "paywall",
    "willing to pay",
    "refund",
    "cancel",
    "charged",
    "cost",
)
_PAIN_CAT_RELIABILITY_KW = (
    "broken",
    "bug",
    "crash",
    "error",
    "inaccurate",
    "hallucinat",
    "regression",
    "stuck",
    "freeze",
    "fail",
    "latency",
    "unstable",
)
_PAIN_CAT_WORKFLOW_KW = (
    "workflow",
    "agent",
    "harness",
    "prompt",
    "build",
    "game",
    "pipeline",
    "automate",
    "manual",
    "tedious",
    "export",
    "alternative",
    "setup",
    "config",
)


def classify_pain_category(title: str, excerpt: str = "", subreddit: str = "") -> str:
    """Classify a community pain point into a concise editorial friction category."""
    sub_lower = str(subreddit or "").strip().lower()
    combined = f"{title or ''} {excerpt or ''}".lower()

    if sub_lower in ("r/mcp", "mcp") or any(kw in combined for kw in _PAIN_CAT_MCP_KW):
        return "MCP & Tool Overhead"
    if any(kw in combined for kw in _PAIN_CAT_TOKEN_KW):
        return "Token & Context Bloat"
    if any(kw in combined for kw in _PAIN_CAT_PRICING_KW):
        return "Pricing & Billing Friction"
    if any(kw in combined for kw in _PAIN_CAT_RELIABILITY_KW):
        return "Reliability & Bug Friction"
    if any(kw in combined for kw in _PAIN_CAT_WORKFLOW_KW):
        return "Agent Workflow & Craft"
    return "Community Friction"


def contains_banned_cliche(text: str) -> list[str]:
    """Return any banned AI-cliché phrases present in ``text``."""
    if not isinstance(text, str) or not text:
        return []
    return [phrase for phrase in BANNED_AI_CLICHES if phrase in text]


def scrub_banned_cliches(text: str) -> str:
    """Remove any accidentally introduced banned cliché phrases."""
    cleaned = text
    for phrase in BANNED_AI_CLICHES:
        if phrase in cleaned:
            cleaned = cleaned.replace(phrase, "")
    return cleaned


def _format_views_cn(views: int) -> str:
    if views >= 1_000_000:
        return f"{views / 1_000_000:.1f}M"
    if views >= 10_000:
        return f"{views / 10_000:.1f}万"
    if views > 0:
        return f"{views:,}"
    return ""


_ASCII_WORD_CH_RE = re.compile(r"[A-Za-z0-9'’]")


def truncate_clean(text: object, max_chars: int, ellipsis: str = "…") -> str:
    """Truncate text cleanly without slicing inside an ASCII word, contraction, or decimal number."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if max_chars <= 0 or not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    budget = max_chars - len(ellipsis)
    if budget <= 0:
        return ellipsis[:max_chars]

    prefix = cleaned[:budget]
    next_ch = cleaned[budget]
    cut = prefix

    # Backtrack if budget splits an ASCII word/number, hyphenated compound (re-reading), or decimal (97.6%)
    mid_word = bool(prefix and _ASCII_WORD_CH_RE.match(prefix[-1]) and _ASCII_WORD_CH_RE.match(next_ch))
    mid_hyphen = bool(
        prefix
        and _ASCII_WORD_CH_RE.match(prefix[-1])
        and next_ch == "-"
        and budget + 1 < len(cleaned)
        and cleaned[budget + 1].isalnum()
    )
    mid_decimal = bool(
        len(prefix) >= 2 and prefix[-1] == "." and prefix[-2].isdigit() and next_ch.isdigit()
    )
    if mid_word or mid_hyphen or mid_decimal:
        i = len(prefix)
        while i > 0 and (
            _ASCII_WORD_CH_RE.match(prefix[i - 1])
            or (i >= 2 and prefix[i - 1] in ".-" and prefix[i - 2].isalnum())
        ):
            i -= 1
        if i > 0:
            cut = prefix[:i]

    cut = cut.rstrip(" \t\r\n,;:-—–/([{\"'\u2018\u201c.")
    if not cut:
        cut = prefix.rstrip()
    return f"{cut}{ellipsis}"


def _short_quote(text: str, max_len: int = 96) -> str:
    return truncate_clean(text, max_len)


def classify_hook_mechanism(
    opening_transcript: str,
    *,
    title: str = "",
    views: int = 0,
    duration_sec: int = 0,
) -> tuple[str, str]:
    """Classify a video opening transcript into a dynamic ``(hook_type, hook_mechanism)`` pair."""
    opening = str(opening_transcript or "").strip()
    combined = f"{opening} {title}".strip()
    lower = combined.lower()
    open_lower = opening.lower()

    nums = [m.group(0).strip() for m in _NUMBER_TOKEN_RE.finditer(combined)]
    unique_nums: list[str] = []
    for n in nums:
        if n not in unique_nums:
            unique_nums.append(n)

    if any(kw in open_lower for kw in _CONTRARIAN_KW) or any(kw in lower for kw in ("stop ", "mistake", "wrong", "burning")):
        anchor = f"（关键数字 {unique_nums[0]}）" if unique_nums else ""
        return (
            "contrarian_myth",
            f"反共识纠偏钩子{anchor}：开头直戳常规做法的隐性浪费，靠认知冲突撬动完播",
        )

    if any(kw in lower for kw in ("$0", "zero cost", "for free", "no subscription")) and any(
        kw in lower for kw in ("seconds", "minutes", "faster", "automate", "instant", "save ")
    ):
        anchor = f"（{' / '.join(unique_nums[:2])}）" if unique_nums else ""
        return (
            "cost_speed_collapse",
            f"成本/效率坍缩钩子{anchor}：主打极速省时或零门槛回报，零铺垫给出即时收益预期",
        )

    if len(unique_nums) >= 2:
        pair_txt = " vs ".join(unique_nums[:2])
        return (
            "numeric_contrast",
            f"极端量化数字反差钩子（核心锚点：{pair_txt}），前 3 秒直接拉大结果落差留住滑屏",
        )

    if any(kw in lower for kw in _COST_SPEED_KW):
        anchor = f"（{unique_nums[0]}）" if unique_nums else ""
        return (
            "cost_speed_collapse",
            f"成本/效率坍缩钩子{anchor}：主打极速省时或低门槛回报，零铺垫给出即时收益预期",
        )

    if "?" in opening[:150] or any(kw in open_lower for kw in _CURIOSITY_KW):
        return (
            "curiosity_gap",
            "悬念追问/好奇缺口钩子：前 5 秒抛出未解问题或逼问第一步，驱动观众停留找答案",
        )

    if duration_sec >= 1800 or any(kw in lower for kw in _PROOF_KW):
        dur_note = f"{duration_sec // 60} 分钟长内容" if duration_sec >= 600 else "实操战绩"
        anchor = f"（{unique_nums[0]}）" if unique_nums else ""
        return (
            "outcome_proof",
            f"结果背书型硬核钩子{anchor}：用{dur_note}与一线产出快速立威，直奔结构化干货目录",
        )

    if any(kw in open_lower for kw in _DEMO_KW):
        return (
            "live_demo",
            "对话代入/实操首帧钩子：省略背景介绍直接进入演示动作，显著降低前 3 秒理解阻力",
        )

    views_str = _format_views_cn(safe_int(views))
    views_note = f"（{views_str} 播放样本）" if views_str else ""
    lead_words = _short_quote(opening or title, 36)
    return (
        "direct_value",
        f"痛点直给型开场{views_note}：开篇围绕「{lead_words}」直切场景结论，减少无效寒暄",
    )


def synthesize_truth_matrix(
    topic: str,
    viral_hooks: list[dict[str, Any]],
    pain_points: list[dict[str, Any]],
    comments_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a structured Red-vs-Blue verification matrix for ``/truth`` mode."""
    blue_claims: list[dict[str, Any]] = []
    for hook in viral_hooks[:3]:
        claim_text = hook.get("core_skeleton") or hook.get("opening_transcript") or hook.get("title") or ""
        src_title = truncate_clean(hook.get("title") or topic, 160)
        views_val = safe_int(hook.get("views"))
        hook_type = str(hook.get("hook_type") or "").strip()
        if not hook_type:
            hook_type = classify_hook_mechanism(
                str(hook.get("opening_transcript") or claim_text),
                title=src_title,
                views=views_val,
                duration_sec=safe_int(hook.get("duration_sec")),
            )[0]
        blue_claims.append(
            {
                "claim": _short_quote(claim_text, 180),
                "source_title": src_title,
                "source_url": sanitize_url(hook.get("url")),
                "author": str(hook.get("author") or "YouTube Creator"),
                "views": views_val,
                "hook_type": hook_type,
            }
        )

    red_friction: list[dict[str, Any]] = []
    for post in pain_points[:4]:
        body = str(post.get("excerpt") or "").strip()
        title = truncate_clean(post.get("title") or "", 160)
        sub = str(post.get("subreddit") or "r/community")
        friction_txt = f"{title} — {_short_quote(body, 110)}" if body else title
        pain_cat = str(post.get("pain_category") or "").strip() or classify_pain_category(title, body, sub)
        red_friction.append(
            {
                "friction": _short_quote(friction_txt, 200),
                "source_title": title,
                "source_url": sanitize_url(post.get("url")),
                "subreddit": sub,
                "pain_category": pain_cat,
                "score": safe_int(post.get("score")),
            }
        )
    for comm in comments_evidence[:3]:
        txt = str(comm.get("text") or "").strip()
        if not txt:
            continue
        src_title = truncate_clean(comm.get("source_title") or f"{topic} discussion", 160)
        sub_label = str(comm.get("platform") or "Reddit Comment")
        red_friction.append(
            {
                "friction": _short_quote(txt, 180),
                "source_title": src_title,
                "source_url": sanitize_url(comm.get("source_url")),
                "subreddit": sub_label,
                "pain_category": classify_pain_category(src_title, txt, sub_label),
                "score": safe_int(comm.get("likes")),
            }
        )

    blue_count = len(blue_claims)
    red_count = len(red_friction)
    if blue_count and red_count:
        top_blue = _short_quote(blue_claims[0]["source_title"], 52)
        top_red = _short_quote(red_friction[0]["friction"], 64)
        verdict = (
            f"交叉核验 {blue_count} 条 YouTube 评测逐字稿与 {red_count} 条 Reddit 真实反馈："
            f"蓝方主推亮点集中在「{top_blue}」，但红方高频踩坑指向「{top_red}」——"
            f"适合先小规模实测边界再决定是否主力迁移。"
        )
    elif blue_count:
        verdict = (
            f"当前采集到 {blue_count} 条 YouTube 评测逐字稿（Reddit 红方样本暂缺），"
            f"建议结合自身业务场景做 1 次小样本压测再下判断。"
        )
    elif red_count:
        verdict = (
            f"当前采集到 {red_count} 条 Reddit 一线吐槽样本（YouTube 蓝方评测暂缺），"
            f"核心风险集中在「{_short_quote(red_friction[0]['friction'], 68)}」。"
        )
    else:
        verdict = f"本轮关于 {topic} 的红蓝双边样本均不足，建议调整关键词后重扫。"

    recommended_for: list[str] = []
    if blue_claims:
        recommended_for.append(
            f"追求「{_short_quote(blue_claims[0]['source_title'], 42)}」所展示核心能力、且愿意按文档调优配置的进阶使用者"
        )
    recommended_for.append(f"需要快速验证 {topic} 是否能替代现有高耗时环节的轻量试用团队")

    avoid_if: list[str] = []
    if red_friction:
        avoid_if.append(
            f"无法承受社区高频反馈的暗坑：「{_short_quote(red_friction[0]['friction'], 58)}」"
        )
    if len(red_friction) > 1:
        avoid_if.append(
            f"核心工作流强依赖稳定性、且受限于「{_short_quote(red_friction[1]['friction'], 52)}」"
        )
    else:
        avoid_if.append(f"期望 {topic} 零配置开箱即用、不愿做前期对比验收的场景")

    return {
        "blue_claims": blue_claims,
        "red_friction": red_friction,
        "verdict_summary": scrub_banned_cliches(verdict),
        "recommended_for": [scrub_banned_cliches(x) for x in recommended_for],
        "avoid_if": [scrub_banned_cliches(x) for x in avoid_if],
    }


def _infer_flaw_and_mvp(topic: str, text: str) -> tuple[str, str, str]:
    """Infer signal strength, existing tool flaw, and concrete lightweight MVP angle."""
    lower = text.lower()
    if any(kw in lower for kw in _BUYING_INTENT_HIGH):
        signal = "高付费意愿"
    elif any(kw in lower for kw in _BUYING_INTENT_ALT):
        signal = "明确替代需求"
    elif any(kw in lower for kw in _BUYING_INTENT_MANUAL):
        signal = "高频手动痛点"
    else:
        signal = "社区高频反馈"

    if any(kw in lower for kw in ("expensive", "price", "pricing", "subscription", "cost", "paywall", "overpriced")):
        flaw = "现有方案订阅门槛偏高或按量计费不透明，轻度/个人用户觉得性价比失衡"
        mvp = f"做一款一次性买断或按次计费的轻量 {topic} 单点工具，把核心 20% 高频动作做到极低成本"
    elif any(kw in lower for kw in ("manual", "hours", "tedious", "repetitive", "copy", "paste", "slow")):
        flaw = "核心流程仍依赖大量人工复制粘贴或反复手动调整，耗时高且容易出错"
        mvp = f"切入 {topic} 最耗时的单一步骤做浏览器插件/CLI 一键自动化，先跑通输入→批处理→导出"
    elif any(kw in lower for kw in ("broken", "bug", "crash", "wrong", "inaccurate", "fail", "missing", "sync")):
        flaw = "主流工具在边界场景下稳定性或输出准确率不达标，用户被迫二次返工"
        mvp = f"围绕 {topic} 做带结构化校验与可视化核对的垂直替代品，用零报错导出建立口碑"
    else:
        flaw = "现有方案功能臃肿或学习门槛高，用户找不到开箱即用的聚焦替代品"
        mvp = f"面向 {topic} 单一痛点做极简 Web/本地微工具，30 秒内完成首单交付验证付费意愿"
    return signal, flaw, mvp


def synthesize_opportunities(
    topic: str,
    pain_points: list[dict[str, Any]],
    comments_evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rank buying-intent signals from Reddit posts and video comments into MVP opportunity rows."""
    candidates: list[tuple[int, dict[str, Any]]] = []

    for post in pain_points:
        title = str(post.get("title") or "").strip()
        excerpt = str(post.get("excerpt") or "").strip()
        quote = f"{title}: {excerpt}" if excerpt else title
        if not quote.strip():
            continue
        lower = quote.lower()
        score = safe_int(post.get("score"))
        intent_bonus = 0
        if any(kw in lower for kw in _BUYING_INTENT_HIGH):
            intent_bonus += 500
        if any(kw in lower for kw in _BUYING_INTENT_ALT):
            intent_bonus += 300
        if any(kw in lower for kw in _BUYING_INTENT_MANUAL):
            intent_bonus += 200
        signal, flaw, mvp = _infer_flaw_and_mvp(topic, quote)
        sub = str(post.get("subreddit") or "r/community").strip() or "r/community"
        pain_cat = str(post.get("pain_category") or "").strip() or classify_pain_category(title, excerpt, sub)
        candidates.append(
            (
                intent_bonus + score,
                {
                    "pain_quote": _short_quote(quote, 220),
                    "source_url": sanitize_url(post.get("url")),
                    "platform": f"Reddit ({sub})",
                    "subreddit": sub,
                    "pain_category": pain_cat,
                    "signal_strength": signal,
                    "existing_flaw": flaw,
                    "mvp_angle": mvp,
                    "engagement": score,
                },
            )
        )

    for comm in comments_evidence:
        text = str(comm.get("text") or "").strip()
        if len(text) < 12:
            continue
        lower = text.lower()
        likes = safe_int(comm.get("likes"))
        intent_bonus = 0
        if any(kw in lower for kw in _BUYING_INTENT_HIGH):
            intent_bonus += 500
        if any(kw in lower for kw in _BUYING_INTENT_ALT):
            intent_bonus += 300
        if any(kw in lower for kw in _BUYING_INTENT_MANUAL):
            intent_bonus += 200
        signal, flaw, mvp = _infer_flaw_and_mvp(topic, text)
        plat_label = str(comm.get("platform") or "Video Comment")
        pain_cat = classify_pain_category(str(comm.get("source_title") or ""), text, plat_label)
        candidates.append(
            (
                intent_bonus + likes,
                {
                    "pain_quote": _short_quote(text, 220),
                    "source_url": sanitize_url(comm.get("source_url")),
                    "platform": plat_label,
                    "subreddit": "",
                    "pain_category": pain_cat,
                    "signal_strength": signal,
                    "existing_flaw": flaw,
                    "mvp_angle": mvp,
                    "engagement": likes,
                },
            )
        )

    candidates.sort(key=lambda pair: pair[0], reverse=True)
    seen: set[str] = set()
    opportunities: list[dict[str, Any]] = []
    for _, item in candidates:
        dedup_key = re.sub(r"\W+", "", item["pain_quote"].lower())[:48]
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        opportunities.append(item)
        if len(opportunities) >= 8:
            break
    return opportunities


def synthesize_drafts(
    *,
    topic: str,
    mode: str,
    viral_hooks: list[dict[str, Any]],
    pain_points: list[dict[str, Any]],
    mode_insights: dict[str, Any] | None = None,
    comments_evidence: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Synthesize evidence-grounded Chinese drafts for X, Xiaohongshu, and Douyin (zero clichés)."""
    insights = mode_insights or {}
    comments = comments_evidence or []

    if mode == "truth":
        matrix = insights.get("truth_matrix") or {}
        blue = matrix.get("blue_claims") or []
        red = matrix.get("red_friction") or []
        verdict = matrix.get("verdict_summary") or ""
        blue_line = (
            f"蓝方（YouTube {len(blue)} 条评测）：主打「{_short_quote(blue[0]['source_title'], 48)}」——{_short_quote(blue[0]['claim'], 72)}"
            if blue
            else "蓝方（YouTube 评测）：本轮暂未抓到完整评测逐字稿"
        )
        red_line = (
            f"红方（Reddit {len(red)} 条一线吐槽）：集中踩坑在「{_short_quote(red[0]['friction'], 82)}」"
            if red
            else "红方（Reddit 社区）：本轮暂未检出高赞负面帖"
        )
        x_post = (
            f"把海外关于 {topic} 的高播 YouTube 评测逐字稿和 Reddit 真实翻车帖放在同一张表里对账，结论比吹捧文章实在得多：\n\n"
            f"→ {blue_line}\n"
            f"→ {red_line}\n"
            f"→ 决策结论：{verdict or f'先拿 {topic} 跑一个低风险小任务，别上来就全量迁移'}\n\n"
            f"完整红蓝原链和逐字稿底单已压成单页对照表，按需自取👇"
        )
        xhs = (
            f"【封面大字】别急着跟风上车 {topic}！扒完海外评测+Reddit 差评的真话版\n\n"
            f"【首屏正文】省得你啃几小时英文评测视频！我把 {topic} 的博主夸点和真实用户踩坑拆成红蓝两栏：\n"
            f"1）真香点：{blue_line}\n"
            f"2）暗坑边界：{red_line}\n"
            f"到底值不值得换，看清这两条再决定。"
        )
        dy = (
            f"【0-3秒黄金口播】打算上手 {topic} 的先停一下！我刚把海外高播评测逐字稿和 Reddit 真实吐槽对了一遍账："
            f"{_short_quote(red[0]['friction'], 46) if red else f'真实体验和演示视频差得可不小'}，30 秒带你看完哪些人真香、哪些人直接劝退。"
        )
        return {
            "x_post": scrub_banned_cliches(x_post),
            "xiaohongshu": scrub_banned_cliches(xhs),
            "douyin_3s": scrub_banned_cliches(dy),
        }

    if mode == "hunt":
        opps = insights.get("opportunities") or []
        if opps:
            top1 = opps[0]
            top2 = opps[1] if len(opps) > 1 else None
            bullet_lines = [
                f"→ [{top1['platform']} · {top1['signal_strength']}] 原话：「{_short_quote(top1['pain_quote'], 72)}」｜切入：{top1['mvp_angle']}"
            ]
            if top2:
                bullet_lines.append(
                    f"→ [{top2['platform']} · {top2['signal_strength']}] 原话：「{_short_quote(top2['pain_quote'], 72)}」｜切入：{top2['mvp_angle']}"
                )
            x_post = (
                f"用 $0 免费接口扫了 {topic} 赛道最近 30 天的 Reddit 求助帖和视频评论区，筛出 {len(opps)} 条带明确买单意向的真实需求：\n\n"
                + "\n".join(bullet_lines)
                + "\n\n不猜需求、只看原话和原链，每条都能直接验证轻量 MVP。"
            )
            xhs = (
                f"【封面大字】0 元挖出 {len(opps)} 个 {topic} 真实付费痛点，全是老外评论区原话！\n\n"
                f"【首屏正文】做微产品别闭门造车。刚从 {topic} 相关社区和评论区筛出一批「{top1['signal_strength']}」信号：\n"
                f"最高频抱怨：「{_short_quote(top1['pain_quote'], 76)}」\n"
                f"现成切入思路：{top1['mvp_angle']}"
            )
            dy = (
                f"【0-3秒黄金口播】想在 {topic} 找小而美变现方向？别自己拍脑袋了！我在海外评论区免费捞出 {len(opps)} 条现成买单抱怨，"
                f"排第一的就是「{_short_quote(top1['pain_quote'], 42)}」，照这个缝隙做轻量工具最快。"
            )
        else:
            x_post = (
                f"本轮针对 {topic} 扫描了社区与评论区买单信号（共检出 {len(pain_points)} 帖 / {len(comments)} 条评论），"
                f"暂未命中高密度付费抱怨原话。建议换成更具体的动作词（如导出、转换、对账、替代品）再跑一轮 /hunt。"
            )
            xhs = (
                f"【封面大字】{topic} 需求掘金初筛记录：为什么宽泛词很难挖出付费痛点？\n\n"
                f"【首屏正文】把 {topic} 放进海外社区跑了一轮，发现宽泛赛道词噪音太多，建议拆到具体报错或重复手工环节再抓评论区原话。"
            )
            dy = f"【0-3秒黄金口播】刚用免费接口替你们测了一轮 {topic} 的海外买单信号，宽泛关键词很难抓准需求，换成具体场景词才能捞出真金矿。"
        return {
            "x_post": scrub_banned_cliches(x_post),
            "xiaohongshu": scrub_banned_cliches(xhs),
            "douyin_3s": scrub_banned_cliches(dy),
        }

    # Default /viral mode: strictly grounded in collected viral_hooks + pain_points
    top_hook = viral_hooks[0] if viral_hooks else None
    second_hook = viral_hooks[1] if len(viral_hooks) > 1 else None
    top_pain = pain_points[0] if pain_points else None

    if top_hook and top_pain:
        h_views = _format_views_cn(safe_int(top_hook.get("views")))
        h_plat = str(top_hook.get("platform") or "海外视频")
        h_quote = _short_quote(top_hook.get("opening_transcript") or top_hook.get("title") or "", 84)
        h_mech = str(top_hook.get("hook_mechanism") or "强反差直给开场")
        p_sub = str(top_pain.get("subreddit") or "Reddit")
        p_score = safe_int(top_pain.get("score"))
        p_title = _short_quote(top_pain.get("title") or "", 78)

        extra_hook_line = ""
        if second_hook:
            s_views = _format_views_cn(safe_int(second_hook.get("views")))
            s_plat = str(second_hook.get("platform") or "")
            extra_hook_line = (
                f"\n→ 另一条 {s_plat} 样本（{s_views or '高互动'}）：「{_short_quote(second_hook.get('title') or '', 52)}」"
            )

        x_post = (
            f"刚用 $0 免费接口扒完海外 {topic} 的高播视频原声逐字稿和社区高赞吐槽，爆款背后的套路和真实痛点对得严丝合缝：\n\n"
            f"→ {h_plat} 代表作（{h_views or '高播'}播放）前 3 秒原话：「{h_quote}」\n"
            f"→ 钩子拆解：{h_mech}{extra_hook_line}\n"
            f"→ {p_sub} 高赞真实痛点（{p_score:,} 赞）：「{p_title}」\n\n"
            f"拿「前 3 秒结果反差 + 社区真实踩坑数字」二合一写内容，比纯搬运教程有效得多。原始逐字稿与来源链接放看板里了👇"
        )
        xhs = (
            f"【封面大字】扒完 {h_plat} {h_views or '高播'} 爆款和 {p_sub} 热帖：{topic} 真正让人卡壳的痛点曝光\n\n"
            f"【首屏正文】不用硬啃英文长视频！直接拆完海外 {topic} 爆款前 3 秒原声钩子（{h_mech}），再对照 {p_sub} {p_score:,} 赞吐槽「{p_title}」，"
            f"照这 3 个实测要点做笔记/短视频，开头停留直接拉满："
        )
        dy = (
            f"【0-3秒黄金口播】做 {topic} 内容老没流量？海外 {h_plat} 这条 {h_views or '高播'} 爆款开头直接甩出一句「{_short_quote(h_quote, 44)}」，"
            f"再接上 {p_sub} 真实吐槽「{_short_quote(p_title, 36)}」，今天带你三步把这套结构直接套进自己的口播。"
        )
    elif top_hook:
        h_views = _format_views_cn(safe_int(top_hook.get("views")))
        h_plat = str(top_hook.get("platform") or "海外视频")
        h_quote = _short_quote(top_hook.get("opening_transcript") or top_hook.get("title") or "", 84)
        h_mech = str(top_hook.get("hook_mechanism") or "强反差开场")
        x_post = (
            f"刚免费抽完海外 {topic} 在 {h_plat} 的高播视频逐字稿（{h_views or '高互动'}，本轮社区检索受限已保留视频一手样本）：\n\n"
            f"→ 开头原声：「{h_quote}」\n"
            f"→ 底层钩子：{h_mech}\n"
            f"→ 改写思路：保留前 3 秒反差骨架，替换成本土读者最在意的具体成本与结果数字。"
        )
        xhs = (
            f"【封面大字】{h_plat} {h_views or '高播'} 爆款逐字稿拆解：{topic} 开头 3 秒凭什么留住人？\n\n"
            f"【首屏正文】实测抽回原声台词「{_short_quote(h_quote, 64)}」，拆出可复用的核心结构：{h_mech}。"
        )
        dy = (
            f"【0-3秒黄金口播】刚免费扒完 {h_plat} 上关于 {topic} 的高播逐字稿，人家前 3 秒根本不废话，张口就是「{_short_quote(h_quote, 42)}」，"
            f"今天把这套开口结构直接拆给你用。"
        )
    elif top_pain:
        p_sub = str(top_pain.get("subreddit") or "Reddit")
        p_score = safe_int(top_pain.get("score"))
        p_title = _short_quote(top_pain.get("title") or "", 84)
        p_ex = _short_quote(top_pain.get("excerpt") or "", 90)
        x_post = (
            f"本轮视频逐字稿暂未抓回有效样本，但 {p_sub} 关于 {topic} 的一线讨论直接给足了选题弹药：\n\n"
            f"→ 最高共鸣原帖（{p_score:,} 赞）：「{p_title}」\n"
            + (f"→ 关键细节：{p_ex}\n" if p_ex else "")
            + f"\n直接用这条真实痛点做首句发问，再补上你的实操解法，就是一篇高互动干货。"
        )
        xhs = (
            f"【封面大字】{p_sub} {p_score:,} 赞热议：{topic} 用户最头疼的真实坑点\n\n"
            f"【首屏正文】刚扫完海外社区一手反馈，最高赞吐槽直接点名：「{p_title}」。把这条痛点做成避坑清单，评论区互动稳了。"
        )
        dy = (
            f"【0-3秒黄金口播】别再凭感觉写 {topic} 选题了！海外 {p_sub} 一条 {p_score:,} 赞热帖直接戳中痛处：「{_short_quote(p_title, 42)}」，"
            f"拿这个真实吐槽当开头，完播率立马上来。"
        )
    else:
        x_post = (
            f"本轮针对 {topic} 的多平台扫描暂未抓回有效逐字稿或热帖（可能受上游 404/限流或关键词过冷影响）。"
            f"建议精简英文检索词后重试，原始运行审计与告警已记录在看板底部。"
        )
        xhs = (
            f"【封面大字】{topic} 情报扫盘降级提示：当前暂无有效一手样本\n\n"
            f"【首屏正文】本轮未获取到可用的海外视频逐字稿与社区热帖，请检查关键词拼写或稍后重跑，避免拿未经核验的数据硬写。"
        )
        dy = f"【0-3秒黄金口播】本轮关于 {topic} 的海外一手数据暂缺，先换个更通用的英文关键词跑通真实样本再开拍。"

    return {
        "x_post": scrub_banned_cliches(x_post),
        "xiaohongshu": scrub_banned_cliches(xhs),
        "douyin_3s": scrub_banned_cliches(dy),
    }
