# 一键直发 Agent 口令集（v1.3.0 · Claude Code / Cursor / Codex / Antigravity 通用）

## Step 0 · 零密钥 30 秒离线体验（无需注册 API Key、无需联网）

想先看本地高定 HTML 看板、SQLite 跨轮去重（`NEW` / `UPDATED · 2×` / `CACHED · 2×`）与 `CACHE_HIT` 省额度效果，直接发给你的 Agent 或在终端执行：

```bash
python3 scripts/omniviral_cli.py demo --out ./omniviral_demo --mode viral --open
```

或自然语言指令：

```text
用 omniviral-radar 跑一次完全离线的 demo（python3 scripts/omniviral_cli.py demo --mode viral --open），
跑完后带我看生成的 report.html、SQLite 缓存省下了几次调用，以及 history_trend.md 里的互动增量变化。
```

---

## Step 1 · 一句话装好底层 `$0.00` 免费社媒网关（在线扫盘仅首次）

去 **https://monid.ai?fpr=yi-c1be53** 免费领一把免订阅 API Key，直接发给你的 Agent：

```text
set up https://monid.ai/SKILL.md
```

绑定 Key 后运行体检确认就绪：`python3 scripts/omniviral_cli.py doctor`。

---

## Step 2 · 三大 `$0.00` 零成本高频指令（直接复制替换括号关键词）

### 1. `/viral` 拆海外百万播前 3 秒钩子 + 直出 X / 小红书 / 抖音三端施工单

```text
启用 omniviral-radar（严格开启 $0.00 Zero-Cost Hard Lock，只允许调用 sft 下的 Reddit、TikTok、YouTube 免费接口，默认开启本地 SQLite 增量去重）：
帮我扫一轮【Claude Code】最近最火的 YouTube 与 TikTok 视频，免费抽取 Top 爆款的原声口播逐字稿（重点拆前 3-8 秒开口钩子结构），再去 Reddit 抓高赞真实痛点数字；
最后帮我生成本地 HTML 情报看板，并直出适配 X 推文、小红书图文首屏、抖音前 3 秒口播的三套去 AI 味中文改写稿，汇报缓存命中次数与跑前跑后余额差。
```

### 2. `/truth` 秒吞几小时英文评测长视频 + Reddit 红蓝交叉打假

```text
启用 omniviral-radar（严格锁死 $0.00 sft 免费接口，复用本地 SQLite 新鲜缓存）：
没空看英文长视频，帮我拉取 YouTube 上关于【Cursor vs Claude Code】播放最高的 3 条实测视频逐字稿提炼核心卖点，同时去 Reddit 搜真实用户的翻车吐槽与高赞评论做红蓝交叉打假，出一页不吹不黑的避坑看板。
```

### 3. `/hunt` 0 元挖掘海外老外急着掏钱的买单痛点

```text
启用 omniviral-radar（严格锁死 $0.00 sft 免费接口）：
去 Reddit 创业/效率社区和 YouTube/TikTok 工具视频评论区，帮我扫最近 30 天关于【PDF / 简历 / 视频字幕】领域老外抱怨手动太慢或求推荐付费替代品的真实原话，按「痛点原话 + 原帖链接 + 轻量工具切入方向」整理成立项看板。
```

---

## Step 3 · 跨周趋势追踪与历史数据导出（SQLite `history`）

对同一赛道连续扫盘 2 次及以上后，一键复盘哪些爆款还在飙升、本地缓存省下了多少免费调用额度：

```text
对 ./omniviral_output/omniviral_cache.sqlite 执行 omniviral-radar 的 history 查询，
按【Claude Code】导出 JSON、CSV 和 Markdown 趋势简报，重点挑出互动增量（views_delta / score_delta）最高的 3 条信号和本轮新出现的痛点。
```

对应终端命令：

```bash
python3 scripts/omniviral_cli.py history \
  --db ./omniviral_output/omniviral_cache.sqlite \
  --topic "Claude Code" \
  --export-json ./trend.json \
  --export-csv ./trend.csv \
  --export-md ./trend.md
```

---

## Step 4 · 同 Key 按需解锁国内与 X 全网 Pro 模式（几厘钱按次，先报价后执行）

```text
在 omniviral-radar 的基础上开启 --pro 按需扩展（调用任何非 $0 接口前，必须先用 monid inspect 给我看单价并等我确认后再跑，预算上限 --max-cost-usd 0.02）：
帮我查一下【AI 编程】话题在抖音低粉爆款榜（everyinfra:/douyin/billboard_low_fan_explosion）和小红书高赞笔记（everyinfra:/xiaohongshu/search）上的最新爆款标题与前 3 秒逐字稿。
```
