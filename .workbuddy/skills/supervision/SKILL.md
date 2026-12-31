---
name: supervision
description: 工程监理——当用户要求给项目做监理、跑规范检查、问能不能出包/发布、看违规清单或接入别人的方法论，或你正要/刚刚改完项目文件，或刚接通 MCP/Skill 需要主动提议建立监理门禁规则（并说清通用级 / 项目级）时，用 Project Supervision（规则包 / 方法论模板）执行 主动提议门禁 → 自动检查 → 按 findings 修复 → gate；未豁免 block 清零前不得声称可出包，出口以 gate 为准，review 必须人工签核。触发词：监理、规范检查、门禁、能不能出包、能不能发布、接入方法论、建立规则、supervision。
---

# 工程监理：用 Project Supervision 给项目体检、把关出口

把「规范」变成可执行的门禁：项目登记进 Project Supervision 后，用规则包 / 方法论模板检查，按 `findings[].fix` 修，出口用 `supervision gate` 拦截。平台本地运行（Python 3.10+，仅标准库），三种使用面：localhost 网页看板、CLI `supervision`、MCP（stdio）。

## 自动监理（硬规则：用户不会手动点检查）

- **每次写入 / 修改项目文件后，必须立刻调用 `supervision_check {project}`**（MCP）或 `supervision check --project <id>`（CLI）；有未豁免 block 就按 `findings[].fix` 修到没有拦截再继续。不要把「改完了」当成「检查过了」；结束回复前必须有一次最新检查结果（block=0 才可以说通过/可交付）。
- 三道自动通道（任一开启，用户都不用手点）：
  1. **Agent 钩子（最强）**：`supervision_agent_hooks {action: "install", project}` / CLI `supervision agent-hooks install [--project <id>] [--scope global] [--agent all|qoder|claude|workbuddy|trae|codex]`。安装后：每次 Write/Edit 自动跑 `supervision hook post-edit`（有拦截 → 退出码 2，把问题和「怎么改」回传给你）；`Stop` 钩子在拦截未清零或改动未检查时**不让你结束回复**；`SessionStart` 会提示本会话受监理。支持 5 家（按本机装了的 Agent 自动识别）：Qoder CN（`.qoder/settings.local.json` · `~/.qoder-cn/settings.json`）、Claude Code（`.claude/*`）、WorkBuddy / CodeBuddy（`.codebuddy/settings.local.json` · `~/.codebuddy/settings.json`）、Trae（`.trae/hooks.json` · `~/.trae-cn/hooks.json`）、Codex（`.codex/hooks.json` · `~/.codex/hooks.json`）。提醒用户：WorkBuddy Code CLI 与 Codex 需在 `/hooks` 面板信任一次新钩子；Trae 需在 设置 → Hooks 把运行方式设为「本地自动运行」。用户经网页登记或 `supervision quickstart` 时默认已装好；没装就顺手装上。
  2. **看板 / 守护进程心跳**：`supervision start`（或 `supervision daemon install`）每 2 秒盯文件，改完约 4 秒内自动检查、SSE 推送看板、写监理日志「自动检查」。
  3. **MCP 自动刷新**：`supervision_status` 发现项目有改动会先自动补检再返回（`auto_checked` 列出补检的项目）；`supervision_check` 永远可用。
- **用户说「把自动监理装上」/ 贴来设置页的「复制安装提示词」**：你自己就能装完，不需要用户点页面或敲命令——调用 `supervision_agent_hooks {action: "install", scope: "global", agent: "all"}`（一次给本机所有 Agent 装全局钩子；没配 MCP 时运行 `supervision agent-hooks install --scope global`）→ 再 `supervision_agent_hooks {action: "status"}` 核对 → 把返回的 `targets` / `next`（还差哪步确认：WorkBuddy、Codex 的 `/hooks` 信任一次，Trae 设「本地自动运行」）用大白话告诉用户。项目级同理：`{action: "install", scope: "project", project: "<id>"}`。
- 不要等用户催检查；用户只看结果、确认或放行（页面已无手动「检查一下 / 做一次验收」按钮：检查全自动、可交付自动判定）。
- **用户在看板「督促 AI 修复」的条目**：`supervision_status` 的项目行 / `supervision_check` 返回里带 `pending_nudges` 时（含 `rule / file / message / fix`），必须按每条 `fix` 立即修复并 `supervision_check`，直到 `pending_nudges` 清空（对应 finding 消失后平台自动消除）；装了 Agent 钩子时它也会在 `Stop` 时拦住你，不得忽略。用户在看板对某条问题点「删除」= 彻底不显示（记录里可恢复），不改变规则与代码。

