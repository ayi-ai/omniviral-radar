![OmniViral Radar Cover](cover.png)

# OmniViral Radar `v1.3.0` · Zero-Cost Global Viral Hook & Pain-Point Intelligence Radar

> [中文](README.md) · **English** | 100% Python Stdlib · Zero External Dependencies · Zero Monthly Subscription · `$0.00` Hard-Locked

> **Turn Claude Code / Cursor / Codex / Antigravity into a physically `$0.00`-locked global viral transcript & community pain-point radar — try a full 2-pass incremental demo completely offline with zero API key, then connect a free Monid key to digest 3-hour YouTube reviews, million-view TikTok spoken hooks, and Reddit pain points into local SQLite trend deltas, 3-platform ready-to-shoot drafts, and a Zero-XSS editorial HTML dashboard.**

---

## 30-Second Zero-Key Offline Demo (Zero API Key · Zero Network)

No sign-up, no Node installation, no credentials needed. Run one command to execute **2 real `run_sweep` passes completely offline**, demonstrating genuine SQLite `CACHE_HIT` API savings, cross-run deduplication (`NEW` / `UPDATED · 2×` / `CACHED · 2×`), engagement deltas (`+Δ`), Markdown trend exports, and the interactive HTML dashboard:

```bash
python3 scripts/omniviral_cli.py demo --open
```

You can also invoke `sweep --demo` across all 3 modes (`viral`, `truth`, `hunt`) or with any custom topic:

```bash
python3 scripts/omniviral_cli.py sweep --demo --mode truth --open
python3 scripts/omniviral_cli.py demo --mode hunt --topic "PDF Invoice" --out ./omniviral_demo --open
```

Four artifacts are created immediately in `./omniviral_demo/`:
- `report.html` — standalone Editorial HTML Dashboard v2 (4-axis filter ribbon, collapsible transcripts, 3-platform one-click copy, Light/Dark theme switcher)
- `omniviral_bundle.json` — structured intelligence bundle with `cache_summary`, per-item `dedup_status`, `views_delta`/`score_delta`, and `$0.0000` billing ledger
- `omniviral_cache.sqlite` — local SQLite WAL incremental deduplication & snapshot database
- `history_trend.md` — run-over-run engagement delta & cache savings Markdown report

---

## Key Capabilities (`v1.3.0`)

- **Physical `$0.00` Zero-Cost Hard Lock**: Closure-isolated 17-endpoint allowlist in [`scripts/omniviral/guard.py`](scripts/omniviral/guard.py) + pre-exec `argv` chokepoint in [`scripts/omniviral/client.py`](scripts/omniviral/client.py) + [`SKILL.md`](SKILL.md) guardrails physically block any paid endpoint by default. Only Monid's 17 free Reddit, TikTok, and YouTube `sft` endpoints (including spoken video `transcript` extraction) can run at `$0.00/call`.
- **Three Dedicated Intelligence Modes**:
  1. **`/viral <topic>` (Viral Hook Radar)**: Parallel TikTok + YouTube top spoken opening hooks (3–8s transcripts) + Reddit top pain points → automatic hook mechanism classification + ready-to-shoot drafts for **X, Xiaohongshu, and Douyin**;
  2. **`/truth <tool / model>` (Red-vs-Blue Fact Check)**: Skips TikTok; compares 2–3 long-form YouTube review transcripts (Blue claims) against Reddit real-world failure threads & top comments (Red friction) in a single decision matrix;
  3. **`/hunt <niche>` (Zero-Cost Demand Hunter)**: Skips video transcripts; scans Reddit buying-intent threads + YouTube/TikTok video comments to produce a ranked lightweight MVP opportunity table.
- **Editorial HTML Dashboard v2 (Zero-XSS Pure Safe DOM)**:
  - **4-Axis Filter Ribbon**: Instant client-side filtering across Platform, Hook Type, Pain Category, and Keyword Search with zero external CDN dependencies;
  - **Collapsible Transcripts & 3-Platform Draft Studio**: Expand full spoken transcripts inline, copy X / Xiaohongshu / Douyin drafts in one click, or export a full Markdown brief;
  - **Newsroom Broadsheet (Light) ⇄ Midnight Wire Desk (Dark)**: Verified WCAG contrast tokens, strictly zero `innerHTML` / `eval` / inline `on*=` handlers;
  - **Incremental Cache & Trend Delta Badges**: Displays `NEW`, `UPDATED · N×`, `CACHED · N×`, `+Δ` view/upvote shifts, and calm emerald `CACHE_HIT` billing audit rows when SQLite caching is active.
- **Local SQLite Incremental Dedup Cache & `history` Trend Export**:
  - Automatically stores sweeps in `<out>/omniviral_cache.sqlite` (WAL mode, canonical URL/ID normalization via `canonical_item_id`, 168-hour default TTL);
  - Skips redundant `/free/.../transcript` and `/free/.../comments` calls on fresh hits (`CACHE_HIT`, `$0.0000`), stretching the free `200/day` quota while computing exact `views_delta`, `likes_delta`, `score_delta`, and `comments_delta`;
  - Query multi-run trends and export **JSON / CSV (spreadsheet formula-neutralized) / Markdown** via `history`.

