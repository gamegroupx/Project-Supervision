# Project Supervision（`supervision`）

**本地监理工作台**：将工程与监理方法论转化为可执行的门禁。任意本地项目登记后，通过规则包 / 方法论声明检查内容、检查方式与严重程度；AI 每次修改文件后自动执行检查，拦截问题回传给 AI 修复。页面自动给出「可交付」或「不可交付」及原因；出口 `gate` 供 pre-push 钩子 / CI / Agent 交付前调用，不通过不放行。

本地单机运行（Python 3.10+，**仅标准库**，不依赖 git，无需服务器）。三种用法：**localhost 网页看板** · **CLI `supervision`** · **MCP**（供 AI 编程助手直接调用）。

[![状态页](docs/screenshots/home.png)](docs/OPERATIONS.md)

[配置项目](docs/CONFIGURE.md) · [操作手册](docs/OPERATIONS.md) · [架构说明](docs/ARCHITECTURE.md) · [MCP 接入](docs/mcp.md) · [Rulepack 规范](docs/rulepack-spec.md) · [术语表](docs/GLOSSARY.md) · [文案规范](docs/COPY_STYLE.md) · [接入自有方法论](docs/authoring-methodology.md) · [方法论库](docs/methodology/) · [参与贡献](CONTRIBUTING.md) · [治理与发布](GOVERNANCE.md)

---

## AI Agent 阅读指引（优先阅读）

> **面向 AI 编程助手 / 自动化代理**：本 README 即平台操作规程，按以下顺序执行：

1. **确认安装**：`supervision --version`。未安装时在仓库根执行 `pip install -e .`（或直接使用 `python3 -m supervision ...` 免安装）。
2. **接入平台**：优先使用 **MCP**（`supervision mcp-config` 输出的配置，或仓库自带 `.mcp.json`）或本仓库的 **`supervision` Skill**（`skills/supervision/SKILL.md`，4 个入口自动发现）。MCP 的 `initialize.instructions` 已内置全部硬规则，连接后自动生效。
3. **查看现状**：`supervision_status`（或 CLI `supervision list`）；尚无项目时向用户询问待监理目录。
4. **主动提议建立监理门禁规则**（无需等待用户提出）：对尚未绑定任何规则包 / 方法论的项目，先识别项目类型，从 [docs/rules-catalog.md](docs/rules-catalog.md) 挑选 2-3 条具体建议；每条须说明**检查内容、拦截还是提醒、属于「通用级」还是「项目级」**；经用户确认后再执行 import / create / attach。详见下文《接入后：Agent 主动提议建立监理门禁规则（通用级 / 项目级）》。
5. **每次写入 / 修改项目文件后**：立即调用 `supervision_check`，按每条 `findings[].fix` 修复至无未豁免的拦截（block）；交付前调用 `supervision_gate`（**check 通过 ≠ gate 通过**）。
6. **硬规则**：未豁免 block 清零前不得声称可出包 / 可发布；`review` 项须由用户本人签核（`supervision signoff`）；**所有写操作先由平台挂起，经用户在面板点击「允许」后由平台立即按原参数执行并记录结果**：首次调用不带 `approval_id`，返回 `needs_approval + approval_id`；用户允许即执行，AI 重试同一调用只读回已记录结果（不重复执行）；不得伪造或复用，也不得自行扫描磁盘或登记未经提及的目录；不得通过修改用户项目脚本来使检查通过，不得将项目专属规则声明为通用级。
7. **需要更多细节**：下文《核心概念》《自带的通用规则与方法论》《接入后：Agent 主动提议建立监理门禁规则》《接入自有方法论》《Agent 钩子：作用与安装规范》 · [自带通用规则总览](docs/rules-catalog.md) · [接入自有方法论与规则包](docs/authoring-methodology.md) · [MCP 接入](docs/mcp.md) · [操作手册](docs/OPERATIONS.md) · [Rulepack 规范](docs/rulepack-spec.md) · [配置](docs/CONFIGURE.md) · [架构](docs/ARCHITECTURE.md)。

**硬规则速查（违反即视为违规操作）**

- 每次写入 / 修改项目文件后必须立即 `supervision_check`，按 `findings[].fix` 修复到无未豁免 block；不得把「已修改」当「已通过」，不得声称已通过或可交付。
- `check` 通过不等于 `gate` 通过；能否出包 / 发布只引用 `supervision_gate` 的 `ok` 与退出码。
- `supervision_status` / `supervision_check` 返回 `pending_nudges`（用户在看板点了「督促 AI 修复」）时，必须优先按每条 `fix` 修复并重新 `supervision_check`，直到清空。
- 所有 MCP 写操作先挂起：把「AI 请求：<summary>」告知用户，请其在看板任意页面顶部的确认条点「允许」；不得伪造 / 复用 `approval_id`，不得把挂起说成已完成。
- 不得用 `waive` 掩盖 block；豁免、`signoff` 必须由用户本人确认；人工确认（review）项不得代签。
- 未经用户确认不得登记目录、导入 / 创建 / 绑定规则包或方法论；不得自行扫描磁盘。
- 提及规则包 / 方法论必须说明「通用级」或「项目级」；不得把项目专属规则声明为通用级。
- 更新已有规则包 / 方法论：保持 id 不变、升 version 重新导入，**不要先 remove**；`apply` 只补缺失文件，不覆盖已改脚本。
- 不得通过修改用户项目脚本 / 文档、删除规则或降低级别使检查通过。
- 钩子安装默认只装调用方 Agent 自己所在平台（`hooks:false` 可关闭）；要装其他平台 / `all` 必须显式指定并经用户确认（见《Agent 钩子：作用与安装规范》）。

