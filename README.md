![OmniViral Radar Cover](cover.png)

# OmniViral Radar `v1.3.0` · 全网爆款钩子与痛点情报雷达 Skill

> **中文** · [English](README_EN.md) | 100% Python 标准库 · 零外部依赖 · 零订阅月费 · 物理锁死 `$0.00`

> **给 Claude Code / Cursor / Codex / Antigravity 装上一台物理锁死 `$0.00` 的全球爆款逐字稿拆解与社区痛点雷达——无需 API Key 即可一行命令离线跑通 2 轮增量 Demo；接上免费 Key 后 1 分钟免费吞完 3 小时英文长课与百万播短视频前 3 秒钩子，内置本地 SQLite 增量去重与趋势导出，直出 X / 小红书 / 抖音三端施工单与 Zero-XSS 高定 HTML 情报看板。**

---

## 30 秒零门槛试跑（零 API Key · 零网络 · 开箱体验完整 v1.3.0）

无需注册、无需安装 Node、无需配置任何密钥——克隆仓库后直接执行一行命令，离线跑完 **2 轮真实 `run_sweep` 增量扫盘**，立刻体验 `CACHE_HIT` 省额度、SQLite 跨轮去重（`NEW` / `UPDATED · 2×` / `CACHED · 2×`）、互动增量 `+Δ`、Markdown 趋势表与高定 HTML 看板：

```bash
python3 scripts/omniviral_cli.py demo --open
```

也可以直接用 `sweep --demo` 体验任意模式（`viral` / `truth` / `hunt`）或自定义赛道词：

```bash
python3 scripts/omniviral_cli.py sweep --demo --mode truth --open
python3 scripts/omniviral_cli.py demo --mode hunt --topic "PDF Invoice" --out ./omniviral_demo --open
```

运行完成后自动在 `./omniviral_demo/` 产出 4 份完整工件：
- `report.html`：单文件离线高定情报看板 v2（4 轴过滤、可折叠完整逐字稿、3 端一键复制、明暗双主题切换）
- `omniviral_bundle.json`：含 `cache_summary`、`dedup_status`、互动增量 `views_delta`/`score_delta` 与 `$0.0000` 账单审计底单
- `omniviral_cache.sqlite`：WAL 模式本地 SQLite 增量去重与历史快照库
- `history_trend.md`：跨轮次趋势增量与缓存节省统计报告

---

## 核心特性（v1.3.0）

- **物理防误扣费硬锁（`Zero-Cost Hard Lock`）**：[`SKILL.md`](SKILL.md)、[`scripts/omniviral/guard.py`](scripts/omniviral/guard.py) 与 [`scripts/omniviral/client.py`](scripts/omniviral/client.py) 闭包隔离白名单 + Pre-Exec `argv` 闸门三重物理锁死，默认**仅允许调用 Monid 免费开放的 17 个 Reddit / TikTok / YouTube 接口（含视频语音逐字稿 `transcript`，全部 `$0.00/次`，免订阅月费）**，彻底消除 Agent 误扣费焦虑。
- **三大独立实战模式（各有专属管线与面板）**：
  1. **`/viral <赛道词>`（爆款钩子雷达）**：并发拉取 TikTok + YouTube 高播视频前 3~8 秒原声逐字稿与 Reddit 高赞痛点 → 自动拆解钩子机制并降维改写为 **X 深度推文、小红书封面首屏、抖音 3s 黄金口播**；
  2. **`/truth <新工具/模型>`（红蓝交叉打假）**：跳过 TikTok，专注抓取 2~3 条高播 YouTube 评测长视频逐字稿（蓝方）× Reddit 真实吐槽帖与高赞评论（红方），同屏输出红蓝决策矩阵；
  3. **`/hunt <品类词>`（0 元需求掘金）**：跳过视频逐字稿，精准扫盘 Reddit 付费求助帖 + YouTube/TikTok 视频评论区买单信号，输出空白微产品 MVP 立项评估表。
