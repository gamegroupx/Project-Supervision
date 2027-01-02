---
name: supervision
description: 工程监理——当用户要求为项目执行监理、运行规范检查、询问能否出包或发布、查看违规清单或导入既有方法论，或 Agent 正在或刚刚修改项目文件，或刚接通 MCP/Skill 需主动提议建立监理门禁规则（并说明通用级 / 项目级）时，使用 Project Supervision（规则包 / 方法论模板）执行：提议门禁规则 → 自动检查 → 按 findings 修复 → gate；未豁免 block 清零前不得声称可出包，出口以 gate 为准，review 必须人工签核。触发词：监理、规范检查、门禁、能不能出包、能不能发布、接入方法论、建立规则、supervision。
---

# 工程监理：用 Project Supervision 为项目执行检查并把关出口

将「规范」转化为可执行的门禁：项目登记进 Project Supervision 后，使用规则包 / 方法论模板执行检查，按 `findings[].fix` 修复，出口由 `supervision gate` 拦截。平台本地运行（Python 3.10+，仅标准库），提供三种使用面：localhost 网页看板、CLI `supervision`、MCP（stdio）。

## 自动监理（硬规则：用户无需手动触发检查）

- 每次写入 / 修改项目文件后，必须立刻调用 `supervision_check {project}`（MCP）或 `supervision check --project <id>`（CLI）；存在未豁免 block 时按 `findings[].fix` 修复至无拦截再继续。不得将「已修改」视为「已检查」；结束回复前必须有一次最新检查结果（block=0 才可表述为通过 / 可交付）。
- 三条自动通道（任一开启即无需用户手动触发）：
  1. Agent 钩子（最强）：`supervision_agent_hooks {action: "install", project}` / CLI `supervision agent-hooks install [--project <id>] [--scope global] [--agent all|qoder|claude|workbuddy|trae|codex]`。安装后：每次 Write/Edit 自动运行 `supervision hook post-edit`（存在拦截时退出码 2，回传问题与修复建议）；`Stop` 钩子在拦截未清零或改动未检查时不允许结束回复；`SessionStart` 会提示本会话受监理。支持 5 类 Agent（按本机已安装的 Agent 自动识别）：Qoder CN（`.qoder/settings.local.json` · `~/.qoder-cn/settings.json`）、Claude Code（`.claude/*`）、WorkBuddy / CodeBuddy（`.codebuddy/settings.local.json` · `~/.codebuddy/settings.json`）、Trae（`.trae/hooks.json` · `~/.trae-cn/hooks.json`）、Codex（`.codex/hooks.json` · `~/.codex/hooks.json`）。需提醒用户：WorkBuddy Code CLI 与 Codex 需在 `/hooks` 面板信任一次新钩子；Trae 需在 设置 → Hooks 将运行方式设为「本地自动运行」。用户经网页登记或 `supervision quickstart` 时默认已安装；未安装时一并安装。
  2. 看板 / 守护进程心跳：`supervision start`（或 `supervision daemon install`）每 2 秒监听文件，修改后约 4 秒内自动检查、SSE 推送看板、写监理日志「自动检查」。
  3. MCP 自动刷新：`supervision_status` 发现项目有改动时先自动补检再返回（`auto_checked` 列出补检项目）；`supervision_check` 始终可用。
