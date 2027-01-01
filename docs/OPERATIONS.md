# 操作手册（从安装到发布）

> 面向本地单人使用：图形界面为 localhost 网页（`http://127.0.0.1:9211/`，浏览器打开），同时提供 CLI 与 MCP（Agent）接口，不提供桌面客户端。
> 文中命令默认在仓库根目录执行，或在 `pipx install .` / `pip install -e .` 后直接使用 `supervision` 命令；`python -m supervision` 与之等价。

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

> 规则选择参考：**[docs/rules-catalog.md](rules-catalog.md)** 收录仓库自带的全部通用规则包 / 方法论（每条规则的检查内容、拦截或提醒级别、修复建议）及按场景的选用建议。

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
| **一键启动（推荐）** | `./start.sh`（macOS 可双击 `start.command`，Windows `start.bat`）或 `supervision start` | 启动脚本自动查找 Python 3.10+ 并执行 `python -m supervision start`，无需先 pip install；启动时进行运行环境预检：缺失 node / ruby / python3 等且本机能自动安装（Homebrew）的直接安装，无法自动安装的打印安装命令（`--no-auto-env` 关闭自动安装）。随后启动 localhost 看板 + 内嵌 watch（SSE 实时刷新）+ 自动打开浏览器；默认 `127.0.0.1:9211`。`--no-open` 不打开浏览器，`--no-notify` 关闭桌面通知，`--demo` 启动前先创建示例工作区 |
| 前台分别运行 | `supervision serve --watch --open` / `supervision watch --all` | 同上（`start` 是 `serve --watch` 的别名）；`watch --all` 仅监听，无网页 |
| **常驻服务** | `supervision daemon install` | 生成并加载用户服务（macOS launchd `com.supervision.serve` / Linux systemd --user），运行 `serve --watch --port N`，开机自启、崩溃重启、日志 `~/.supervision/logs/serve*.log`；`daemon status` 查看安装与健康状态，`daemon uninstall` 删除服务配置；`--print` 只打印单元文件 |

打开浏览器后有 5 个页面：`/` 我的项目 · `/project/<id>` 项目详情 · `/register` 登记新项目 · `/rulepacks` 监理库（规则包 / 方法论 / 策略三标签；旧链接 `/methodologies`、`/strategies` 仍可用）· `/settings` 设置；另有 `/insights` 跨项目统计（隐藏页，设置页有入口），详见 §7。

**首次使用预览**：`supervision demo`（或看板空状态点击「生成示例项目」，或 `supervision start --demo`）会在 `~/.supervision/demo/` 生成 2 个示例项目（default / 策略 / 方法论模板多通道，含示例豁免与首次检查报告），并导入 5 个示例规则包与 4 个方法论模板；不改动任何外部项目，可重复执行以重置示例区。随后可在首页「登记项目」点击「📁 选择文件夹」选中待监理项目，再点击「登记并检查」（默认自动探测配置并执行首次检查）；无需操作页面的用户，可将首页「复制给 AI 助手」话术发送给已接入 MCP 的 AI 助手。

## 2. 准备规则包 / 模板 / 策略（导入即加载）