---

## 解决的问题

AI 编程场景下，「规范写在文档里」与「代码实际合规」之间缺少一个执行层：

- 修改后无人负责每次运行检查脚本；
- 检查发现的问题无法可靠传达给 AI，也不保证被修复；
- 发布前缺少可核对的出口判定。

Project Supervision 补充的正是这一层：**写入时自动检查；按修复建议清零问题；发布前验收通过后放行**。规则来自可导入的**规则包**与**方法论**（仓库自带通用方法论，见下），平台本身领域中立，不假设语言或项目类型。

## 核心概念：方法论、规则、规则包与项目

- **规则**：最小执行单元（检查文件、检查内容、运行命令 / 脚本）。同一条规则可被多个规则包**引用复用**（`ref`），不复制定义。
- **规则包**：一组检查规则，是唯一绑定到项目上的单位。分两级：
  - **通用级**（`scope: generic`，缺省）：任何项目均可绑定；
  - **项目级**（`scope: project` + `project: <项目 id>`）：仅归属于该项目，检查对象为该项目自身的文档 / 脚本 / 命令；其他项目不能绑定、不能引用，组合规则包引用它时继承该归属。
- **组合规则包**：从已有规则中选取并组合成一包（引用复用），可将某条「提醒」升级为「拦截」，或要求发布前验收时由本人确认；用于**同一项目内合并与调严**。
- **方法论**：可导入的检查知识来源，即一整套做法（文档：门禁 / 红线 / 指南 + 可选**检查程序** + 可选规则文件）。执行 `methodology import` 后：每个**检查程序生成 2 条规则**（已接入项目、运行通过）；规则文件原样成为规则；统一打包为一个规则包（`<id>.gates`）。**门禁 / 红线属于文字要求，不会自动逐条检查**。`methodology apply` 将自带检查程序复制进项目并加入命令白名单。概念与数量关系见 **[术语表](docs/GLOSSARY.md)**。

## 特性

