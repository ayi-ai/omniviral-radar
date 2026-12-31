"""Renderer compatibility, XSS neutralization, URL scheme sanitization, and mode UI tests."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from scripts.omniviral.guard import sanitize_url
from scripts.omniviral.renderer import render_editorial_html

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_JSON = REPO_ROOT / "examples" / "claude_code_live_demo.json"


class TestRendererAndXSS(unittest.TestCase):
    def test_v1_demo_json_backwards_compatibility(self) -> None:
        data = json.loads(DEMO_JSON.read_text(encoding="utf-8"))
        rendered = render_editorial_html(data)

        self.assertIn("Claude Code", rendered)
        self.assertIn("$0.0000 (10 calls)", rendered)
        self.assertIn("$5.00 USD → $5.00 USD", rendered)
        self.assertIn("2,235,748 views", rendered)
        self.assertIn("9,732 likes", rendered)
        self.assertIn("3h 18m", rendered)
        self.assertIn("switchTab", rendered)
        self.assertIn("copyActiveDraft", rendered)
        self.assertIn('rel="noopener noreferrer"', rendered)
        self.assertNotIn('<section class="notice-banner', rendered)
        self.assertNotIn("BILLING ANOMALY ALERT", rendered)

    def test_xss_escaping_and_dangerous_url_scheme_neutralization(self) -> None:
        bad_urls = [
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "java\tscript:alert(1)",
            "java\nscript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)",
            "file:///etc/passwd",
            "ftp://example.com/a",
            "https:///missing-host",
            "https://:80/empty-host",
            "//evil.com/protocol-relative",
            "",
            None,
        ]
        for url in bad_urls:
            self.assertEqual(sanitize_url(url), "#", f"Failed to neutralize {url!r}")

        self.assertEqual(sanitize_url("https://example.com/path?a=1"), "https://example.com/path?a=1")
        self.assertEqual(sanitize_url("http://example.org/test"), "http://example.org/test")

        payload = {
            "topic": '<script>alert("topic")</script>',
            "mode": "viral",
            "generated_at": "2026-12-31 UTC",
            "billing_audit": {
                "balance_before": "$5.00 USD",
                "balance_after": "$5.00 USD",
                "total_cost_usd": "$0.0000",
                "total_calls": 1,
            },
            "viral_hooks": [
                {
                    "platform": "TikTok",
                    "title": '<img src=x onerror=alert(1)> " onmouseover="alert(2)',
                    "views": "1,234",
                    "likes": "-50",
                    "duration_sec": "bad_num",
                    "url": "javascript:alert(1)",
                    "opening_transcript": "<svg/onload=alert(3)>",
                    "hook_mechanism": "<b>mech</b>",
                    "run_id": "01XSS",
                }
            ],
            "pain_points": [
                {
                    "subreddit": "r/sec",
                    "title": "<script>evil()</script>",
                    "excerpt": "<iframe src=javascript:alert(1)>",
                    "score": "not-a-number",
                    "comments": None,
                    "url": "data:text/html,<script>alert(9)</script>",
                }
            ],
            "drafts": {
                "x_post": "<script>draft()</script>",
                "xiaohongshu": "<img onerror=x>",
                "douyin_3s": "safe text",
            },
            "runs_ledger": [{"endpoint": "sft /free/tiktok/search", "runId": "01XSS", "cost": "$0.0000"}],
            "warnings": ['<script>warn()</script>'],
        }
        html_out = render_editorial_html(payload)

        # No unescaped executable tags or dangerous href schemes
        self.assertNotIn('<script>alert("topic")</script>', html_out)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_out)
        self.assertNotIn("<svg/onload=alert(3)>", html_out)
        self.assertNotIn("<script>evil()</script>", html_out)
        self.assertNotIn("<script>draft()</script>", html_out)
        self.assertNotIn("<script>warn()</script>", html_out)
        self.assertNotIn('href="javascript:', html_out.lower())
        self.assertNotIn('href="data:', html_out.lower())
        self.assertNotIn('href="vbscript:', html_out.lower())
        # Escaped text & safe fallback href present
        self.assertIn("&lt;script&gt;alert(&quot;topic&quot;)&lt;/script&gt;", html_out)
        self.assertIn('href="#"', html_out)
        # Safe numeric formatting did not crash, formatted "1,234", and clamped negative likes to 0
        self.assertIn("1,234 views", html_out)
        self.assertIn("0 likes", html_out)
        self.assertNotIn("-50 likes", html_out)

    def test_empty_states_warning_banners_truth_and_hunt_panels(self) -> None:
        # 1. Empty hooks/pains + cost anomaly warning banner
        empty_bundle = {
            "topic": "Empty Test",
            "mode": "viral",
            "billing_audit": {
                "balance_before": "$5.00 USD",
                "balance_after": "$4.95 USD",
                "total_cost_usd": "$0.0500",
                "total_calls": 2,
                "cost_anomaly": True,
            },
            "viral_hooks": [],
            "pain_points": [],
            "drafts": {"x_post": "Fallback X", "xiaohongshu": "Fallback XHS", "douyin_3s": "Fallback DY"},
            "runs_ledger": [{"endpoint": "sft /free/tiktok/search", "runId": "01FAIL", "status": "TIMEOUT", "cost": "UNKNOWN"}],
            "warnings": ["COST_ANOMALY: Wallet balance drifted"],
        }
        empty_html = render_editorial_html(empty_bundle)
        self.assertIn("BILLING ANOMALY ALERT", empty_html)
        self.assertIn("empty-state", empty_html)
        self.assertIn("TIMEOUT", empty_html)

        # 2. /truth Red-vs-Blue panel
        truth_bundle = {
            "topic": "Cursor",
            "mode": "truth",
            "billing_audit": {"total_cost_usd": "$0.0000", "total_calls": 5},
            "viral_hooks": [],
            "pain_points": [],
            "mode_insights": {
                "truth_matrix": {
                    "blue_claims": [
                        {"claim": "Fast inline edits", "source_title": "Cursor Review", "source_url": "https://youtube.com/watch?v=1", "author": "Bench", "views": 120000}
                    ],
                    "red_friction": [
                        {"friction": "Rate limits spike at peak hours", "source_title": "Rate limit thread", "source_url": "javascript:alert(1)", "subreddit": "r/cursor", "score": 310}
                    ],
                    "verdict_summary": "Strong editor with predictable quota ceiling.",
                    "recommended_for": ["Daily TypeScript builders"],
                    "avoid_if": ["Need strictly offline air-gapped workflows"],
                }
            },
            "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
            "runs_ledger": [],
        }
        truth_html = render_editorial_html(truth_bundle)
        self.assertIn('id="truth-panel"', truth_html)
        self.assertIn("红蓝交叉打假矩阵", truth_html)
        self.assertIn("Fast inline edits", truth_html)
        self.assertIn("Rate limits spike at peak hours", truth_html)
        self.assertNotIn('href="javascript:', truth_html.lower())

        # 3. /hunt MVP Opportunity table
        hunt_bundle = {
            "topic": "PDF Invoice",
            "mode": "hunt",
            "billing_audit": {"total_cost_usd": "$0.0000", "total_calls": 6},
            "viral_hooks": [],
            "pain_points": [],
            "mode_insights": {
                "opportunities": [
                    {
                        "pain_quote": "I would pay $15/mo for instant batch PDF invoice export.",
                        "source_url": "https://reddit.com/r/SideProject/comments/1",
                        "platform": "Reddit (r/SideProject)",
                        "signal_strength": "高付费意愿",
                        "existing_flaw": "Existing tools charge $49/mo",
                        "mvp_angle": "Build a lightweight local CLI + web batch exporter",
                    }
                ]
            },
            "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
            "runs_ledger": [],
        }
        hunt_html = render_editorial_html(hunt_bundle)
        self.assertIn('id="hunt-panel"', hunt_html)
        self.assertIn("海外高付费意愿买单信号立项表", hunt_html)
        self.assertIn("高付费意愿", hunt_html)
        self.assertIn("Build a lightweight local CLI", hunt_html)


if __name__ == "__main__":
    unittest.main()
