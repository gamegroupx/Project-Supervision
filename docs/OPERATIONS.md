# 全套操作手册（从安装到出包，一条龙）

> 面向本地单人使用：**图形界面 = localhost 网页**（`http://127.0.0.1:9211/`，浏览器打开），同时提供 CLI 与 MCP（Agent）。不做桌面客户端。
> 文中默认在仓库根目录执行，或已 `pipx install .` / `pip install -e .` 后直接用 `supervision` 命令；`python -m supervision` 等价。

## 0. 安装与自检

```bash
# 任选其一
python -m supervision --version          # 仓库内直接跑（免安装，Python 3.10+ 标准库）
pipx install .                            # 推荐：全局隔离安装 → 得到 supervision 命令
pip install -e .                          # 可编辑安装
python -m pip wheel . --no-deps -w dist   # 离线构建 wheel → pip install dist/project_supervision-*.whl

supervision --help                        # 子命令总览
supervision doctor                        # 环境诊断（✓/!/✗ + 修复命令）
```

> 不知道给项目绑哪些规则？先看 **[docs/rules-catalog.md](rules-catalog.md)**——仓库自带的全部通用规则包 / 方法论（每条规则查什么、拦还是提醒、怎么改）与按场景的选用建议。

平台数据在 `~/.supervision/`（可用环境变量 `SUPERVISION_HOME` 隔离，例如多套环境或测试）：

```
~/.supervision/
├─ config.toml            # 全局配置（可选）：[llm] / [server].port / [gate].require_review / [storage].keep_reports
├─ approvals.json         # 写操作审批队列（AI 的 MCP 写操作 → 看板弹确认条；无面板用 supervision approvals）
├─ projects.json          # 项目注册表：id/name/path/rulepacks/strategies/methodologies
├─ rulepacks/             # 已安装规则包（index.json + <id>@<version>/）
├─ rulepacks-drafts/      # 规则包编辑器草稿
├─ strategies/            # 策略 strategy/v0（<id>.json）
├─ methodologies/         # 已导入方法论模板（index.json + <id>@<version>/{methodology.json,CHECKLIST.md,source/}）
├─ shared/                # 规则包分享目录（index.json + zip）
├─ signing.key            # 分享签名密钥（keygen 生成，0600）
└─ projects/<id>/
   ├─ state.json / stamp.json / reports/       # default 通道
   ├─ lanes/<策略或模板id>/{state.json,stamp.json,reports/}   # 各独立通道
   ├─ filecache.json  rulecache.json  waivers.json  signoffs.json  llm-cache.json  llm-usage.json
   └─ logs?（daemon 日志在 ~/.supervision/logs/）
```

## 1. 启动（三种方式）

| 方式 | 命令 | 说明 |
| --- | --- | --- |
| **一键启动（推荐）** | `./start.sh`（macOS 可双击 `start.command`，Windows `start.bat`）或 `supervision start` | 启动脚本自动找 Python 3.10+ 并 `python -m supervision start`（不用先 pip install）；启动时做运行环境预检：缺 node/ruby/python3… 且本机能自动装（Homebrew）的**直接装好**，装不了的打印安装命令（`--no-auto-env` 关闭自动安装）。随后启动 localhost 看板 + 内嵌 watch（SSE 实时刷新）+ 自动打开浏览器；默认 `127.0.0.1:9211`。`--no-open` 不弹浏览器，`--no-notify` 关桌面通知，`--demo` 启动前先建示例工作区 |
| 前台分开跑 | `supervision serve --watch --open` / `supervision watch --all` | 同上（`start` 就是 `serve --watch` 的别名）；`watch --all` 只监听无网页 |
| **常驻服务** | `supervision daemon install` | 生成并加载用户服务（macOS launchd `com.supervision.serve` / Linux systemd --user），运行 `serve --watch --port N`，开机自启、崩溃重启、日志 `~/.supervision/logs/serve*.log`；`daemon status` 看安装与健康，`daemon uninstall` 卸载；`--print` 只打印单元文件 |