- 用户提出「把自动监理装上」，或粘贴设置页的「复制安装提示词」：Agent 可直接完成安装，用户无需操作页面或执行命令——调用 `supervision_agent_hooks {action: "install", scope: "global"}`（未指定 agent 时只为本机调用方 Agent 自己所在平台安装全局钩子；要装其他平台或全部检测到的平台需显式传 `agent` 并在用户确认条中确认；未配置 MCP 时运行 `supervision agent-hooks install --scope global`）→ 再执行 `supervision_agent_hooks {action: "status"}` 核对 → 将返回的 `targets` / `next`（尚需用户一次性确认的步骤：WorkBuddy、Codex 的 `/hooks` 信任一次，Trae 设为「本地自动运行」）以简明语言告知用户。项目级同理：`{action: "install", scope: "project", project: "<id>"}`。
- 不应等待用户催促检查；用户只看结果、确认或放行（页面已无手动「手动检查 / 手动验收」按钮：检查全自动执行，可交付自动判定）。
- 用户在看板点击「督促 AI 修复」的条目：`supervision_status` 的项目行 / `supervision_check` 返回中带 `pending_nudges` 时（含 `rule / file / message / fix`），必须按每条 `fix` 立即修复并调用 `supervision_check`，直至 `pending_nudges` 清空（对应 finding 消失后平台自动消除）；装有 Agent 钩子时 `Stop` 钩子同样会拦截，不得忽略督促项。用户在看板对某条问题点击「删除」表示彻底不显示（记录中可恢复），不改变规则与代码。

## 接通后先做：主动提议建立监理门禁规则（说清 通用级 / 项目级）

接通（MCP / Skill）后不应等待用户先提出检查内容：先调用 `supervision_status` 查看项目；对已登记但未绑定任何规则包 / 方法论的项目，或用户要求为某项目建立监理时，主动向用户提议建立监理门禁规则：

1. 先查看项目（类型、目录构成：docs / 源码 / 素材 / 导出物等），不要连环追问；信息不足时仅询问 1-2 个关键问题。
2. 给出 2-3 条具体建议（每条含：名称、检查内容、级别（拦截 / 提醒）、层级），例如：
   - 任意软件：通用级 `common.anti-patterns`（调试输出 / 硬编码密钥按拦截处理；TODO 无主 / 缺 PRD 按提醒处理）+ 通用级 `prd.docs`（PRD 与真值表 → 提醒）；需要整套工程钢架时选用通用级方法论 `steel-frame`。
   - 游戏：通用级 `art.pixel-basics` / `art.export-budget` + 通用级方法论 `game-engineering-methodology`；需要 RPG 设计指导时选用指导型 `rpg-design`（非门禁），可搭配可选底线规则包 `rpg.design-baseline`。
   - 仅检查某项目自身的文档 / 脚本 / 命令时，新建项目级规则包（`scope: "project"` + `project: "<项目 id>"`）。
   - 仓库自带的通用规则清单与选用建议见 `docs/rules-catalog.md`（5 个规则包 · 4 个方法论 · 11 个内置原子）。
3. 每条建议必须说明层级：「通用级（任何项目均可绑定）」或「项目级（只属于项目 <id>）」。此后向用户提及规则包 / 方法论时，一律带上层级（工具返回的 `scope_label` 可直接复述）。
4. 先征询用户意愿，再执行：用户确认前不得 import / create / attach；单次安装数量保持适度（2-3 条即可）。
5. 用户同意后：通用级用 `supervision_import_rulepack` / `supervision_import_methodology`（缺省通用级）→ `supervision_attach`；项目级用 `supervision_rulepack_create {manifest, fixtures, scope: "project", project: "<项目id>"}`（或导入时带 scope/project）→ `supervision_attach` → `supervision_check`。

| 规则查什么 | 层级 | 怎么建 |
| --- | --- | --- |
| 跨项目可复用的规范（命名 / 禁用词 / 体积 / 文档 / 素材约定等） | 通用级 `scope: "generic"` | 导入自带或已有的；`supervision_rulepack_create` 不传 scope（缺省通用级） |
| 只查某个项目自身的文档 / 脚本 / 命令 | 项目级 `scope: "project"` + `project: "<项目 id>"` | 创建时传 `scope: "project"` + `project`；其他项目绑定或引用会被拒绝 |

## 开始工作（每次会话先确认三件事）

