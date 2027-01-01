# MCP 与 Agent 接入

> 如需将自有方法论、脚本集合或长文档接入平台：见 [docs/authoring-methodology.md](authoring-methodology.md)（含数十万字文档与数百个脚本的容量实测及写法建议）。

`supervision mcp` 是一个本地 stdio MCP Server（newline-delimited JSON-RPC 2.0，不监听端口、无第三方依赖），将监理平台能力提供给支持 MCP 的 AI Agent / 客户端（Claude Desktop、Cursor、Qoder 等）。

## 1. 一键生成配置

```bash
python -m supervision mcp-config                    # 打印可直接粘贴的 JSON（mcpServers 风格）
python -m supervision mcp-config --client vscode    # VS Code 风格（servers + type: stdio）
python -m supervision mcp-config --out ./mcp-supervision.json   # 写入文件
```

仓库根目录另提供 [`.mcp.json`](../.mcp.json)（`python3 -m supervision mcp`）：在支持 `.mcp.json` 的客户端中打开仓库目录（如 Qoder）即可直接发现本 Server，无需手工粘贴。

> 未配置 MCP 时仍可接入：仓库包含 4 个项目级 Agent Skill 入口（`.agents/`（Codex）· `.claude/`（Claude Code）· `.codebuddy/` · `.workbuddy/` 下的 `supervision` Skill，源 `skills/supervision/SKILL.md`，`python3 scripts/sync_agent_skills.py --check` 校验一致）。将仓库根目录提供给 AI 工具，并要求「使用仓库内的 `supervision` Skill 为该项目执行一次监理」，Agent 会按 Skill 流程使用 CLI 完成 状态 → check → 修复 → gate。MCP 与 Skill 可同时存在：可用 MCP 工具时优先使用，否则使用等价 CLI（规则一致）。

输出示例（`command` 为当前 Python，`PYTHONPATH` 指向本仓库，`SUPERVISION_HOME` 指向平台数据目录）：

```json
{
  "mcpServers": {
    "supervision": {
      "command": "/path/to/python3",
      "args": ["-m", "supervision", "mcp"],
      "env": {
        "PYTHONPATH": "/path/to/Project-Supervision",
        "SUPERVISION_HOME": "/path/to/your/.supervision"
      }
    }
  }
}
```

将 `mcpServers.supervision` 合并进客户端的 MCP 配置后重启客户端：

| 客户端 | 配置文件 |
| --- | --- |
| Claude Desktop (macOS) | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Claude Desktop (Windows) | `%APPDATA%\Claude\claude_desktop_config.json` |
| Cursor | `~/.cursor/mcp.json` 或项目内 `.cursor/mcp.json` |
| Qoder | 设置 → MCP（或项目 `.mcp.json`），粘贴同一段 `mcpServers` |
| 其它 MCP stdio 客户端 | 任何接受 `{command, args, env}` 的 stdio 配置 |

> 执行 `pip install -e .` 后，亦可将 `command` 改为 `supervision`、`args` 改为 `["mcp"]`，并省略 `PYTHONPATH`。
> Server 运行期间不向 stdout 输出任何非 JSON-RPC 内容；诊断信息仅输出至 stderr / 日志。

## 2. MCP 规则（`initialize.instructions`）

`initialize` 响应的 `instructions` 字段自带平台规则，Agent 连接后即自动遵守，无需人工粘贴提示词：