打开浏览器后（默认 `http://127.0.0.1:9211/`）有 5 个页面：`/` 看板 · `/project/<id>` 项目详情 · `/register` 登记新项目 · `/rulepacks` 监理库（规则包 / 方法论 / 策略 三标签；旧链接 `/methodologies`、`/strategies` 仍可用）· `/settings` 设置；另有 `/insights` 跨项目统计（隐藏页，设置页有入口）（详见 §7）。

**第一次使用先看效果**：`supervision demo`（或看板空状态点「一键体验示例」，或 `supervision start --demo`）会在 `~/.supervision/demo/` 生成 2 个示例项目（default/策略/方法论模板多通道 + 示例豁免 + 首次检查报告）、导入 5 个示例规则包与 4 个方法论模板；不动任何外部项目，可重复执行重置示例区。之后在首页「登记项目」点「📁 选择文件夹」选中你的项目 →「登记并检查」即可（默认自动探测配置 + 首次自动检查）；不想点页面就把首页「复制给 AI 助手」那段话发给接好 MCP 的 AI 助手。

## 2. 准备规则 / 模板 / 策略（导入什么就加载什么）

```bash
# 规则包：import 目录/zip（校验 schema → 自动试跑 fixtures → 安装；无 fixtures 标 unverified 且 block 降级 warn）
supervision rulepack import examples/rulepacks/art.pixel-basics
supervision rulepack import examples/rulepacks/common.anti-patterns
supervision rulepack list / show art.pixel-basics / remove art.pixel-basics
supervision rulepack export art.pixel-basics -o art.zip        # 确定性 zip（export→import→export 字节一致）

# 别人的方法论 → 模板（模板可配套不限量规则文件：rulepack.json 目录 / *.rulepack.json / rules/*.json 片段）
supervision methodology import docs/methodology                # 通用游戏方法论 v2 → 26 门禁/10 红线/governance-gates 程序
supervision methodology import examples/methodologies/export-kit
supervision methodology import examples/methodologies/steel-frame  # 架构钢架 · 工程监理通用版（9 门禁/10 红线/steel_frame_gates 程序，按项目 CONFIG 启用六段检查）
supervision methodology list / show export-kit / remove export-kit
supervision methodology import notes.md --with-llm-review      # 纯文档方法论 → 加 advisory LLM 审阅规则
supervision methodology import notes.md --extract-llm          # 可选：LLM 抽散文门禁草稿（需 [llm] 配置；标注待确认）

# 策略（规则包组合 + 按规则升降级 + gate.require_review），可跨项目复用
supervision strategy set art-strict --name "美术严格监理" \
  --rulepacks art.pixel-basics,art.export-budget \
  --override art.png.max_size=block --override art.file.max_kb=block \
  --require-review release,export
supervision strategy set --file examples/strategies/art-strict.json
supervision strategy list / show art-strict / remove art-strict

# 分发：分享目录（完整性哈希 + 可选 HMAC 签名）
supervision keygen                                             # 生成 ~/.supervision/signing.key（0600）
supervision rulepack share art.pixel-basics --dir /path/to/share
supervision rulepack browse --dir /path/to/share
supervision rulepack pull art.pixel-basics --dir /path/to/share
```

## 3. 配置项目（详见 docs/CONFIGURE.md）

```bash
supervision demo                                       # 可选：先生成示例工作区看效果（~/.supervision/demo）
supervision quickstart /path/to/your-game --examples   # 探测+init+导入示例+登记+首次检查+下一步
# 或分步：
supervision init /path/to/your-game --detect
supervision add /path/to/your-game [--id 名字] [--rulepacks a,b]
supervision use art-strict --project 名字            # 挂策略 → 独立通道
supervision methodology use export-kit --project 名字  # 绑模板（配置即加载：规则包 + 程序白名单）
supervision methodology matrix                       # 模板 ↔ 项目 多对多矩阵
supervision doctor --project 名字                    # 诊断 + 修复命令
```

字段、自动探测规则、各类型项目配置模板与常见报错见 [docs/CONFIGURE.md](CONFIGURE.md)。

## 4. 日常循环（改代码 → 检查 → 修复 → 放行）