- **Editorial HTML 看板 v2（Zero-XSS 纯安全 DOM 架构）**：
  - **4 轴实时过滤丝带**：按平台、钩子类型、痛点分类与关键词实时联动筛选，零延迟无外部 CDN 请求；
  - **可折叠完整逐字稿 + 3 端一键复制工作台**：支持单端复制（X / 小红书 / 抖音）与完整 Markdown 简报一键导出；
  - **双主题切换**：Newsroom Broadsheet（纸感晨报白）⇄ Midnight Wire Desk（午夜电讯黑），纯安全 DOM API（零 `innerHTML`、零内联 `on*=` 事件处理器）；
  - **SQLite 趋势与缓存徽标**：自动展示 `NEW` / `UPDATED · N×` / `CACHED · N×`、互动增量 `+Δ` 与静默翠绿 `CACHE_HIT` 账单状态。
- **本地 SQLite 增量去重与 `history` 趋势导出**：
  - 默认持久化至 `<out>/omniviral_cache.sqlite`（WAL 模式、规范化跨 URL 变体 `canonical_item_id`、168 小时 TTL 缓存复用）；
  - 同一视频/帖子二次扫盘自动命中本地缓存，跳过重复的 `transcript` / `comments` 接口调用（在 `200次/天` 免费额度内成倍拉高产出），自动计算 `views_delta` / `likes_delta` / `score_delta` / `comments_delta`；
  - 内置 `history` 子命令一键导出趋势 **JSON / CSV（防表格公式注入）/ Markdown**。

---

## `$0.00` 免费 17 接口物理白名单（Zero-Cost Hard Lock）

默认模式下，代码级白名单与 Pre-Exec 校验器严格锁死以下 **17 个 `sft` `$0.00/次` 免费接口**（与 `scripts/omniviral/guard.py` 严格一一对应）：

| 平台 | 数量 | 允许调用的 `$0.00` Endpoint（Provider 固定 `sft`） | 核心能力 |
| :--- | :---: | :--- | :--- |
| **YouTube** | 6 | `/free/youtube/search` · `/free/youtube/video` · `/free/youtube/transcript` · `/free/youtube/comments` · `/free/youtube/channel` · `/free/youtube/channel-videos` | 搜高播长/短视频、频道列表、**秒抽完整口播逐字稿**、抓观众高赞评论 |
| **TikTok** | 6 | `/free/tiktok/search` · `/free/tiktok/profile` · `/free/tiktok/videos` · `/free/tiktok/video` · `/free/tiktok/transcript` · `/free/tiktok/comments` | 搜 `most-liked` 爆款短视频、**抽前 3 秒原声钩子逐字稿**、抓评论区反馈 |
| **Reddit** | 5 | `/free/reddit/search` · `/free/reddit/subreddit-posts` · `/free/reddit/post` · `/free/reddit/comments` · `/free/reddit/user` | 搜 `top` 社区真实痛点、子版块热帖、帖子全文与高赞讨论 |

---

## 真机实测战果（连跑 10 次跨平台接口 · 账单 `$0.0000`）

2026-12-27 实测扫盘 `Claude Code` 赛道（跑前余额 **`$5.00 USD`** → 跑后余额 **`$5.00 USD`**，净花费 **`$0.0000`**）：
- **TikTok `2,235,748` 播放爆款秒抽逐字稿**：精准扒出 `@whatif.sim` 前 5 秒极端反差开口钩子（*“Uh, Claude, my last video got 6 views. 6. This one got 2.6 million...”*）；
- **YouTube `650,509` 播放、`3 小时 18 分`全英文大课 8.4 秒吞完**：免下载音频免跑 Whisper，直接抽回完整课程逐字稿与高赞评论；
- **Reddit 硬核痛点数据直出**：抓出开发者分析 8 周日志的真实暴击帖——**`97.6%` 的 Token 全花在重读聊天历史，仅 `0.36%` 在写代码**，以及乱挂 6 个 MCP 开局白烧 `30k` Token。

![OmniViral Radar 本地高定 HTML 情报看板实拍](assets/dashboard_preview.png)

---

## 1 分钟实战接入（在线 `$0.00` 实时扫盘）