## 接通后先做：主动提议建立监理门禁规则（说清 通用级 / 项目级）

接通（MCP / Skill）后不要等用户自己提「要查什么」：先 `supervision_status` 看项目；对**已登记但一个规则包 / 方法论都没绑**的项目，或用户刚让你给某个项目上监理时，**主动向用户提议建立监理门禁规则**：

1. 先看项目（类型、目录里有什么：docs / 源码 / 素材 / 导出物…），别连环追问；信息不够只问 1-2 个关键的。
2. 给 **2-3 条具体建议**（每条：名字 + 查什么 + 拦还是提醒 + 层级），例如：
   - 任意软件：通用级 `common.anti-patterns`（调试输出 / 硬编码密钥 → 拦截；TODO 无主 / 缺 PRD → 提醒）+ 通用级 `prd.docs`（PRD 与真值表 → 提醒）；要整套工程钢架 → 通用级方法论 `steel-frame`。
   - 游戏：通用级 `art.pixel-basics` / `art.export-budget` + 通用级方法论 `game-engineering-methodology`；想做 RPG 但没头绪 → 指导型 `rpg-design`（不是门禁）± 可选底线规则包 `rpg.design-baseline`。
   - 只查这个项目自己的文档 / 脚本 / 命令 → 新建**项目级**规则包（`scope: "project"` + `project: "<项目 id>"`）。
   - 仓库自带的通用规则清单与选用建议见 `docs/rules-catalog.md`（5 个规则包 · 4 个方法论 · 11 个内置原子）。
3. **每条都必须说清层级**：「通用级（任何项目都能绑）」还是「项目级（只属于项目 <id>）」。此后凡是对用户提到规则包 / 方法论，都要带上层级（工具返回里的 `scope_label` 可直接复述）。
4. **先问用户要不要，再动手**：用户没确认前不要 import / create / attach；一次别装太多（2-3 条即可）。
5. 用户同意后：通用级用 `supervision_import_rulepack` / `supervision_import_methodology`（缺省通用级）→ `supervision_attach`；项目级用 `supervision_rulepack_create {manifest, fixtures, scope: "project", project: "<项目id>"}`（或导入时带 scope/project）→ `supervision_attach` → `supervision_check`。

| 规则查什么 | 层级 | 怎么建 |
| --- | --- | --- |
| 跨项目可复用的规范（命名 / 禁用词 / 体积 / 文档 / 素材约定…） | **通用级** `scope: "generic"` | 导入自带或已有的；`supervision_rulepack_create` 不传 scope（缺省通用级） |
| 只查某个项目自己的文档 / 脚本 / 命令 | **项目级** `scope: "project"` + `project: "<项目 id>"` | 创建时传 `scope: "project"` + `project`；别的项目绑定 / 引用会被拒 |

## 开工（每次会话先确认三件事）

1. **命令在不在**：`supervision --version`。不在：在 Project Supervision 仓库根目录执行 `pip install -e .`（或 `python3 -m supervision ...` 免安装直接用）。
2. **目标项目登记了没有**：`supervision list`（或 MCP `supervision_status`）。没有就登记——**登记前必须先经用户明确同意**（登记会写入目标项目的 `.supervision/project.json`、`.qoder/settings.local.json` 并开始自动检查）；用户只是让你看别的项目 / 改代码时，**不要顺手把没提过的目录登记成项目**：
   - 一条命令：`supervision quickstart <项目路径> --examples`（自动探测 assets/docs/source/ignore → 生成配置 → 导入示例规则包 → 登记 → 装自动监理钩子 → 首次检查）
   - 只登记：`supervision add <路径> --rulepacks a,b`（规则包先 `supervision rulepack import <目录|zip>`）