1. `supervision start`（或 `watch --all` / daemon）保持监听：改文件后 ≤5s 自动出增量报告，网页自动刷新（SSE），只重跑受影响规则（`执行 X / 复用 Y`）。
2. 看报告：
   - 网页 `/` 卡片（最新 findings 带 fix）→「查看报告」Markdown/历史/按通道/导出 HTML；
   - CLI：`supervision check --project P`（全部通道）或 `--lane <通道>`；`--json` 输出 `report.json`（多通道为 `multi-report/v0`）；`supervision report --project P [--lane] [--html] [--open]`。
3. 按 `findings[].fix` 修复；退出码：`0` 无未豁免 block / `1` 有 block / `2` 用法配置错 / `3` 引擎内部错。
4. 临时接受的违规：`supervision waive <rule> --glob <glob> --reason ... --owner ... [--expires YYYY-MM-DD] --project P`（不填 `--expires` = 长期有效直到手动恢复；填了到期自动失效，`waivers --expired` 查台账；页面「先不管」支持 一直不管 / 14 天 / 30 天 / 自定义日期，且记录里可点「恢复检查」= `POST /api/v1/projects/<id>/waiver_remove`）；`review` 级项用 `supervision signoff <rule> --reason ...` 签核（可选到期）。
5. 出口门禁：`supervision gate --project P --stage pack|release|export [--format json] [--verify-only]`
   - 通过需要：① 当前快照 hash 与通过戳一致（改了文件没重检 → `stale_stamp` + 变更清单）② 最近报告覆盖当前工作区 ③ 无未豁免 block ④（`require_review` 启用时）无未签核 review。
   - 多通道项目逐通道校验，默认聚合（全部通过才 ok）；通过即更新该通道通过戳（`--verify-only` 不更新）。

## 5. 出口集成（不可绕过的门禁）

```bash
# git 钩子：pre-push 自动跑 gate --verify-only，不通过阻止推送
supervision hooks install --project P [--hook pre-push|pre-commit] [--stage pack]
supervision hooks uninstall --project P

# CI 模板：GitHub Actions（pip install → 导入规则包 → add → check → gate → 上传报告）
supervision ci-template --out .github/workflows/supervision.yml

# 导出脚本最后一步（外部工具同理）
supervision gate --project P --stage export --format json || exit 1
```

## 6. 多项目 · 多策略 · 多监理速查

```bash
supervision check --all [--json]              # 所有登记项目 × 所有通道批量检查（退出码取最差）
supervision gate  --all [--verify-only] [--format json]
supervision check --project P --lane art-strict   # 只跑一条通道
supervision check --project P --rulepacks common.anti-patterns   # 临时覆盖 default 通道
supervision methodology use <模板>... --project P / unuse / matrix
supervision use <策略>... --project P / unuse
supervision insights [--json]                 # 跨项目：通道状态/历史条/高频规则/到期豁免签核/LLM 用量
python -m supervision report --project P --lane default --html --out card.html
```

- 通道来源：`default`（project.json `rulepacks`）+ 每条策略（`strategies`）+ 每个方法论模板（`methodologies`，配置即加载）。
- 报告/状态/通过戳按通道隔离（`lanes/<id>/`）；快照缓存、豁免、签核、LLM 缓存为项目级共享。
- 模板带程序（如 `governance-gates.mjs`）：绑定即自动加载命令白名单；`methodology apply <id> --project P` 把模板脚本写入项目（仅缺失时，已绑定不会再重复挂 default）。

## 7. 网页（localhost）页面地图

> **2026-12-30 概念更新**：规则包是唯一绑定单位；**「策略」已并入规则包**（组合规则包：`POST /api/v1/rulepacks/compose` / MCP `supervision_compose_rulepack` / 网页「＋ 组合规则包」——挑已有规则 `ref` 复用 + 调严 + 本人确认）。监理库只剩「规则包 / 方法论」两标签；下表中关于策略页签 / 策略弹框的描述为旧版存档（旧 `strategy/*` CLI/API 兼容保留）。

