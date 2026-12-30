# Project Supervision（`supervision`）

**本地监理工作台** —— 把「工程 / 监理方法论」变成可执行的门禁：给任意本地项目登记后，用规则包 / 方法论模板声明「审什么、怎么审、什么级别」，AI 每改完一次文件**自动检查**、拦截问题回传给 AI 修，发布前用「发布前验收」（gate）把关——不通过不放行。

本地单机运行（Python 3.10+，**仅标准库**，不依赖 git、不要服务器）。三种用法：**localhost 网页看板** · **CLI `supervision`** · **MCP**（给 AI 编程助手直接调用）。

[![状态页](docs/screenshots/home.png)](docs/OPERATIONS.md)

[配置项目](docs/CONFIGURE.md) · [操作手册](docs/OPERATIONS.md) · [架构说明](docs/ARCHITECTURE.md) · [MCP 接入](docs/mcp.md) · [Rulepack 规范](docs/rulepack-spec.md) · [方法论库](docs/methodology/) · [参与贡献](CONTRIBUTING.md) · [治理与发布](GOVERNANCE.md)

---

## 它解决什么问题

用 AI 写代码时，「规范写在了文档里」和「代码真的守规矩」之间缺一层：

- 没人记得每次改完去跑检查脚本；
- 检查发现问题，AI 不知道、也不一定修；
- 发布前「应该没问题吧」——没有可核对的出口。

Project Supervision 补的就是这一层：**写时自动查 → 按「怎么改」修到清零 → 出口验收才放行**。规则来自可导入的**规则包**与**方法论**（仓库自带通用方法论，见下），平台本身领域中立、不假设语言或项目类型。

## 核心概念：方法论 → 规则 → 规则包 → 项目

- **规则** = 最小单元（查文件、查内容、跑命令 / 脚本）。同一条规则可被多个规则包**引用复用**（`ref`，不复制定义）。
- **规则包** = 把若干规则打成一包，是**唯一绑到项目上的单位**。分两级：
  - **通用级**（`scope: generic`，缺省）：任何项目都能绑；
  - **项目级**（`scope: project` + `project: <项目 id>`）：只属于那个项目——查的是它自己的文档 / 脚本 / 命令；别的项目不能绑定、不能引用，组合包引用它也会继承归属。
- **组合规则包**：从已有规则里挑出来打成一包（引用复用），可把某条「提醒」升级为「拦截」、可要求发布前验收时本人确认——用于**同一项目内合并 + 调严**。
- **方法论** = 一整套做法（门禁描述 + 检查程序 + 规则文件）的**导入来源**：`methodology import` 后产出规则并自动打成一个规则包（`<id>.gates`），可绑到任意项目；`methodology apply` 把自带检查程序复制进项目并加命令白名单。

## 特性