0. 自动监理（硬规则）：每次写入 / 修改项目文件后，必须立刻调用 `supervision_check`；存在未豁免 block 时按 `findings[].fix` 修复至无拦截，再继续或结束回复（用户无需手动触发检查）。另有自动通道兜底：Agent 钩子（`supervision_agent_hooks` 可查看 / 安装：写后自动检查并回传拦截，拦截未清零不允许结束）、`supervision_status` 自动补检有改动的项目、看板 / 守护进程心跳。
1. 先 `supervision_status` 查看各项目 / 通道状态（会自动补检有改动的项目），需要全量结果时调用 `supervision_check`。
2. 修复严格按 `findings[].fix`；存在未豁免 block（`severity=block,status=fail`）时不得声称可出包 / 可发布。
3. 出口是否放行以 `supervision gate` 的 `ok` / 退出码为准（CLI `supervision gate --verify-only --stage pack|release|export`），check 通过 ≠ gate 通过。
4. `review` 项必须人工签核（`supervision signoff`）；不得使用 `waive` 掩盖 block——豁免需要负责人与原因（可设到期日或长期，由用户决定）。
5. 方法论模板用 `supervision_methodology_apply` 接入（只写缺失文件，不覆盖）；绑定（规则包 / 方法论）为配置即加载。
5b. 层级（通用级 / 项目级）由 AI 自行判断并在调用参数中声明：只供某个项目使用的检查（检查该项目自身的文档 / 脚本 / 命令）→ `scope: "project"` + `project: "<项目 id>"`（只属于该项目，其他项目不能绑定或引用）；跨项目可复用的通用规则 → `scope: "generic"`（缺省）。`supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_import_methodology` 均接受 `scope` / `project` 参数，返回值带 `scope_label`（通用级 / 项目级）。
5c. 接通后的主动引导：先 `supervision_status` 查看项目；对已登记但尚未绑定任何规则包 / 方法论的项目（或用户要求为某项目建立监理时），主动向用户提议建立监理门禁规则——按项目类型给出 2-3 条具体建议（通用规则包 / 方法论，或为该项目建设项目级规则包；清单与选用建议见 [docs/rules-catalog.md](rules-catalog.md)），每条说明检查内容、级别（拦截或提醒）、是「通用级（任何项目可绑定）」还是「项目级（只属于项目 <id>）」；先征询用户意愿，同意后再执行 import / create / attach，单次安装数量不宜过多。
5d. 向用户提及规则包 / 方法论时，一律带上层级（「通用级」/「项目级」），工具返回的 `scope_label` 可直接复述。
5e. 写操作审批（平台强制，面板确认）：所有写操作工具（`supervision_add_project` / `remove_project`、`attach`、`import_rulepack` / `import_methodology` / `rulepack_create` / `compose_rulepack` / `rulepack_remove`、`methodology_apply` / `methodology_remove`、`agent_hooks` install/uninstall、`allow_command`、`waive` / `signoff`、`baseline` update/clear、`relocate_project`、`set_paused`、`demo`、`doctor` fix、`config` 写入）在没带有效 `approval_id` 时不执行，返回 `needs_approval: true` + `approval_id` + `approval`（含 `summary`）；请用户在看板首页 / 任意页面顶部的确认条点击「允许」或「拒绝」（未打开看板时由用户运行 `supervision approvals allow <id>`）；用户允许后平台立即按原参数执行并记录结果，AI 无需重试（仍带同一 `approval_id` 以相同参数重试只返回已记录的结果，不重复执行；一次性消费，15 分钟过期，参数不一致作废）。只读工具（status / check / report / gate / 列表 / brief / guidance / journal / insights）不需要审批。不得自行扫描磁盘，也不得登记未被提及的项目。
6. 多通道（default + 方法论模板）项目按 `lane` 逐通道出报告，报告带 `lane` 字段。
7. 纯对话即可完成平台全部操作——用户仅需说明目标，无需操作页面或执行命令：项目 `supervision_add_project` / `supervision_remove_project`；规则包 `supervision_rulepack_list` / `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_rulepack_export` / `supervision_rulepack_remove`；方法论 `supervision_methodology_list` / `supervision_import_methodology` / `supervision_methodology_apply` / `supervision_methodology_remove`；组合规则包（规则复用 + 调严，原「策略」并入此处）`supervision_compose_rulepack`；绑定 `supervision_attach`（rulepacks / methodologies）；检查与报告 `supervision_check` / `supervision_report`；出口 `supervision_gate`；豁免 `supervision_waive`、签核 `supervision_signoff`（两者需用户明确确认后才调用）；全局配置 `supervision_config`；洞察 `supervision_insights`；诊断 `supervision_doctor`；示例 `supervision_demo`；启停与日志 `supervision_set_paused`（true=暂停 / false=启动，暂停后监听不再自动检查）/ `supervision_journal`（读监理日志）。典型配置链路：`import_rulepack → add_project（detect/check 默认 true）→ import_methodology → attach → check → gate`。

## 3. 工具一览（31 个，覆盖平台全部功能）