- **自动监理（无需手动触发）**：Agent 钩子（AI 每次写完文件自动检查；存在「拦截」时以退出码 2 将问题与修复建议回传给 AI；拦截未清零不结束回复）· 看板 / 守护进程监听文件（修改后数秒内自动复查）· MCP 状态自动补检。支持 Qoder CN / Claude Code / WorkBuddy / CodeBuddy / Trae / Codex，自动识别本机已安装项；安装默认范围：看板手动安装为检测到的全部平台（弹框默认全选、可取消），Agent 经 MCP 只装调用方自己所在平台（详见下文《Agent 钩子：作用与安装规范》）。
- **三个处理级别、通俗表述**：拦截（必须修复）/ 提醒 / 人工确认（需本人确认）；每条问题均附「怎么改」，并可直接在问题卡片上操作：**豁免**（可设期限或长期，记录中可恢复检查）· **删除**（从问题列表删除该条检查，不计入豁免，记录中可恢复）· **督促 AI 修复**（登记督促项：AI 下次查状态 / 检查时返回 `pending_nudges`，Agent 钩子同样拦截直至修复完成）；人工确认项由用户本人签核。
- **自动化机制：检查与交付结论**：无需手动触发检查或验收——检查由 Agent 钩子、看板文件监听与 MCP 状态补检自动产生；页面自动给出「可交付」或「不可交付」及原因（条件为最新检查覆盖当前代码、block 清零、要求人工确认的已签核）；同一套判定保留为 `supervision gate`，供 pre-push 钩子 / CI / Agent 交付前调用（退出码 0/1）。仅当自动监理未运行时，详情页才显示备用「重新检查」。用户仅负责决策：面板审批 AI 写操作、人工确认、豁免、暂停、取消绑定、删除登记。
- **指导型方法论（提供做法指南，不属于门禁）**：当用户提出「想做一个 RPG 但缺少经验」这类需求时，AI 调用 `supervision_guidance {query: "RPG"}`（或 CLI `supervision guide RPG`）按主题获取指南，据此逐步引导用户完成；按需取用，不占用上下文。自带示例 `rpg-design`（覆盖世界观 / 地图 / 角色 / 数值等主题）。检查与拦截仍由规则包负责：配套的可选**底线规则包 `rpg.design-baseline`** 仅将 5 份核心设计文档列为提醒（warn，不拦截发布），文档缺失时会被点名提示，补齐后即通过。
- **开机自启 / 后台常驻（需用户授权）**：设置页「后台常驻与开机自启」一键开启——开启前先弹出确认框，说明将写入当前用户的开机启动项（macOS LaunchAgent / Linux systemd --user，无需管理员权限）；开启后登录电脑时自动在后台运行看板与文件监听检查（仅监听 127.0.0.1，不弹出浏览器），异常退出后自动重启；可随时在同一位置关闭（关闭即停止后台服务，不删除任何数据）。Windows 显示不支持；也可通过 CLI `supervision daemon install|status|uninstall` 管理。
- **存量基线（只减不增）**：既有项目的历史问题可一键记入基线（`supervision baseline update`）——基线内问题不再阻断，**新增问题照常拦截**；基线仅允许收紧，扩大需 `--force` 并填写理由。
- **项目目录迁移 / 改名**：通过 `supervision relocate <id> <新路径>` 一条命令重新定位；`supervision doctor` 会提示无主的状态目录。
- **规则包自证**：导入时自动试跑内附的 fixtures（good 全部通过、bad 至少一条失败），通过才标记「已验证」（verified）；未附带 fixtures 的规则包降级为提醒。
- **自带通用规则目录（自动生成）**：[docs/rules-catalog.md](docs/rules-catalog.md) 列出全部自带规则包（5 个 · 23 条规则）、方法论（4 个 · 门禁 / 红线 / 检查程序）与 11 个内置原子的每条细节、级别、修复建议和选用建议；由 `scripts/gen_rules_catalog.py` 从清单生成，CI 校验同步；**全部显式 `scope: "generic"`、不含任何项目信息**。
- **接入后主动提议建立门禁（说明通用级 / 项目级）**：MCP `initialize.instructions`、`supervision` Skill、设置页「复制给 AI 助手」话术均要求 AI 接入后先查看项目，**主动建议 2-3 条监理门禁规则**（自带通用规则包 / 方法论，或为该项目建设项目级规则包），每条说明属于**「通用级」还是「项目级」**，经用户确认后再导入 / 绑定。
- **写操作面板审批（强制闸门）**：AI 通过 MCP 发起的**所有写操作**（登记项目、删除登记、绑定、导入 / 创建 / 组合 / 取消绑定规则包与方法论、安装钩子、放行命令、豁免、签核、修改基线、重新定位、启停等）平台先挂起不执行，返回 `needs_approval + approval_id`；**看板任意页面顶部弹出确认条**（写明 AI 请求内容）——用户点击「允许」后，平台按暂存的原参数立即执行并记录结果（AI 无需重试）；拒绝、过期（15 分钟）或参数不一致均不执行。只读工具（status / check / report / gate / 列表 / brief / guidance）不受影响。未打开看板时可用 `supervision approvals list|allow <id>|deny <id>`。
- **规则即数据**：Rulepack v0（JSON + `schemas/rulepack.schema.json`）；11 个内置原子（`naming` `forbidden_regex` `exists` `file_size` `png_size` `png_palette` `glob_count` `json_schema` `manifest_refs` `text_contains` `asset_refs`）+ `command`（白名单 + 超时 + 输出截断；可直接读取外部检查工具的标准报告格式 SARIF，无需编写适配）/ `script`（规则包自带脚本，需信任）/ `llm`（可选，仅建议，默认关闭）/ `prompt`（**提示词规则**：不属于检查，是写给 AI 的指引；仅在规则包需要与 AI 交互时声明，否则没有该项；需要时随简报提供给 Agent）。
- **方法论导入**：解析 Skill 目录 / `methodology.json` / Markdown 表格（`G-*` 门禁、`R*` 红线）/ `scripts/` 检查程序 / 规则文件，生成规则包与审计清单。
- **本地网页工作台**（localhost，5 页）：我的项目（顶部 Agent 连接状态条 + 项目卡片：最新结论 / 可交付 / 检查次数 / 发现问题 / 已解决）· 项目详情（监理进度与自动可交付判定 / 当前问题 / 自动监理控制台（实时）· 检查内容与规则 / 历史报告 / 监理日志）· 登记新项目 · 监理库（规则包 / 方法论两级 tab）· 设置。中文界面，规则详情以通俗表述解释每条规则。
- **MCP 31 工具**：平台全部功能均可通过对话完成（登记、绑定规则包 / 方法论、检查、发布前验收、豁免、日志、钩子、导入导出等）；MCP 规则写在 `initialize.instructions`。**可选**：`supervision_brief` 一页项目简报（状态 / 检查内容 / 当前问题与修复建议 / 上次发布前验收）＋ MCP resources / prompts——按需拉取，不自动注入上下文。
- **多项目 · 多通道**：`--lane` 独立通道（default + 每个绑定的方法论）；组合规则包；`insights` 跨项目统计；`daemon install` 常驻服务（macOS launchd / Linux systemd）。
- **零第三方依赖**：纯 Python 标准库；数据均存于 `~/.supervision/`，**不修改被监理项目的源码**（仅写项目自身的 `.supervision/project.json` 与可选的钩子配置）。