1. 命令是否可用：`supervision --version`。不存在时：在 Project Supervision 仓库根目录执行 `pip install -e .`（或以 `python3 -m supervision ...` 免安装直接使用）。
2. 目标项目是否已登记：`supervision list`（或 MCP `supervision_status`）。未登记时先登记——登记前必须经用户明确同意（登记会写入目标项目的 `.supervision/project.json`、`.qoder/settings.local.json` 并开始自动检查）；用户仅要求查看其他项目或修改代码时，不得将未提及的目录登记为项目：
   - 一条命令：`supervision quickstart <项目路径> --examples`（自动探测 assets/docs/source/ignore → 生成配置 → 导入示例规则包 → 登记 → 安装自动监理钩子 → 首次检查）
   - 仅登记：`supervision add <路径> --rulepacks a,b`（规则包先 `supervision rulepack import <目录|zip>`）
3. 未配置 MCP 时改用 CLI：MCP 工具共 31 个，平台全部功能均可仅通过对话完成（用户无需操作页面或执行命令）——项目：`supervision_add_project`（detect + 首次检查）/ `supervision_remove_project` / `supervision_status`（自动刷新）；规则包：`supervision_rulepack_list` / `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_rulepack_export` / `supervision_rulepack_remove` / `supervision_compose_rulepack`（组合规则包：规则复用 + 调严 + 要求本人确认）；方法论：`supervision_methodology_list` / `supervision_import_methodology` / `supervision_methodology_apply` / `supervision_methodology_remove`；绑定：`supervision_attach`；检查/报告/门禁：`supervision_check` / `supervision_report` / `supervision_gate`；治理：`supervision_waive` / `supervision_signoff`（需用户确认）/ `supervision_baseline`（存量基线：show / update 只减不增 / clear——旧问题不拦截、新增项照常拦截；update 扩大或初次新建需要 force，并先向用户说明）/ `supervision_relocate_project`（项目目录移动后重新定位）；启停与日志：`supervision_set_paused` / `supervision_journal`；自动监理钩子：`supervision_agent_hooks`；命令白名单：`supervision_allow_command`（command 规则报「命令不在 commands.allow 白名单」时，将待放行命令告知用户，经同意后调用：`{project, bin, args_prefix}`）；其他：`supervision_config` / `supervision_insights` / `supervision_doctor` / `supervision_demo`；可选（按需调用，不应每次自动调用）：`supervision_brief`（一页项目简报：状态 / 检查内容 / 当前问题与修复建议 / 上次验收——仅在需要向用户汇报或将上下文交给其他 Agent 时使用）、`supervision_guidance`（指导型方法论：用户提出「想做一个 RPG / 第一次做某类东西」等需求时按主题获取「怎么做」的指南——不是检查规则；默认返回 6000 字，大文档传 `offset` 翻页（见返回的 `next_offset` / `total_chars`），不应一次性将数十万字全部读入上下文）、MCP resources（`supervision://projects/<id>/brief` 等，拉取式）、prompt `project-review`。未配置 MCP 时使用下方等价 CLI。

## 纯对话配置（用户无需操作页面，全部配置由 Agent 完成）