3. **MCP 没有就退回 CLI**：MCP 工具 31 个，**平台全部功能都可以只靠对话完成（用户不必自己点页面或敲命令）**——项目：`supervision_add_project`（detect + 首次检查）/ `supervision_remove_project` / `supervision_status`（自动刷新）；规则包：`supervision_rulepack_list` / `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_rulepack_export` / `supervision_rulepack_remove` / `supervision_compose_rulepack`（组合规则包：规则复用 + 调严 + 要求本人确认）；方法论：`supervision_methodology_list` / `supervision_import_methodology` / `supervision_methodology_apply` / `supervision_methodology_remove`；绑定：`supervision_attach`；检查/报告/门禁：`supervision_check` / `supervision_report` / `supervision_gate`；治理：`supervision_waive` / `supervision_signoff`（需用户确认）/ `supervision_baseline`（存量基线：show / update 只减不增 / clear——旧问题不阻断、新增照常拦；update 扩大/新建要 force 并先向用户说明）/ `supervision_relocate_project`（项目目录搬走重新定位）；启停与日志：`supervision_set_paused` / `supervision_journal`；自动监理钩子：`supervision_agent_hooks`；命令白名单：`supervision_allow_command`（command 规则报「命令不在 commands.allow 白名单」时，把要放行的命令告诉用户，经同意后调它：`{project, bin, args_prefix}`）；其他：`supervision_config` / `supervision_insights` / `supervision_doctor` / `supervision_demo`；可选（按需别每次调）：`supervision_brief`（一页项目简报：状态 / 在查什么 / 当前问题与怎么改 / 上次验收——要汇报或把上下文给别的 Agent 时才用）、`supervision_guidance`（指导型方法论：用户说「我想做一个 RPG / 第一次做某类东西」时按主题取「怎么做」的指南——不是检查规则；默认返回 6000 字，大文档传 `offset` 翻页——见返回的 `next_offset` / `total_chars`，别一次把几十万字全拉进上下文）、MCP resources（`supervision://projects/<id>/brief` 等，拉取式）、prompt `project-review`。未配置 MCP 时用下方等价 CLI。

## 纯对话配置（用户不想点页面时，由你完成全部配置）

1. `supervision_import_rulepack {path: "<规则包目录或 zip 的绝对路径>"}`（导入规则包）
2. `supervision_add_project {path: "<项目目录绝对路径>", name?: "...", rulepacks: ["..."]}`：`detect` 默认 true（缺失时自动探测写入 `.supervision/project.json`），`check` 默认 true（立即首次检查并返回每个通道的 status/summary）
3. `supervision_agent_hooks {action: "install", project: "<id>"}`（装自动监理钩子：AI 写完自动检查、拦截未修完不让停）
4. `supervision_import_methodology {path}`（导入 = 产出规则 + 自动打成一个规则包；在「规则包」里带「来自方法论」标）→ `supervision_attach {project, methodologies: ["..."]}`（= 把它的规则包绑到项目 + 接入检查程序）
5. `supervision_check {project}` → `supervision_gate {project, stage: "pack"|"release"|"export"}`
6. 改 `.supervision/project.json` 等文件前先告诉用户会写哪些文件；`supervision_waive` / `supervision_signoff` 必须先得到用户明确同意。
7. 其余常用：`supervision_compose_rulepack {name, rules: [{ref, severity?}], require_review?}` 做「组合规则包」（挑已有规则打成一包：合并多来源 / 把某条提醒升为拦截 / 要求发布前验收本人确认——原「策略」并入这里）；`supervision_rulepack_create`（manifest + fixtures 直接建包）；`supervision_rulepack_export` / `supervision_rulepack_remove`；`supervision_methodology_remove`；`supervision_config` 读写全局配置；`supervision_set_paused` 启停 / `supervision_journal` 看日志；`supervision_insights` / `supervision_doctor` / `supervision_demo` / `supervision_remove_project`。

## 概念模型（定位）：方法论 → 规则 → 规则包 → 项目