## 安装与快速开始

需要 **Python 3.10+**。

```bash
git clone <本仓库> && cd Project-Supervision   # 或下载 Release 源码包
pip install -e .                                # 安装 supervision 命令（也可 pipx install . / python -m supervision）
supervision start --demo                        # 生成示例工作区 + 启动看板（http://127.0.0.1:9211/）
```

- 无需先执行 `pip install`：在仓库根直接运行 `./start.sh`（macOS 可双击 `start.command`；Windows 双击 `start.bat`），脚本自动查找 Python 3.10+、补齐缺失的运行环境后启动看板。
### 通过 AI 助手完成安装

在具备文件读取与终端执行能力的 AI 工具中打开本仓库根目录，将以下内容发送给该工具：

```text
请在这台电脑上安装并启动 Project Supervision。在仓库根目录执行 pip install -e . 安装 supervision 命令；
运行 supervision demo 生成示例工作区并启动看板（确认 http://127.0.0.1:9211/api/v1/health 返回 ok）；
运行 supervision agent-hooks install --scope global 给本机检测到的 AI 编程工具装好自动监理钩子，并告诉我哪些 Agent 还需要我在 /hooks 面板确认一次；
最后告诉我看板地址和怎么对一个项目跑 check 和 gate。
```

安装后自检：`supervision doctor`（逐项输出 ✓/!/✗ 并给出修复命令）。

## 自带的通用规则与方法论（全部通用级）

仓库自带 **5 个通用规则包 + 4 个通用方法论**（3 个门禁型 + 1 个指导型），**全部显式 `scope: "generic"`、不含任何具体项目的数据 / 路径 / 脚本 / 私有信息**。每条规则、门禁、红线、检查程序、修复建议与选用建议的完整明细见 **[docs/rules-catalog.md](docs/rules-catalog.md)**（由 `scripts/gen_rules_catalog.py` 从清单自动生成，CI 校验同步）。

**规则包（5 个）**

| 规则包 | 规则数 | 检查内容 | 来源 |
| --- | --- | --- | --- |
| `common.anti-patterns` | 4 | 调试输出 / 硬编码密钥（拦截）· 无主 TODO / 缺 PRD（提醒） | [`examples/rulepacks/common.anti-patterns/`](examples/rulepacks/common.anti-patterns/) |
| `prd.docs` | 5 | PRD 验收清单 + 真值表三态（提醒） | [`examples/rulepacks/prd.docs/`](examples/rulepacks/prd.docs/) |
| `art.pixel-basics` | 4 | 素材命名 / 尺寸 / 体积 / 代码引用存在（2 拦截 · 2 提醒） | [`examples/rulepacks/art.pixel-basics/`](examples/rulepacks/art.pixel-basics/) |
| `art.export-budget` | 3 | 导出数量 / 色板 / 清单引用（1 拦截 · 2 提醒） | [`examples/rulepacks/art.export-budget/`](examples/rulepacks/art.export-budget/) |
| `rpg.design-baseline` | 7 | RPG 5 份设计文档（概念含核心循环 / 世界观 / 地图 / 角色 / 数值），对应 6 条提醒 + 1 条提示词，不拦截发布 | [`examples/rulepacks/rpg.design-baseline/`](examples/rulepacks/rpg.design-baseline/) |

**方法论（4 个）**

| 方法论 | 类型 | 内容 | 来源 |
| --- | --- | --- | --- |
| `steel-frame` v1.0.0 | 门禁型 | 9 条门禁（G-SF-1~9：文档指针 / 文档治理 / 不变量反模式 / i18n 对齐 / 分层方向 / 模块归属 + 测试 / 真实流程 / 变更分级）、10 条红线、1 个零依赖门禁程序（六段 CONFIG 按项目启用） | [`examples/methodologies/steel-frame/`](examples/methodologies/steel-frame/) · [详解](examples/methodologies/steel-frame/docs/规则与脚本详解.md) |
| `game-engineering-methodology` v2.0 | 门禁型 | 26 条门禁（G-*，含真实物理可玩性 BFS、确定性回放、旧数据兜底、美术尺寸契约、音频 QA、触屏优先等）、10 条红线（R1–R10）、1 个零依赖门禁程序（`governance-gates.mjs`）+ 2 个配套脚本模板（`audio-qa.py` / `playability-bfs.mjs`）、踩坑复盘手册 | [`docs/methodology/`](docs/methodology/) · [详解](docs/methodology/规则与脚本详解.md) |
| `export-kit` v1.0.0 | 门禁型（示例） | 2 条门禁 + 2 条红线 + 1 个检查程序模板（演示「方法论自带检查程序经 `apply` 复制进项目」） | [`examples/methodologies/export-kit/`](examples/methodologies/export-kit/) |
| `rpg-design` v1.0.0 | **指导型**（不是门禁） | RPG 游戏设计指南：世界观 / 地图场景 / 角色 / 剧情任务 / 战斗数值 / 经济 / 美术音频 / 引导 / 存档 / 测试发布；AI 用 `supervision_guidance` 按主题取用；配套可选底线规则包 `rpg.design-baseline` | [`examples/methodologies/rpg-design/`](examples/methodologies/rpg-design/) |