1. `supervision_import_rulepack {path: "<规则包目录或 zip 的绝对路径>"}`（导入规则包）
2. `supervision_add_project {path: "<项目目录绝对路径>", name?: "...", rulepacks: ["..."]}`：`detect` 默认 true（缺失时自动探测写入 `.supervision/project.json`），`check` 默认 true（立即首次检查并返回每个通道的 status/summary），`hooks` 默认 true（一并为本项目安装调用方 Agent 自己所在平台的自动监理钩子；`hooks:false` 关闭）
3. `supervision_agent_hooks {action: "install", project: "<id>"}`（安装自动监理钩子：AI 写入后自动检查、拦截未修完不允许停止；未指定 agent 时只装调用方自己所在平台，装其他平台需显式传 `agent`，走确认条）
4. `supervision_import_methodology {path}`（导入 = 产出规则 + 自动打成一个规则包；在「规则包」里带「来自方法论」标）→ `supervision_attach {project, methodologies: ["..."]}`（= 将其规则包绑定到项目 + 接入检查程序）
5. `supervision_check {project}` → `supervision_gate {project, stage: "pack"|"release"|"export"}`
6. 修改 `.supervision/project.json` 等文件前，先告知用户将写入哪些文件；`supervision_waive` / `supervision_signoff` 必须先获得用户明确同意。
7. 其余常用：`supervision_compose_rulepack {name, rules: [{ref, severity?}], require_review?}` 创建「组合规则包」（从已有规则中选取打成一包：合并多来源 / 将某条「提醒」升为「拦截」/ 要求发布前验收时本人确认——原「策略」并入此处）；`supervision_rulepack_create`（manifest + fixtures 直接建包）；`supervision_rulepack_export` / `supervision_rulepack_remove`；`supervision_methodology_remove`；`supervision_config` 读写全局配置；`supervision_set_paused` 启停 / `supervision_journal` 查看日志；`supervision_insights` / `supervision_doctor` / `supervision_demo` / `supervision_remove_project`。

## 概念模型（定位）：方法论 → 规则 → 规则包 → 项目