> 界面文案面向非程序员：级别叫「拦截 / 提醒 / 待确认 / 仅参考 / 检查出错」；资源在库里叫「删除」、在项目上叫「绑定 / 解绑」（不再出现 挂载 / 卸载 / 移除）；**页面不再有「检查一下 / 做一次验收」按钮**——检查全自动，页面自动显示「可交付 / 还不能交付 + 原因」（只读判定，不写日志不计数）；`gate` 只留给 CLI / MCP / pre-push 钩子 / CI。
>
> **自动监理（2026-12-29 起）**：不再靠用户点「检查一下」；**2026-12-31 起页面撤掉了「检查一下 / 做一次验收」主按钮**——检查全自动（三道通道：**Agent 钩子** 写完自动查并把拦截回传、未修完不让结束；**看板 / 守护进程心跳** 每 2 秒盯文件、改完约 4 秒自动检查、SSE 刷新；**MCP `supervision_status` 自动补检**），可交付结论自动显示。只有自动监理没在运行时，详情页右上才出现备用「立即重查」。

| 页面 | 你能做什么 |
| --- | --- |
| `/` 我的项目 | **Agent 连接面板** `#agent-panel`（每家有检测到的 AI 工具一行：`自动监理钩子：已装（全局）/ 已装（n/m 个项目）/ 未装` + 一句说明；`AI 助手 · MCP` 一行：已连接（最近活动 + 调用的工具）/ 暂时没连上 / 未连接；底部 `#live-ind` 看板盯文件状态）；**项目卡片**（`监理中` / `已暂停监理` 状态开关 · `正在检查…` · 最新检查结论（说人话：「3 条规则拦截（必须修）· 3 条提醒 · 2 条规则通过 · 1 条已豁免」）· 最新结论旁自动「✓ 可交付 / ✗ 还不能交付」标签 `.deliver-tag` · 漏斗 `#proj-funnel`：检查次数 / 发现问题 / 已解决（下方「指标说明」）· 在用检查 · 进入 →，整卡可点（卡片上无手动检查/暂停按钮））；右上「＋ 登记新项目」。空状态「第一次使用？三步看懂」+ 一键体验示例 |
| `/project/<id>` 项目详情 | 顶部 = **监理状态（总开关）** `#p-sup-pill`（`监理中` / `已暂停监理`）+ 暂停/启动 `#btn-pause`；**监理进度** `#progress-sec`（`#p-verdict` 最新结论 + `#p-deliver` 自动可交付判定：绿「✓ 现在可以交付」/ 红「✗ 还不能交付 + 原因」，只读自动更新、不需要点；`#p-funnel` 检查次数 / 发现问题 / 已解决）；**当前问题**（指标条带量词：`N 条拦截（必须修）/ N 条提醒 / N 条待确认 / N 条规则通过 / N 条已豁免` + 检查通道 pills + 问题卡片：中文级别胶囊、说明、文件、怎么改、规则编号；动作按钮「督促 AI 修复」/「先不管…」/「删除」/「我来确认」弹框；「督促 AI 修复」= POST `/api/v1/projects/<id>/nudge`（登记 pending_nudges，MCP status/check 返回、Stop 钩子拦截直到修完）；「删除」= POST `/api/v1/projects/<id>/mute`（彻底隐藏，不计豁免；记录区「已删除的检查项」可 `mute_remove` 恢复））；无手动检查/验收按钮（自动监理未运行时右上才显示 `#btn-check-fallback` 立即重查）；**自动监理 · 控制台** `#live-sec`（`#auto-line` 状态行 + `#btn-hook` 装/撤钩子 + `#auto-diff` 暂停监理 vs 撤钩子的区别；`#ctl-last` 最近一次检查（时间 · 触发方式（手动/看板盯文件/Agent 钩子/AI 查状态/MCP）· 耗时 · 各通道结果）；`#ctl-progs` 这次检查跑了什么（内置规则条数 · 命令 · 脚本清单）；`#live-feed` 最近动态（平台日志 + AI 助手 MCP 调用流水，`/api/v1/projects/<id>/live` 每 4 秒轮询，`checking.json` 标记正在检查））；**这个项目在查什么** `#checks-sec`（`#checks-tree` 层级树：策略 → 包含的规则包 → 每一条规则（级别胶囊 + 标题 + 命令/脚本；升级过的标「已从 X 升级为拦截」）→ 解绑 `chip-x`；直接绑定的规则包；方法论（生成规则包 + 程序）；「＋ 绑定检查内容」弹框讲清三种同时勾选如何叠加（全部生效、同一规则包不重复、最严优先））；**历史报告**（通道/历史下拉 + 查看报告，固定高度滚动区 `report-scroll`，不再有「新窗口 HTML 版」链接）；**监理日志**（每页 10 条 + 分页器 `#j-pager`）；**我已确认与处理记录**（先放过（豁免）/ 已删除的检查项（可恢复）/ 人工确认）；删除登记 |
| `/register` 登记新项目 | 「选择文件夹」目录浏览器（`GET /api/v1/fs`，限主目录内）；带说明的规则包 / 方法论卡片（可留空；纯清单方法论标「只有清单，不能绑定」）；自动识别目录（生成 `.supervision/project.json`）；默认勾选「给 AI 装自动检查钩子」（`POST /api/v1/agent-hooks`）→「登记项目」→ 绑定所选 + 首次检查 → 跳项目详情 |
| `/rulepacks` 监理库 | 两标签（规则包 / 方法论）+ 顶部 4 级层级图（方法论 → 规则 → 规则包 → 项目）+「＋ 组合规则包」弹窗（按来源列规则、勾选 + 每条级别可选「默认/拦截/提醒/待确认」+ 要求本人确认）；**规则包 = 一份检查清单 / 方法论 = 别人整理的一整套做法**；方法论生成的包也在规则包列表里（「来自方法论」标）。旧版策略说明存档如下：**规则包**：拖拽/批量上传 zip、全部导出、列表（说明/自检通过/已绑定项目 chips）、「看规则」弹框（每条规则：级别 + 标题 + 查什么（11 原子中文化）+ 适用文件 + 怎么改 + 折叠技术细节）、导出、删除（被策略引用时 409 提示先改策略；删除自动从项目解绑）；**方法论**：zip / 路径导入（空提交温和提醒）、列表、「看详情」弹框（门禁→规则关系说明 / 门禁 / 程序 / 红线 / 规则包 / 原始信息）、「绑定到项目…」**多选弹框** `#bind-proj-modal`（勾多个项目一次绑好，已绑自动勾上；新绑的自动 apply 接入程序；取消勾选 = 解绑）、chip ✕ 解绑、删除（彻底删 + 自动解绑 + 删生成的规则包）；**策略**：列表（包含规则包 / 升级为拦截 N 条 / 是否要求人工确认 / 已绑定项目）+「＋ 新建策略」弹框（名称、说明、规则包多选卡片、「把哪些提醒升级为拦截」勾选（来自所选规则包）、「待确认必须我本人确认」开关）→ 保存（后端按名字自动生成 id）、编辑、**「绑定到项目…」同一个多选弹框**（替换原单选下拉）、删除；页首「三者关系（层级）」`#lib-map`：层级图（方法论（整套做法，导入 → 生成）→ **规则包**（最小单元·真正执行检查，高亮）← 策略（规则包套餐 + 调严））+ 说明「项目里绑定策略或规则包；方法论绑定 = 它生成的规则包 + 程序；三者可同时绑全部叠加生效」 |
| `/settings` 设置 | **后台常驻与开机自启（`#sec-daemon`）**：显示状态（已开启 · 开机自动启动 / 后台运行中 / 当前未响应 / 未开启 / 当前系统不支持）+ 一个开关按钮（`#daemon-toggle`）：开启前弹确认框**授权**（`POST /api/v1/daemon {action:"install", consent:true}`；没带 `consent:true` 的请求返回 400 拒绝），确认后写入开机启动项并加载服务（macOS launchd `RunAtLoad + KeepAlive`；Linux systemd `--user` `Restart=always`）；关闭时确认后 `uninstall`（停止并移除服务，不删项目/规则包/报告/日志）；Windows 显示「当前系统不支持」。接口：`GET /api/v1/daemon`（`installed / healthy / supported / autostart / url …`）、`POST /api/v1/daemon`。**自动监理（`#sec-auto`）**：看板心跳（`watch.alive`）+ 全局 / 各项目 Agent 钩子状态 + 「给所有项目装 Agent 钩子 / 撤掉钩子」一键按钮（`POST /api/v1/agent-hooks`）；**AI 助手接入（MCP）**两步（复制配置 generic/vscode + 复制一句话提示词）+ 在线状态；**AI 模型（可选）**表单（开关/协议/模型/base_url/key/调用上限）→ `[llm]`；**发布前验收规则**：勾选「『待确认』项必须由我本人确认过才放行」（`require_review`）；数据位置；`/insights` 入口 |
| `/insights` 跨项目统计（隐藏页） | 各项目历史条、高频规则、到期台账、AI 用量 |

