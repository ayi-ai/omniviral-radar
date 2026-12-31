"""Deterministic offline fixtures and FakeMonidRunner for OmniViral Radar v1.1.0 tests.

Zero live network calls, zero real subprocess calls, zero secrets or personal paths.
"""
from __future__ import annotations

import json
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence


def make_tiktok_search_payload(topic: str) -> dict[str, Any]:
    slug = topic.lower().replace(" ", "-")
    return {
        "videos": [
            {
                "id": f"tk-{slug}-1",
                "url": f"https://www.tiktok.com/@creator1/video/1001",
                "text": f"How {topic} took our channel from 12 views to 1.8M views",
                "author": {"handle": "creator1"},
                "views": 1_840_000,
                "likes": 142_500,
                "durationSeconds": 58,
            },
            {
                "id": f"tk-{slug}-2",
                "url": f"https://www.tiktok.com/@creator2/video/1002",
                "text": f"Stop wasting 4 hours every week on {topic} manual setup",
                "author": {"handle": "creator2"},
                "views": 620_000,
                "likes": 48_200,
                "durationSeconds": 45,
            },
            {
                "id": f"tk-{slug}-3",
                "url": f"https://www.tiktok.com/@creator3/video/1003",
                "text": f"Quick {topic} teardown for beginners",
                "author": {"handle": "creator3"},
                "views": 190_000,
                "likes": 11_300,
                "durationSeconds": 39,
            },
        ]
    }


def make_tiktok_transcript_payload(topic: str, video_url: str) -> dict[str, Any]:
    if "1001" in video_url:
        return {
            "segments": [
                {"start": 0.0, "text": f"My previous {topic} clip got 12 views."},
                {"start": 2.1, "text": "12. This new workflow hit 1.8 million views in 48 hours."},
                {"start": 4.8, "text": "Wait, how did you change the opening?"},
                {"start": 7.0, "text": "Let me show you step one right now."},
                {"start": 10.2, "text": f"First, lock down your {topic} baseline before filming."},
                {"start": 14.5, "text": f"Second, tighten the pacing around {topic} proof frames."},
                {"start": 21.0, "text": "Third, cut every intro greeting and start with the result."},
            ]
        }
    return {
        "segments": [
            {"start": 0.0, "text": f"Stop wasting 4 hours every single week configuring {topic} by hand."},
            {"start": 3.5, "text": "Here is the exact mistake 90% of newcomers make on day one."},
            {"start": 7.2, "text": f"Instead of tweaking 20 sliders in {topic}, automate the preset export."},
            {"start": 12.0, "text": "That single change cut my prep time down to 90 seconds."},
            {"start": 16.5, "text": "Try the preset checklist on your next run."},
            {"start": 22.0, "text": f"Core workflow: template -> batch check -> final {topic} output."},
        ]
    }


def make_youtube_search_payload(topic: str) -> dict[str, Any]:
    return {
        "videos": [
            {
                "id": "yt-vid-1",
                "url": "https://www.youtube.com/watch?v=demoVid0001",
                "title": f"{topic} Full Review After 90 Days of Daily Use",
                "channel": {"name": "BenchLab Reviews"},
                "views": 540_200,
                "likes": 18_400,
                "durationSeconds": 2460,
            },
            {
                "id": "yt-vid-2",
                "url": "https://www.youtube.com/watch?v=demoVid0002",
                "title": f"Why {topic} Replaced My $49/mo Stack (Honest Benchmarks)",
                "channel": {"name": "Workflow Studio"},
                "views": 312_900,
                "likes": 9_850,
                "durationSeconds": 1140,
            },
            {
                "id": "yt-vid-3",
                "url": "https://www.youtube.com/watch?v=demoVid0003",
                "title": f"{topic} Deep Dive: Speed vs Cost Comparison",
                "channel": {"name": "Practical Craft"},
                "views": 185_000,
                "likes": 6_100,
                "durationSeconds": 980,
            },
        ]
    }