- 规则 = 最小单元，实际被执行检查的就是它。规则可复用：同一规则 id 可被任意多个规则包编入（`ref` 引用，不复制定义；原规则包更新时，组合包中的该条规则随之生效）。
- 规则包 = 将若干规则打成一包（可来自不同来源；可调严：把某条「提醒」升为「拦截」、要求发布前验收时本人确认）。规则包是唯一绑定到项目上的对象（可绑定多个，全部生效；同一规则命中多个包时按最严级别取值，不重复执行）。
- 方法论 = 团队或用户的「整套做法」（文档：门禁 / 红线 / 指南 + 可选检查程序 + 可选规则文件）——只是导入来源：每个检查程序生成 2 条规则（已接入项目 + 运行通过）、规则文件原样成为规则，自动打成一个规则包（带「来自方法论」标）；门禁 / 红线是文字要求，不会自动逐条检查；绑定方法论 = 绑定其产出的规则包 + 接入检查程序。
- 「策略」已取消：原策略的「多包合并 / 调严 / 本人确认」现在均由「组合规则包」（`supervision_compose_rulepack`）承担；不要再使用 `strategy_*` 工具，也不要向用户提及「策略」。
- 通用级 / 项目级（归属）由 AI 自行判断并在调用参数中声明：只供某个项目使用的检查（检查该项目自身的文档 / 脚本 / 命令）→ 项目级 `scope: "project"` + `project: "<项目id>"`；跨项目可复用的通用规则（命名 / 禁用词 / 体积 / 文档链接等）→ 通用级 `scope: "generic"`（缺省）。入口：`supervision_rulepack_create {manifest, fixtures, scope?, project?}`（scope/project 会写入 manifest；也可直接写在 manifest 里）、`supervision_import_rulepack {path, scope?, project?}`、`supervision_import_methodology {path, scope?, project?}`（CLI 同名 `--scope generic|project --project <id>`；未提供 scope/project 时沿用清单自身声明，缺省为通用级）。项目级内容只属于对应项目：其他项目绑定、引用或勾选都会被拒绝（错误信息含「项目级」）；使用项目级规则创建组合包时，组合包自动继承该项目归属；方法论生成的规则包继承方法论归属。`supervision_rulepack_list` / `supervision_methodology_list` 每项带 `scope` / `project`，操作前可先查询。
- 用户要求「给这个项目做监理 / 立个规矩」时——只写规则包：将规范写成 Rulepack v0（优先使用 builtin 原子，其次 command / script；llm 仅作 advisory；若为「要交代给 AI 的注意事项 / 提示词」而非检查，写成 `kind: "prompt"` 规则——`check.prompt` 正文，不拦截、不计入统计，按需出现在 brief 中）+ fixtures（good 全部通过、bad 至少一条失败），调用 `supervision_rulepack_create {manifest, fixtures}` 建包 → `supervision_attach {project, rulepacks: ["<id>"]}` 绑定 → `supervision_check`。不应顺带编写方法论：仅服务单个项目时使用规则包即可；方法论面向跨项目复用，不为单个项目编写。
- 需要合并规则 / 调严 / 一包多绑时——使用组合规则包：`supervision_compose_rulepack {name, rules: [{ref: "<已有规则 id>", severity: "block"?}], require_review: ["release"]?}`（引用已有规则实现复用；每条规则的默认级别可用 severity 覆盖）→ `supervision_attach {project, rulepacks: ["<新包 id>"]}`。用户在网页「监理库 → ＋ 组合规则包」也可点选。
- 用户要求接入自有方法论 / 脚本集合 / 长文档：按 `docs/authoring-methodology.md`——文档放 `docs/`（可拆篇）、脚本放 `scripts/`（每个脚本自动成为程序，生成 installed + run 两条规则）、可自动判定的写成 `rules/*.json` 或 `methodology.json` 的 `gates[]`；`supervision methodology import <目录|zip|md> --json` 查看 `gate_count / redline_count / program_count / rulepacks / warnings` → `apply` → `use` → `check`；数十万字文档与数百个脚本均可接入（外部规则并发执行、跨进程规则缓存、指南按 offset 翻页）。
- 用户要求「把这套做法沉淀成方法论 / 供其他项目复用」时——才写方法论：生成一个目录或 zip：`methodology.json`（`schema: "methodology/v0"`；`id`、`name`、`gates[]`（id/name/type/checker/fix）、`redlines[]`、`programs[]`（name/install_to/run）、`rulepack_path` 指向自带规则文件）或 `SKILL.md` + Markdown 门禁表（`G-*` 门禁、`R*` 红线）；可自动判定的门禁配套检查程序放 `scripts/`，需固化的检查写成 `rulepack.json` / `*.rulepack.json`（不限量）→ `supervision_import_methodology {path}` → 任何项目 `supervision_attach {project, methodologies: ["<id>"]}`（模板带程序时一并接入；纯文字方法论只有清单、不能绑定）。
- 选用原则：「立规矩」使用规则包；「合并 / 调严 / 要求本人确认」使用组合规则包；「整套做法跨项目复用」使用方法论（导入产出规则 + 自动打包）。不建组合包亦可直接使用规则包；不写方法论亦可执行检查。
- 领域中立、支持任意语言的检查程序：平台不假设项目类型或语言（示例中的像素美术 / PRD 仅为示例）。规则用 `when.include` glob 圈定文件，适用于任意语言。检查程序三种写法均可执行：① `command` 规则运行项目内命令（python3 / pytest / npm / go / 编译好的二进制）：若 check 报「命令不在 commands.allow 白名单中」，将待运行命令告知用户、征得同意后调用 `supervision_allow_command {project, bin, args_prefix}`（或 `supervision allow-command --project <id> --bin python3 --prefix tools/check.py`）放行，再执行 check；② `script` 规则运行规则包自带脚本：`.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua`，其他语言在脚本首行写 `#!` 或做成可执行文件即可；③ 方法论 `programs[]`：`.py/.js/.sh/.rb/.pl/.php/.lua` 或 `#!` 自动推导 run，其他语言显式声明 `run`（如 `["go","run","."]`），绑定模板时自动附带白名单。无法执行时查看 finding 的 message：其中写明缺失项（解释器不在 PATH / 缺文件 / 未信任 / 未白名单），按提示修复。
- 缺少运行环境（找不到解释器：node / ruby / python3 等）：`supervision_doctor`（或 `supervision doctor`）列出缺失工具及依赖它的规则 / 方法论；将待安装项告知用户，经同意后调用 `supervision_doctor {fix: true}`（或 `supervision doctor --fix`）一键安装（macOS 已安装 Homebrew 时直接安装；其他系统返回可复制的命令）；用户在网页「设置 → 运行环境」也可一键安装。安装完成后重新 check。启动项目 / 看板使用仓库根的 `./start.sh`（macOS 双击 `start.command`，Windows 运行 `start.bat`）或 `supervision start`——启动时自动预检并安装缺失的运行环境。