> 旧链接 `/methodologies`、`/strategies` 仍可用（渲染监理库页面，支持 `#methodologies` / `#strategies` 直接切标签）；`/insights` 保留为跨项目统计页（设置页有入口）。

JSON API 一览见 README「API」表；只绑 `127.0.0.1`，拒绝跨域写请求（Origin/Host 校验）。

## 8. MCP 与 Agent 互动

```bash
python scripts/sync_agent_skills.py --check  # 校验 4 个项目级 Agent Skill 入口与源一致（SKILL.md 源在 skills/supervision/）
supervision mcp-config                     # 打印可粘贴的 mcpServers 配置（含 python 绝对路径/PYTHONPATH/SUPERVISION_HOME）
supervision mcp-config --client vscode     # VS Code 风格（servers + type: stdio）
supervision mcp                            # stdio MCP server 本体（客户端会拉起）
python scripts/smoke_mcp.py                # 协议自测（initialize/tools/list/tools/call）
```

- **项目级 Skill（接入 AI 工具）**：仓库把同一份 `supervision` Skill（源 `skills/supervision/SKILL.md`，`sync_agent_skills.py` 同步）放到 4 个 Agent 能自动识别的目录：`.agents/skills/supervision/`（Codex）· `.claude/skills/supervision/`（Claude Code）· `.codebuddy/skills/supervision/`（CodeBuddy）· `.workbuddy/skills/supervision/`（WorkBuddy）。用法：把仓库根目录交给 AI 工具并说「用仓库里的 `supervision` Skill 给这个项目做一次监理」。Skill 写明开工三件事（命令/项目登记/MCP 退回 CLI）、工作流程（状态 → check → 按 fix 修 → 豁免/签核 → gate → 方法论模板）与硬规则（block 未清零不得声称可出包、check ≠ gate、不得用 waive 掩盖 block、review 不得代签）。
- 仓库根已带 `.mcp.json`（`python3 -m supervision mcp`）：在 Qoder / Claude Code / Cursor 等打开本仓库即可发现该 MCP。
- 工具（27 个，**平台全部功能都能只靠对话完成**；删除=彻底删并自动解绑、被组合规则包复用的规则包不可删（409））：状态/检查/报告 `supervision_status`（有改动先自动补检，返回 `auto_checked`）/ `supervision_check` / `supervision_report`；项目 `supervision_add_project`（detect + 首次检查）/ `supervision_remove_project`；规则包 `supervision_rulepack_list` / `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_rulepack_export` / `supervision_rulepack_remove` / `supervision_compose_rulepack`（组合规则包：规则复用 ref + 调严 + 要求本人确认）；方法论 `supervision_methodology_list` / `supervision_import_methodology` / `supervision_methodology_apply` / `supervision_methodology_remove`；绑定 `supervision_attach`（rulepacks / methodologies 绑定与解绑）；门禁 `supervision_gate`；治理 `supervision_waive` / `supervision_signoff`（需用户确认）；启停与日志 `supervision_set_paused` / `supervision_journal`；自动监理钩子 `supervision_agent_hooks`（status / install / uninstall）；白名单 `supervision_allow_command`（project + bin + args_prefix → 加进项目 commands.allow，command 规则 / 检查程序报「不在白名单」时放行）；其他 `supervision_config` / `supervision_insights` / `supervision_doctor` / `supervision_demo`。
- **通用执行 / 领域中立**：平台不假设项目类型或语言。`command` 规则 = 白名单命令（任意可执行：python3/pytest/npm/go/二进制；`supervision allow-command --project <id> --bin python3 --prefix tools/check.py`（`-` 开头的参数写成 `--prefix=-q`）或 MCP `supervision_allow_command`、HTTP `POST /api/v1/projects/<id>/commands`）；`script` 规则 = 规则包自带脚本（`.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua` 或首行 `#!` / 可执行文件直接跑）；方法论 `programs[]` 缺省按扩展名 / `#!` 推导 run，任意语言显式 `run` 即可，绑定自动带白名单；HTTP `POST /api/v1/projects/<id>/commands {bin, args_prefix}` 允许命令（写 `project.json` 的 `commands.allow`，幂等）。**运行环境预检 + 一键安装**：`GET /api/v1/env`（requirements / missing，含 needed_by 与安装命令）；`POST /api/v1/env/install {tool?}`（不传 = 安装全部缺失）；`supervision doctor --fix`；MCP `supervision_doctor {fix: true}`；`supervision serve/start` 启动时若缺解释器会打印 `⚠ 运行环境缺：…`；看板顶部 `#env-banner` 与「设置 → 运行环境」`#sec-env` 有「一键安装」。macOS 有 Homebrew 时自动执行 `brew install <formula>`，没有 Homebrew 或 Linux/Windows 时返回可复制的命令（can_auto=false）。
- **MCP 规则**写在 `initialize.instructions` 里（Agent 侧自动遵守）：**第 0 条：每次写入 / 修改项目文件后必须立刻 `supervision_check`**，有未豁免 block 按 `findings[].fix` 修到没有拦截再结束回复（用户不会手动点检查；`status` 会先自动补检）；未豁免 block 未清零不得声称可出包；出口以 `gate` 的 ok/退出码为准（check 通过 ≠ gate 通过）；review 必须人工 signoff、不得用 waive 掩盖 block；方法模板用 `supervision_methodology_apply` 接入（只写缺失文件）；纯对话配置按 `add_project → import_* → attach → check → gate` 顺序调用，豁免/签核需用户确认。完整说明与客户端配置见 [docs/mcp.md](mcp.md)。
- **自动监理（不靠用户手点；页面也无检查/验收按钮）**：
  - **Agent 钩子（最强）**：`supervision agent-hooks install [--project <id>] [--agent all|qoder|claude|workbuddy|trae|codex] [--scope project|global]` / `status` / `uninstall`（或 MCP `supervision_agent_hooks`、网页设置 / 项目详情按钮）。按本机装了的 Agent 自动识别，支持 5 家（同一套 `supervision hook` 运行时，均为「退出码 2 + stderr 回传」协议）：**Qoder CN** `.qoder/settings.local.json` · `~/.qoder-cn/settings.json`；**Claude Code** `.claude/settings.local.json` · `~/.claude/settings.json`；**WorkBuddy / CodeBuddy** `.codebuddy/settings.local.json` · `~/.codebuddy/settings.json`（WorkBuddy Code CLI 官方 hooks 参考同此 `.codebuddy` 布局）；**Trae** `.trae/hooks.json` · `~/.trae-cn/hooks.json`（国际版 `~/.trae/hooks.json`；`version:1`、PostToolUse matcher `^(Write|Edit)$`、Stop `loop_limit: 8`）；**Codex** `.codex/hooks.json` · `~/.codex/hooks.json`（PostToolUse matcher 含 `apply_patch`、SessionStart matcher `startup|resume`）。`--scope global` 写用户级配置。注意：WorkBuddy Code CLI 与 Codex 需在 `/hooks` 面板信任一次外部写入的钩子；Trae 需在 设置 → Hooks 把运行方式设为「本地自动运行」。写入三条钩子（与用户已有 hooks 合并、幂等、可撤）；**钩子命令是跨平台纯 argv**：`<python> <包目录>/supervision/_hook_launcher.py hook <子命令> --home <平台数据目录>`（POSIX sh 与 Windows cmd 都能直接跑，不依赖 `PYTHONPATH=…` 环境变量前缀，也不要求先 `pip install`）；旧版 `PYTHONPATH=… SUPERVISION_HOME=… python -m supervision hook …` 前缀写法仍被识别为「我们的」，重装时自动替换、卸载能清掉：
    - `PostToolUse`（Write / Edit / MultiEdit / NotebookEdit…）→ `supervision hook post-edit`：自动补检；有「拦截」→ **退出码 2 + stderr** 把 findings 与「怎么改」回传给 AI（Qoder CN / Claude Code 的阻塞协议），没拦截静默放行；
    - `Stop` → `supervision hook stop`：AI 想结束回复时，仍有未豁免拦截（或改动未检查，自动补检后）→ **退出码 2 打回**，让它继续修；`stop_hook_active` 为真时放行防死循环；
    - `SessionStart` → `supervision hook session-start`：告诉 AI 本会话受监理（写完必须检查、结束前无拦截）。
  - **钩子运行时**：读 stdin 的事件 JSON（`cwd` / `tool_input.file_path` / `workspace_dirs` / Trae 的 `workspace_roots`）→ 定位登记项目 → `autocheck.ensure_fresh`（`~/.supervision/projects/<id>/autocheck.json` 记录检查时的 stat 指纹，只有文件真变过才增量检查；未绑定检查内容的项目不空跑；已暂停项目静默跳过）→ 日志写「自动检查（lane）…」。
  - **看板 / 守护进程心跳**：`WatcherService` 每轮写 `~/.supervision/watch-status.json`；`GET /api/v1/health` 返回 `watch_alive`，`GET /api/v1/auto` 返回 `watch{alive,interval,debounce,projects}` + `hooks{global,projects,targets}` + `projects{<id>:{stale,last_check,trigger,paused}}`。
  - **MCP 自动刷新**：`supervision_status` 对 stale 项目先 `perform_checks(trigger="status")` 再返回（`auto_checked` 列出）；`supervision_check` 的 `trigger="mcp"`；检查日志里 `hook` / `status` / `watch` 触发的记作「自动检查」。