- **规则** = 最小单元，真正执行检查的就是它。规则**可复用**：同一个规则 id 可以被任意多个规则包编入（`ref` 引用，不复制定义；原规则包更新，组合包里的那条跟着变）。
- **规则包** = 把若干规则打成一包（可来自不同来源；可调严：把某条「提醒」升为「拦截」、要求发布前验收时本人确认）。**规则包是唯一绑到项目上的东西**（可绑多个，全部生效；同一条规则命中多个包按最严算、不重复跑）。
- **方法论** = 别人/用户的「整套做法」（文档：门禁 / 红线 / 指南 + 可选**检查程序** + 可选规则文件）——只是**导入来源**：每个**检查程序生成 2 条规则**（已接入项目 + 能跑通）、规则文件原样成为规则，自动打成一个规则包（带「来自方法论」标）；**门禁 / 红线是文字要求，不会自动逐条检查**；绑定方法论 = 绑它产出的规则包 + 接入检查程序。
- **「策略」已取消**：原策略的「多包合并 / 调严 / 本人确认」现在都由「组合规则包」（`supervision_compose_rulepack`）承担；不要再用 `strategy_*` 工具或向用户提「策略」。
- **通用级 vs 项目级（归属）——你（AI）自己判断并在调用里声明**：只给某个项目用的检查（查该项目自己的文档 / 脚本 / 命令）→ 项目级 `scope: "project"` + `project: "<项目id>"`；跨项目可复用的通用规则（命名 / 禁用词 / 体积 / 文档链接…）→ 通用级 `scope: "generic"`（缺省）。入口：`supervision_rulepack_create {manifest, fixtures, scope?, project?}`（scope/project 会写进 manifest；也可直接写在 manifest 里）、`supervision_import_rulepack {path, scope?, project?}`、`supervision_import_methodology {path, scope?, project?}`（CLI 同名 `--scope generic|project --project <id>`；不给 scope/project 就沿用清单自己的，缺省通用级）。**项目级只属于那个项目**：别的项目绑定 / 引用 / 勾选都会被拒（错误含「项目级」）；用项目级规则做组合包，组合包自动继承该项目归属；方法论生成的规则包继承方法论归属。`supervision_rulepack_list` / `supervision_methodology_list` 每项带 `scope` / `project`，动手前可先查。
- **用户说「给这个项目做监理 / 立个规矩」——只写规则包**：把规范写成 Rulepack v0（能用 builtin 原子就用原子，其次 command / script；llm 只作 advisory；如果是「要交代给 AI 的注意事项/提示词」而不是检查，写成 `kind: "prompt"` 规则——`check.prompt` 正文，不阻断不进统计，按需出现在 brief 里）+ fixtures（good 全过、bad 至少一条失败），调 `supervision_rulepack_create {manifest, fixtures}` 建包 → `supervision_attach {project, rulepacks: ["<id>"]}` 绑定 → `supervision_check`。**不要顺手写方法论**：只为一个项目用不需要方法论——方法论不是给单个项目写的。
- **需要合并规则 / 更严 / 一包多绑 —— 组合规则包**：`supervision_compose_rulepack {name, rules: [{ref: "<已有规则 id>", severity: "block"?}], require_review: ["release"]?}`（引用已有规则复用；每条规则的默认级别可用 severity 覆盖）→ `supervision_attach {project, rulepacks: ["<新包 id>"]}`。用户在网页「监理库 → ＋ 组合规则包」也能点选。
- **用户要把自己的方法论 / 一堆脚本 / 长文档接进来**：照 `docs/authoring-methodology.md`——文档放 `docs/`（可拆篇）、脚本放 `scripts/`（每个脚本自动成为程序 → 生成 installed + run 两条规则）、能自动判的写成 `rules/*.json` 或 `methodology.json` 的 `gates[]`；`supervision methodology import <目录|zip|md> --json` 看 `gate_count / redline_count / program_count / rulepacks / warnings` → `apply` → `use` → `check`；几十万字 / 几百个脚本都接得住（外部规则并发执行、跨进程规则缓存、指南按 offset 翻页）。
- **用户说「把这套做法沉淀成方法论 / 给别的项目复用」——才写方法论**：生成一个目录或 zip：`methodology.json`（`schema: "methodology/v0"`；`id`、`name`、`gates[]`（id/name/type/checker/fix）、`redlines[]`、`programs[]`（name/install_to/run）、`rulepack_path` 指向自带规则文件）或 `SKILL.md` + Markdown 门禁表（`G-*` 门禁、`R*` 红线）；能自动判的门禁配检查程序放 `scripts/`，要固化的检查写成 `rulepack.json` / `*.rulepack.json`（不限量）→ `supervision_import_methodology {path}` → 任何项目 `supervision_attach {project, methodologies: ["<id>"]}`（模板带程序时一并接入；纯文字只有清单、不能绑定）。
- 口诀：**要「立规矩」→ 规则包；要「合并 / 调严 / 要求本人确认」→ 组合规则包；要「整套做法跨项目复用」→ 方法论（导入出规则 + 自动打包）。不建组合包也能用，不写方法论也能查。**
- **领域中立 + 任意语言的检查程序**：平台不假设项目类型或语言（示例里的像素美术/PRD 只是示例）。规则用 `when.include` glob 圈文件，哪门语言都行。检查程序三种写法都能跑：① `command` 规则跑项目里的命令（python3 / pytest / npm / go / 编译好的二进制）：**若 check 报「命令不在 commands.allow 白名单中」，把要运行的那条命令告诉用户、征得同意后调 `supervision_allow_command {project, bin, args_prefix}`（或 `supervision allow-command --project <id> --bin python3 --prefix tools/check.py`）放行**，再 check；② `script` 规则跑规则包自带脚本：`.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua`，其它语言在脚本首行写 `#!` 或做成可执行文件即可；③ 方法论 `programs[]`：`.py/.js/.sh/.rb/.pl/.php/.lua` 或 `#!` 自动推导 run，其它语言显式 `run`（如 `["go","run","."]`），绑定模板自动带白名单。**跑不起来时看 finding 的 message：会明确写缺什么（解释器不在 PATH / 缺文件 / 未信任 / 未白名单），按其提示修。**
- **缺运行环境（找不到解释器：node/ruby/python3…）**：`supervision_doctor`（或 `supervision doctor`）会列出缺哪个工具、哪条规则/方法论需要它；把要装的告诉用户，经同意后调 `supervision_doctor {fix: true}`（或 `supervision doctor --fix`）一键安装（macOS 有 Homebrew 直接装；其它系统返回可复制的命令）；用户在网页「设置 → 运行环境」也能一键装。装好后重新 check。**启动项目/看板**用仓库根的 `./start.sh`（macOS 双击 `start.command`、Windows `start.bat`）或 `supervision start` —— 启动时会自动预检并自动装缺的运行环境。

