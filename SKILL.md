---
name: omniviral-radar
description: Zero-cost global viral hook & pain-point intelligence radar powered by Monid Free Social API (Reddit, TikTok, YouTube at $0.00/call), with optional pay-per-call expansion for X, Douyin low-fan viral boards, Xiaohongshu, Bilibili, and WeChat OA. Extracts video spoken transcripts & raw community pain points, persists local SQLite incremental dedup & trend deltas, and compiles ready-to-shoot drafts for X, Xiaohongshu, and Douyin plus a local Zero-XSS editorial HTML dashboard.
metadata:
  version: "1.3.0"
  author: "AYi (@AYi_AInotes)"
  license: "MIT"
---

# OmniViral Radar `v1.3.0` · 全网爆款钩子与痛点情报雷达 Skill

把你的 Coding Agent（Claude Code / Cursor / Codex / Antigravity）变成一台**物理防误扣费、支持本地 SQLite 增量去重与零密钥离线试跑的全网爆款拆解与痛点掘金雷达**。

- **零密钥 30 秒离线 Demo**：`python3 scripts/omniviral_cli.py demo --open`（或 `sweep --demo`）无需 API Key、无需联网，直接跑通 2 轮真实增量扫盘，体验 `CACHE_HIT` 省额度、互动增量 `+Δ`、Markdown 趋势导出与高定 HTML 看板。
- **默认 `$0.00` 永久免费档（`Zero-Cost Hard Lock`）**：闭包隔离白名单 + Pre-Exec `argv` 闸门物理锁死，仅调用 Monid `Simple Free Tools (sft)` 下的 **17 个 Reddit、TikTok、YouTube 免费接口**（含视频语音逐字稿转写 `transcript`，全程 **`$0.00/次`**，无订阅月费，工作区共享额度 `50次/小时 · 200次/天`）。
- **本地 SQLite 增量去重与趋势追踪**：默认写入 `<out>/omniviral_cache.sqlite`（WAL 模式、规范化 URL `canonical_item_id`、默认 `168h` TTL），同一视频/帖子二次扫盘自动命中 `CACHE_HIT` 跳过重复 API 调用，记录 `NEW` / `UPDATED` / `CACHED` 与 `views_delta`/`score_delta`，并支持 `history` 一键导出 JSON / CSV / Markdown。
- **三端本土化降维直出 + Zero-XSS 看板**：抓回海外一手百万播前 3 秒钩子与社区痛点后，自动清洗翻译腔，直出 **X 推文、小红书封面首屏、抖音前 3 秒黄金口播** 三端中文施工单，生成单文件纯安全 DOM 本地 HTML 看板 v2。
- **可选同 Key 全网 Pro 扩展档（默认关闭）**：当且仅当用户显式要求原生抓取 **X (Twitter)、抖音低粉爆款榜/抖音逐字稿、小红书爆款笔记、B站或微信公众号** 时，先调用 `monid inspect` 展示精确单价，经用户显式 `--confirm-paid` 且未超 `--max-cost-usd` 上限后才按次调用。

---

## Step 0 · 离线体验或在线环境自检

### 方式 A：零密钥离线试跑（无需安装 `monid`、无需网络）

```bash
python3 scripts/omniviral_cli.py demo --out ./omniviral_demo --mode viral --open
# 或通过 sweep --demo 试跑 /truth、/hunt：
python3 scripts/omniviral_cli.py sweep --demo --mode truth --open
```

### 方式 B：在线 `$0.00` 扫盘前环境体检

执行任何在线雷达任务前，先检查本机 `monid` CLI 与凭证状态：

```bash
NO_COLOR=1 monid whoami
# 或直接运行内置体检命令：
python3 scripts/omniviral_cli.py doctor
```

- 若提示未安装 `monid`：先引导用户运行官方接入指令 `set up https://monid.ai/SKILL.md`（或 `npm install -g @monid-ai/cli@latest`）。
- 若提示 `No active API key`：引导用户前往 **https://monid.ai?fpr=yi-c1be53** 免费注册并获取 API Key（免月租订阅），运行 `monid keys add -l main` 粘贴激活。

---

## Module 1 · `$0.00` 物理白名单防扣费硬锁（Zero-Cost Hard Lock）

