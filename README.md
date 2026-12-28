![OmniViral Radar Cover](cover.png)

# OmniViral Radar · 全网爆款钩子与痛点情报雷达 Skill

> **给 Claude Code / Cursor / Codex 装上一台物理锁死 `$0.00` 的全球爆款逐字稿拆解与社区痛点雷达——1 分钟免费吞完 3 小时英文长课与百万播短视频前 3 秒钩子，直出 X、小红书、抖音三端爆款施工单与本地高定 HTML 看板。**

- **物理防误扣费硬锁（`Zero-Cost Hard Lock`）**：[`SKILL.md`](SKILL.md) 与 [`scripts/omniviral_cli.py`](scripts/omniviral_cli.py) 代码级白名单锁死，默认**仅允许调用 Monid 免费开放的 Reddit、TikTok、YouTube 接口（含视频语音逐字稿转写 `transcript`，单次全部 `$0.00`，无订阅月费）**，彻底消除小白“怕 Agent 抽风乱扣钱”的焦虑。
- **买一送二 · 三大高频模式开箱即用**：
  1. **`/viral <赛道词>`（爆款钩子雷达）**：秒抽海外百万播视频前 3~8 秒原声钩子 + Reddit 热议痛点 → 一键降维改写为 **X 深度推文、小红书封面首屏、抖音 3s 口播**；
  2. **`/truth <新工具/模型>`（红蓝交叉打假）**：30 秒吞完几小时全英文 YouTube 评测逐字稿 × Reddit 真实老哥翻车吐槽同屏验真；
  3. **`/hunt <品类词>`（0 元需求掘金）**：跨扫 Reddit 求助帖与视频评论区里的老外买单信号，直出空白产品立项表。
- **中外全平台无缝扩展（同 Key 按需几厘钱）**：无需自己搭爬虫、无需维护易封号的 Cookie——同一个 Monid 账号下按需开启 `--pro`（强制先报价确认后调用），几厘钱直连 **X 高级搜索（`$0.0004/次`）、抖音低粉爆款榜与逐字稿（`$0.0005~$0.0008/次`）、小红书 20 篇高赞笔记（`$0.0055/次`）、B站与微信公众号**。

---

## 真机实测战果（连跑 10 次跨平台接口 · 账单 `$0.0000`）

2026-12-27 实测扫盘 `Claude Code` 赛道（跑前余额 **`$5.00 USD`** → 跑后余额 **`$5.00 USD`**，净花费 **`$0.0000`**）：
- **TikTok `2,235,748` 播放爆款秒抽逐字稿**：精准扒出 `@whatif.sim` 前 5 秒极端反差开口钩子（*“Uh, Claude, my last video got 6 views. 6. This one got 2.6 million...”*）；
- **YouTube `650,509` 播放、`3 小时 18 分`全英文大课 8.4 秒吞完**：免下载音频免跑 Whisper，直接抽回完整课程逐字稿与高赞评论；
- **Reddit 硬核痛点数据直出**：抓出开发者分析 8 周日志的真实暴击帖——**`97.6%` 的 Token 全花在重读聊天历史，仅 `0.36%` 在写代码**，以及乱挂 6 个 MCP 开局白烧 `30k` Token。

![OmniViral Radar 本地高定 HTML 情报看板实拍](assets/dashboard_preview.png)

---

## 1 分钟保姆级上手（零绑卡 `$0.00` 跑通）

### 第 1 步 · 激活免费社媒数据底座（仅首次）

1. 打开 **[https://monid.ai?fpr=yi-c1be53](https://monid.ai?fpr=yi-c1be53)** 免费注册并生成一把 API Key（`Reddit / TikTok / YouTube` 免费接口列表见 [monid.ai/tools/sft](https://monid.ai/tools/sft)，免月租订阅）；
2. 在 Claude Code / Cursor / Codex / Antigravity 里直接发送官方安装口令：

```text
set up https://monid.ai/SKILL.md
```

并在终端绑定你的免费 Key：`monid keys add -l main`。

### 第 2 步 · 安装本开源雷达 Skill

```bash
npx skills add ayi-ai/omniviral-radar
```

或者直接克隆到你的 `.agents/skills/` / `~/.claude/skills/` 目录：

```bash
git clone https://github.com/ayi-ai/omniviral-radar.git ~/.agents/skills/omniviral-radar
```

### 第 3 步 · 一句话开跑（或命令行直出 HTML 看板）

- **在 Agent 对话框里直接喊**（更多复制即用口令见 [`prompts/quickstart_prompts.md`](prompts/quickstart_prompts.md)）：
  > `用 omniviral-radar 免费扫一轮 AI Agent 赛道最近最火的 YouTube/TikTok 视频逐字稿钩子和 Reddit 痛点，帮我生成本地 HTML 看板和 X/小红书/抖音三端改写稿`
- **或在终端一行命令直出交互看板**：

```bash
python3 scripts/omniviral_cli.py sweep --topic "Claude Code" --mode viral --out ./omniviral_output --open
```

---

## 双档位全网架构与透明边界

![OmniViral 双档位防扣费架构图](assets/architecture.png)

| 档位 | 覆盖平台与能力 | 费用与额度边界 | 防扣费保护机制 |
| :--- | :--- | :--- | :--- |
| **默认 `$0.00` 免费档**<br>(`Zero-Cost Hard Lock`) | **Reddit · TikTok · YouTube**<br>搜索、帖子、评论、**视频口播逐字稿 (`transcript`)** | **`$0.00 / 次`**<br>工作区共享 `50次/小时 · 200次/天` | Python 与 Skill 双重 17 接口白名单硬锁，物理拦截一切非 `$0` 接口 |
| **可选 `--pro` 全网档**<br>*(同 Key [monid.ai](https://monid.ai?fpr=yi-c1be53) / [monid.ai/tools](https://monid.ai/tools) 5,200+ 接口按次付费)* | **X** 高级搜索 · **抖音**低粉爆款榜与逐字稿 · **小红书**高赞笔记 · **B站 / 公众号** | `$0.0004 ~ $0.008 / 次`<br>*(无月租订阅，按次几厘钱)* | 默认关闭；开启后强制先 `monid inspect` 报价，本人确认才执行 |

> **诚实边界说明**：免费 `$0.00` 额度仅限 **Reddit、TikTok、YouTube** 公开内容（私密或已删帖返回 `404` 同样不计费）。日常个人选题拆解 `200次/天` 绰绰有余。

---

## 目录结构

```text
omniviral-radar/
├── SKILL.md                                  # 核心开源 Skill 规范（含 $0 白名单锁与三模式 SOP）
├── scripts/
│   └── omniviral_cli.py                      # 零依赖采集 CLI + 本地高定 HTML 情报看板编译器
├── prompts/
│   └── quickstart_prompts.md                 # 零代码小白复制即用三模式口令集
├── examples/
│   ├── claude_code_live_demo.json            # 2026-12-27 10 次调用 $0.0000 真实跑测数据包
│   └── claude_code_live_report.html          # 生成的单文件交互式情报看板样板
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