```bash
# 规则包：import 目录/zip（校验 schema → 自动试跑 fixtures → 安装；无 fixtures 标 unverified 且 block 降级 warn）
supervision rulepack import examples/rulepacks/art.pixel-basics
supervision rulepack import examples/rulepacks/common.anti-patterns
supervision rulepack list / show art.pixel-basics / remove art.pixel-basics
supervision rulepack export art.pixel-basics -o art.zip        # 确定性 zip（export→import→export 字节一致）

# 已有方法论 → 模板（模板可配套任意数量规则文件：rulepack.json 目录 / *.rulepack.json / rules/*.json 片段）
supervision methodology import docs/methodology                # 通用游戏方法论 v2 → 26 门禁/10 红线/governance-gates 程序
supervision methodology import examples/methodologies/export-kit
supervision methodology import examples/methodologies/steel-frame  # 架构钢架 · 工程监理通用版（9 门禁/10 红线/steel_frame_gates 程序，按项目 CONFIG 启用六段检查）
supervision methodology list / show export-kit / remove export-kit
supervision methodology import notes.md --with-llm-review      # 纯文档方法论 → 加 advisory LLM 审阅规则
supervision methodology import notes.md --extract-llm          # 可选：由 LLM 从正文抽取门禁草稿（需 [llm] 配置；标注待人工确认）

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

## 4. 日常流程（修改、检查、修复、放行）

1. `supervision start`（或 `watch --all` / daemon）保持监听：文件修改后 ≤5 秒自动产出增量报告，网页自动刷新（SSE），只重跑受影响规则（`执行 X / 复用 Y`）。
2. 查看报告：
   - 网页 `/` 项目卡片（最新 findings 含 fix）；点击「查看报告」可查看 Markdown、历史、按通道结果或导出 HTML；
   - CLI：`supervision check --project P`（全部通道）或 `--lane <通道>`；`--json` 输出 `report.json`（多通道为 `multi-report/v0`）；`supervision report --project P [--lane] [--html] [--open]`。
3. 按 `findings[].fix` 修复；退出码：`0` 无未豁免 block / `1` 有 block / `2` 用法配置错 / `3` 引擎内部错。
4. 临时接受的违规：`supervision waive <rule> --glob <glob> --reason ... --owner ... [--expires YYYY-MM-DD] --project P`（不填 `--expires` 为长期有效，直到手动恢复；填写后到期自动失效，`waivers --expired` 查询台账；页面豁免操作支持「一直不管 / 14 天 / 30 天 / 自定义日期」，记录中可「恢复检查」= `POST /api/v1/projects/<id>/waiver_remove`）；`review` 级项用 `supervision signoff <rule> --reason ...` 签核（可选到期）。
5. 出口门禁：`supervision gate --project P --stage pack|release|export [--format json] [--verify-only]`
   - 通过条件：① 当前快照 hash 与通过戳一致（修改文件后未重新检查时返回 `stale_stamp` 与变更清单）② 最近报告覆盖当前工作区 ③ 无未豁免 block ④（`require_review` 启用时）无未签核 review。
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
- 模板自带检查程序（如 `governance-gates.mjs`）：绑定即自动加载命令白名单；`methodology apply <id> --project P` 将模板脚本写入项目（仅在缺失时写入；已绑定的模板不会重复绑定 default 通道）。

## 7. 网页（localhost）页面地图

> **2026-12-30 概念更新**：规则包是唯一绑定单位；**「策略」已并入规则包**（组合规则包：`POST /api/v1/rulepacks/compose` / MCP `supervision_compose_rulepack` / 网页「＋ 组合规则包」——挑已有规则 `ref` 复用 + 调严 + 本人确认）。监理库只剩「规则包 / 方法论」两标签；下表中关于策略页签 / 策略弹框的描述为旧版存档（旧 `strategy/*` CLI/API 兼容保留）。

> 界面文案面向非程序员：严重程度显示为「拦截 / 提醒 / 人工确认 / 仅参考 / 检查出错」；资源在库里叫「删除」，在项目上叫「绑定 / 解绑」（不再出现「挂载 / 卸载 / 移除」）；**页面没有「手动检查 / 手动验收」按钮**：检查全自动，页面自动显示「可交付 / 不可交付 + 原因」（只读判定，不写日志、不计数）；`gate` 只留给 CLI / MCP / pre-push 钩子 / CI。
>
> **自动监理（2026-12-29 起）**：检查不再依赖用户手动触发；**2026-12-31 起页面移除了「手动检查 / 手动验收」主按钮**。检查由三道通道自动执行：**Agent 钩子**（写入后自动检查并回传拦截项，未修复完成不结束回复）；**看板 / 守护进程心跳**（每 2 秒巡检文件，修改后约 4 秒自动检查，SSE 刷新）；**MCP `supervision_status` 自动补检**。可交付结论自动展示。仅当自动监理未运行时，详情页右上角才显示备用「重新检查」按钮。

| 页面 | 主要功能 |
| --- | --- |
| `/` 我的项目 | **Agent 连接面板** `#agent-panel`：每个检测到的 AI 工具一行，自动监理钩子显示 已安装（全局）/ 已安装（全部 N 个项目）/ 部分项目已安装（N/M）/ 未安装（附说明：可在「设置 → 自动监理」或项目详情页勾选要安装的平台，默认 Qoder CN）；顶部状态条只列出已装钩子的平台，全部未装时显示「AI 钩子 · 未安装」；`AI 助手 · MCP` 一行显示 已接通（最近活动 + 调用的工具）/ 已配置，近期无调用 / 未配置；底部 `#live-ind` 显示看板文件监听状态。**项目卡片**（`监理中` / `已暂停监理` 状态开关 · `正在检查` · 最新检查结论，通俗表述如「3 条拦截项（必须修复）· 3 条提醒 · 2 条规则通过 · 1 条已豁免」· 最新结论旁自动展示「可交付 / 不可交付」标签 `.deliver-tag` · 漏斗 `#proj-funnel`：检查次数 / 发现问题 / 已解决，说明见下方「指标说明」· 在用检查 · 「进入」入口；整卡可点击，卡片上无手动检查 / 暂停按钮）；右上角「＋ 登记新项目」；空状态提供「快速上手」引导与生成示例项目 |
| `/project/<id>` 项目详情 | 顶部为 **监理状态（总开关）** `#p-sup-pill`（`监理中` / `已暂停监理`）与暂停 / 启动按钮 `#btn-pause`；**监理进度** `#progress-sec`：`#p-verdict` 最新结论、`#p-deliver` 自动可交付判定（绿色「现在可以交付」/ 红色「不可交付 + 原因」，只读、自动更新，无需手动操作）、`#p-funnel` 检查次数 / 发现问题 / 已解决；**当前问题**（指标条带量词：`N 条拦截（必须修复）/ N 条提醒 / N 条人工确认 / N 条规则通过 / N 条已豁免`；检查通道 pills；问题卡片：中文级别胶囊、说明、文件、修复建议、规则编号；操作为「督促 AI 修复」/「豁免」/「删除」/「人工确认」弹框。「督促 AI 修复」= POST `/api/v1/projects/<id>/nudge`（登记 pending_nudges，MCP status/check 返回，Stop 钩子拦截直至修复完成）；「删除」= POST `/api/v1/projects/<id>/mute`（从问题列表删除，不计入豁免；记录区「已删除的检查项」可经 `mute_remove` 恢复））；无手动检查 / 验收按钮（自动监理未运行时右上角才显示 `#btn-check-fallback` 重新检查）；**自动监理控制台** `#live-sec`：`#auto-line` 状态行、`#btn-hook` 安装或删除 Agent 钩子（点击后弹 `#hook-pick-modal` 平台选择框：列出本机检测到的 AI 平台，默认只勾 Qoder CN，其他平台勾选后一并写入）、`#auto-diff` 暂停监理与删除 Agent 钩子的区别；`#ctl-last` 最近一次检查（时间 · 触发方式（手动 / 看板监听文件 / Agent 钩子 / AI 查状态 / MCP）· 耗时 · 各通道结果）；`#ctl-progs` 本次检查执行内容（内置规则条数 · 运行命令 · 脚本清单）；`#live-feed` 最近动态（平台日志 + AI 助手 MCP 调用流水，`/api/v1/projects/<id>/live` 每 4 秒轮询，`checking.json` 标记正在检查）；**检查内容与规则** `#checks-sec`：`#checks-tree` 层级树，策略、所含规则包、每一条规则（级别胶囊 + 标题 + 运行命令 / 运行脚本；升级过的标「已从 X 升级为拦截」）、解绑入口 `chip-x`；直接绑定的规则包；方法论（生成规则包 + 检查程序）；「＋ 绑定检查内容」弹框说明三种同时勾选的叠加方式（全部生效、同一规则包不重复、最严优先）；**历史报告**（通道 / 历史下拉 + 查看报告，固定高度滚动区 `report-scroll`，无「新窗口 HTML 版」链接）；**监理日志**（每页 10 条 + 分页器 `#j-pager`）；**我已确认与处理记录**（豁免记录 / 已删除的检查项（可恢复）/ 人工确认记录）；删除登记 |
| `/register` 登记新项目 | 「选择文件夹」目录浏览器（`GET /api/v1/fs`，限主目录内）；带说明的规则包 / 方法论卡片（可留空；纯清单方法论标「只有清单，不能绑定」）；自动识别目录（生成 `.supervision/project.json`）；默认勾选「为 AI 安装自动检查钩子」（`#add-hooks`）：登记完成后弹平台选择框（本机检测到的平台默认全选，可自行勾选），按所选平台 `POST /api/v1/agent-hooks`；点击「登记项目」后绑定所选内容并执行首次检查，随后跳转项目详情 |
| `/rulepacks` 监理库 | 两标签（规则包 / 方法论）+ 顶部层级图（方法论 → 规则 → 规则包 → 项目）+「＋ 组合规则包」弹窗；**规则包：一组检查规则，绑定到项目的唯一单位；方法论：可导入的检查知识来源（别人整理的一整套做法）**；规则包列表（说明 / 已验证 · 未验证 / 含运行命令 N 条 / 已绑定项目 chips）；看规则弹框（每条规则：级别 + 标题 + 检查方式（内置检查 / 运行命令 / 运行脚本 / AI 审阅 / 提示词）+ 适用文件 + 修复建议）；导出、删除（被组合规则包引用时返回 409；删除后自动从项目解绑）。方法论列表（自动检查：N 个检查程序 · 文字要求：N 条门禁、N 条红线 / 生成规则包）；看详情弹框（说明「门禁是文字要求，不自动检查；每个检查程序生成 2 条规则：已接入项目 + 运行通过」+ 门禁 / 检查程序 / 红线）；绑定到项目弹框（多选项目；绑定 = 绑定其规则包 + 接入检查程序；取消勾选 = 解绑）；删除。术语以 [GLOSSARY.md](GLOSSARY.md) 为准。 |
| `/settings` 设置 | **后台常驻与开机自启（`#sec-daemon`）**：显示状态（已开启 · 开机自动启动 / 后台运行中 / 当前未响应 / 未开启 / 当前系统不支持）与开关按钮（`#daemon-toggle`）：开启前弹出确认框请求**授权**（`POST /api/v1/daemon {action:"install", consent:true}`；未携带 `consent:true` 的请求返回 400 拒绝），确认后写入开机启动项并加载服务（macOS launchd `RunAtLoad + KeepAlive`；Linux systemd `--user` `Restart=always`）；关闭时确认后卸载服务（停止并移除，不删除项目 / 规则包 / 报告 / 日志）；Windows 显示「当前系统不支持」。接口：`GET /api/v1/daemon`（返回 `installed / healthy / supported / autostart / url` 等字段）、`POST /api/v1/daemon`。**自动监理（`#sec-auto`）**：看板心跳（`watch.alive`）+ 全局 / 各项目 Agent 钩子状态 +「为所有项目安装或删除 Agent 钩子」一键按钮（`POST /api/v1/agent-hooks`）；**AI 助手接入（MCP）**：两步复制（配置 generic / vscode + 一句话提示词）与在线状态；**AI 模型（可选）**表单（开关 / 协议 / 模型 / base_url / key / 调用上限），保存至 `[llm]` 段；**发布前验收规则**：勾选「『人工确认』项必须由本人本人确认过才放行」（`require_review`）；数据位置；`/insights` 入口 |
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

- **项目级 Skill（接入 AI 工具）**：仓库将同一份 `supervision` Skill（源 `skills/supervision/SKILL.md`，经 `sync_agent_skills.py` 同步）放入 4 个 Agent 可自动识别的目录：`.agents/skills/supervision/`（Codex）· `.claude/skills/supervision/`（Claude Code）· `.codebuddy/skills/supervision/`（CodeBuddy）· `.workbuddy/skills/supervision/`（WorkBuddy）。用法：将仓库根目录提供给 AI 工具，并要求「使用仓库内的 `supervision` Skill 给这个项目执行一次监理」。Skill 写明开工三件事（命令 / 项目登记 / MCP 退回 CLI）、工作流程（status、check、按 fix 修复、豁免 / 签核、gate、方法论模板）与硬规则（block 未清零不得声称可出包、check 通过不等于 gate 通过、不得以 waive 掩盖 block、review 不得代签）。
- 仓库根已带 `.mcp.json`（`python3 -m supervision mcp`）：在 Qoder / Claude Code / Cursor 等打开本仓库即可发现该 MCP。
- 工具（27 个，**平台全部功能均可通过对话完成**；删除指彻底删除并自动解绑，被组合规则包复用的规则包不可删除（409））：状态 / 检查 / 报告 `supervision_status`（有改动时先自动补检，返回 `auto_checked`）/ `supervision_check` / `supervision_report`；项目 `supervision_add_project`（detect + 首次检查）/ `supervision_remove_project`；规则包 `supervision_rulepack_list` / `supervision_import_rulepack` / `supervision_rulepack_create` / `supervision_rulepack_export` / `supervision_rulepack_remove` / `supervision_compose_rulepack`（组合规则包：规则复用 ref + 调严 + 要求本人确认）；方法论 `supervision_methodology_list` / `supervision_import_methodology` / `supervision_methodology_apply` / `supervision_methodology_remove`；绑定 `supervision_attach`（rulepacks / methodologies 绑定与解绑）；门禁 `supervision_gate`；治理 `supervision_waive` / `supervision_signoff`（需用户确认）；启停与日志 `supervision_set_paused` / `supervision_journal`；自动监理钩子 `supervision_agent_hooks`（status / install / uninstall）；白名单 `supervision_allow_command`（project + bin + args_prefix，加入项目 commands.allow；command 规则 / 检查程序报「不在白名单」时用于放行）；其他 `supervision_config` / `supervision_insights` / `supervision_doctor` / `supervision_demo`。
- **通用执行 / 领域中立**：平台不假设项目类型或语言。`command` 规则 = 白名单命令（任意可执行：python3 / pytest / npm / go / 二进制；放行方式：`supervision allow-command --project <id> --bin python3 --prefix tools/check.py`（`-` 开头的参数写成 `--prefix=-q`）或 MCP `supervision_allow_command`、HTTP `POST /api/v1/projects/<id>/commands`）；`script` 规则 = 规则包自带脚本（`.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua`，或首行 `#!` / 可执行文件直接运行）；方法论 `programs[]` 缺省按扩展名 / `#!` 推导 run，任意语言显式声明 `run` 即可，绑定自动附带命令白名单；HTTP `POST /api/v1/projects/<id>/commands {bin, args_prefix}` 添加允许命令（写入 `project.json` 的 `commands.allow`，幂等）。**运行环境预检 + 一键安装**：`GET /api/v1/env`（requirements / missing，含 needed_by 与安装命令）；`POST /api/v1/env/install {tool?}`（不传参数即安装全部缺失项）；`supervision doctor --fix`；MCP `supervision_doctor {fix: true}`；`supervision serve/start` 启动时若缺解释器会打印 `⚠ 运行环境缺：…`；看板顶部 `#env-banner` 与「设置 → 运行环境」`#sec-env` 提供「一键安装」。macOS 装有 Homebrew 时自动执行 `brew install <formula>`；无 Homebrew 或 Linux / Windows 时返回可复制的命令（can_auto=false）。
- **MCP 规则**写在 `initialize.instructions` 里（Agent 侧自动遵守）：**第 0 条：每次写入 / 修改项目文件后必须立刻调用 `supervision_check`**，存在未豁免 block 时按 `findings[].fix` 修复至无拦截再结束回复（检查不依赖用户手动触发；`status` 会先自动补检）；未豁免 block 未清零不得声称可出包；出口以 `gate` 的 ok / 退出码为准（check 通过不等于 gate 通过）；review 必须人工签核，不得用 waive 掩盖 block；方法论模板用 `supervision_methodology_apply` 接入（只写缺失文件）；纯对话配置按 `add_project → import_* → attach → check → gate` 顺序调用，豁免 / 签核需用户确认。完整说明与客户端配置见 [docs/mcp.md](mcp.md)。
- **自动监理（无需用户手动触发；页面亦无检查 / 验收按钮）**：
  - **Agent 钩子（最强）**：`supervision agent-hooks install [--project <id>] [--agent qoder|claude|workbuddy|trae|codex|all] [--scope project|global]` / `status` / `uninstall`（或 MCP `supervision_agent_hooks`、网页设置 / 项目详情按钮）。网页入口先弹平台选择框（默认全选检测到的平台，可取消）；CLI 手动执行默认 all（本机检测到的全部平台），`--agent` 可指定单个或逗号分隔多个；MCP install 未指定 agent 时只装调用方 Agent 自己所在平台（clientInfo 识别，识别不到回退 qoder），uninstall 默认 all。按本机已安装的 Agent 自动识别，支持 5 家（同一套 `supervision hook` 运行时，均为「退出码 2 + stderr 回传」协议）：**Qoder CN** `.qoder/settings.local.json` · `~/.qoder-cn/settings.json`；**Claude Code** `.claude/settings.local.json` · `~/.claude/settings.json`；**WorkBuddy / CodeBuddy** `.codebuddy/settings.local.json` · `~/.codebuddy/settings.json`（WorkBuddy Code CLI 官方 hooks 参考同此 `.codebuddy` 布局）；**Trae** `.trae/hooks.json` · `~/.trae-cn/hooks.json`（国际版 `~/.trae/hooks.json`；`version:1`、PostToolUse matcher `^(Write|Edit)$`、Stop `loop_limit: 8`）；**Codex** `.codex/hooks.json` · `~/.codex/hooks.json`（PostToolUse matcher 含 `apply_patch`、SessionStart matcher `startup|resume`）。`--scope global` 写入用户级配置。注意：WorkBuddy Code CLI 与 Codex 需在 `/hooks` 面板信任一次外部写入的钩子；Trae 需在设置 → Hooks 将运行方式设为「本地自动运行」。共写入三条钩子（与用户已有 hooks 合并、幂等、可撤销）；**钩子命令为跨平台纯 argv**：`<python> <包目录>/supervision/_hook_launcher.py hook <子命令> --home <平台数据目录>`（POSIX sh 与 Windows cmd 均可直接运行，不依赖 `PYTHONPATH=…` 环境变量前缀，也不要求先 `pip install`）；旧版 `PYTHONPATH=… SUPERVISION_HOME=… python -m supervision hook …` 前缀写法仍被识别为本平台写入，重装时自动替换，卸载可清除：
    - `PostToolUse`（Write / Edit / MultiEdit / NotebookEdit 等）→ `supervision hook post-edit`：自动补检；存在「拦截」时**以退出码 2 + stderr** 将 findings 与修复建议回传给 AI（Qoder CN / Claude Code 的阻塞协议），无拦截时静默放行；
    - `Stop` → `supervision hook stop`：AI 准备结束回复时，若仍有未豁免拦截（或改动未检查，自动补检后）→ **以退出码 2 打回**，使其继续修复；`stop_hook_active` 为真时放行，防止死循环；
    - `SessionStart` → `supervision hook session-start`：告知 AI 本会话处于监理之下（写入后必须检查、结束前不得有拦截）。
  - **钩子运行时**：读取 stdin 的事件 JSON（`cwd` / `tool_input.file_path` / `workspace_dirs` / Trae 的 `workspace_roots`），定位登记项目，调用 `autocheck.ensure_fresh`（`~/.supervision/projects/<id>/autocheck.json` 记录检查时的 stat 指纹，仅文件实际变更才执行增量检查；未绑定检查内容的项目不空跑；已暂停项目静默跳过），日志记「自动检查（lane）…」。
  - **看板 / 守护进程心跳**：`WatcherService` 每轮写 `~/.supervision/watch-status.json`；`GET /api/v1/health` 返回 `watch_alive`，`GET /api/v1/auto` 返回 `watch{alive,interval,debounce,projects}` + `hooks{global,projects,targets}` + `projects{<id>:{stale,last_check,trigger,paused}}`。
  - **MCP 自动刷新**：`supervision_status` 对 stale 项目先执行 `perform_checks(trigger="status")` 再返回（`auto_checked` 列出）；`supervision_check` 的 `trigger="mcp"`；检查日志中 `hook` / `status` / `watch` 触发的记作「自动检查」。
- **由 AI 自行安装（复制提示词即可）**：网页「设置 → 自动监理 → 复制安装提示词」，发送给 AI 助手；Agent 调用 `supervision_agent_hooks {action:"install", scope:"global", agent:"qoder"}`（或 CLI `supervision agent-hooks install --scope global --agent qoder`）为本机 Qoder CN 安装钩子（其他平台由用户在看板勾选），再调 `{action:"status"}` 核对，并向用户转告 `next` / `reminders`（WorkBuddy / Codex 的 `/hooks` 信任、Trae 本地自动运行）。`supervision_agent_hooks` 的 install 返回 `targets` + `next`，status 返回 `reminders`，CLI 同步打印。
- **纯对话操作全部功能**：网页首页 AI 助手卡第一步「复制 MCP 配置」（`GET /api/v1/mcp-config`，可选通用 / VS Code，无需执行 `supervision mcp-config`），第二步「复制给 AI 助手」一句话提示词（自动带上已填的项目路径）；用户将该话术发送给已接入 MCP / Skill 的 AI 助手，即可完成登记、导入、绑定、检查、修复、门禁、豁免 / 签核、配置全流程，无需操作页面或输入命令。

## 9. 排障

```bash
supervision doctor                      # 全局 + 所有项目逐项诊断（✓/!/✗，每条带 → 修复命令；含检查程序需要的运行环境）
supervision doctor --fix                # 缺少运行环境（node / ruby / python3 等）时自动安装：macOS 使用 Homebrew，其它系统输出可复制命令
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