### 第 1 步 · 激活免费社媒数据底座（仅首次）

1. 打开 **[https://monid.ai?fpr=yi-c1be53](https://monid.ai?fpr=yi-c1be53)** 免费注册并生成一把 API Key（免费接口列表见 [monid.ai/tools/sft](https://monid.ai/tools/sft)，免月租订阅）；
2. 在 Claude Code / Cursor / Codex / Antigravity 里直接发送官方安装口令：

```text
set up https://monid.ai/SKILL.md
```

并在终端绑定你的免费 Key、体检环境：

```bash
monid keys add -l main
python3 scripts/omniviral_cli.py doctor
```

### 第 2 步 · 安装本开源雷达 Skill

```bash
npx skills add ayi-ai/omniviral-radar
```

或者直接克隆到你的 `.agents/skills/` / `~/.claude/skills/` 目录：

```bash
git clone https://github.com/ayi-ai/omniviral-radar.git ~/.agents/skills/omniviral-radar
```

### 第 3 步 · 实时扫盘 + SQLite 增量去重 + 趋势历史导出

- **在 Agent 对话框里直接喊**（更多复制即用口令见 [`prompts/quickstart_prompts.md`](prompts/quickstart_prompts.md)）：
  > `用 omniviral-radar 免费扫一轮 AI Agent 赛道最近最火的 YouTube/TikTok 视频逐字稿钩子和 Reddit 痛点，帮我生成本地 HTML 看板和 X/小红书/抖音三端改写稿`
- **或在终端一键扫盘（默认开启 SQLite 168h 增量去重）**：

```bash
# 实时 $0.00 扫盘（自动读写 ./omniviral_output/omniviral_cache.sqlite）
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --mode viral --out ./omniviral_output --open

# 自定义缓存库路径 / TTL / 强制刷新 / 临时关闭缓存
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --mode truth \
  --cache-db ./my_radar.sqlite --cache-ttl-hours 72 --refresh-cache
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --no-cache

# 查跨轮趋势与缓存省额度统计，一键导出 JSON / CSV / Markdown
python3 scripts/omniviral_cli.py history \
  --db ./omniviral_demo/omniviral_cache.sqlite \
  --topic "Claude Code" \
  --limit 20 \
  --export-json ./trend.json \
  --export-csv ./trend.csv \
  --export-md ./trend.md
```

---

## 双档位全网架构与诚实边界

![OmniViral 双档位防扣费架构图](assets/architecture.png)

| 档位 | 覆盖平台与能力 | 费用与额度边界 | 防扣费保护机制 |
| :--- | :--- | :--- | :--- |
| **默认 `$0.00` 免费档**<br>(`Zero-Cost Hard Lock`) | **Reddit · TikTok · YouTube**<br>搜索、帖子、评论、**视频口播逐字稿 (`transcript`)** | **`$0.00 / 次`**<br>工作区共享 `50次/小时 · 200次/天` | 闭包隔离 17 接口白名单 + Pre-Exec `argv` 闸门，物理拦截一切非 `$0` 接口 |
| **可选 `--pro` 全网档**<br>*(同 Key [monid.ai](https://monid.ai?fpr=yi-c1be53) / [monid.ai/tools](https://monid.ai/tools) 按次付费)* | **X** 高级搜索 · **抖音**低粉爆款榜与逐字稿 · **小红书**高赞笔记 · **B站 / 公众号** | `$0.0004 ~ $0.008 / 次`<br>*(无月租订阅，按次几厘钱)* | 默认关闭；未传 `--confirm-paid` 仅跑只读 `monid inspect` 报价（0 次付费调用）；需单次有效 HMAC 确认令牌且硬控 `--max-cost-usd` 上限 |

> **诚实边界说明**：免费 `$0.00` 额度仅限 **Reddit、TikTok、YouTube** 公开内容（私密或已删帖返回 `404` 同样不计费）。X / 抖音 / 小红书 / B站 / 公众号均为按次计费接口，仅在用户显式启用 `--pro --pro-endpoint ... --confirm-paid` 且通过预算校验后才执行。

---

## 离线自检、测试套件与发布门禁

无需 API Key、无需联网，克隆仓库即可一键完成全套安全与功能校验：

```bash
# 1. 快速离线自检（17 接口白名单 + Pre-Exec 防绕过 + SQLite Schema + Zero-XSS）
python3 scripts/omniviral_cli.py self-test

# 2. 全量离线单元测试套件（0 真实子进程 / 0 网络调用）
python3 -m unittest discover -s tests -v

# 3. 7 闸门发布级结构校验器（卫生扫描 / 17 接口一致性 / 版本号一致 / 投毒 monid 离线全流程 / 单测 / HTML 零 XSS / 零第三方依赖 AST）
python3 scripts/validate_repo.py
```

---

## 目录结构（v1.3.0）

```text
omniviral-radar/
├── README.md                                 # 中文主文档（本文件）
├── README_EN.md                              # English documentation
├── SKILL.md                                  # 核心开源 Skill 规范（v1.3.0 · $0 白名单锁、三模式、SQLite 缓存与 history）
├── scripts/
│   ├── omniviral_cli.py                      # 统一 CLI 入口（demo / sweep / history / render-report / doctor / self-test）
│   ├── validate_repo.py                      # 7 闸门零依赖结构发布校验器
│   └── omniviral/
│       ├── __init__.py                       # 包导出与版本号 (__version__ = "1.3.0")
│       ├── guard.py                          # 闭包隔离 17 接口 $0.00 硬锁、Pre-Exec argv 闸门、Pro HMAC 审批与脱敏
│       ├── client.py                         # 线程安全 Monid CLI 客户端（超时/重试/熔断/真实计费/CACHE_HIT 记账）
│       ├── cache.py                          # 本地 SQLite WAL 增量去重、canonical_item_id、互动增量与 JSON/CSV/MD 导出
│       ├── modes.py                          # /viral、/truth、/hunt 三模式并发管线与缓存集成
│       ├── synthesis.py                      # 钩子机制分类器、痛点分类、红蓝矩阵/MVP 立项与去 AI 腔三端改写
│       ├── renderer.py                       # Zero-XSS Editorial HTML 情报看板 v2 编译器（纯安全 DOM、明暗双主题）
│       └── demo.py                           # 零网络 2 轮离线 Demo 引擎（展示 CACHE_HIT 与互动增量 +Δ）
├── prompts/
│   └── quickstart_prompts.md                 # 零代码小白复制即用 Agent 口令集（含离线 Demo 与趋势复盘）
├── examples/
│   ├── claude_code_live_demo.json            # 2026-12-27 10 次调用 $0.0000 真实跑测数据包
│   └── claude_code_live_report.html          # 生成的单文件交互式情报看板样板
├── tests/
│   ├── fixtures.py                           # 确定性离线模拟器（FakeMonidRunner）
│   ├── test_zero_cost_lock.py                # $0.00 硬锁、argv 防绕过与 Pro 令牌红队测试
│   ├── test_client_resilience.py             # 超时、429 重试、配额熔断、脱敏与计费异常测试
│   ├── test_modes_and_synthesis.py           # /viral、/truth、/hunt 模式隔离与合成测试
│   ├── test_renderer_and_xss.py              # Zero-XSS、色板规范、缓存徽标与兼容性测试
│   ├── test_cache_and_history.py             # SQLite WAL、canonical_item_id、跨轮去重与 history 导出测试
│   ├── test_demo_and_validator.py            # 离线 demo/sweep --demo 三模式与 validate_repo 7 闸门测试
│   └── test_cli_integration.py               # 端到端 CLI 集成与源码卫生测试
├── assets/
│   ├── dashboard_preview.png                 # 看板实拍预览
│   └── architecture.png                      # 双档位架构图
├── cover.png                                 # 仓库主视觉
└── LICENSE                                   # MIT License
```

---

## 作者

- **阿绎**（X: [@AYi_AInotes](https://x.com/AYi_AInotes)）
- 觉得这套 `$0.00` 爆款雷达省时间的话，欢迎点个 **Star ⭐** 支持持续迭代！