---

## Exact 17-Endpoint `$0.00` Zero-Cost Hard Lock Table

By default, OmniViral Radar strictly locks onto these **17 `sft` `$0.00/call` endpoints** (exact set parity enforced by `scripts/validate_repo.py` against `scripts/omniviral/guard.py`):

| Platform | Count | Allowed `$0.00` Endpoints (Provider fixed to `sft`) | Primary Use |
| :--- | :---: | :--- | :--- |
| **YouTube** | 6 | `/free/youtube/search` · `/free/youtube/video` · `/free/youtube/transcript` · `/free/youtube/comments` · `/free/youtube/channel` · `/free/youtube/channel-videos` | High-view video & channel discovery, **instant spoken transcripts**, audience comments |
| **TikTok** | 6 | `/free/tiktok/search` · `/free/tiktok/profile` · `/free/tiktok/videos` · `/free/tiktok/video` · `/free/tiktok/transcript` · `/free/tiktok/comments` | `most-liked` viral clips, **first-3-second spoken hook transcripts**, comment sentiment |
| **Reddit** | 5 | `/free/reddit/search` · `/free/reddit/subreddit-posts` · `/free/reddit/post` · `/free/reddit/comments` · `/free/reddit/user` | Top community pain points, subreddit feeds, post bodies, and top comment threads |

---

## Verified Live Run Evidence (10 Cross-Platform Calls · `$0.0000` Total Spend)

Live 2026-12-27 sweep on `Claude Code` (wallet balance before: **`$5.00 USD`** → after: **`$5.00 USD`**, net spend: **`$0.0000`**):
- **TikTok `2,235,748`-view viral clip**: Extracted `@whatif.sim`'s extreme numeric contrast hook (*"Uh, Claude, my last video got 6 views. 6. This one got 2.6 million..."*);
- **YouTube `650,509`-view, `3h 18m` advanced course**: Digested full spoken transcript in 8.4 seconds with zero audio downloads or local Whisper;
- **Reddit quantitative pain points**: Surfaced an 8-week log audit showing **`97.6%` of tokens spent re-reading chat history vs `0.36%` writing code**, plus `30k` tokens burned upfront by 6 MCP servers.

![OmniViral Radar Local Editorial HTML Dashboard](assets/dashboard_preview.png)

---

## 1-Minute Live Setup (`$0.00` Monid Free Social API)

### Step 1 · Activate Free Social Data Gateway (One-Time)