## 更新已有的规则包 / 方法论（先认 id：不要删、不要换 id）

- **id 是身份、version 是版本**：每行 `supervision_rulepack_list` / `supervision_methodology_list` 都有 `id` / `version`；动手前先看清要改的是哪个 id。
- **更新规则包**：保持 `id` 不变，改 rules / fixtures，`version` 按 semver 升（如 1.0.0 → 1.1.0）→ `supervision rulepack test <目录>`（或 import 自动试跑）→ `supervision_import_rulepack {path}` / `supervision_rulepack_create {manifest, fixtures}`（写操作会弹面板确认）→ **同一 id 重新导入自动替换旧安装副本**；已绑定的项目不用解绑/重绑，下次 `supervision_check` 自动用新版。**不要先 `rulepack_remove`**（会连同解绑）。
- **更新方法论**：保持 `id`、升 `version`，改文档 / `scripts/` / 规则文件 → `supervision_import_methodology {path}`（替换模板 + 重新生成 `<id>.gates`）→ `use` 绑定保留、下次 check 自动用新版。**程序脚本**：`methodology apply` 只补缺失——新增程序再 apply 一次；**已拷进项目的同名脚本不会被覆盖**（改了内容要显式更新项目里那个脚本，或换 `install_to`）。
- 层级（通用级 / 项目级）重新导入时保持一致（同样的 `scope` / `project` 或写进 manifest）；只有做全新一套才换新 `id`；同 id 不保留旧版并存。

## 工作流程

1. **看状态**：`supervision_status`（自动补检有改动的项目；或 `supervision list` + `supervision report --project <id>`）。
2. **跑检查**：MCP `supervision_check {project, lane?}` 或 `supervision check --project <id>`（全通道；`--lane <通道>` 单通道；`--json` 拿 `report.json`）。退出码：`0` 无未豁免 block / `1` 有 block / `2` 用法配置错 / `3` 内部错。**每次改完文件都要跑**（装了钩子会自动跑并把拦截回传给你）。
3. **按 fix 修**：逐条读 `findings[].fix` 改文件，block 必须清零。多通道项目每个通道独立报告，都要看。
4. **豁免与签核（要用户确认，不要自作主张）**：
   - 豁免（先不管）：`supervision waive <rule> --glob <glob> --reason ... [--expires YYYY-MM-DD] --owner ... --project <id>`（不填 expires = 长期有效，直到用户手动恢复；填了到期自动失效；**不要用 waive 掩盖 block 来"通过"**）。
   - `review` 级项必须人工签核：`supervision signoff <rule> --reason ... [--owner] [--expires] --project <id>`（由用户/负责人签，AI 不得代签）。