导入自带方法论：

```bash
supervision methodology import examples/methodologies/steel-frame
supervision methodology import docs/methodology            # 游戏方法论 v2.0（26 门禁 / 10 红线 / 1 程序）
supervision methodology import examples/methodologies/export-kit
supervision methodology import examples/methodologies/rpg-design   # 指导型：通过 supervision guide 调用
supervision methodology use steel-frame --project <项目路径> --json
supervision methodology apply steel-frame --project <项目路径>   # 写入检查程序文件并追加命令白名单
```

> 方法论同样可声明为**项目级**（`scope: "project"` + `project`）：仅归属指定项目，其它项目无法绑定。MCP 与 CLI 的导入接口均接受 `scope` / `project` 参数，层级由调用方判断。详见 [docs/rulepack-spec.md §22.4](docs/rulepack-spec.md)。

## 对自有项目执行监理

1. **登记项目**：看板点击「＋ 登记新项目」，选择文件夹并勾选要绑定的规则包 / 方法论（可留空），系统自动生成 `.supervision/project.json`、执行首次检查，并默认安装自动监理钩子（登记完成后弹框选择平台，本机检测到的平台默认全选、可自行勾选）；或执行 `supervision quickstart /path/to/project --examples`。也可通过 MCP / Skill 由 AI 完成登记、绑定与检查（AI 发起的登记默认只安装调用方 Agent 自己所在平台的钩子）。
2. **自动检查，按「怎么改」修复**：AI 每次修改文件后自动执行检查（钩子 / 文件监听 / MCP 状态补检）；拦截项未清零时，钩子会阻止 AI 结束回复。看板与项目详情实时显示当前问题、检查次数、已解决数。
3. **自动结论与出口**：页面自动显示「可交付」或「不可交付」及原因，无需手动触发；对接自动化出口（pre-push 钩子 / CI / Agent 交付前）使用 `supervision gate --project <id> --stage pack|release|export --verify-only`（退出码 0 放行 / 1 拒绝）。**检查通过不等于可以交付**。

## 接入 AI 工具（Skill + MCP）

- **Agent Skill**：仓库内置 `supervision` Skill 的 4 个入口：`.agents/skills/supervision/`（Codex）· `.claude/skills/supervision/`（Claude Code）· `.codebuddy/skills/supervision/`（CodeBuddy）· `.workbuddy/skills/supervision/`（WorkBuddy）——内容同一份，源文件为 `skills/supervision/SKILL.md`，`python3 scripts/sync_agent_skills.py --check` 校验一致。将仓库根目录提供给 AI 工具即可自动发现。
- **MCP**：设置页「AI 助手接入」两步复制（MCP 配置 + 一句话提示词）；仓库根自带 `.mcp.json`；`supervision mcp-config` 输出其它客户端格式。31 个工具覆盖平台全部功能（项目 / 规则包 / 方法论 / 绑定 / 检查 / 发布前验收 / 豁免签核 / 钩子 / 日志等），详见 [docs/mcp.md](docs/mcp.md)。
- 钩子与 MCP 的自动通道、各 Agent 的确认事项（WorkBuddy / Codex 的 `/hooks` 信任、Trae 的本地自动运行）见 [docs/OPERATIONS.md](docs/OPERATIONS.md)。

### Agent 钩子：作用与安装规范

钩子把检查接入 AI 的工作循环：AI 每次写入 / 修改文件后立即检查，有拦截项时把问题与修复方法回传给 AI；`Stop` 钩子拦住未修完就想结束的回复。**没有钩子时看板文件监听仍会自动检查并显示问题**，但结果不会回传 AI，也不会拦住 AI 停止——差异只在「发现问题后谁来修」。

| 场景 | 默认安装范围 | 说明 |
| --- | --- | --- |
| 看板手动安装（登记页勾选「为 AI 安装自动检查钩子」、项目详情页按钮、设置页「为所有项目安装 Agent 钩子」） | **本机检测到的全部平台**（弹框默认全选，可自行取消勾选） | 登记页默认勾选该选项：登记完成后弹出平台选择框，按所选平台写入 |
| Agent 经 MCP 登记项目 `supervision_add_project` | **只装调用方 Agent 自己所在平台** | 由 MCP `initialize` 的 `clientInfo` 识别（Qoder CN → `.qoder`、Claude Code → `.claude`、Trae → `.trae`、Codex → `.codex`、WorkBuddy / CodeBuddy → `.codebuddy`），识别不到回退 Qoder CN；`hooks:false` 关闭；确认条摘要注明平台；返回 `hooks{agent,installed,next}` |
| Agent 调 `supervision_agent_hooks {action:"install"}` | 未指定 `agent` 时同上，只装调用方平台 | 显式传 `agent: "trae"`（其他平台）或 `"all"` 才装别的，走审批确认条；`uninstall` 默认 `all`（清理各平台钩子配置） |
| CLI `supervision agent-hooks install`（手动） | `all`（本机检测到的全部平台） | `--agent trae` 单个，`--agent qoder,trae` 逗号多个 |
| `supervision quickstart` | 默认安装 | `--no-hooks` 跳过 |