def make_youtube_transcript_payload(topic: str, video_url: str) -> dict[str, Any]:
    if "demoVid0001" in video_url:
        return {
            "segments": [
                {"start": 0.0, "text": f"This is the definitive 90-day {topic} review with real benchmarks."},
                {"start": 4.2, "text": f"We tested {topic} across 120 real sessions to measure output quality."},
                {"start": 9.0, "text": "No fluff, here are the three areas where it shines."},
                {"start": 14.5, "text": f"Number one: consistent {topic} results out of the box."},
                {"start": 20.1, "text": "Number two: fast batch repeatability under heavy load."},
                {"start": 28.0, "text": f"Number three: predictable maintenance cost compared to legacy {topic} gear."},
                {"start": 35.0, "text": "Watch out for the calibration drift after week six though."},
            ]
        }
    if "demoVid0002" in video_url:
        return {
            "segments": [
                {"start": 0.0, "text": f"Can {topic} really replace a $49 per month subscription?"},
                {"start": 3.8, "text": "We ran side-by-side latency and accuracy tests for 30 days."},
                {"start": 8.4, "text": f"The {topic} free tier covered 85% of our daily production needs."},
                {"start": 15.0, "text": "Where it breaks down is multi-user sync and custom exports."},
                {"start": 21.0, "text": "Let us walk through the exact setup and failure modes."},
                {"start": 29.0, "text": f"Step-by-step migration checklist for {topic} solo builders."},
            ]
        }
    return {
        "segments": [
            {"start": 0.0, "text": f"Here is the unfiltered speed test for {topic} on standard hardware."},
            {"start": 4.0, "text": f"Cold start took 14 seconds while batch throughput stayed steady."},
            {"start": 9.5, "text": "The biggest win is zero lock-in exports."},
            {"start": 15.0, "text": "The biggest trade-off is steep initial config learning curve."},
            {"start": 21.0, "text": f"Overall {topic} works best for power users who automate templates."},
            {"start": 28.0, "text": "Skip it if you want a one-click mobile companion."},
        ]
    }


def make_reddit_search_payload(topic: str, query: str) -> dict[str, Any]:
    if "willing to pay" in query.lower() or "manual workflow" in query.lower():
        return {
            "posts": [
                {
                    "subreddit": "SideProject",
                    "title": f"I would gladly pay $15/mo for a clean {topic} batch exporter without bloated menus",
                    "text": f"Every {topic} tool charges $49/mo and still forces manual copy-paste cleanup for 2 hours every Friday.",
                    "likes": 412,
                    "comments": 94,
                    "url": "https://www.reddit.com/r/SideProject/comments/hunt001/",
                },
                {
                    "subreddit": "productivity",
                    "title": f"Any lightweight alternative to existing {topic} suites? Manual workflow is killing my week",
                    "text": f"Looking for a simple local utility that automates repetitive {topic} formatting without breaking exports.",
                    "likes": 287,
                    "comments": 61,
                    "url": "https://www.reddit.com/r/productivity/comments/hunt002/",
                },
            ]
        }
    return {
        "posts": [
            {
                "subreddit": "enthusiasts",
                "title": f"Logged 6 weeks of {topic} usage: 73% of failures came from poor default settings",
                "text": f"Everyone praises {topic} online, yet after 6 weeks of logs, default presets wasted 73% of my setup time.",
                "likes": 618,
                "comments": 142,
                "url": "https://www.reddit.com/r/enthusiasts/comments/pain001/",
            },
            {
                "subreddit": "reviews",
                "title": f"Honest {topic} issue: hidden maintenance costs and flaky sync after update",
                "text": f"Love the core speed of {topic}, but sync broke twice this month and support took 9 days to reply.",
                "likes": 304,
                "comments": 88,
                "url": "https://www.reddit.com/r/reviews/comments/pain002/",
            },
        ]
    }


def make_comments_payload(topic: str, platform: str) -> dict[str, Any]:
    if platform == "Reddit":
        return {
            "comments": [
                {
                    "author": "real_user_1",
                    "text": f"Can confirm this {topic} bug: export formatting breaks whenever filenames have spaces.",
                    "likes": 124,
                },
                {
                    "author": "real_user_2",
                    "text": f"Switched away from {topic} pro tier because pricing jumped 2x with no offline mode.",
                    "likes": 89,
                },
            ]
        }
    if platform == "YouTube":
        return {
            "comments": [
                {
                    "author": "yt_builder",
                    "text": f"Is there any tool that automates {topic} batch exports? I am willing to pay for a simple one-click app.",
                    "likes": 215,
                },
                {
                    "author": "yt_maker",
                    "text": f"Existing {topic} apps are way too expensive for solo creators who only need quick templates.",
                    "likes": 97,
                },
            ]
        }
    return {
        "comments": [
            {
                "author": "tk_viewer",
                "text": f"Please tell me an alternative for {topic} that does not require manual cleanup every single day!",
                "likes": 164,
            },
            {
                "author": "tk_founder",
                "text": f"I hate how slow {topic} sync gets after 50 items, would pay immediately for a fast replacement.",
                "likes": 78,
            },
        ]
    }


def _extract_flag_value(cmd: Sequence[str], short_flag: str, long_flag: str) -> str | None:
    for idx, tok in enumerate(cmd):
        if tok in (short_flag, long_flag) and idx + 1 < len(cmd):
            return cmd[idx + 1]
        if tok.startswith(f"{long_flag}="):
            return tok.split("=", 1)[1]
    return None