1. Sign up free at **[https://monid.ai?fpr=yi-c1be53](https://monid.ai?fpr=yi-c1be53)** and generate an API key (see free endpoints at [monid.ai/tools/sft](https://monid.ai/tools/sft), zero monthly subscription);
2. Send the official setup instruction inside Claude Code / Cursor / Codex / Antigravity:

```text
set up https://monid.ai/SKILL.md
```

Then bind your free key and verify readiness:

```bash
monid keys add -l main
python3 scripts/omniviral_cli.py doctor
```

### Step 2 · Install This Open-Source Skill

```bash
npx skills add ayi-ai/omniviral-radar
```

Or clone directly into your `.agents/skills/` or `~/.claude/skills/` directory:

```bash
git clone https://github.com/ayi-ai/omniviral-radar.git ~/.agents/skills/omniviral-radar
```

### Step 3 · Run Live `$0.00` Sweeps & Export SQLite Trend History

```bash
# Live $0.00 sweep with automatic SQLite incremental dedup (<out>/omniviral_cache.sqlite)
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --mode viral --out ./omniviral_output --open

# Custom cache DB, custom TTL, forced refresh, or cache disabled
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --mode truth \
  --cache-db ./my_radar.sqlite --cache-ttl-hours 72 --refresh-cache
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --no-cache

# Inspect cross-run trends & export JSON / CSV / Markdown
python3 scripts/omniviral_cli.py history \
  --db ./omniviral_demo/omniviral_cache.sqlite \
  --topic "Claude Code" \
  --limit 20 \
  --export-json ./trend.json \
  --export-csv ./trend.csv \
  --export-md ./trend.md
```

Ready-to-paste natural language Agent prompts live in [`prompts/quickstart_prompts.md`](prompts/quickstart_prompts.md).

---

## Dual-Tier Architecture & Honest Boundaries

![OmniViral Dual-Tier Zero-Cost Architecture](assets/architecture.png)

| Tier | Platforms & Capabilities | Cost & Quota Boundaries | Spend Protection |
| :--- | :--- | :--- | :--- |
| **Default `$0.00` Free Tier**<br>(`Zero-Cost Hard Lock`) | **Reddit · TikTok · YouTube**<br>Search, posts, comments, **spoken video `transcript`** | **`$0.00 / call`**<br>Shared workspace quota `50/hr · 200/day` | Closure-isolated 17-endpoint allowlist + pre-exec `argv` chokepoint physically blocks all paid calls |
| **Opt-In `--pro` Expansion**<br>*(Same key on [monid.ai](https://monid.ai?fpr=yi-c1be53) / [monid.ai/tools](https://monid.ai/tools) pay-per-call)* | **X** advanced search · **Douyin** low-fan viral board & transcripts · **Xiaohongshu** top notes · **Bilibili / WeChat OA** | `$0.0004 – $0.008 / call`<br>*(Pay-per-call, no subscription)* | OFF by default; `--pro` without `--confirm-paid` executes read-only `monid inspect` only (0 paid runs); requires single-use HMAC approval token capped by `--max-cost-usd` |

> **Honest Scope Disclosure**: `$0.00` free endpoints cover **public Reddit, TikTok, and YouTube data only** (deleted/private 404 items also bill `$0.00`). X, Douyin, Xiaohongshu, Bilibili, and WeChat OA are paid pay-per-call endpoints that never run unless explicitly unlocked with `--pro --pro-endpoint ... --confirm-paid` within `--max-cost-usd`.

---

## Offline Verification & Structural Release Gate

Zero API keys and zero network calls required:

```bash
# 1. Fast offline self-test (17-endpoint lock + pre-exec guard + SQLite schema + Zero-XSS)
python3 scripts/omniviral_cli.py self-test

# 2. Full offline unittest suite (0 real subprocesses / 0 network calls)
python3 -m unittest discover -s tests -v

# 3. 7-gate structural release validator (hygiene / 17-endpoint parity / version parity / poisoned-monid offline CLI flows / full unittests / HTML Zero-XSS / AST stdlib-only)
python3 scripts/validate_repo.py
```

---

## Repository Structure (`v1.3.0`)

```text
omniviral-radar/
├── README.md                                 # Primary Chinese documentation
├── README_EN.md                              # English documentation (this file)
├── SKILL.md                                  # Open-source Agent Skill specification (v1.3.0)
├── scripts/
│   ├── omniviral_cli.py                      # Unified CLI (demo / sweep / history / render-report / doctor / self-test)
│   ├── validate_repo.py                      # 7-gate stdlib-only structural release validator
│   └── omniviral/
│       ├── __init__.py                       # Package exports & version (__version__ = "1.3.0")
│       ├── guard.py                          # Closure-isolated 17-endpoint $0.00 lock, pre-exec argv guard, Pro HMAC tokens & redaction
│       ├── client.py                         # Thread-safe Monid CLI wrapper (timeouts, retries, circuit breaker, billing, CACHE_HIT ledger)
│       ├── cache.py                          # Local SQLite WAL dedup cache, canonical_item_id, metric deltas & JSON/CSV/MD exporters
│       ├── modes.py                          # /viral, /truth, /hunt parallel pipelines with SQLite cache integration
│       ├── synthesis.py                      # Hook classifier, pain taxonomy, truth matrix, MVP table & cliché-free 3-platform drafts
│       ├── renderer.py                       # Zero-XSS Editorial HTML Dashboard v2 compiler (safe DOM, Light/Dark themes)
│       └── demo.py                           # Zero-network 2-pass offline demo engine (CACHE_HIT & +Δ showcase)
├── prompts/
│   └── quickstart_prompts.md                 # Copy-paste Agent prompts for offline demo, 3 modes, trends & Pro
├── examples/
│   ├── claude_code_live_demo.json            # Verified 2026-12-27 10-call $0.0000 live capture
│   └── claude_code_live_report.html          # Standalone editorial HTML dashboard example
├── tests/
│   ├── fixtures.py                           # Deterministic offline FakeMonidRunner
│   ├── test_zero_cost_lock.py                # $0.00 lock, argv bypass & Pro HMAC red-team tests
│   ├── test_client_resilience.py             # Timeouts, 429 retries, circuit breaker, redaction & cost anomaly tests
│   ├── test_modes_and_synthesis.py           # /viral, /truth, /hunt mode isolation & synthesis tests
│   ├── test_renderer_and_xss.py              # Zero-XSS, palette invariants, cache badges & backwards-compat tests
│   ├── test_cache_and_history.py             # SQLite WAL, canonical_item_id, cross-run dedup & history export tests
│   ├── test_demo_and_validator.py            # Offline demo/sweep --demo across all 3 modes & validate_repo gate tests
│   └── test_cli_integration.py               # End-to-end CLI integration & source hygiene tests
├── assets/
│   ├── dashboard_preview.png                 # Dashboard screenshot preview
│   └── architecture.png                      # Dual-tier architecture diagram
├── cover.png                                 # Repository cover artwork
└── LICENSE                                   # MIT License
```

---

## Author

- **AYi** (X: [@AYi_AInotes](https://x.com/AYi_AInotes))
- If this `$0.00` intelligence radar saves you hours every week, consider leaving a **Star ⭐**!