- 已有钩子可随时更换或取消：项目详情页「删除 Agent 钩子」/ 设置页「删除已安装的钩子」弹框只列出已装钩子的平台，勾选后删除；同一弹框可加装其他检测到的平台。
- WorkBuddy / Codex 首次需在其 `/hooks` 面板信任一次；Trae 需在「设置 → Hooks」选「本地自动运行」（工具返回的 `next` 会列出这些待确认项）。
- 钩子只写项目本地的钩子配置文件（`.qoder/`、`.claude/`、`.codebuddy/`、`.trae/`、`.codex/` 下的 settings / hooks 文件），不修改项目其他文件。

## 接入后：Agent 主动提议建立监理门禁规则（通用级 / 项目级）

接入（MCP 或 Skill）后，Agent **应主动开展建议，而非等待用户提出检查需求**：先查看项目，主动给出 2-3 条具体建议，说明层级，经用户确认后再执行。该规则同时写在三处（接入后即生效）：MCP `initialize.instructions`（5c / 5d）、`supervision` Skill、设置页「复制给 AI 助手」话术。

**Agent 标准流程**

1. **查看项目**：调用 `supervision_status`（无项目时向用户询问待监理目录）；查看目录构成（docs / 源码 / 素材 / 导出物等），信息不足时仅提出 1-2 个关键问题。
2. **主动给出建议**（2-3 条，不宜一次安装过多）：按项目类型从 [docs/rules-catalog.md](docs/rules-catalog.md) 的「怎么选」选取——任意软件默认 `common.anti-patterns` + `prd.docs` 或方法论 `steel-frame`；游戏项目用 `art.pixel-basics` / `art.export-budget` + `game-engineering-methodology`；RPG 设计缺少经验时用指导型 `rpg-design`（可配 `rpg.design-baseline`）；仅检查该项目自身的文档 / 脚本 / 命令时，新建项目级规则包。
3. **每条建议必须包含 4 项**：名称 · 检查内容 · 级别（拦截 / 提醒 / 人工确认）· **层级：通用级还是项目级**（及理由）。用户确认前不得调用 `add_project` / `import` / `create` / `attach`——登记新项目同样需经用户明确同意，不得将未经提及的目录一并登记。
4. **执行时在调用中声明层级**：通用级 `scope: "generic"`（缺省）；项目级 `scope: "project"` + `project: "<项目 id>"`。工具返回中的 `scope_label` 即「通用级」/「项目级」，回复用户时直接复述。
   **写操作由平台挂起，需用户在面板确认**：AI 的登记 / 绑定 / 导入创建 / 安装钩子 / 豁免签核 / 修改基线 / 删除等调用返回 `needs_approval + approval_id`，**看板任意页面顶部弹出确认条**（写明「AI 请求修改监理配置（待批准，点击允许后立即执行）」及摘要），用户点击「允许」后平台立即按原参数执行并记录结果；拒绝、15 分钟过期或参数不一致均不执行。未打开看板时可在终端执行 `supervision approvals allow <id>` / `deny <id>`。
5. **绑定与检查后仍复述层级**：此后凡提及规则包 / 方法论，均附带「通用级 / 项目级」。

| | 通用级 `scope: "generic"` | 项目级 `scope: "project"` + `project: "<项目 id>"` |
| --- | --- | --- |
| 适用内容 | 跨项目可复用的规范（命名 / 禁用词 / 体积 / 文档 / 素材约定等） | 仅检查某个项目自身的文档 / 脚本 / 命令 |
| 可绑定范围 | 任何项目 | 仅归属的那个项目；其他项目绑定或引用会被拒绝 |
| 自带示例 | 前述 5 个规则包与 4 个方法论均为通用级 | 无，由 Agent / 用户在本地新建（不入库） |
| 创建方式 | 导入自带 / 已有规则包；`supervision_rulepack_create` 不传 scope | `supervision_rulepack_create {manifest, fixtures, scope: "project", project: "<项目id>"}` |

**面向用户的话术示例**（按此表述）：

> 为本项目建议 2 条**通用级**规则（任何项目均可绑定）：①《common.anti-patterns》：调试输出 / 硬编码密钥为拦截；TODO 无主 / 缺 PRD 为提醒。②《prd.docs》：PRD 验收清单与真值表为提醒。另可为本项目单独建立 1 条**项目级**规则（仅归属本项目）：`docs/API.md` 必须存在，级别为拦截。请确认需要安装哪些，确认后执行绑定。

