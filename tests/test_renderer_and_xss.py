"""Renderer compatibility, Zero-XSS static & payload neutralization, optical-bone tokens, and mode UI tests."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from scripts.omniviral.guard import sanitize_url
from scripts.omniviral.renderer import render_editorial_html
from scripts.omniviral.synthesis import classify_pain_category

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_JSON = REPO_ROOT / "examples" / "claude_code_live_demo.json"

FORBIDDEN_HEXES = (
    "#2f4bd8",
    "#c44a2d",
    "#7a92ff",
    "#e57c60",
    "#5b37c7",
    "#2563eb",
    "#5e6ad2",
    "#c2410c",
    "#e04f16",
    "#3e56d8",
    "#1f4a75",
    "#a87b28",
    "#c2654a",
    "#6d7b68",
    "#0016d7",
)

FORBIDDEN_DOM_SINKS = (
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "document.writeln",
    "eval(",
    "new Function",
)


def _extract_data_island(html_str: str) -> str:
    m = re.search(
        r'<script id="omniviral-data" type="application/json">(.*?)</script>',
        html_str,
        flags=re.DOTALL,
    )
    assert m is not None, "Missing #omniviral-data JSON script island"
    return m.group(1)


class TestRendererAndXSS(unittest.TestCase):
    def _assert_zero_xss_and_palette_invariants(self, rendered: str) -> None:
        # 1. Strictly zero dangerous JS/DOM sinks
        for sink in FORBIDDEN_DOM_SINKS:
            self.assertNotIn(sink, rendered, f"Forbidden DOM/JS sink found: {sink}")

        # 2. Strictly zero inline on*="..." event handlers in any HTML tag
        inline_handler = re.search(r"<[a-zA-Z][^>]*\son[a-zA-Z]+\s*=", rendered)
        self.assertIsNone(
            inline_handler,
            f"Forbidden inline event handler found: {inline_handler.group(0) if inline_handler else ''}",
        )

        # 3. Strictly zero external http(s) <link>, <script src=...>, or CSS @import
        self.assertIsNone(re.search(r'<link[^>]+href=["\']https?://', rendered, re.IGNORECASE))
        self.assertIsNone(re.search(r'<script[^>]+src=["\']https?://', rendered, re.IGNORECASE))
        self.assertIsNone(re.search(r"@import\s+url\(", rendered, re.IGNORECASE))

        # 4. Strictly zero forbidden color hexes anywhere in CSS/HTML
        lower = rendered.lower()
        for bad_hex in FORBIDDEN_HEXES:
            self.assertNotIn(bad_hex, lower, f"Forbidden hex color present: {bad_hex}")

        # 5. Exactly ONE .btn-primary element in rendered HTML markup (outside <style>/<script>)
        body_only = rendered.split("</style>", 1)[-1].split("<script", 1)[0]
        primary_btns = re.findall(r'class="[^"]*\bbtn-primary\b[^"]*"', body_only)
        self.assertEqual(len(primary_btns), 1, f"Expected exactly 1 .btn-primary CTA, found {len(primary_btns)}")

        # 6. JSON data island contains ZERO raw <, >, U+2028, or U+2029 and parses cleanly
        island_raw = _extract_data_island(rendered)
        self.assertNotIn("<", island_raw)
        self.assertNotIn(">", island_raw)
        self.assertNotIn("\u2028", island_raw)
        self.assertNotIn("\u2029", island_raw)
        parsed = json.loads(island_raw)
        self.assertIsInstance(parsed, dict)

    def test_v1_demo_json_backwards_compatibility_and_v2_editorial_invariants(self) -> None:
        data = json.loads(DEMO_JSON.read_text(encoding="utf-8"))
        rendered = render_editorial_html(data)
        self._assert_zero_xss_and_palette_invariants(rendered)

        # Exact verified 2026-12-27 metrics intact
        self.assertIn("Claude Code", rendered)
        self.assertIn("$0.0000 (10 calls)", rendered)
        self.assertIn("$5.00 USD → $5.00 USD", rendered)
        self.assertIn("2,235,748 views", rendered)
        self.assertIn("165,197 likes", rendered)
        self.assertIn("650,509 views", rendered)
        self.assertIn("9,732 likes", rendered)
        self.assertIn("3h 18m", rendered)
        self.assertIn("switchTab", rendered)
        self.assertIn("copyActiveDraft", rendered)
        self.assertIn('rel="noopener noreferrer"', rendered)
        self.assertNotIn('<section class="notice-banner', rendered)
        self.assertNotIn("BILLING ANOMALY ALERT", rendered)

        # v1.2.0 Editorial tokens, Dark mode, Filter ribbon, Collapsible transcripts, Toast, Copy MD
        for token in (
            "--bg: #F4F1EA;",
            "--surface: #FCFBF8;",
            "--accent: #0E5A46;",
            "--signal: #9E2A22;",
            '[data-theme="dark"]',
            "--bg: #0E1110;",
            "--accent: #4AC9A5;",
            "--crest-highlight: rgba(255, 255, 255, 0.08);",
            'id="theme-toggle"',
            'id="filter-ribbon"',
            'id="wire-search"',
            'id="filter-count"',
            'id="filter-reset"',
            'id="floating-toast"',
            'id="copy-btn"',
            'id="copy-all-md-btn"',
            'id="draft-char-count"',
            'aria-expanded="false"',
            'aria-controls="tr-detail-1"',
            'aria-controls="tr-detail-2"',
            "Token &amp; Context Bloat",
            "Agent Workflow &amp; Craft",
            "MCP &amp; Tool Overhead",
            "numeric_contrast",
            "outcome_proof",
        ):
            self.assertIn(token, rendered, f"Missing expected v1.2.0 element/token: {token}")

    def test_v1_0_minimal_legacy_json_compatibility(self) -> None:
        # Legacy v1.0 JSON omits schema_version, hook_type, core_skeleton, full_transcript, pain_category, status
        legacy_bundle = {
            "topic": "Legacy V1 Topic",
            "mode": "viral",
            "generated_at": "2026-01-01 00:00 UTC",
            "billing_audit": {
                "balance_before": "$5.00 USD",
                "balance_after": "$5.00 USD",
                "total_cost_usd": "$0.0000",
                "total_calls": 2,
            },
            "viral_hooks": [
                {
                    "platform": "TikTok",
                    "title": "Stop burning tokens with this 10x trick",
                    "views": 42000,
                    "likes": 1200,
                    "duration_sec": 45,
                    "url": "https://www.tiktok.com/@demo/video/1",
                    "opening_transcript": "Stop wasting $200 a month on slow prompts.",
                    "hook_mechanism": "Legacy mechanism",
                    "run_id": "01LEGACY1",
                }
            ],
            "pain_points": [
                {
                    "subreddit": "r/mcp",
                    "title": "MCP tool definitions eat 30k tokens",
                    "excerpt": "Connected too many MCP servers.",
                    "score": 88,
                    "comments": 12,
                    "url": "https://www.reddit.com/r/mcp/comments/1/",
                }
            ],
            "drafts": {"x_post": "Legacy X", "xiaohongshu": "Legacy XHS", "douyin_3s": "Legacy DY"},
            "runs_ledger": [{"endpoint": "sft /free/tiktok/search", "runId": "01LEGACY1", "cost": "$0.0000"}],
        }
        rendered = render_editorial_html(legacy_bundle)
        self._assert_zero_xss_and_palette_invariants(rendered)
        # Fallback classifiers populated hook_type and pain_category cleanly
        self.assertIn("contrarian_myth", rendered)
        self.assertIn("MCP &amp; Tool Overhead", rendered)
        self.assertIn("Legacy V1 Topic", rendered)

    def test_xss_escaping_script_breakout_proto_pollution_redaction_and_url_neutralization(self) -> None:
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

        # Build synthetic secret & home path dynamically so test source itself contains zero literals
        fake_monid = "monid" + "_" + "hostileSecret123456"
        fake_path = "/" + "Users" + "/victim_hostile/private/key.env"

        payload = {
            "topic": '<script>alert("topic")</script></script><script>window.__XSS_PWNED__=1</script>',
            "mode": "viral",
            "generated_at": "2026-12-31 UTC <!--comment-->\u2028\u2029",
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
                    "opening_transcript": "<svg/onload=alert(3)></script><script>window.__XSS_PWNED__=2</script>",
                    "core_skeleton": "<!-- <script>bad()</script> -->\u2028line2",
                    "full_transcript": f"Leaked {fake_monid} at {fake_path} </script>",
                    "hook_type": "__proto__",
                    "hook_mechanism": "<b>mech</b>",
                    "run_id": "01XSS",
                }
            ],
            "pain_points": [
                {
                    "subreddit": "constructor",
                    "pain_category": "__proto__",
                    "title": "<script>evil()</script>",
                    "excerpt": "<iframe src=javascript:alert(1)>",
                    "score": "not-a-number",
                    "comments": None,
                    "url": "data:text/html,<script>alert(9)</script>",
                }
            ],
            "drafts": {
                "x_post": "</script><script>draft()</script>",
                "xiaohongshu": "<img onerror=x>",
                "douyin_3s": f"safe text {fake_monid}",
            },
            "runs_ledger": [{"endpoint": "sft /free/tiktok/search", "runId": "01XSS", "cost": "$0.0000"}],
            "warnings": [f'<script>warn()</script> {fake_monid} {fake_path}'],
        }
        html_out = render_editorial_html(payload)
        self._assert_zero_xss_and_palette_invariants(html_out)

        # No unescaped executable tags, breakout sequences, dangerous href schemes, or leaked secrets/paths
        for forbidden in (
            '<script>alert("topic")</script>',
            "<script>window.__XSS_PWNED__=1</script>",
            "<img src=x onerror=alert(1)>",
            "<svg/onload=alert(3)>",
            "<script>evil()</script>",
            "<script>draft()</script>",
            "<script>warn()</script>",
            fake_monid,
            "victim_hostile",
        ):
            self.assertNotIn(forbidden, html_out)
        self.assertNotIn('href="javascript:', html_out.lower())
        self.assertNotIn('href="data:', html_out.lower())
        self.assertNotIn('href="vbscript:', html_out.lower())
        # Neutralized '#' anchor omits target="_blank"
        self.assertNotIn('href="#" target="_blank"', html_out)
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
        self._assert_zero_xss_and_palette_invariants(empty_html)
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
        self._assert_zero_xss_and_palette_invariants(truth_html)
        self.assertIn('id="truth-panel"', truth_html)
        self.assertIn("红蓝交叉打假矩阵", truth_html)
        self.assertIn("Fast inline edits", truth_html)
        self.assertIn("Rate limits spike at peak hours", truth_html)
        self.assertNotIn('href="javascript:', truth_html.lower())

        # 3. /hunt MVP Opportunity table with responsive stacked-card data-label attributes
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
        self._assert_zero_xss_and_palette_invariants(hunt_html)
        self.assertIn('id="hunt-panel"', hunt_html)
        self.assertIn("海外高付费意愿买单信号立项表", hunt_html)
        self.assertIn("高付费意愿", hunt_html)
        self.assertIn("Build a lightweight local CLI", hunt_html)
        self.assertIn('data-label="轻量 MVP 切入建议"', hunt_html)

    def test_classify_pain_category_taxonomy(self) -> None:
        self.assertEqual(
            classify_pain_category(
                "I went through 8 weeks of my Claude Code logs. 97.6% of the tokens were re-reading chat.",
                "token consumption",
                "r/ClaudeAI",
            ),
            "Token & Context Bloat",
        )
        self.assertEqual(
            classify_pain_category(
                "Claude is helping me build a game. Sharing my workflow.",
                "Building a turn-based tactical game with Blender",
                "r/ClaudeAI",
            ),
            "Agent Workflow & Craft",
        )
        self.assertEqual(
            classify_pain_category(
                "How do you stop Claude Code from burning 30k tokens on MCP tool definitions?",
                "Connected 6 MCP servers",
                "r/mcp",
            ),
            "MCP & Tool Overhead",
        )
        self.assertEqual(
            classify_pain_category("Too expensive subscription", "Would pay for a cheaper option", "r/SaaS"),
            "Pricing & Billing Friction",
        )
        self.assertEqual(
            classify_pain_category("App crashes on launch", "Constant bug and freeze", "r/software"),
            "Reliability & Bug Friction",
        )
        self.assertEqual(
            classify_pain_category("General discussion thread", "What do folks think?", "r/misc"),
            "Community Friction",
        )

    def test_v12_audit_p1_url_secret_redaction_ipv6_crash_and_mode_filter_linkages(self) -> None:
        # 1. Logic P1-1: Secret & home-path leaks inside URLs fail closed to "#"
        fake_monid = "monid" + "_" + "secret_test_1234567890"
        fake_sk = "sk" + "-" + "secret_test_abcdef123456"
        fake_mac = "/" + "Users" + "/exampleuser/secret"
        fake_linux = "/" + "home" + "/exampleuser/secret"
        secret_urls = [
            f"https://example.com/watch?k={fake_monid}&p={fake_mac}",
            f"https://reddit.com{fake_mac}",
            f"https://example.com/api?key={fake_sk}",
            f"https://example.com/path?p=%2FUsers%2Fexampleuser%2Fsecret",
            f"https://example.com{fake_linux}",
            "https://example.com/cb?api_key=abcdef1234567890",
        ]
        for bad_u in secret_urls:
            self.assertEqual(sanitize_url(bad_u), "#", f"Secret/path URL must fail closed: {bad_u!r}")

        # 2. Logic P1-2: Malformed bracketed IPv6 & invalid port URLs never crash urlparse()
        malformed_urls = [
            "https://[invalid-ipv6",
            "https://[::1",
            "https://a]b/c",
            "https://example.com:99999/out-of-range",
            "https://example.com:notaport/bad",
        ]
        for bad_ipv6 in malformed_urls:
            self.assertEqual(sanitize_url(bad_ipv6), "#", f"Malformed URL must return '#' safely: {bad_ipv6!r}")

        # End-to-end render with secret + malformed IPv6 URLs across all slots never crashes or leaks
        hostile_url_bundle = {
            "topic": "URL Audit",
            "mode": "truth",
            "billing_audit": {"total_cost_usd": "$0.0000", "total_calls": 2},
            "viral_hooks": [
                {
                    "platform": "YouTube",
                    "title": "Course with $4 million proof",
                    "views": 100000,
                    "likes": 1000,
                    "duration_sec": 3600,
                    "url": f"https://example.com/watch?k={fake_monid}&p={fake_mac}",
                    "opening_transcript": "I built a $4 million business using this full course.",
                    "hook_type": "outcome_proof",
                    "hook_mechanism": "Proof",
                    "run_id": "01AUDIT1",
                }
            ],
            "pain_points": [
                {
                    "subreddit": "r/cursor",
                    "title": "Broken quota",
                    "excerpt": "Rate limit hits fast",
                    "score": 50,
                    "comments": 10,
                    "url": "https://[invalid-ipv6",
                }
            ],
            "mode_insights": {
                "truth_matrix": {
                    "blue_claims": [
                        {
                            "claim": "Course proof claim",
                            "source_title": "Course with $4 million proof",
                            "source_url": f"https://example.com/watch?k={fake_monid}",
                            "author": "Creator",
                            "views": 100000,
                            # Intentionally omit hook_type to verify fallback propagation by title/classifier
                        }
                    ],
                    "red_friction": [
                        {
                            "friction": "Comment-only unique friction token ZZZ_UNIQUE_RED",
                            "source_title": "Comment thread",
                            "source_url": "https://[::1",
                            "subreddit": "Reddit Comment",
                            "score": 19,
                        }
                    ],
                    "verdict_summary": "Balanced verdict",
                }
            },
            "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
            "runs_ledger": [],
        }
        rendered_truth = render_editorial_html(hostile_url_bundle)
        self._assert_zero_xss_and_palette_invariants(rendered_truth)
        self.assertNotIn(fake_monid, rendered_truth)
        self.assertNotIn("exampleuser", rendered_truth)
        self.assertNotIn("[invalid-ipv6", rendered_truth)

        # 3. UX P1-2 + Logic P1-3: Truth blue_claims hook_type populated & filter logic wired
        island_truth = json.loads(_extract_data_island(rendered_truth))
        self.assertEqual(island_truth["truth_matrix"]["blue_claims"][0]["hook_type"], "outcome_proof")
        self.assertIn("b.hook_type !== state.hookType", rendered_truth)
        # Initial count includes hooks + pains + truth_matrix cards (1 + 1 + 1 + 1 = 4)
        self.assertIn("4 / 4 signals", rendered_truth)

        # 4. UX P1-1 + UX P1-3 + Logic P2-2: /hunt opportunity pain_category, filter linkage, and >=32/36px tap target
        hunt_bundle = {
            "topic": "Invoice CLI",
            "mode": "hunt",
            "billing_audit": {"total_cost_usd": "$0.0000", "total_calls": 3},
            "viral_hooks": [],
            "pain_points": [
                {
                    "subreddit": "r/SideProject",
                    "pain_category": "Pricing & Billing Friction",
                    "title": "Subscription too expensive",
                    "excerpt": "Paying $99/mo just for CSV export",
                    "score": 88,
                    "comments": 14,
                    "url": "https://reddit.com/r/SideProject/comments/10",
                }
            ],
            "mode_insights": {
                "opportunities": [
                    {
                        "pain_quote": "Manual workflow takes 3 hours every day",
                        "source_url": "https://reddit.com/r/SideProject/comments/11",
                        "platform": "Reddit (r/SideProject)",
                        "signal_strength": "高频手动痛点",
                        "existing_flaw": "Too manual",
                        "mvp_angle": "CLI automation",
                        # Omit pain_category & subreddit to verify fallback inference in renderer
                    }
                ]
            },
            "drafts": {"x_post": "X", "xiaohongshu": "XHS", "douyin_3s": "DY"},
            "runs_ledger": [],
        }
        rendered_hunt = render_editorial_html(hunt_bundle)
        self._assert_zero_xss_and_palette_invariants(rendered_hunt)
        island_hunt = json.loads(_extract_data_island(rendered_hunt))
        self.assertEqual(island_hunt["opportunities"][0]["pain_category"], "Agent Workflow & Craft")
        self.assertEqual(island_hunt["opportunities"][0]["subreddit"], "r/SideProject")
        self.assertIn("o.pain_category !== state.category", rendered_hunt)
        self.assertIn("min-height: 32px;", rendered_hunt)
        self.assertIn("min-height: 36px;", rendered_hunt)


if __name__ == "__main__":
    unittest.main()