| 工具 | 参数 | 返回（JSON 文本） |
| --- | --- | --- |
| `supervision_status` | `project?`（id 或路径） | 全部或单个项目的 `status / summary / findings 摘要 / skipped / waivers / mutes / pending_nudges`；文件在上次检查后发生变更时，先自动补检再返回（`auto_checked` 列出补检项目）；返回带 `pending_nudges`（用户在看板点击「督促 AI 修复」）时，必须优先按每条 `fix` 修复 |
| `supervision_check` | `project`（必填）、`lane?`（只跑某通道）、`rulepacks?`（临时覆盖绑定集合） | 立即执行一次检查（硬规则：每次写入或修改文件后立即调用）：`exit_code / status / summary / findings / waived / skipped / pending_nudges / manifest_hash / report_path`（多通道时含 `lanes`）；`pending_nudges` = 用户在看板督促修复的条目（对应 finding 消失后自动消除） |
| `supervision_report` | `project`（必填） | 最近一次完整 `report.json`（`report/v0`）+ 文件路径 |
| `supervision_rulepack_list` | — | 已安装规则包（`id / version / verified / rule_count / scope`（通用级或项目级）`/ project`（归属项目）`/ hash`） |
| `supervision_methodology_list` | — | 已导入方法论模板（`gate_count / redline_count / program_count / rulepacks / scope / project`） |
| `supervision_methodology_apply` | `methodology`、`project` | 将方法论模板接入项目：拷贝程序脚本（仅缺失时）、绑定规则包、写 `commands.allow`、写审计清单（返回 `actions`） |
| `supervision_add_project` | `path`、`name?`、`id?`、`rulepacks?`、`detect?`（默认 true）、`check?`（默认 true）、`hooks?`（默认 true：只装调用方 Agent 自己所在平台） | 登记项目：配置缺失时自动探测并写入 `.supervision/project.json`；绑定规则包后执行首次检查；默认并为本项目安装调用方 Agent 自己所在平台的自动监理钩子（确认条摘要会注明平台）→ `created / project / detected / config_written / exit_code / check[{lane,status,summary}] / hooks{agent,installed,next}` |
| `supervision_import_rulepack` | `path`（目录或 zip）、`trust_script?`、`scope?`（`generic` 通用级 / `project` 项目级）、`project?`（scope=project 的归属项目 id） | 校验 → 试跑 fixtures → 安装：`pack`（带 `scope / project`）`/ fixtures / warnings`。层级由 AI 判断：只供某个项目使用的检查 → 项目级；跨项目可复用的通用规则 → 通用级（缺省）；未提供 `scope`/`project` 时沿用规则包清单自身的声明 |
| `supervision_import_methodology` | `path`（目录 / zip / md）、`with_llm_review?`、`trust_script?`、`scope?`、`project?`（同 import_rulepack，层级由 AI 判断；生成规则包跟随同一层级） | 导入方法论为模板：`methodology`（带 `scope / project`）`/ checklist / warnings` |
| `supervision_attach` | `project`、`rulepacks?`、`methodologies?`、`remove_rulepacks?`、`remove_methodologies?` | 绑定 / 解绑规则包，或绑定 / 解绑方法论模板（配置即加载：模板成为独立通道并接入检查程序）→ 当前 `rulepacks / methodologies`。项目级（只属于某个项目）的规则包 / 方法论不能绑定到其他项目（返回 ok:false，错误信息含「项目级」） |
| `supervision_gate` | `project`、`stage?`（pack/release/export，默认 pack）、`lane?`、`require_review?` | 出口门禁（只校验不写戳）：`ok / reasons / lanes`；是否可出包/可发布以此为准 |
| `supervision_waive` | `project`、`rule`、`glob`、`reason`、`expires?`、`owner?` | 登记豁免（需用户明确同意）；`expires` 可空 = 长期有效直到手动恢复；参数非法返回 `ok:false` |
| `supervision_baseline` | `project`、`action?`（show / update / clear，默认 show）、`force?` | 存量基线（只减不增）：`update` 用最近一次检查结果重设基线——已有基线时只允许收紧（缩小范围或剔除已修复项）；要扩大或初次新建需传 `force:true`（先向用户说明）；基线内旧问题不拦截、不计入当前问题，新增项照常拦截 → `count / entries / previous_count / forced` |
| `supervision_relocate_project` | `project`（id 或旧路径）、`path`（新目录） | 项目目录移动或改名后重新定位登记（仅修改登记的 path，不改动项目文件）→ `project / path / changed` |
| `supervision_signoff` | `project`、`rule`、`reason`、`glob?`、`owner?`、`expires?` | 人工签核 review 项（不得代签）；返回 `signoff / status / days` |
| `supervision_remove_project` | `project` | 删除项目登记（仅删除平台登记与状态，不改动项目文件）→ `removed / removed_state` |
| `supervision_doctor` | `project?`、`fix?` | 环境 / 项目诊断（逐项 ✓/!/✗ + 修复命令，含检查程序所需运行环境 node / ruby / python3 等）；传 `fix: true` 尝试一键安装缺失的运行环境（使用系统包管理器，如 macOS Homebrew；需用户同意后调用）→ `env_fix.results[]` |
| `supervision_insights` | — | 跨项目洞察：各项目历史 / 高频规则 / 到期豁免与签核台账 / LLM 用量 |
| `supervision_demo` | — | 一键示例工作区（2 示例项目 + 4 规则包 + 组合规则包 + 2 模板 + 首次检查；不动外部项目，可重复重置） |
| `supervision_config` | `text?` | 不传 = 读全局 config.toml（text/parsed/errors）；传 = 校验并保存（语法错返回 errors） |
| `supervision_rulepack_create` | `manifest`（Rulepack v0 对象）、`fixtures?`（`{good:{路径:文本}, bad:{路径:文本}}`）、`scope?`、`project?`、`trust_script?` | 直接建包并安装（同网页「高级：手动创建一个规则包」）；带 fixtures 才 verified。层级由 AI 判断：传 `scope:'project'` + `project:'<项目id>'` 或将其写入 manifest（`scope / project` 参数覆盖 manifest）→ 包返回带 `scope / project` |
| `supervision_rulepack_export` | `id`、`out?` | 导出确定性 zip（默认 `~/.supervision/exports/<id>.zip`）→ `path` |
| `supervision_rulepack_remove` | `id` | 删除已安装的规则包（不修改项目配置） |
| `supervision_compose_rulepack` | `name`、`rules`（`[{ref: 已有规则 id, severity?: block/warn/review}]`）、`description?`、`require_review?`（bool / 阶段数组） | 组合规则包（规则复用：`ref` 引用已有规则，不复制定义；可合并多来源 + 调严 + 要求发布前验收本人确认）→ `pack / manifest`。引用项目级规则 → 组合包自动继承该项目归属（只能绑定该项目）；同时引用两个项目的项目级规则会被拒绝。之后用 `supervision_attach {project, rulepacks: ["<id>"]}` 绑定 |
| `supervision_methodology_remove` | `id`、`keep_rulepacks?` | 删除方法论模板（默认同时删除其生成的规则包） |
| `supervision_set_paused` | `project`、`paused`（true=暂停 / false=启动） | 启动 / 暂停项目监理（暂停后 watcher 不再自动检查，手动 check 仍可用）；变化写入监理日志 |
| `supervision_journal` | `project`、`limit?`（默认 50） | 项目监理日志（登记 / 启动暂停 / 检查·自动检查 / 门禁 / 豁免 / 签核 / 绑定 事件，最新在前） |
| `supervision_agent_hooks` | `action?`（status / install / uninstall，默认 status）、`project?`（id 或路径，不传 = 所有已登记项目）、`agent?`（all / qoder / claude / workbuddy / trae / codex；install 未指定时只装调用方 Agent 自己所在平台——由 initialize 的 clientInfo 识别，识别不到回退 qoder；uninstall 缺省 all）、`scope?`（project 默认 / global） | 自动监理钩子：查看 / 安装 / 卸载。支持 Qoder CN（`.qoder/settings.local.json`·`~/.qoder-cn/settings.json`）、Claude Code（`.claude/*`）、WorkBuddy·CodeBuddy（`.codebuddy/settings*.json`）、Trae（`.trae/hooks.json`·`~/.trae-cn/hooks.json`）、Codex（`.codex/hooks.json`·`~/.codex/hooks.json`）；默认按本机正在使用的 Agent 自动识别。安装后 AI 每次写入文件即自动检查并回传拦截结果，拦截未清零时不允许结束回复 → `targets[{agent,scope,project,path,installed,events}]` + `next`（仍需用户一次性确认的步骤，如 `/hooks` 信任、Trae 本地自动运行；由 Agent 转告用户即可）；status 返回 `reminders`。安装提示词可在网页「设置 → 自动监理 → 复制安装提示词」直接复制 |
| `supervision_allow_command` | `project`、`bin`、`args_prefix?`（字符串数组；空 = 该 bin 任意参数都允许） | 把 `{bin, args_prefix}` 加进项目的 `commands.allow` 白名单（幂等）→ `added / allow / path`。当 check 报「命令不在 commands.allow 白名单中」（command 类规则 / 检查程序）时，将待放行命令告知用户，经同意后调用本工具即可执行任意语言的检查程序 |
| `supervision_brief` | `project`、`full?` | 可选、按需：一页项目监理简报（状态 / 检查内容 / 当前问题与修复建议 / 上次验收）；默认最多 12 条问题（`full:true` 全部）。仅在需要向用户汇报或将项目上下文交给其他 Agent 时调用——不会自动注入上下文 |
| `supervision_guidance` | `query?`（主题词）、`id?`（方法论 id）、`file?`、`full?`、`offset?`、`max_chars?` | 可选、按需：指导型方法论（「怎么做」的指南，不是检查）——`query` 按主题检索（如 RPG）返回目录与文档清单；`id` 取正文（默认截 6000 字；大文档用 `offset` 翻页，返回 `total_chars` / `next_offset`；`file` 看单篇、`full` 看全） |