- **让 AI 自己装（无脑复制）**：网页「设置 → 自动监理 → 复制安装提示词」→ 发给 AI 助手 → Agent 调 `supervision_agent_hooks {action:"install", scope:"global", agent:"all"}`（或 CLI `supervision agent-hooks install --scope global`）一次装齐本机所有 Agent → `{action:"status"}` 核对 → 转告 `next`/`reminders`（WorkBuddy / Codex 的 `/hooks` 信任、Trae 本地自动运行）。`supervision_agent_hooks` 的 install 返回 `targets` + `next`，status 返回 `reminders`，CLI 同步打印。
- **纯对话操作全部功能**：网页首页 AI 助手卡第一步「复制 MCP 配置」（`GET /api/v1/mcp-config`，可选通用 / VS Code，无需敲 `supervision mcp-config`），第二步「复制给 AI 助手」一句话提示词（自动带上已填的项目路径）；用户把话发给已接好 MCP / Skill 的 AI 助手即可完成 登记 → 导入 → 挂载 → 检查 → 修复 → 门禁 → 豁免/签核 → 配置，全程不用点页面或敲命令。

## 9. 排障

```bash
supervision doctor                      # 全局 + 所有项目逐项诊断（✓/!/✗，每条带 → 修复命令；含检查程序需要的运行环境）
supervision doctor --fix                # 缺运行环境（node/ruby/python3…）时自动安装（macOS Homebrew 一键装；其它系统给可复制命令）
supervision doctor --project P --json   # 机器可读
supervision config                      # 全局配置路径/示例/解析结果
supervision waivers --project P [--expired]
supervision signoffs --project P [--expired]
python scripts/bench.py                 # 性能基准（10k 文件：快照/内置规则 p95/watch 增量）
python -m pytest -q                     # 全量测试（慢用例可 -m "not slow"）
```

常见报错与修复对照表见 [docs/CONFIGURE.md §6](CONFIGURE.md#6-常见报错与修复)。

## 10. 命令索引（全）

`add` `remove` `list` `init [--detect]` `quickstart` `doctor` `start` `serve [--watch] [--open]` `watch [--all]` `daemon install/uninstall/status` `check [--lane|--all|--json]` `gate [--lane|--all|--stage|--format|--verify-only|--require-review]` `report [--lane|--html|--open]` `insights` `waive` `waivers` `signoff` `signoffs` `baseline show/update/clear` `relocate` `brief` `guide [query|--id]` `strategy set/list/show/remove` `use` `unuse` `rulepack test/import/export/list/show/remove/share/browse/pull` `keygen` `methodology import/list/show/remove/apply/use/unuse/matrix` `scaffold truth-table` `hooks install/uninstall` `ci-template` `mcp` `mcp-config [--client]` `config`。全部支持 `--json`（除明确标注外）。