> 工具实现：MCP `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_import_methodology` 都接受 `scope` / `project`；`supervision_rulepack_list` / `supervision_methodology_list` 每行带 `scope` / `scope_label` / `project`。详见 [docs/mcp.md §2](docs/mcp.md) 与 [docs/rules-catalog.md](docs/rules-catalog.md)。

## 自定义规则：规则类型、内置原子与项目级规则包

- **先确定层级**：仅检查该项目自身内容的定为**项目级**（`scope: "project"` + `project`，只归属该项目）；可跨项目复用的定为**通用级**（`scope: "generic"`，可入库 / 分享）。不得为使规则可用而将项目专属规则声明为通用级。
- **规则写法**（Rulepack v0 的最小示例，项目级）：

```json
{
  "schema": "rulepack/v0",
  "id": "my-app.checks",
  "scope": "project",
  "project": "my-app",
  "name": "my-app 项目检查",
  "version": "1.0.0",
  "targets": ["prd"],
  "rules": [
    {
      "id": "my-app.checks.api_doc",
      "title": "API 文档存在",
      "severity": "block",
      "kind": "builtin",
      "check": { "type": "exists", "paths": ["docs/API.md"] },
      "message": "缺少 docs/API.md",
      "fix": "补 docs/API.md：接口清单 + 字段说明"
    }
  ],
  "fixtures": { "good": ["fixtures/good"], "bad": ["fixtures/bad"] }
}
```

- **规则类型选择**（共 5 种，详见 [docs/rulepack-spec.md](docs/rulepack-spec.md)）：

| kind | 说明 | 适用场景 |
| --- | --- | --- |
| `builtin` | 内置原子（11 个：`exists` `text_contains` `forbidden_regex` `naming` `file_size` `png_size` `png_palette` `glob_count` `json_schema` `manifest_refs` `asset_refs`） | 可确定性判定时优先使用：结果确定、零依赖，fixtures 会试跑 |
| `command` | 运行项目内一条命令（需 `commands.allow` 白名单；支持 `exit_code` / `json` / `json_file` / `sarif`） | 项目已有检查脚本 / 外部 linter（eslint / semgrep / ruff 的 SARIF 可直接读取） |
| `script` | 运行规则包自带脚本（需信任） | 脚本随规则包一同分发 |
| `llm` | 模型审阅（只给 `warn` / `review`，永不 `block`，默认关闭） | 仅能主观判定的项；只作建议 |
| `prompt` | 提示词规则（不是检查；`check.prompt` 写正文，按需出现在 brief） | 需要向 AI 说明操作方法的注意事项 / 指引 |

- **附带 fixtures 才会标记「已验证」**：`fixtures/good` 必须 0 条 block 失败且 0 条 error，`fixtures/bad` 至少 1 条失败；未附带 fixtures 的拦截规则导入后会自动降级为提醒。
- **创建与绑定**：MCP `supervision_rulepack_create {manifest, fixtures, scope?, project?}`（或写好目录后执行 `supervision rulepack import <目录|zip>`），随后 `supervision_attach {project, rulepacks: ["..."]}`，再 `supervision_check`。仅当需要「整套做法跨项目复用」时才编写方法论（见 [CONTRIBUTING.md](CONTRIBUTING.md) / [docs/rulepack-spec.md](docs/rulepack-spec.md)）。
- **更新已有的规则包 / 方法论**：`id` 是身份、`version` 是版本。先通过 `rulepack list` / `methodology list` 查看现有 id；修改内容后**保持 id、升级 version 并重新导入**（同一 id 会替换旧安装副本，已绑定项目无需重新绑定，下次自动检查即生效）；**不要先执行 remove**（会连带取消绑定）。方法论的程序脚本 `apply` 只补缺失文件：新增程序后再次 apply；修改已拷入项目的脚本内容需显式更新项目内该脚本。详见 [docs/authoring-methodology.md](docs/authoring-methodology.md)。

## 接入自有方法论（支持大量文档、脚本与规则）

平台的价值不在自带多少方法论，而在**支持、文档、运行环境、运行机制**：自有做法、外部方法论、数十万字文档、数百个脚本均可接入，平台负责校验、试跑、打包、检查、拦截与发布前验收。完整指南：**[docs/authoring-methodology.md](docs/authoring-methodology.md)**（输入格式、目录组织、导入产出、排错、Agent 操作规程）。