> 自动监理语义（2026-12-29 起）：`supervision_status` 对「文件在上次检查后发生变更」的项目先自动补检（`autocheck.json` 记录 stat 指纹，`auto_checked` 返回补检项目）；Agent 钩子（`supervision_agent_hooks`）使 AI 写入后自动被检查，不依赖用户操作页面；`supervision_add_project` 默认联动安装调用方 Agent 自己所在平台的钩子（返回 `hooks` 字段；`hooks:false` 关闭）；网页登记完成后弹平台选择框（检测到的平台默认全选，可取消）；`quickstart` 默认安装钩子。
>
> 删除语义（2026-12-29 起）：删除规则包 / 方法论 / 策略指彻底删除，并自动从所有项目解绑（响应带 `unbound_from`）；被组合规则包复用的规则包不能直接删除（`DELETE /api/v1/rulepacks/<id>` 返回 409，需先删除或修改组合包）；网页的「交付前把关」对应 `gate` 的 `stage=release`（CLI / MCP 仍支持 pack/release/export 三阶段）。

失败约定：`tools/call` 的参数/业务错误以 `result.isError: true` 返回，文本里是 `{"ok": false, "error": "…"}`；未知方法返回 JSON-RPC error `-32601`。

> 写操作审批：属于「写操作」的工具额外接受可选参数 `approval_id`。不带该参数调用时返回 `{"ok": false, "needs_approval": true, "executed": false, "approval_id": "apr_…", "approval": {"summary": "…"}}`；用户在面板点击「允许」（`POST /api/v1/approvals/<id> {"action": "allow"}`）后，平台按暂存参数立即执行并记录结果（响应含 `result_ok` 与 `result`，请求状态变为 `consumed`），AI 无需重试；面板每 2.5 秒轮询 `GET /api/v1/approvals`，在所有页面顶部显示确认条。