@dataclass
class FakeMonidRunner:
    """Deterministic offline simulator for ``monid`` CLI invocations."""

    topic_hint: str = "Demo Topic"
    balance_sequence: list[str] = field(default_factory=lambda: ["$5.00 USD", "$5.00 USD"])
    whoami_stdout: str = "demo-workspace (free-tier)"
    whoami_rc: int = 0
    whoami_stderr: str = ""
    pro_inspect_prices: dict[tuple[str, str], float] = field(
        default_factory=lambda: {
            ("anyapi", "/twitter.search"): 0.0007,
            ("everyinfra", "/xiaohongshu/search"): 0.005556,
            ("everyinfra", "/douyin/billboard_low_fan_explosion"): 0.000806,
        }
    )
    pro_run_costs: dict[tuple[str, str], float] = field(
        default_factory=lambda: {
            ("anyapi", "/twitter.search"): 0.0007,
            ("everyinfra", "/xiaohongshu/search"): 0.005556,
            ("everyinfra", "/douyin/billboard_low_fan_explosion"): 0.000806,
        }
    )
    custom_handler: Callable[[list[str], str, str | None, str | None, dict[str, Any], Path | None, Path | None, int], Any] | None = None

    calls: list[dict[str, Any]] = field(default_factory=list)
    _balance_idx: int = 0
    _run_seq: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def call_count(self) -> int:
        with self._lock:
            return len(self.calls)

    def _next_run_id(self) -> str:
        with self._lock:
            self._run_seq += 1
            return f"01MOCKRUN{self._run_seq:08d}"

    def __call__(
        self,
        cmd: Sequence[str],
        *,
        timeout: float = 65.0,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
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
        except Exception:
            body = {}

        with self._lock:
            call_num = len(self.calls) + 1
            self.calls.append(
                {
                    "cmd": cmd_list,
                    "subcommand": subcmd,
                    "provider": provider,
                    "endpoint": endpoint,
                    "body": body,
                    "timeout": timeout,
                    "no_color": (env or {}).get("NO_COLOR"),
                }
            )

        if self.custom_handler is not None:
            override = self.custom_handler(
                cmd_list, subcmd, provider, endpoint, body, out_path, save_path, call_num
            )
            if override is not None:
                return override

        if subcmd == "whoami":
            return subprocess.CompletedProcess(
                cmd_list, self.whoami_rc, self.whoami_stdout, self.whoami_stderr
            )

        if subcmd == "balance":
            with self._lock:
                idx = min(self._balance_idx, len(self.balance_sequence) - 1)
                self._balance_idx += 1
                bal = self.balance_sequence[idx]
            return subprocess.CompletedProcess(cmd_list, 0, f"Workspace Balance: {bal}\n", "")

        if subcmd == "inspect":
            price = self.pro_inspect_prices.get((provider or "", endpoint or ""), 0.001)
            payload = {
                "provider": provider,
                "endpoint": endpoint,
                "priceUsd": price,
                "currency": "USD",
            }
            return subprocess.CompletedProcess(cmd_list, 0, json.dumps(payload), "")

        if subcmd == "run":
            run_id = self._next_run_id()
            query = str(body.get("query") or self.topic_hint)
            topic = self.topic_hint if self.topic_hint != "Demo Topic" else query.split()[0]

            if provider == "sft":
                cost_usd = 0.0
                if endpoint == "/free/tiktok/search":
                    data = make_tiktok_search_payload(topic)
                elif endpoint == "/free/tiktok/transcript":
                    data = make_tiktok_transcript_payload(topic, str(body.get("video") or ""))
                elif endpoint == "/free/tiktok/comments":
                    data = make_comments_payload(topic, "TikTok")
                elif endpoint == "/free/youtube/search":
                    data = make_youtube_search_payload(topic)
                elif endpoint == "/free/youtube/transcript":
                    data = make_youtube_transcript_payload(topic, str(body.get("video") or ""))
                elif endpoint == "/free/youtube/comments":
                    data = make_comments_payload(topic, "YouTube")
                elif endpoint == "/free/reddit/search":
                    data = make_reddit_search_payload(topic, query)
                elif endpoint == "/free/reddit/comments":
                    data = make_comments_payload(topic, "Reddit")
                else:
                    data = {"ok": True}
            else:
                cost_usd = self.pro_run_costs.get((provider or "", endpoint or ""), 0.0007)
                data = {
                    "items": [
                        {
                            "title": f"Pro result for {topic}",
                            "url": "https://example.com/pro-item",
                            "likes": 999,
                        }
                    ]
                }

            meta = {"runId": run_id, "status": "COMPLETED", "costUsd": cost_usd}
            if out_path is not None:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            if save_path is not None:
                save_path.parent.mkdir(parents=True, exist_ok=True)
                save_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            return subprocess.CompletedProcess(cmd_list, 0, json.dumps(meta), "")

        return subprocess.CompletedProcess(cmd_list, 1, "", f"Unknown subcommand: {subcmd}")