- **四种输入**：`methodology.json` 清单 · `SKILL.md` Skill 目录 · 单个 `.md`（自动从表格提取 `G-*` 门禁 / `R*` 红线）· 任意 zip；规则文件不限量（`rules/*.json`、`*.rulepack.json`、`rulepack.json`），`scripts/` 下每个脚本自动成为检查程序。
- **可承载规模（实测，Apple arm64 · Python 3.10）**：36 万字 Markdown 导入 0.05–0.06s；32 万字 + 100 门禁 + 40 红线 + **300 个脚本**的方法论导入 0.24–0.4s；**350 条规则**（300 script）的规则包导入 0.1–0.15s、首次检查约 1.6–2s；950 条外部规则全量重跑约 2.4–3.1s（并发），无改动再查约 0.2–0.36s（规则缓存）。
- **支撑机制**：外部规则（`command` / `script`）**并发执行**（最多 8 路、结果按规则顺序回填）；**跨进程规则缓存** `rulecache.json`（未变更即复用，CLI / 钩子 / MCP / 看板通用）；每条规则独立超时 + 输出截断 + 报错隔离；zip 流式解压带上限（5 万条目 / 512MB）；不向模型提交全文——指南默认 6000 字，**大文档按 `offset` 翻页**（`supervision guide --offset` / `supervision_guidance {offset, max_chars}`，返回 `total_chars` / `next_offset`）；网页上传 zip 上限 64MB。
- **给 Agent**：按 [docs/authoring-methodology.md §6](docs/authoring-methodology.md) 的话术执行——先 `methodology import --json` 查看门禁 / 红线 / 检查程序 / 规则包 / warnings，再依次 `apply`、`use`、`check`、`gate`；层级（通用级 / 项目级）需明确说明。

## 界面

| 我的项目 `/`（顶部 Agent 状态条 + 项目卡片与漏斗） | 项目详情 `/project/<id>`（监理进度与自动可交付 / 当前问题 / 自动监理控制台 / 检查内容与规则 / 监理日志） |
| --- | --- |
| ![看板](docs/screenshots/home.png) | ![项目详情](docs/screenshots/project.png) |
| **登记新项目 `/register`** | **监理库 `/rulepacks`**（规则包 / 方法论 · 通用级 / 项目级） |
| ![登记](docs/screenshots/register.png) | ![监理库](docs/screenshots/library.png) |
| **设置 `/settings`** | 首次引导（生成示例项目） |
| ![设置](docs/screenshots/settings.png) | ![引导](docs/screenshots/onboarding.png) |

## 常用命令

```bash
supervision demo                       # 示例工作区（~/.supervision/demo）
supervision add <path> [--rulepacks a,b] / remove / list / quickstart [--examples]
supervision check [--project P] [--lane id|--all] [--json]
supervision gate  [--project P] [--stage pack|release|export] [--verify-only] [--json]
supervision report / insights / doctor / waive / signoff / journal / baseline show|update|clear / relocate <id> <新路径> / brief [--full] / guide [query|--id <id>]
supervision approvals list|allow <id>|deny <id>   # 写操作审批队列：AI 通过 MCP 发起的写操作需在看板或此处选择允许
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
docs/                   # rules-catalog（通用规则总览，自动生成）/ authoring-methodology（方法论与规则包编写指南）/ CONFIGURE / OPERATIONS / mcp / rulepack-spec / ARCHITECTURE / screenshots
skills/supervision/     # supervision Skill 源文件（同步到 .agents / .claude / .codebuddy / .workbuddy）
scripts/                # gen_rules_catalog.py · check_examples.py · sync_agent_skills.py · check_repo_hygiene.py · smoke_mcp.py · bench.py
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
python scripts/check_examples.py           # 自带通用规则包 / 方法论验收（通用级 / 无项目字段 / 规则完整 / fixtures）
python scripts/gen_rules_catalog.py --check  # docs/rules-catalog.md 与仓库同步
python scripts/check_repo_hygiene.py       # 仓库卫生门禁（无本机绝对路径 / 密钥模式 / 私密信息）
```

## 参与贡献与治理

- 贡献方式（提交 Issue、提交规则包或方法论、修改代码、运行门禁）：[CONTRIBUTING.md](CONTRIBUTING.md)
- 维护机制（维护者职责、审核标准、合并条件、发版与版本号规则）：[GOVERNANCE.md](GOVERNANCE.md)
- 安全问题私下报告：[SECURITY.md](SECURITY.md) · 社区准则：[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)

**贡献门禁（每次 PR 自动执行）**：三平台测试矩阵 · 示例规则包 / 方法论验收 · 通用规则目录同步（`gen_rules_catalog.py --check`）· 仓库卫生检查 · Skill 入口一致性。规则包 / 方法论类贡献的附加要求：附带 fixtures，写明版本号与适用层级（通用级 / 项目级）。

## 设计边界

- 方法论导入是结构化解析（表格 `G-*` / `R*`、`scripts/`、规则文件）；纯散文只进审计清单（可选 LLM 抽取草稿，标注人工确认）。模板脚本需按项目修改 CONFIG。
- LLM 评审只给建议（`warn` / `review`），默认关闭，不能单独作为拦截。
- `review` 默认不阻断发布前验收（规则包可设 `gate.require_review` 分段启用）。
- 分享签名是本地 HMAC（非 PKI）；规则包仅接收 JSON。
- 浏览器走查测试依赖 Playwright + 本机 Chrome（缺失时自动 skip）；`daemon` 常驻服务支持 macOS / Linux（Windows 无 daemon，但 CLI / 看板 / 钩子跨平台可用）。
- 只读被监理项目：除登记时写 `.supervision/project.json` 与可选的钩子配置外，不修改项目任何文件。

## License

[MIT](LICENSE)