## 4. Agent 互动示例

- 示例指令：「每次修改文件后，自动让监理检查」。自动监理，用户无需手动触发检查。
  Agent：`supervision_agent_hooks {action: "install", project: "my-game"}`（或 `scope: "global"` 对所有项目生效）→ 此后每次 Write/Edit 由钩子自动触发检查；存在拦截时 Agent 直接收到问题与修复建议，并被 `Stop` 钩子要求修复完毕后再结束；也可随时调用 `supervision_status`（自动补检）或 `supervision_check`。
- 示例指令：「查看 pixel-quest 当前能否出包」。
  1. `supervision_status {project: "pixel-quest"}` → 查看 status/summary；
  2. 如需最新结果：`supervision_check {project: "pixel-quest"}` → 取得 findings（含 `fix`）；
  3. 出口校验执行 CLI `supervision gate --project pixel-quest --stage export`（或由 Agent 读取 `GET /api/v1/projects/pixel-quest/gate`，由 serve 提供）。
- 示例指令：「为这个项目配置监理」。纯对话配置，无需操作页面。
  Agent 依次调用：`supervision_import_rulepack {path: ".../common.anti-patterns"}` → `supervision_add_project {path: "/path/to/project", name: "我的游戏", rulepacks: ["common.anti-patterns"]}`（自动探测配置 + 首次检查）→ `supervision_attach {project: "我的游戏", methodologies: ["export-kit"]}` → `supervision_check` → `supervision_gate {stage: "pack"}`。这些写操作会先返回 `needs_approval + approval_id`：用户在看板顶部确认条点击「允许」后，平台立即按原参数执行并记录结果，Agent 无需重试；网页首页「复制给 AI 助手」的提示词即为该流程。