**默认模式下，严禁调用以下 17 个 `sft` `$0/call` 以外的任何接口（物理杜绝扣费焦虑）：**

| 平台 | 允许调用的 `$0.00` 免费 Endpoint（Provider 固定 `-p sft`，参数均传 `-i '<JSON>'`） | 核心用途 |
| :--- | :--- | :--- |
| **YouTube** | `/free/youtube/search` · `/free/youtube/video` · `/free/youtube/transcript` · `/free/youtube/comments` · `/free/youtube/channel` · `/free/youtube/channel-videos` | 搜高播长/短视频、频道列表、**秒抽完整口播逐字稿**、抓观众高赞追问 |
| **TikTok** | `/free/tiktok/search` · `/free/tiktok/profile` · `/free/tiktok/videos` · `/free/tiktok/video` · `/free/tiktok/transcript` · `/free/tiktok/comments` | 搜 `most-liked` 爆款短视频、**抽带毫秒时间戳的前 3 秒原声钩子**、抓评论区反馈 |
| **Reddit** | `/free/reddit/search` · `/free/reddit/subreddit-posts` · `/free/reddit/post` · `/free/reddit/comments` · `/free/reddit/user` | 搜 `top` / `comments` 真实社区吐槽、子版块热帖与硬核实测避坑 |

> **合规与事实边界**：免费 `$0.00` 社媒接口**仅限 Reddit、TikTok、YouTube**。向用户汇报时绝不可声称 X/Twitter 或国内社媒平台免费；若遇删帖或无效链接返回 `404`，平台计费仍为 `$0.00`，自动跳至下一条候选即可。

---

## Module 2 · 三大高频实战模式（输入一句话即自动闭环）

用户可用自然语言或以下 3 个斜杠指令触发（优先直接运行本仓库配套脚本 `python3 scripts/omniviral_cli.py sweep --topic "<关键词>" --mode <viral|truth|hunt> --out ./omniviral_output` 自动拉数、写入 SQLite 增量去重库并直出 HTML 看板）：

### 1. `/viral <赛道关键词>` —— 全球百万播钩子拆解 & 三端爆款施工单（默认主打）
1. **并发抓一手源 + 本地缓存复用**：
   - 调 `/free/tiktok/search`（`sortBy: "most-liked"`, `limit: 6`）与 `/free/youtube/search`（`limit: 6`）锁定最高互动代表作；
   - 对 Top 1~2 条视频先查 SQLite 新鲜缓存，未命中才调 `/free/tiktok/transcript` 与 `/free/youtube/transcript`，提取**前 3~8 秒原声开口钩子**与中段核心骨架；命中则记为 `CACHE_HIT`（`$0.0000`）节省调用额度；
   - 调 `/free/reddit/search`（`sort: "top"`, `postedWithin: "this-month"`）抓取该赛道最高共鸣的真实痛点数字。
2. **拆骨不抄皮 + 三端改写直出**：
   - 提炼原片钩子底层机制（如：`极端悬殊数字反差`、`反常识成本坍缩`、`真实日志踩坑暴击`）；
   - 一键输出 **① X 深度干货主推首屏双响炮 + 骨架**、**② 小红书高点击封面大字 + 首屏痛点**、**③ 抖音/视频号前 3 秒零废话黄金口播稿**（彻底清除 AI 腔套话）。

### 2. `/truth <工具名 / 新模型 / 热门项目>` —— 英文长视频秒吞 & Reddit 红蓝交叉打假
1. **蓝方（博主怎么吹）**：调 `/free/youtube/search` + `/free/youtube/transcript`（自动复用 SQLite 新鲜逐字稿缓存）秒读 2~3 条高播评测长视频逐字稿，提取核心卖点与实操技巧。
2. **红方（真实用户怎么骂）**：调 `/free/reddit/search` + `/free/reddit/comments`（自动复用 SQLite 新鲜评论缓存）抓真实用户踩坑数据与翻车边界。
3. **一页纸决策结论**：同屏并列「核心真香点 vs 真实暗坑边界 vs 适用人群建议」。