- **自动监理（不靠人点）**：Agent 钩子（AI 每次写完文件自动检查；有「拦截」→ 退出码 2 把问题 + 怎么改回传给 AI；拦截未清零不让结束回复）· 看板 / 守护进程盯文件（改完几秒内自动复查）· MCP 状态自动补检。支持 Qoder CN / Claude Code / WorkBuddy / CodeBuddy / Trae / Codex，自动识别本机已装的。
- **三种级别、说人话**：拦截（必须修）/ 提醒 / 待确认（要本人确认）；每条发现都给「怎么改」；临时接受可登记限时豁免；待确认项人工签核。
- **发布前验收（gate）**：回答「现在能不能交付」——校验最近一次检查是否过期、block 是否清零、要求人工确认的是否签核；CLI 退出码 0/1 可接 pre-push 钩子与 CI。
- **指导型方法论（不是门禁，是「怎么做」的指南）**：用户说「我想做一个 RPG 但不会」时，AI 调 `supervision_guidance {query: "RPG"}`（或 `supervision guide RPG`）按主题取指南，照着带用户一步步做——按需取用、不占上下文；自带示例 `rpg-design`（世界观 / 地图 / 角色 / 数值…）。检查/拦截仍由规则包负责——配套的可选**底线规则包 `rpg.design-baseline`** 只把最硬的 5 份设计文档列为提醒（warn，不拦发布）：跑偏会被点名，补齐即转绿。
- **存量基线（只减不增）**：老项目的历史问题可一键记成基线（`supervision baseline update`）——基线内不再阻断、**新增照常拦截**；基线只允许收紧（扩大要 `--force` 并写理由）。
- **项目目录搬走 / 改名**：`supervision relocate <id> <新路径>` 一条命令重新定位；`supervision doctor` 会提示孤儿状态目录。
- **规则包自证**：导入时自动试跑内附的 fixtures（good 全部通过、bad 至少一条失败），通过才标「已验证」（verified）；没有 fixtures 的会降级为提醒。
- **规则即数据**：Rulepack v0（JSON + `schemas/rulepack.schema.json`）；11 个内置原子（`naming` `forbidden_regex` `exists` `file_size` `png_size` `png_palette` `glob_count` `json_schema` `manifest_refs` `text_contains` `asset_refs`）+ `command`（白名单 + 超时 + 输出截断；还能直接读外部检查工具的标准报告格式 SARIF，不用自己写适配）/ `script`（规则包自带脚本，需信任）/ `llm`（可选，仅建议，默认关）/ `prompt`（**提示词规则**：不是检查，是写给 AI 的指引——规则包要跟 AI 互动才写，不写就没有；需要时随简报交给 Agent）。
- **方法论导入**：解析 Skill 目录 / `methodology.json` / Markdown 表格（`G-*` 门禁、`R*` 红线）/ `scripts/` 程序 / 规则文件 → 生成规则包 + 审计清单。
- **小白工作台**（localhost 网页，5 页）：我的项目（Agent 连接 + 漏斗：检查次数 / 发现问题 / 已解决 / 验收次数）· 项目详情（当前问题 / 发布前验收 / 自动监理控制台（实时）· 这个项目在查什么 / 历史报告 / 监理日志）· 登记新项目 · 监理库（规则包 / 方法论 两级 tab）· 设置。中文界面，规则详情用大白话解释每条规则。
- **MCP 31 工具**：平台全部功能都能只靠对话完成（登记、绑规则包 / 方法论、检查、验收、豁免、日志、钩子、导入导出…）；MCP 规则写在 `initialize.instructions`。**可选**：`supervision_brief` 一页项目简报（状态 / 在查什么 / 当前问题与怎么改 / 上次验收）＋ MCP resources / prompts——按需拉取，不自动注入上下文。
- **多项目 · 多通道**：`--lane` 独立通道（default + 每个绑定的方法论）；组合规则包；`insights` 跨项目统计；`daemon install` 常驻服务（macOS launchd / Linux systemd）。
- **零第三方依赖**：纯 Python 标准库；数据都在 `~/.supervision/`，**不修改被监理项目的源码**（只写它自己的 `.supervision/project.json` 与钩子配置）。

## 安装与快速开始

需要 **Python 3.10+**。

```bash
git clone <本仓库> && cd Project-Supervision   # 或下载 Release 源码包
pip install -e .                                # 安装 supervision 命令（也可 pipx install . / python -m supervision）
supervision start --demo                        # 生成示例工作区 + 启动看板（http://127.0.0.1:9211/）
```

- 不想先 `pip install`：仓库根直接 `./start.sh`（macOS 可双击 `start.command`；Windows 双击 `start.bat`）——自动找 Python 3.10+、补齐缺的运行环境，然后启动看板。
### 让 AI 帮你安装

在能读取文件、运行终端的 AI 工具里打开本仓库根目录，把下面这段发给它：

```text
请在这台电脑上安装并启动 Project Supervision。在仓库根目录执行 pip install -e . 安装 supervision 命令；
运行 supervision demo 生成示例工作区并启动看板（确认 http://127.0.0.1:9211/api/v1/health 返回 ok）；
运行 supervision agent-hooks install --scope global 给本机所有 AI 编程工具装好自动监理钩子，并告诉我哪些 Agent 还需要我在 /hooks 面板确认一次；
最后告诉我看板地址和怎么对一个项目跑 check 和 gate。
```

装完自检：`supervision doctor`（逐项 ✓/!/✗ 并给修复命令）。

## 自带的方法论与示例

仓库自带两套**通用方法论**（可直接导入 / 同时是 Agent Skill）与若干示例规则包：