5. **出口门禁**：`supervision gate --project <id> --stage pack|release|export [--verify-only] [--format json]`。**check 通过 ≠ gate 通过**：gate 还会校验通过戳（stamp）、快照是否过期（`stale_stamp` / `report_stale`）、未签核 review（`unsigned_review`）。是否可出包/可发布一律以 gate 的 `ok` / 退出码为准。
6. **方法论模板**：`supervision methodology import <目录|zip|md>` 导入别人的方法论；`supervision methodology use <模板> --project <id>` 绑定（配置即加载：模板规则包自动成独立通道 + 程序命令白名单）；模板带程序时 `supervision methodology apply <模板> --project <id>`（只写缺失文件，不覆盖）。MCP 用 `supervision_methodology_apply`。

## 硬规则

- **写操作审批（平台强制，面板确认）**：登记/移除项目、绑定/解绑、导入/创建/组合/卸载规则包与方法论、装/卸钩子、放行命令、豁免、签核、改基线、重定位、启停、demo、doctor fix、改全局配置——调用时若没带有效 `approval_id`，平台**不执行**，返回 `needs_approval: true` + `approval_id` + `approval.summary`。把「AI 请求：<summary>」告诉用户，请他在**看板任意页面顶部的确认条**点「允许」或「拒绝」（没开看板就让他运行 `supervision approvals allow <id>`）；用户允许后带上同一个 `approval_id` 以相同参数重试同一调用才会真正执行（一次性，15 分钟有效，参数不同作废）。不得伪造/复用 `approval_id`，不得把 pending 说成已完成。只读工具（`status` / `check` / `report` / `gate` / `list` / `brief` / `guidance` / `journal` / `insights`）不需要审批。不得自行扫描磁盘或顺手登记其它目录。
- **未豁免 block 清零前，不得声称项目"可出包 / 可发布 / 通过"**；引用具体 findings 的 `rule_id` 与 `file`。
- **check 通过 ≠ gate 通过**；出口结论只引用 `supervision gate` 的结果。
- **不得用 waive 掩盖 block**；豁免必须由用户确认，且带规则、glob、原因、负责人（到期日可选：不填 = 长期有效，由用户决定）。
- **review 项不得代签**：提示用户运行 `supervision signoff`。
- 修复优先改项目文件，不要改规则包 / 降 severity 来"让它过"；规则不合适就告诉用户，由用户决定豁免、调规则级别（组合规则包）或换规则包。
- 每次 check 会写报告 / state / stamp 到 `~/.supervision/projects/<id>/`（或 `$SUPERVISION_HOME`）；敏感文件（`.env*` / `*.pem` / `*.key` 等）永不进快照与报告。

## 排障与文档

- 给用户解释时说人话：block=拦截 / warn=提醒 / review=待确认；问题卡片上的动作：「先不管」= 豁免（可限期/长期，记录里可恢复）；「删除」= 彻底不显示这一条（记录里可恢复）；「督促 AI 修复」= 登记督促项（AI 下次 status/check / 钩子触发时必须修，见 pending_nudges）；网页**已无「检查一下 / 做一次验收」按钮**——检查全自动、页面自动显示「可交付 / 还不能交付 + 原因」；只有自动监理没运行时详情页才出现备用「立即重查」（= `supervision check`）；`supervision gate` 只用于 pre-push 钩子 / CI / Agent 交付前出口校验（网页不展示验收计数）。资源库「删除」= 彻底删除并自动解绑，项目上「解绑」= 只从该项目拿掉。`supervision_rulepack_remove` 遇到被组合规则包复用会返回 409（先删/改组合包）。
- 自动监理状态：`supervision agent-hooks status`；`/api/v1/auto` 返回看板心跳（watch.alive）+ 钩子安装情况 + 各项目是否「有改动未检查」。
- `supervision doctor [--project <id>]`：逐项 ✓/!/✗ + 修复命令。
- 配置项目：`docs/CONFIGURE.md`；全套操作：`docs/OPERATIONS.md`；规则包规范：`docs/rulepack-spec.md`；MCP：`docs/mcp.md`；自带通用规则总览：`docs/rules-catalog.md`（导入前先看它）；**接入用户自己的方法论 / 脚本 / 长文档**：`docs/authoring-methodology.md`（支持格式、目录摆法、大输入实测、排错）。
- 网页看板：`supervision start` → `http://127.0.0.1:9211/`；没有项目时可一键生成示例工作区（`supervision demo`）。