## 更新已有的规则包 / 方法论（先认 id：不要删、不要换 id）

- id 是身份、version 是版本：`supervision_rulepack_list` / `supervision_methodology_list` 的每条记录均含 `id` / `version`；操作前先确认要修改的目标 id。
- 更新规则包：保持 `id` 不变，修改 rules / fixtures，`version` 按 semver 升级（如 1.0.0 → 1.1.0）→ `supervision rulepack test <目录>`（或 import 时自动试跑）→ `supervision_import_rulepack {path}` / `supervision_rulepack_create {manifest, fixtures}`（写操作需面板确认）→ 同一 id 重新导入会自动替换旧安装副本；已绑定项目无需解绑或重绑，下次 `supervision_check` 自动使用新版。不要先 `rulepack_remove`（会连带解绑）。
- 更新方法论：保持 `id`、升级 `version`，修改文档 / `scripts/` / 规则文件 → `supervision_import_methodology {path}`（替换模板 + 重新生成 `<id>.gates`）→ `use` 绑定保留、下次 check 自动使用新版。程序脚本：`methodology apply` 只补缺失文件——新增程序后再 apply 一次；已拷入项目的同名脚本不会被覆盖（若内容已改，需显式更新项目中的该脚本，或更换 `install_to`）。
- 层级（通用级 / 项目级）在重新导入时保持一致（相同的 `scope` / `project`，或写入 manifest）；仅在全新的一套内容时使用新 `id`；同一 id 不保留旧版本并存。

## 工作流程

1. 查看状态：`supervision_status`（自动补检有改动的项目；或 `supervision list` + `supervision report --project <id>`）。
2. 执行检查：MCP `supervision_check {project, lane?}` 或 `supervision check --project <id>`（全通道；`--lane <通道>` 单通道；`--json` 获取 `report.json`）。退出码：`0` 无未豁免 block / `1` 有 block / `2` 用法配置错 / `3` 内部错误。每次修改文件后均需执行（装有钩子时自动执行并回传拦截结果）。
3. 按 fix 修复：逐条阅读 `findings[].fix` 修改文件，block 必须清零。多通道项目中每个通道各有独立报告，均需查看。
4. 豁免与签核（需用户确认，不得自行决定）：
   - 豁免：`supervision waive <rule> --glob <glob> --reason ... [--expires YYYY-MM-DD] --owner ... --project <id>`（不填 expires = 长期有效，直至用户手动恢复；填写后到期自动失效；不得以 waive 掩盖 block 来获得「通过」）。
   - `review` 级项必须人工签核：`supervision signoff <rule> --reason ... [--owner] [--expires] --project <id>`（由用户 / 负责人签署，AI 不得代签）。
5. 出口门禁：`supervision gate --project <id> --stage pack|release|export [--verify-only] [--format json]`。check 通过 ≠ gate 通过：gate 还会校验通过戳（stamp）、快照是否过期（`stale_stamp` / `report_stale`）、未签核 review（`unsigned_review`）。是否可出包 / 可发布一律以 gate 的 `ok` / 退出码为准。
6. 方法论模板：`supervision methodology import <目录|zip|md>` 导入既有方法论；`supervision methodology use <模板> --project <id>` 绑定（配置即加载：模板规则包自动成为独立通道 + 程序命令白名单）；模板带程序时 `supervision methodology apply <模板> --project <id>`（只写缺失文件，不覆盖）。MCP 使用 `supervision_methodology_apply`。