| 位置 | 是什么 | 内容 |
| --- | --- | --- |
| [`examples/methodologies/steel-frame/`](examples/methodologies/steel-frame/) | **通用软件开发 · 架构钢架 + 工程监理（`steel-frame` v1.0.0）** | 9 条门禁（G-SF-1~9：文档指针 / 文档治理 / 不变量反模式 / i18n 对齐 / 分层方向 / 模块归属 + 测试 / 真实流程 / 变更分级）、10 条红线、1 个零依赖门禁程序（六段 CONFIG 按项目启用）。详解：[规则与脚本详解](examples/methodologies/steel-frame/docs/规则与脚本详解.md) |
| [`docs/methodology/`](docs/methodology/) | **通用游戏研发 · 游戏工程与监理方法论（`game-engineering-methodology` v2.0）** | 26 条门禁（G-*，含真实物理可玩性 BFS、确定性回放、旧数据兜底、美术尺寸契约、音频 QA、触屏优先…）、10 条红线（R1–R10）、3 个零依赖脚本模板（`governance-gates.mjs` / `audio-qa.py` / `playability-bfs.mjs`）、踩坑复盘手册。详解：[规则与脚本详解](docs/methodology/规则与脚本详解.md) |
| [`examples/methodologies/export-kit/`](examples/methodologies/export-kit/) | 示例方法论：导出卫生检查套件 | 2 条门禁 + 1 个检查程序模板（演示「方法论自带程序 → `apply` 复制进项目」） |
| [`examples/methodologies/rpg-design/`](examples/methodologies/rpg-design/) | **指导型方法论 · RPG 游戏设计指南（不是门禁）** | 不会做 RPG 时照这个来：世界观 / 地图场景 / 角色 / 剧情任务 / 战斗数值 / 经济 / 美术音频 / 引导 / 存档 / 测试发布；AI 用 `supervision_guidance` 按主题取用。配套可选底线规则包 [`rpg.design-baseline`](examples/rulepacks/rpg.design-baseline/)：5 份设计文档（概念含核心循环 / 世界观 / 地图 / 角色 / 数值）做提醒，不拦发布 |
| [`examples/rulepacks/`](examples/rulepacks/) | 5 个示例规则包 | 像素美术基础规范 · 导出物预算与色板 · 通用反模式 · 文档与真值表 · RPG 设计底线（演示 11 个内置原子与 fixtures 自证） |

导入自带方法论：

```bash
supervision methodology import examples/methodologies/steel-frame
supervision methodology import docs/methodology            # 游戏方法论 v2.0（26 门禁 / 10 红线 / 1 程序）
supervision methodology use steel-frame --project <你的项目> --json
supervision methodology apply steel-frame --project <你的项目>   # 复制检查程序进项目 + 命令白名单
```

> 方法论也可以是「项目级」（`scope: "project"` + `project`）——只属于某个项目、其它项目不能绑定；MCP 与 CLI 的导入接口都接受 `scope` / `project`（由调用方 / AI 自行判断）。详见 [docs/rulepack-spec.md §22.4](docs/rulepack-spec.md)。

## 用你自己的项目做监理

1. **登记项目**：看板点「＋ 登记新项目」→ 选文件夹 → 勾选要绑的规则包 / 方法论（可留空）→ 自动生成 `.supervision/project.json`、首次检查并默认装好自动监理钩子；或 `supervision quickstart /path/to/project --examples`。也可以用 MCP / Skill 让 AI 替你登记、绑、查。
2. **自动检查 → 按「怎么改」修**：AI 每改完一次自动跑（钩子 / 盯文件 / MCP 状态补检）；拦截项未清零，钩子会拦住 AI 不让结束回复。看板 / 项目详情实时显示当前问题、检查次数、已解决数。
3. **发布前验收**：项目详情点「做一次验收」或 `supervision gate --project <id> --stage pack|release|export --verify-only`（退出码 0 放行 / 1 拒绝）。**检查通过 ≠ 可以交付**。

## 接入 AI 工具（Skill + MCP）

- **Agent Skill**：仓库内置 `supervision` Skill 的 4 个入口：`.agents/skills/supervision/`（Codex）· `.claude/skills/supervision/`（Claude Code）· `.codebuddy/skills/supervision/`（CodeBuddy）· `.workbuddy/skills/supervision/`（WorkBuddy）——内容同一份，源 `skills/supervision/SKILL.md`，`python3 scripts/sync_agent_skills.py --check` 校验一致。把仓库根目录交给 AI 工具即可发现。
- **MCP**：网页「设置 → AI 助手接入」两步复制（MCP 配置 + 一句话提示词）；仓库根自带 `.mcp.json`；`supervision mcp-config` 输出其它客户端格式。31 个工具覆盖平台全部功能（项目 / 规则包 / 方法论 / 绑定 / 检查 / 验收 / 豁免签核 / 钩子 / 日志…），详见 [docs/mcp.md](docs/mcp.md)。
- 钩子与 MCP 的自动通道、各 Agent 的确认事项（WorkBuddy / Codex 的 `/hooks` 信任、Trae 的本地自动运行）见 [docs/OPERATIONS.md](docs/OPERATIONS.md)。

## 界面

