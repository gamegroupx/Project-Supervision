# docs/methodology — 通用游戏研发方法论（`game-engineering-methodology` v2.0）

> 本目录是 `game-engineering-methodology` 的**唯一源**（v2.0.0）：引擎 / 平台 / 语言无关的通用游戏研发方法论 + 可执行监理门禁，不含任何具体产品的业务规则或案例。
> - Qoder 用户级 skill `~/.qoder-cn/skills/game-engineering-methodology` 软链接到本目录（AI 会话照常加载）。
> - 监理库导入：`supervision methodology import docs/methodology`（生成模板规则包 + 审计清单；`supervision demo` 也用它）——文档解析出 **26 条门禁 / 10 条红线 / 1 个检查程序**。

| 文件 | 内容 |
| --- | --- |
| `规则与脚本详解.md` | **完整清单**：26 条门禁逐条（怎么查 / 挂了怎么改）、10 条红线、3 个脚本模板的 CONFIG 与用法 |
| `SKILL.md` | 入口：核心规则、怎么用、产出物约定（带 skill frontmatter） |
| `methodology.json` | 方法论清单（id、version `2.0.0`、1 个程序 governance-gates → `scripts/governance-gates.mjs`） |
| `references/engineering-methodology.md` | 工程层（怎么造对）：立项 / 玩法与可玩空间 / 数值仿真 / 架构 / 内容管线（美术·特效·音频） / 触屏交互 / 测试 / 发布 / 用户旅程 / 12 角色评分 |
| `references/supervision-methodology.md` | 监理层（规范 + 门禁）：三道防线、五类门禁、SSOT 与所有权登记表、防重复造、架构/存档/后端/命名规范、红线 R1–R10、PR/发布门禁、监理节奏 L1–L5 |
| `references/pitfall-playbook.md` | 踩坑复盘手册：症状 → 根因 → 处置 → 固化（含新游戏 20 问） |
| `scripts/governance-gates.template.mjs` | 零依赖门禁脚本骨架（governance-gates 程序：分层 / SSOT / 反模式 / 素材尺寸 / 音频 / 可玩性 / 存档 / 埋点等 G-*） |
| `scripts/audio-qa.template.py` | 音频质检模板（G-AUDIO-QA：BGM 响度 / 循环、SFX 峰值、非静音；需要 ffmpeg） |
| `scripts/playability-bfs.template.mjs` | 可玩空间可达性校验模板（G-PLAYABLE：真实物理 BFS） |

更新方式：直接在本目录改并提交（不再维护外部副本）。