## 硬规则

- 写操作审批（平台强制，面板确认）：登记 / 删除项目、绑定 / 解绑、导入 / 创建 / 组合 / 删除规则包与方法论、安装 / 卸载钩子、放行命令、豁免、签核、修改基线、重新定位、启停、demo、doctor fix、修改全局配置——调用时若未携带有效 `approval_id`，平台不执行，返回 `needs_approval: true` + `approval_id` + `approval.summary`。将「AI 请求：<summary>」告知用户，请用户在看板任意页面顶部的确认条点击「允许」或「拒绝」（未打开看板时由用户运行 `supervision approvals allow <id>`）；用户点击「允许」后，平台立即按原参数执行并记录结果，无需重试；仍带同一 `approval_id` 以相同参数重试只返回已记录的结果，不重复执行（一次性，15 分钟有效，参数不同作废）。不得伪造 / 复用 `approval_id`，不得将 pending 表述为已完成。只读工具（`status` / `check` / `report` / `gate` / `list` / `brief` / `guidance` / `journal` / `insights`）不需要审批。不得自行扫描磁盘，也不得将未提及的目录登记为项目。
- 未豁免 block 清零前，不得声称项目「可出包 / 可发布 / 通过」；引用具体 findings 的 `rule_id` 与 `file`。
- check 通过 ≠ gate 通过；出口结论只引用 `supervision gate` 的结果。
- 不得以 waive 掩盖 block；豁免必须由用户确认，且带规则、glob、原因、负责人（到期日可选：不填 = 长期有效，由用户决定）。
- review 项不得代签：提示用户运行 `supervision signoff`。
- 修复优先修改项目文件；不得通过修改规则包或降低 severity 来使其通过。规则不合适时告知用户，由用户决定豁免、调整规则级别（组合规则包）或更换规则包。
- 每次 check 会将报告 / state / stamp 写入 `~/.supervision/projects/<id>/`（或 `$SUPERVISION_HOME`）；敏感文件（`.env*` / `*.pem` / `*.key` 等）永不进入快照与报告。

## 排障与文档

- 向用户解释时使用统一表述：block=拦截 / warn=提醒 / review=人工确认；问题卡片动作：「豁免」= 该条问题不再提示（可设限期或长期，记录中可恢复）；「删除」= 从问题列表删除该条（记录中可恢复）；「督促 AI 修复」= 登记督促项（AI 下次 status/check 或钩子触发时必须处理，见 `pending_nudges`）。网页已无「手动检查 / 手动验收」按钮：检查全自动执行，页面自动显示「可交付 / 不可交付 + 原因」；仅当自动监理未运行时，详情页才出现备用「重新检查」（= `supervision check`）；`supervision gate` 只用于 pre-push 钩子 / CI / Agent 交付前出口校验（网页不展示验收计数）。资源库「删除」= 彻底删除并自动解绑；项目页「解绑」= 仅从该项目解除绑定。`supervision_rulepack_remove` 遇到被组合规则包复用的情况会返回 409（需先删除或修改组合包）。
- 自动监理状态：`supervision agent-hooks status`；`/api/v1/auto` 返回看板心跳（watch.alive）+ 钩子安装情况 + 各项目是否「有改动未检查」。
- `supervision doctor [--project <id>]`：逐项输出 ✓/!/✗ 与修复命令。
- 配置项目：`docs/CONFIGURE.md`；全套操作：`docs/OPERATIONS.md`；规则包规范：`docs/rulepack-spec.md`；MCP：`docs/mcp.md`；自带通用规则总览：`docs/rules-catalog.md`（导入前先看它）；接入用户自有方法论 / 脚本 / 长文档：`docs/authoring-methodology.md`（支持格式、目录结构、大输入实测、排错）。
- 网页看板：`supervision start` → `http://127.0.0.1:9211/`；无项目时可一键生成示例工作区（`supervision demo`）。
