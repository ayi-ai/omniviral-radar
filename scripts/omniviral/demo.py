"""Self-contained zero-network, zero-subprocess 2-pass offline demo engine for OmniViral Radar v1.3.0.

100% Python stdlib — ZERO imports from `tests/`, ZERO `subprocess`, ZERO `monid` CLI calls, ZERO network I/O.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Sequence

from .cache import OmniViralCache, export_history_markdown
from .client import MonidClient
from .modes import run_sweep
from .renderer import render_editorial_html

DEFAULT_DEMO_TOPIC = "Claude Code"

_EMBEDDED_CLAUDE_CODE_SEED: dict[str, Any] = {
    "topic": "Claude Code",
    "viral_hooks": [
        {
            "platform": "TikTok",
            "title": "How to make viral 3D videos with Claude Code (@whatif.sim)",
            "author": "@whatif.sim",
            "views": 2_235_748,
            "likes": 165_197,
            "duration_sec": 63,
            "url": "https://www.tiktok.com/@whatif.sim/video/7701790220236131597",
            "opening_transcript": (
                "Uh, Claude, my last video got 6 views. 6. This one got 2.6 million. "
                "Wait, you made that? That one and 55 more. Almost 35 million views. "
                "Okay, nobody ever shows how. Show me step one..."
            ),
            "full_transcript": (
                "Uh, Claude, my last video got 6 views. 6. This one got 2.6 million. "
                "Wait, you made that? That one and 55 more. Almost 35 million views. "
                "Okay, nobody ever shows how. Show me step one. First we define the camera rig "
                "in a single spec file so Claude Code writes deterministic Three.js scenes with zero drift."
            ),
        },
        {
            "platform": "YouTube",
            "title": "CLAUDE CODE ADVANCED FULL COURSE (3 HOURS)",
            "author": "Nick Saraev",
            "views": 650_509,
            "likes": 9_732,
            "duration_sec": 11_903,
            "url": "https://www.youtube.com/watch?v=UPtmKh1vMN8",
            "opening_transcript": (
                "Hey, this is the definitive Claude Code course for advanced users. "
                "I use Claude Code and AI agents in my own business everyday to generate over "
                "$4 million a year in profit... Assuming you're still here, no fluff, here's what "
                "we're going to cover: CLAUDE.md optimization, agent harnesses, and agent teams."
            ),
            "full_transcript": (
                "Hey, this is the definitive Claude Code course for advanced users. "
                "I use Claude Code and AI agents in my own business everyday to generate over "
                "$4 million a year in profit. Assuming you're still here, no fluff, here's what "
                "we're going to cover: CLAUDE.md optimization, agent harnesses, and agent teams."
            ),
        },
    ],
    "pain_points": [
        {
            "subreddit": "r/ClaudeAI",
            "title": (
                "I went through 8 weeks of my Claude Code logs. 97.6% of the tokens were "
                "Claude re-reading the chat. 0.36% were it writing."
            ),
            "excerpt": (
                "There are days when I'm just sitting there waiting for Claude to reply. "
                "It used to be so fast, now it gets slow. 97.6% of token consumption went "
                "into re-reading conversation history instead of writing code."
            ),
            "score": 236,
            "comments": 75,
            "url": "https://www.reddit.com/r/ClaudeAI/comments/1yla5gi/",
        },
        {
            "subreddit": "r/ClaudeAI",
            "title": "Claude is helping me build a game. Sharing my workflow.",
            "excerpt": (
                "Building a turn-based tactical game with Blender + custom engine: "
                "1) Give strict art direction mood; 2) Iterate Blender output before importing; "
                "3) Match Cycles lighting in realtime shaders."
            ),
            "score": 5_152,
            "comments": 614,
            "url": "https://www.reddit.com/r/ClaudeAI/comments/1ydhog9/claude_is_helping_me_build_a_game_sharing_my/",
        },
        {
            "subreddit": "r/mcp",
            "title": "How do you stop Claude Code from burning 30k tokens on MCP tool definitions?",
            "excerpt": (
                "Connected 6 MCP servers to Claude Code last week and watched ~30k tokens "
                "vanish before my first prompt even ran. Worse, Claude started picking the wrong tools."
            ),
            "score": 24,
            "comments": 37,
            "url": "https://www.reddit.com/r/mcp/comments/1ycocwk/",
        },
    ],
}


def _load_claude_code_seed() -> dict[str, Any]:
    """Load verified examples/claude_code_live_demo.json with self-contained embedded fallback."""
    example_path = Path(__file__).resolve().parents[2] / "examples" / "claude_code_live_demo.json"
    if example_path.is_file():
        try:
            raw = json.loads(example_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("viral_hooks") and raw.get("pain_points"):
                return raw
        except (OSError, ValueError, TypeError):
            pass
    return _EMBEDDED_CLAUDE_CODE_SEED


def _extract_flag_value(cmd: Sequence[str], short_flag: str, long_flag: str) -> str | None:
    for idx, tok in enumerate(cmd):
        if tok in (short_flag, long_flag) and idx + 1 < len(cmd):
            return cmd[idx + 1]
        if tok.startswith(f"{long_flag}="):
            return tok.split("=", 1)[1]
    return None


_CAPTURED_NOTE_RE = re.compile(r"\s*\[Captured opening excerpt[^\]]*\]\s*", re.IGNORECASE)
_DEMO_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _text_to_segments(text: str) -> list[dict[str, Any]]:
    cleaned = _CAPTURED_NOTE_RE.sub(" ", str(text or "")).replace("\n", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    chunks = [part.strip() for part in _DEMO_SENT_SPLIT_RE.split(cleaned) if part.strip()]
    if not chunks:
        chunks = [cleaned] if cleaned else []
    return [
        {
            "start": round(idx * 3.5, 1),
            "text": chunk if chunk.endswith((".", "?", "!", "…")) else f"{chunk}.",
        }
        for idx, chunk in enumerate(chunks)
    ]


class OfflineDemoRunner:
    """In-memory runner for `MonidClient` — zero subprocesses, zero network calls, zero `tests/` imports."""

    def __init__(self, *, topic: str, mode: str, pass_num: int) -> None:
        self._topic = topic.strip() or DEFAULT_DEMO_TOPIC
        self._mode = mode
        self._pass_num = pass_num
        self._is_default_topic = self._topic.lower() == DEFAULT_DEMO_TOPIC.lower()
        self._seed = _load_claude_code_seed()
        self._lock = threading.Lock()
        self._seq = 0
        self.calls: list[dict[str, Any]] = []

    def _next_run_id(self) -> str:
        with self._lock:
            self._seq += 1
            return f"01DEMO{self._pass_num}RUN{self._seq:06d}"

    def _build_viral_tiktok_search(self) -> dict[str, Any]:
        if self._is_default_topic:
            tk_seed = next(
                (h for h in self._seed.get("viral_hooks", []) if str(h.get("platform", "")).lower() == "tiktok"),
                _EMBEDDED_CLAUDE_CODE_SEED["viral_hooks"][0],
            )
            final_views = int(tk_seed.get("views", 2_235_748))
            final_likes = int(tk_seed.get("likes", 165_197))
            v1_views = final_views - 120_000 if self._pass_num == 1 else final_views
            v1_likes = final_likes - 8_000 if self._pass_num == 1 else final_likes
            return {
                "videos": [
                    {
                        "id": "7701790220236131597",
                        "url": str(tk_seed.get("url") or "https://www.tiktok.com/@whatif.sim/video/7701790220236131597"),
                        "text": str(tk_seed.get("title") or "How to make viral 3D videos with Claude Code (@whatif.sim)"),
                        "author": {"handle": str(tk_seed.get("author") or "@whatif.sim").lstrip("@")},
                        "views": v1_views,
                        "likes": v1_likes,
                        "durationSeconds": int(tk_seed.get("duration_sec", 63)),
                    },
                    {
                        "id": "7701790220236139902",
                        "url": "https://www.tiktok.com/@workflow.lab/video/7701790220236139902",
                        "text": "Stop burning 30k tokens in Claude Code before your first prompt",
                        "author": {"handle": "workflow.lab"},
                        "views": 418_200,
                        "likes": 31_400,
                        "durationSeconds": 48,
                    },
                ]
            }

        t = self._topic
        v1_views = 1_420_000 if self._pass_num == 1 else 1_540_000
        v1_likes = 94_000 if self._pass_num == 1 else 102_500
        return {
            "videos": [
                {
                    "id": "7801000000000000001",
                    "url": "https://www.tiktok.com/@creator.lab/video/7801000000000000001",
                    "text": f"How {t} took my clip from 14 views to 1.5M views in 48 hours",
                    "author": {"handle": "creator.lab"},
                    "views": v1_views,
                    "likes": v1_likes,
                    "durationSeconds": 56,
                },
                {
                    "id": "7801000000000000002",
                    "url": "https://www.tiktok.com/@workflow.lab/video/7801000000000000002",
                    "text": f"Stop wasting 4 hours a week on manual {t} setup",
                    "author": {"handle": "workflow.lab"},
                    "views": 384_000,
                    "likes": 28_600,
                    "durationSeconds": 44,
                },
            ]
        }

    def _build_tiktok_transcript(self, video_url: str) -> dict[str, Any]:
        if self._is_default_topic:
            if "7701790220236131597" in video_url:
                tk_seed = next(
                    (h for h in self._seed.get("viral_hooks", []) if str(h.get("platform", "")).lower() == "tiktok"),
                    _EMBEDDED_CLAUDE_CODE_SEED["viral_hooks"][0],
                )
                return {"segments": _text_to_segments(str(tk_seed.get("full_transcript") or tk_seed.get("opening_transcript")))}
            return {
                "segments": [
                    {"start": 0.0, "text": "Stop connecting six MCP servers to Claude Code on day one."},
                    {"start": 3.2, "text": "That single mistake burns 30,000 tokens before your first prompt even runs."},
                    {"start": 7.1, "text": "Instead, keep a thin project CLAUDE.md and lazy-load tools per workspace."},
                    {"start": 12.0, "text": "Reset sessions right after every merged task so context never bloats past 97%."},
                    {"start": 17.4, "text": "Cut your wait time in half with three deterministic guardrails."},
                ]
            }
        t = self._topic
        if "0001" in video_url:
            return {
                "segments": [
                    {"start": 0.0, "text": f"My previous {t} clip got 14 views. 14."},
                    {"start": 2.4, "text": f"This new {t} workflow hit 1.5 million views in 48 hours."},
                    {"start": 5.5, "text": "Okay, nobody ever shows step one. Watch this exact setup."},
                    {"start": 9.8, "text": f"First, lock down your {t} template before recording."},
                    {"start": 14.2, "text": "Second, open directly with the before-and-after proof frame."},
                ]
            }
        return {
            "segments": [
                {"start": 0.0, "text": f"Stop wasting 4 hours every week tweaking {t} defaults by hand."},
                {"start": 3.8, "text": "Here is the one preset mistake 90% of teams make on day one."},
                {"start": 8.0, "text": f"Automate the {t} export step and cut turnaround to 90 seconds."},
                {"start": 13.5, "text": "Step-by-step checklist: baseline -> batch run -> verified diff."},
            ]
        }

    def _build_youtube_search(self) -> dict[str, Any]:
        if self._is_default_topic:
            yt_seed = next(
                (h for h in self._seed.get("viral_hooks", []) if str(h.get("platform", "")).lower() == "youtube"),
                _EMBEDDED_CLAUDE_CODE_SEED["viral_hooks"][1],
            )
            final_views = int(yt_seed.get("views", 650_509))
            final_likes = int(yt_seed.get("likes", 9_732))
            y1_views = final_views - 38_000 if self._pass_num == 1 else final_views
            y1_likes = final_likes - 600 if self._pass_num == 1 else final_likes

            vid1 = {
                "id": "UPtmKh1vMN8",
                "url": str(yt_seed.get("url") or "https://www.youtube.com/watch?v=UPtmKh1vMN8"),
                "title": str(yt_seed.get("title") or "CLAUDE CODE ADVANCED FULL COURSE (3 HOURS)"),
                "channel": {"name": str(yt_seed.get("author") or "Nick Saraev")},
                "views": y1_views,
                "likes": y1_likes,
                "durationSeconds": int(yt_seed.get("duration_sec", 11_903)),
            }
            vid2_truth = {
                "id": "dEmoTrRev02",
                "url": "https://www.youtube.com/watch?v=dEmoTrRev02",
                "title": "Claude Code After 60 Days: Real Token Costs vs Cursor Benchmarks",
                "channel": {"name": "BenchLab Engineering"},
                "views": 294_000,
                "likes": 8_140,
                "durationSeconds": 1_620,
            }
            vid_new = {
                "id": "dEmoNewYt02",
                "url": "https://www.youtube.com/watch?v=dEmoNewYt02",
                "title": "Claude Code Subagents & Git Worktrees in 12 Minutes (Zero Fluff)",
                "channel": {"name": "ShipFast Systems"},
                "views": 198_400,
                "likes": 6_420,
                "durationSeconds": 745,
            }
            if self._mode == "truth":
                return {"videos": [vid1, vid2_truth] if self._pass_num == 1 else [vid1, vid2_truth, vid_new]}
            if self._mode == "hunt":
                return {"videos": [vid1, vid2_truth]}
            # /viral: Pass #1 returns 1 YT video, Pass #2 adds 1 NEW YT video alongside UPDATED vid1
            return {"videos": [vid1] if self._pass_num == 1 else [vid1, vid_new]}

        t = self._topic
        v1_views = 482_000 if self._pass_num == 1 else 520_000
        v1_likes = 14_200 if self._pass_num == 1 else 15_100
        vid1 = {
            "id": "dEmoCusYt01",
            "url": "https://www.youtube.com/watch?v=dEmoCusYt01",
            "title": f"{t} Full Production Review After 90 Days",
            "channel": {"name": "BenchLab Reviews"},
            "views": v1_views,
            "likes": v1_likes,
            "durationSeconds": 2_460,
        }
        vid2 = {
            "id": "dEmoCusYt02",
            "url": "https://www.youtube.com/watch?v=dEmoCusYt02",
            "title": f"Why {t} Replaced Our $49/mo Stack (Honest Benchmarks)",
            "channel": {"name": "Workflow Studio"},
            "views": 265_000,
            "likes": 7_850,
            "durationSeconds": 1_240,
        }
        vid3 = {
            "id": "dEmoCusYt03",
            "url": "https://www.youtube.com/watch?v=dEmoCusYt03",
            "title": f"{t} Speed vs Cost Breakdown in 10 Minutes",
            "channel": {"name": "Practical Craft"},
            "views": 176_500,
            "likes": 5_310,
            "durationSeconds": 620,
        }
        if self._mode == "truth":
            return {"videos": [vid1, vid2] if self._pass_num == 1 else [vid1, vid2, vid3]}
        if self._mode == "hunt":
            return {"videos": [vid1, vid2]}
        return {"videos": [vid1] if self._pass_num == 1 else [vid1, vid3]}

    def _build_youtube_transcript(self, video_url: str) -> dict[str, Any]:
        if self._is_default_topic:
            if "UPtmKh1vMN8" in video_url:
                yt_seed = next(
                    (h for h in self._seed.get("viral_hooks", []) if str(h.get("platform", "")).lower() == "youtube"),
                    _EMBEDDED_CLAUDE_CODE_SEED["viral_hooks"][1],
                )
                return {"segments": _text_to_segments(str(yt_seed.get("full_transcript") or yt_seed.get("opening_transcript")))}
            if "dEmoTrRev02" in video_url:
                return {
                    "segments": [
                        {"start": 0.0, "text": "Can Claude Code really justify its token bill after 60 days of real production work?"},
                        {"start": 4.1, "text": "We benchmarked 140 pull requests side by side with strict cost logging."},
                        {"start": 8.5, "text": "Multi-file refactors landed 3.2x faster when CLAUDE.md stayed under 80 lines."},
                        {"start": 14.0, "text": "Where it hurts is long uninterrupted threads where context compaction burns quota."},
                        {"start": 19.6, "text": "Fresh sessions plus scoped MCP servers cut monthly spend by 68 percent."},
                    ]
                }
            return {
                "segments": [
                    {"start": 0.0, "text": "How to run three parallel Claude Code subagents in isolated git worktrees for $0 extra tooling?"},
                    {"start": 3.8, "text": "Zero merge clashes in 12 minutes flat—here is the exact worktree handoff script."},
                    {"start": 8.2, "text": "Each builder owns disjoint files while a zero-context verifier audits the final diff."},
                    {"start": 13.4, "text": "You cut wall-clock shipping time by 60% without sacrificing deterministic tests."},
                ]
            }

        t = self._topic
        if "dEmoCusYt01" in video_url:
            return {
                "segments": [
                    {"start": 0.0, "text": f"This is the definitive 90-day {t} review with verified production benchmarks."},
                    {"start": 4.2, "text": f"We tracked 120 {t} sessions to measure throughput and failure modes."},
                    {"start": 9.1, "text": "No fluff: here are the three workflows where it beats legacy stacks."},
                    {"start": 14.8, "text": f"Watch out for configuration drift after week six if you skip {t} baselines."},
                ]
            }
        if "dEmoCusYt02" in video_url:
            return {
                "segments": [
                    {"start": 0.0, "text": f"Can {t} really replace a $49 per month subscription stack?"},
                    {"start": 4.0, "text": f"Our 30-day test showed {t} covered 85% of daily production workflows for $0."},
                    {"start": 9.3, "text": "The trade-off is steep initial setup and manual batch export friction."},
                ]
            }
        return {
            "segments": [
                {"start": 0.0, "text": f"How to cut {t} turnaround from 40 minutes to 90 seconds for $0?"},
                {"start": 3.6, "text": f"Watch this live {t} pipeline with repeatable single-file exports."},
                {"start": 8.4, "text": "Step one: lock down inputs. Step two: verify output diffs automatically."},
            ]
        }

    def _build_reddit_search(self) -> dict[str, Any]:
        if self._mode == "hunt":
            t = self._topic
            p1_score = 340 if self._pass_num == 1 else 412
            p1_comments = 78 if self._pass_num == 1 else 94
            posts = [
                {
                    "subreddit": "SideProject",
                    "title": f"I would gladly pay $15/mo for a clean {t} batch exporter without bloated menus",
                    "text": (
                        f"Every {t} suite charges $49/mo and still forces manual copy-paste cleanup "
                        "for 2 hours every Friday. Willing to pay immediately for a fast local CLI."
                    ),
                    "likes": p1_score,
                    "comments": p1_comments,
                    "url": "https://www.reddit.com/r/SideProject/comments/demohunt01/",
                },
                {
                    "subreddit": "productivity",
                    "title": f"Any lightweight alternative to existing {t} tools? Manual workflow is killing my week",
                    "text": (
                        f"Looking for a simple local utility that automates repetitive {t} formatting "
                        "and diff checks without breaking exports or requiring cloud subscriptions."
                    ),
                    "likes": 287,
                    "comments": 61,
                    "url": "https://www.reddit.com/r/productivity/comments/demohunt02/",
                },
            ]
            if self._pass_num >= 2:
                posts.append(
                    {
                        "subreddit": "SaaS",
                        "title": f"Wish there was a $0-lock {t} cost guard before agents run paid APIs",
                        "text": (
                            f"Team members accidentally ran expensive {t} endpoints overnight. "
                            "Would pay for a strict pre-flight quote gate and local SQLite audit log."
                        ),
                        "likes": 165,
                        "comments": 42,
                        "url": "https://www.reddit.com/r/SaaS/comments/demohunt03/",
                    }
                )
            return {"posts": posts}

        if self._is_default_topic:
            seed_pains = list(self._seed.get("pain_points") or _EMBEDDED_CLAUDE_CODE_SEED["pain_points"])
            p0 = seed_pains[0]
            p1 = seed_pains[1] if len(seed_pains) > 1 else _EMBEDDED_CLAUDE_CODE_SEED["pain_points"][1]
            p2 = seed_pains[2] if len(seed_pains) > 2 else _EMBEDDED_CLAUDE_CODE_SEED["pain_points"][2]

            p0_final_score = int(p0.get("score", 236))
            p0_final_comments = int(p0.get("comments", 75))
            posts = [
                {
                    "subreddit": str(p0.get("subreddit") or "r/ClaudeAI").removeprefix("r/"),
                    "title": str(p0.get("title") or ""),
                    "text": str(p0.get("excerpt") or ""),
                    "likes": p0_final_score - 45 if self._pass_num == 1 else p0_final_score,
                    "comments": p0_final_comments - 14 if self._pass_num == 1 else p0_final_comments,
                    "url": str(p0.get("url") or "https://www.reddit.com/r/ClaudeAI/comments/1yla5gi/"),
                },
                {
                    "subreddit": str(p1.get("subreddit") or "r/ClaudeAI").removeprefix("r/"),
                    "title": str(p1.get("title") or ""),
                    "text": str(p1.get("excerpt") or ""),
                    "likes": int(p1.get("score", 5_152)),
                    "comments": int(p1.get("comments", 614)),
                    "url": str(
                        p1.get("url")
                        or "https://www.reddit.com/r/ClaudeAI/comments/1ydhog9/claude_is_helping_me_build_a_game_sharing_my/"
                    ),
                },
            ]
            if self._pass_num >= 2:
                posts.append(
                    {
                        "subreddit": str(p2.get("subreddit") or "r/mcp").removeprefix("r/"),
                        "title": str(p2.get("title") or ""),
                        "text": str(p2.get("excerpt") or ""),
                        "likes": int(p2.get("score", 24)),
                        "comments": int(p2.get("comments", 37)),
                        "url": str(p2.get("url") or "https://www.reddit.com/r/mcp/comments/1ycocwk/"),
                    }
                )
            return {"posts": posts}

        t = self._topic
        p0_score = 415 if self._pass_num == 1 else 468
        p0_comments = 98 if self._pass_num == 1 else 112
        posts = [
            {
                "subreddit": "enthusiasts",
                "title": f"Logged 6 weeks of {t} usage: 73% of slowdowns came from unpruned defaults",
                "text": f"Everyone praises {t} online, yet 6 weeks of logs showed default presets wasted 73% of setup time.",
                "likes": p0_score,
                "comments": p0_comments,
                "url": "https://www.reddit.com/r/enthusiasts/comments/demopain01/",
            },
            {
                "subreddit": "workflows",
                "title": f"Sharing our repeatable {t} production checklist after 100 runs",
                "text": f"Three rules kept {t} fast and predictable: strict schemas, scoped templates, and automated diffs.",
                "likes": 1_240,
                "comments": 184,
                "url": "https://www.reddit.com/r/workflows/comments/demopain02/",
            },
        ]
        if self._pass_num >= 2:
            posts.append(
                {
                    "subreddit": "tooling",
                    "title": f"How do you prevent {t} plugins from bloating startup overhead?",
                    "text": f"Attached 6 extensions to {t} last week and watched cold startup latency triple overnight.",
                    "likes": 64,
                    "comments": 29,
                    "url": "https://www.reddit.com/r/tooling/comments/demopain03/",
                }
            )
        return {"posts": posts}

    def _build_comments(self, platform: str) -> dict[str, Any]:
        t = self._topic
        if platform == "Reddit":
            return {
                "comments": [
                    {
                        "author": "log_auditor",
                        "text": f"Confirmed this {t} bottleneck: long sessions re-read massive history until you split tasks.",
                        "likes": 148,
                    },
                    {
                        "author": "pragmatic_dev",
                        "text": f"Trimming unused plugins in {t} immediately recovered 30k tokens of context budget.",
                        "likes": 93,
                    },
                ]
            }
        if platform == "YouTube":
            return {
                "comments": [
                    {
                        "author": "solo_builder_yt",
                        "text": f"Is there any tool that automates {t} batch exports? I am willing to pay for a clean one-click CLI.",
                        "likes": 215,
                    },
                    {
                        "author": "indie_ops",
                        "text": f"Existing {t} apps are way too expensive for solo creators who only need repeatable templates.",
                        "likes": 112,
                    },
                ]
            }
        return {
            "comments": [
                {
                    "author": "tk_maker",
                    "text": f"Please tell me an alternative for {t} that does not require manual cleanup every single Friday!",
                    "likes": 176,
                },
                {
                    "author": "tk_founder",
                    "text": f"Would pay immediately for a fast offline {t} tracker with built-in dedup and trend exports.",
                    "likes": 89,
                },
            ]
        }

    def __call__(
        self,
        cmd: Sequence[str],
        *,
        timeout: float = 65.0,
        env: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        cmd_list = list(cmd)
        subcmd = cmd_list[1] if len(cmd_list) > 1 and cmd_list[0] == "monid" else cmd_list[0]
        provider = _extract_flag_value(cmd_list, "-p", "--provider")
        endpoint = _extract_flag_value(cmd_list, "-e", "--endpoint")
        raw_input = _extract_flag_value(cmd_list, "-i", "--input") or "{}"
        out_path_s = _extract_flag_value(cmd_list, "-o", "--output")
        save_path_s = _extract_flag_value(cmd_list, "--save", "--save")
        out_path = Path(out_path_s) if out_path_s else None
        save_path = Path(save_path_s) if save_path_s else None

        try:
            body = json.loads(raw_input)
        except ValueError:
            body = {}

        with self._lock:
            self.calls.append(
                {
                    "subcommand": subcmd,
                    "provider": provider,
                    "endpoint": endpoint,
                    "body": body,
                }
            )

        if subcmd == "whoami":
            return 0, "offline-demo-workspace (zero-network)\n", ""

        if subcmd == "balance":
            return 0, "Workspace Balance: $5.00 USD\n", ""

        if subcmd == "run":
            run_id = self._next_run_id()
            if endpoint == "/free/tiktok/search":
                data = self._build_viral_tiktok_search()
            elif endpoint == "/free/tiktok/transcript":
                data = self._build_tiktok_transcript(str(body.get("video") or ""))
            elif endpoint == "/free/tiktok/comments":
                data = self._build_comments("TikTok")
            elif endpoint == "/free/youtube/search":
                data = self._build_youtube_search()
            elif endpoint == "/free/youtube/transcript":
                data = self._build_youtube_transcript(str(body.get("video") or ""))
            elif endpoint == "/free/youtube/comments":
                data = self._build_comments("YouTube")
            elif endpoint == "/free/reddit/search":
                data = self._build_reddit_search()
            elif endpoint == "/free/reddit/comments":
                data = self._build_comments("Reddit")
            else:
                data = {"ok": True}

            meta = {"runId": run_id, "status": "COMPLETED", "costUsd": 0.0}
            if out_path is not None:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            if save_path is not None:
                save_path.parent.mkdir(parents=True, exist_ok=True)
                save_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            return 0, json.dumps(meta), ""

        return 1, "", f"Unsupported offline demo subcommand: {subcmd}"


def _reset_sqlite_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.is_dir():
            raise ValueError(f"Expected SQLite cache file, found directory: {candidate.name}")
        try:
            if candidate.exists():
                candidate.unlink()
        except OSError:
            pass


def run_offline_demo(
    out_dir: Path | str,
    *,
    mode: str = "viral",
    topic: str | None = None,
) -> dict[str, Any]:
    """Run a deterministic 2-pass offline demo showcasing SQLite cache hits, deltas, HTML dashboard, and history export."""
    clean_mode = str(mode or "viral").strip().lower()
    if clean_mode not in ("viral", "truth", "hunt"):
        raise ValueError(f"Unsupported demo mode {mode!r}; expected one of: viral, truth, hunt.")
    clean_topic = str(topic or "").strip() or DEFAULT_DEMO_TOPIC

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    cache_db_path = target_dir / "omniviral_cache.sqlite"
    _reset_sqlite_files(cache_db_path)

    with OmniViralCache(cache_db_path) as cache:
        # Pass #1: Baseline sweep populating SQLite cache (0 cache hits, all NEW)
        runner_p1 = OfflineDemoRunner(topic=clean_topic, mode=clean_mode, pass_num=1)
        client_p1 = MonidClient(
            runner_fn=runner_p1,
            sleep_fn=lambda _: None,
            which_fn=lambda _: "/offline-demo/monid",
        )
        run_sweep(
            topic=clean_topic,
            mode=clean_mode,
            out_dir=target_dir,
            client=client_p1,
            skip_preflight=True,
            cache=cache,
            is_demo=True,
        )

        # Pass #2: Follow-up sweep showing genuine CACHE_HIT savings + NEW / UPDATED / CACHED + engagement deltas
        runner_p2 = OfflineDemoRunner(topic=clean_topic, mode=clean_mode, pass_num=2)
        client_p2 = MonidClient(
            runner_fn=runner_p2,
            sleep_fn=lambda _: None,
            which_fn=lambda _: "/offline-demo/monid",
        )
        bundle_path = run_sweep(
            topic=clean_topic,
            mode=clean_mode,
            out_dir=target_dir,
            client=client_p2,
            skip_preflight=True,
            cache=cache,
            is_demo=True,
        )

        history_data = cache.query_history(topic=clean_topic, limit=20)
        history_md_path = export_history_markdown(history_data, target_dir / "history_trend.md")

    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    report_path = target_dir / "report.html"
    report_path.write_text(render_editorial_html(bundle), encoding="utf-8")

    return {
        "topic": clean_topic,
        "mode": clean_mode,
        "bundle_path": bundle_path,
        "report_path": report_path,
        "cache_db_path": cache_db_path,
        "history_md_path": history_md_path,
        "cache_summary": bundle.get("cache_summary") or {},
        "billing_audit": bundle.get("billing_audit") or {},
        "pass1_live_runs": sum(1 for c in runner_p1.calls if c["subcommand"] == "run"),
        "pass2_live_runs": sum(1 for c in runner_p2.calls if c["subcommand"] == "run"),
    }