| 我的项目 `/`（Agent 连接 + 项目卡片与漏斗） | 项目详情 `/project/<id>`（问题 / 发布前验收 / 控制台 / 在查什么 / 日志） |
| --- | --- |
| ![看板](docs/screenshots/home.png) | ![项目详情](docs/screenshots/project.png) |
| **登记新项目 `/register`** | **监理库 `/rulepacks`**（规则包 / 方法论 · 通用级 / 项目级） |
| ![登记](docs/screenshots/register.png) | ![监理库](docs/screenshots/library.png) |
| **设置 `/settings`** | 首次引导（一键体验示例） |
| ![设置](docs/screenshots/settings.png) | ![引导](docs/screenshots/onboarding.png) |

## 常用命令

```bash
supervision demo                       # 示例工作区（~/.supervision/demo）
supervision add <path> [--rulepacks a,b] / remove / list / quickstart [--examples]
supervision check [--project P] [--lane id|--all] [--json]
supervision gate  [--project P] [--stage pack|release|export] [--verify-only] [--json]
supervision report / insights / doctor / waive / signoff / journal / baseline show|update|clear / relocate <id> <新路径> / brief [--full] / guide [query|--id <id>]
supervision rulepack test|import|export|list|show|remove|share|browse|pull
supervision methodology import|list|show|apply|use|unuse|matrix|remove
supervision start / serve [--watch] / watch [--all] / daemon install|uninstall|status
supervision hooks install|uninstall / ci-template / agent-hooks install|status|uninstall
supervision mcp / mcp-config / config / keygen
```

全部子命令支持 `--json`。命令全集与排障见 [docs/OPERATIONS.md](docs/OPERATIONS.md)。

## 仓库结构

```
supervision/            # Python 包（cli / engine / gate / rulepack / methodology / watcher / server + pages / mcp_server / checks / llm …）
schemas/                # Rulepack v0 JSON Schema（包里有一份同字节副本）
examples/               # 示例规则包（5）+ 示例方法论（steel-frame / export-kit / rpg-design 指导）+ 示例项目（pixel-quest / tiny-farm）
docs/methodology/       # 通用游戏研发方法论 v2.0（同时是 Agent Skill）
docs/                   # CONFIGURE / OPERATIONS / mcp / rulepack-spec / screenshots
skills/supervision/     # supervision Skill 源文件（同步到 .agents / .claude / .codebuddy / .workbuddy）
scripts/                # smoke_mcp.py · bench.py · sync_agent_skills.py · check_repo_hygiene.py
tests/                  # pytest：原子 / 协议 / 工作台 API / 浏览器走查 / 自动监理 / 端到端
.github/                # CI（ubuntu 3.10/3.11/3.12 + macos + windows）· Issue / PR 模板 · Release 打包
start.sh / start.bat / start.command   # 启动脚本（找 Python → 预检 → 启动看板）
```

## 开发与测试

```bash
pip install -e . pytest
python -m pytest -q -m "not slow"          # CI 同款（三平台矩阵见 .github/workflows/ci.yml）
python scripts/smoke_mcp.py                # MCP 协议自测
python scripts/sync_agent_skills.py --check  # 4 个 Agent Skill 入口一致
python scripts/check_repo_hygiene.py       # 仓库卫生门禁（无本机绝对路径 / 密钥模式 / 私密信息）
```

## 参与贡献与治理

- 怎么贡献（提 Issue / 提规则包或方法论 / 改代码 / 跑门禁）：[CONTRIBUTING.md](CONTRIBUTING.md)
- 维护机制（维护者职责、审核标准、合并条件、发版与版本号规则）：[GOVERNANCE.md](GOVERNANCE.md)
- 安全问题私下报告：[SECURITY.md](SECURITY.md) · 社区准则：[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)

**贡献门禁（每次 PR 都会跑）**：三平台测试矩阵 · 示例规则包 / 方法论校验 · 仓库卫生检查 · Skill 入口一致性。规则包 / 方法论类贡献额外要求：带 fixtures、写清版本号与适用级别（通用级 / 项目级）。

## 设计边界

- 方法论导入是结构化解析（表格 `G-*` / `R*`、`scripts/`、规则文件）；纯散文只进审计清单（可选 LLM 抽草稿，标注待确认）。模板脚本需按项目改 CONFIG。
- LLM 评审只给建议（`warn` / `review`），默认关闭，不能单独作为拦截。
- `review` 默认不阻断验收（规则包可设 `gate.require_review` 分段启用）。
- 分享签名是本地 HMAC（非 PKI）；规则包只收 JSON。
- 浏览器走查测试依赖 Playwright + 本机 Chrome（缺失自动 skip）；`daemon` 常驻服务支持 macOS / Linux（Windows 无 daemon，但 CLI / 看板 / 钩子跨平台可用）。
- 只读被监理项目：除登记时写 `.supervision/project.json` 与（可选的）钩子配置外，不修改项目任何文件。

## License

[MIT](LICENSE)