### 3. `/hunt <品类 / 副业方向>` —— `$0` 海外高付费意愿买单信号掘金
1. 组合检索词（如 `"willing to pay"`、`"any tool"`、`"manual workflow"`、`"alternative"`）扫描 `/free/reddit/search` 与 `/free/youtube/comments`、`/free/tiktok/comments`（跳过视频逐字稿，评论支持 SQLite 缓存复用）；
2. 按 **「痛点原话 + 原帖可核验链接 + 现有方案槽点 + 轻量 MVP 切入建议」** 输出立项评估表。

---

## Module 3 · SQLite 增量去重缓存与 `history` 趋势导出

`sweep` 默认自动启用 `<out>/omniviral_cache.sqlite`（WAL 模式、规范化 URL `canonical_item_id`、TTL 默认 `168` 小时）：

- `--cache-db <path>`：指定共享或自定义 SQLite 数据库路径；
- `--cache-ttl-hours <float>`：调整逐字稿与评论缓存有效期（默认 `168` 小时）；
- `--refresh-cache`：跳过已缓存逐字稿/评论强制重抓最新数据，同时仍记录本轮快照与增量；
- `--no-cache`：本轮禁用 SQLite 缓存（无状态扫盘）。

查看历史趋势、API 省额度统计并导出 JSON / CSV / Markdown：

```bash
python3 scripts/omniviral_cli.py history \
  --db ./omniviral_output/omniviral_cache.sqlite \
  --topic "Claude Code" \
  --limit 20 \
  --export-json ./trend.json \
  --export-csv ./trend.csv \
  --export-md ./trend.md
```

> 若 `--db` 指向的文件不存在，`history` 会以非零状态码（`exit 1`）干净报错，绝不自动创建空数据库文件；CSV 导出自动中和文本单元格的表格公式注入前缀（`=`, `+`, `-`, `@`, `\t`, `\r`），同时保留数值型增量列。

---

## Module 4 · 同 Key 全网 Pro 按需扩展层（X / 抖音 / 小红书 / B站 / 公众号）

仅当用户明确要求**直接抓取国内平台或 X 原生实时数据**（如传入 `--pro` 或点名“抓抖音低粉爆款 / 搜小红书对标笔记 / 查 X 高赞推文”）时启用：

1. **强制先报价后执行（Pre-Flight Quote Gate）**：默认 `--pro` 未传 `--confirm-paid` 时仅执行只读 `monid inspect` 报价（`0` 次付费 `monid run`），核实实时单价不超过 `--max-cost-usd` 预算上限并经用户明确同意后再按次调用（通常单次仅 `$0.0004 ~ $0.008`，约几厘至几分钱人民币）：
   - **X (Twitter)**：`anyapi` `/twitter.search`（支持 `min_faves:`、`since:`、`from:` 高级语法，约 `$0.0004–$0.0007/call`）
   - **抖音 (Douyin)**：`everyinfra` `/douyin/billboard_low_fan_explosion`（抖音低粉爆款榜，`$0.000806/call`）+ `/douyin/transcript`（抖音视频逐字稿，`$0.000556/call`）
   - **小红书 (Xiaohongshu)**：`everyinfra` `/xiaohongshu/search`（20 篇/页，`$0.005556/call`）+ `/xiaohongshu/note`（读全文，`$0.005556/call`）
   - **B站 / 微信公众号**：`everyinfra` `/bilibili/popular`（`$0.000806/call`）、`/wechat_oa/article_search` & `/wechat_oa/article_detail`（`$0.005556–$0.008/result`）

---

## Module 5 · 本地可视化 HTML 情报看板与发布门禁交付标准

每次执行完毕后：
1. 调用 `python3 scripts/omniviral_cli.py render-report --data <output.json> --out <report.html>` 生成单文件零外部依赖、Zero-XSS 的本地 HTML 看板 v2，并在桌面环境自动打开预览；
2. 向用户清晰汇报本次调用接口数、本地缓存命中省下的调用次数（`CACHE_HIT`）、每条结果的真实来源链接，以及跑前/跑后钱包余额差（默认免费档必须显示 **`$0.0000`**）；
3. 仓库发布前运行 `python3 scripts/validate_repo.py` 一键通过 7 项结构、安全与离线全流程门禁。