- 示例指令：「把团队的方法论接入这个项目并执行一次检查」。
  1. 先由人执行 `methodology import <dir|zip>`（导入含信任确认，建议保留人工步骤；或走 GUI `/methodologies`）；
  2. Agent：`supervision_methodology_list` → `supervision_methodology_apply {methodology: "export-kit", project: "my-game"}` → `supervision_check {project: "my-game"}`。
- 示例指令：「查询可用的规则包 / 方法论」。
  `supervision_rulepack_list`、`supervision_methodology_list`。
- 示例指令：「获取完整报告」。
  `supervision_report {project: "pixel-quest"}`。

- 示例指令：「更新已有的规则包 / 方法论，不是新建」。id 是身份，不要删除、不要更换 id。
  1. `supervision_rulepack_list` / `supervision_methodology_list` 查看现有 `id / version`；
  2. 修改内容，保持 id 不变、升 version（semver）；
  3. 重新执行 `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_import_methodology`（同一 id 自动替换旧安装副本并重新校验；已绑定项目无需重新绑定，下次 `check` 使用新版；不要先 remove——会连带解绑）；
  4. 方法论的检查程序已 `apply` 进项目：apply 只补缺失文件（新增检查程序后再 apply 一次；修改已有脚本内容时需显式更新项目中的脚本）；
  5. 仅在全新的一套内容时使用新 id（同 id 不保留旧版本并存）。

## 5. 自测与直连调试

```bash
python scripts/smoke_mcp.py     # 协议自测：initialize（含 instructions 规则）/ tools/list / tools/call / 未知方法

# 手工直连（逐行 JSON-RPC）
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"supervision_rulepack_list","arguments":{}}}' \
  | python -m supervision mcp
```

## 6. 安全边界

- 仅使用本地 stdio；不监听端口、不发起外联（LLM 规则仅在 `check` 执行时按 `[llm]` 配置外发，MCP 本身不外发）。
- 每次 `supervision_check` 会写报告/state/stamp（与 CLI 一致）；`supervision_methodology_apply` 只写缺失文件，不覆盖已有文件。
- 写操作面板审批（平台强制）：MCP 写操作在用户于看板确认前不会执行（`approvals.json` 只存参数指纹与摘要，不存完整参数）；所有校验（白名单、信任、路径逃逸）对 MCP 调用同样生效。

## 7. 资源与提示词（可选拉取，不占上下文）

MCP 还暴露了 resources 与 prompts（`initialize.capabilities` 里声明）——都是拉取式：客户端/用户不请求就不会产生任何内容，不增加上下文消耗。

| 资源 URI | 内容 |
| --- | --- |
| `supervision://rulepacks` | 已安装规则包清单（id/version/名称/规则数/通用级或项目级） |
| `supervision://methodologies` | 已导入方法论清单（门禁/红线/程序数/层级） |
| `supervision://projects/<id>/brief` | 该项目的监理简报（同 `supervision_brief`） |

- 提示词 `project-review`（参数 `project`）：一段「看简报 → 修拦截 → 复核 → 发布前验收」的操作说明，用户可在客户端里主动选用。
- 让 Agent 接手一个项目的监理上下文时，显式要求其读取 `supervision://projects/<id>/brief` 或调用 `supervision_brief`；`initialize.instructions` 已明确写明「按需调用，不应每次自动调用」。
