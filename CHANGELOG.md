# 变更记录（Changelog）

本文件记录 Project Supervision 的显著变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [未发布]

### 变更

- **README 增补 Agent 规范**：新增《硬规则速查》（check→fix→gate、pending_nudges 优先、写操作审批、豁免/签核、层级声明、id/version 更新、钩子默认等 10 条）与《Agent 钩子：作用与安装规范》（钩子与看板监听的差异、五种安装入口的默认范围对照表：看板手动全选可取消、MCP 登记/装钩子只装调用方平台、CLI 默认 all、quickstart；取消与换平台）；SKILL 与 OPERATIONS 中「AI 自行安装」措辞同步为调用方平台默认。
- **Agent 钩子安装先勾选平台**：看板登记、项目详情页按钮、设置页「为所有项目安装 Agent 钩子」统一弹出平台选择框（列出本机检测到的 AI 平台，**默认全选**，可取消勾选不需要的平台后安装）；**通过 Agent（MCP `supervision_agent_hooks`）安装且未指定 agent 时，只安装调用方 Agent 自己所在平台的钩子**（由 MCP initialize 的 `clientInfo` 识别，识别不到回退 Qoder CN；显式传 agent 优先且出现在确认条摘要里）；CLI `agent-hooks install` 手动执行默认 `all`（本机检测到的全部平台），`--agent` 可指定单个或逗号分隔多个；uninstall 默认 `all`。状态展示：未安装平台显示灰色「未安装」，仅部分项目安装显示黄色「部分项目已安装（N/M）」，全部安装才显示绿色「已安装（全部 N 个项目）」；首页状态条只列已装钩子的平台。HTTP `POST /api/v1/agent-hooks` 支持 `agents` 数组。**登记联动装钩子**：网页登记页默认勾选「为 AI 安装自动检查钩子」，登记完成后弹平台选择框（检测到的平台默认全选、可自行勾选）；MCP `supervision_add_project` 默认只安装调用方 Agent 自己所在平台的钩子（`hooks:false` 可关闭，确认条摘要注明平台）；已有钩子可随时在项目详情页 / 设置页取消或加装其他平台。
- **写操作审批改为「允许即执行」**：AI 发起的写操作在挂起时把参数一并存入审批记录；用户在看板确认条点击「允许」（或 `supervision approvals allow <id>`）后，平台当场按原参数直接执行并记录结果（`result_ok` / `result`，请求状态变为 `consumed`，参数随即清除，审批文件权限 0600）；AI 无需再带 `approval_id` 重试，下一次 `supervision_status` 等只读调用即可看到结果；旧的重试写法仍可用——已执行过的请求只读回记录的结果，不重复执行。修复「用户点了允许但 AI 已结束回合、操作静默过期未执行」的握手缺口。

- **全平台文案改为正式说明书语体**：网页界面、CLI 帮助与输出、MCP 指令与工具说明、HTTP 返回文案、内置规则包 / 方法论清单文字、README 与 docs 全部改写；不改变任何功能、判断条件与数值。
- **新增文案规范**：[docs/COPY_STYLE.md](docs/COPY_STYLE.md) 收录语体规则、统一词表（状态、动作、区块、按钮、交付原因）、禁改清单与自检命令，作为后续文案的唯一依据。
- **术语收口**：「先不管」→「豁免」、「待确认」→「人工确认」、「还不能交付」→「不可交付」、「看板盯文件」→「文件监听」、「立即重查」→「重新检查」、「查法」→「检查方式」、「能跑通」→「运行通过」、「自检通过」→「已验证」；`supervision` 后端消息与 CLI 帮助同步使用同一词表，并在 `docs/GLOSSARY.md` 中给出唯一含义。问题卡片的「删除」保持原词（不改写为「不再显示」等委婉说法）。
- **禁用词扩展到后端**：`uninstall` 等命令名保留英文，中文说明统一使用「删除 / 取消绑定 / 发布前验收」；`server.py` 与 `strategies.py` 中「未挂载任何规则包」改为「未绑定任何规则包」，零通道检查与自动交付判定的匹配逻辑随之更新。

## [1.0.0] — 2026-12-30

首个公开版本。

### 新增

- **本地监理工作台**：localhost 网页看板（我的项目 / 项目详情 / 登记新项目 / 监理库 / 设置）+ CLI `supervision` + MCP（31 个工具）+ Agent Skill（4 个入口）。
- **自动监理**：Agent 钩子（写后自动检查、拦截项回传、拦截项未修复完成前不结束回复；支持 Qoder CN / Claude Code / WorkBuddy / CodeBuddy / Trae / Codex）· 看板盯文件 · MCP 状态自动补检。
- **规则即数据**：Rulepack v0 规范 + 11 个内置原子 + `command` / `script` / `llm` 规则；fixtures 自证（verified / unverified）。
- **概念模型**：方法论 → 规则 → 规则包 → 项目；组合规则包（`ref` 规则复用 + 调严 + 要求发布前验收本人确认）；规则包 / 方法论分**通用级 / 项目级**（项目级只属于所属项目，跨项目绑定 / 引用会被拒）。
- **方法论导入**：Skill 目录 / `methodology.json` / Markdown 表格 / `scripts/` 程序 / 规则文件 → 生成规则包 + 审计清单；`methodology apply` 复制检查程序并加白名单。
- **发布前验收（gate）**：通过戳（stamp）+ 快照一致性 + block 清零校验；pre-push 钩子与 CI 模板。
- **存量基线（只减不增）**：`baseline show/update/clear`（MCP `supervision_baseline`）——旧问题记入基线后不阻断、新增照常拦截；扩大要 `--force`。
- **项目重定位 / 诊断**：`relocate`（MCP `supervision_relocate_project`）把搬走的项目重新定位；`doctor` 提示孤儿状态目录。
- **看板**：项目详情「趋势与规则排行」「上次验收结果」；洞察页纳入顶栏导航。
- **按需提供给 Agent（可选）**：`supervision brief` / MCP `supervision_brief`（一页项目简报）；MCP resources（规则包/方法论/项目简报）与 prompt `project-review`——拉取式，不自动注入上下文。
- **外部 linter 接入**：`command` 规则新增 `parse: "sarif"`（eslint / semgrep / ruff 等的 SARIF 输出直接变 findings）。
- **规则包里的提示词规则**：`kind: "prompt"`——写给 AI 的指引（不是检查，不阻断不进统计），需要跟 Agent 互动才写；按需出现在 brief / MCP 资源里。
- **大量输入与运行机制加固（几十万字方法论 / 几百个脚本的规则包）**：
  - `command` / `script` 外部规则**并发执行**（最多 8 路，按 CPU 核数封顶；结果按规则原始顺序回填，findings / 缓存 / 统计与串行一致；单条规则异常仍按规则包隔离）；
  - **跨进程规则缓存** `rulecache.json`（CLI / 钩子 / MCP / 看板共用：签名没变的规则不重跑；缓存里的 findings 去掉 waiver/signoff/baseline 等运行时标注，避免串味）；
  - **指南分页**：`supervision guide --offset/--max-chars`、MCP `supervision_guidance {offset, max_chars}`，返回 `total_chars` / `next_offset` / `truncated`——几十万字指南按页读不爆上下文；
  - **zip 安全上限**（条目 ≤ 50,000、解压后 ≤ 512MB，流式解压防 zip 炸弹）、`hash_dir` 流式哈希、网页上传请求体上限 16MB → 64MB；
  - 新增 **[docs/authoring-methodology.md](docs/authoring-methodology.md)**「方法论与规则包编写指南」（四种输入、目录摆法、导入产出、排错、可转发给 Agent 的剧本、大输入实测与写法建议）；实测：36 万字 Markdown 导入 0.05–0.06s、300 脚本方法论导入 0.24–0.4s、350 条规则（300 script）首次检查 ~1.6–2s、950 条外部规则全量重跑 ~2.4–3.1s、无改动再查 ~0.2–0.36s（Apple arm64 · Python 3.10）。
- **通用规则整理与验收**：新增自动生成的 [docs/rules-catalog.md](docs/rules-catalog.md)——全部自带规则包（5 个 · 23 条规则）、方法论（4 个：门禁 / 红线 / 程序 / 文档）、11 个内置原子、5 种规则类型与「怎么选」建议，逐条列出 id / 级别 / 查什么 / 怎么改；`scripts/gen_rules_catalog.py --check` 纳入 CI。全部自带清单显式 `"scope": "generic"`、不含项目信息；`scripts/check_examples.py` 升级为验收门禁（层级干净 / 无 project 字段 / rule id 全局唯一 / 规则字段完整 / fixtures 通过 / 程序模板存在）；发布附件 zip 加入 `rpg-design`。
- **检查 vs 验收的区分更直白**：详情页「监理进度」头加「去做一次验收 ↓」跳转；「发布前验收」数字旁标注「点「做一次验收」才 +1」；点「检查一下」后提示「检查次数 x→y（+1），发布前验收还是 N 次——它只会因为你点『做一次验收』而 +1」；指标说明补一句「一个是查问题，一个是交出去前的总验收」。
- **首页 Agent 连接改成顶部小状态条**：原先占一大块的「Agent 连接」面板收成置顶的一排小状态（每个 Agent 的钩子装/未装、MCP 已接通/已配置·最近没调用/未配置、看板盯文件运行中/未运行），点击弹框看完整说明与逐项详情（`#agent-modal`）。
- **看板与详情页指标统一 + 指标解释**：项目详情页新增「监理进度」区块（最新结论 + 检查次数 / 发现问题 / 已解决 / 发布前验收，与首页卡片同一组数字）；首页卡片与详情页都加一行「指标说明」；「N 次验收（通过 N）」统一改名为「N 次发布前验收（通过 N 次）」，并在「发布前验收」区块写明：只有点「做一次验收」才计数、日常自动检查不算；「当前问题」各统计项加悬浮说明。
- **全系统术语梳理 + 术语表**：新增 [docs/GLOSSARY.md](docs/GLOSSARY.md)（每个概念唯一含义 + 数量关系：检查程序 × 2 = 生成规则数；门禁/红线是文字要求不自动查；先不管 vs 删除 vs 督促 AI；旧→新文案对照）。界面统一：规则包 → 「一组检查规则」（不再叫「一份检查清单」）；方法论卡片 → 「自动检查：N 个检查程序 · 文字要求：N 门禁 / N 红线」；规则查法统一为「运行命令 / 运行脚本」；「自检通过/未自检」→「已验证/未验证」；方法论详情与项目详情「在查什么」明确写出**已加载：规则包 X 个 · 实际检查 N 条规则（来自 M 个检查程序，每个 = 2 条规则：已接入 + 能跑通）；不自动检查：N 门禁 / N 红线只是文字要求**；生成规则的标题由「方法论程序 …」统一为「检查程序 …」；库页说明纠正「2 条门禁各成为一条规则」的错误示例。
- **问题卡片新增「删除」与「督促 AI 修复」**：
  - **删除**（`POST /api/v1/projects/<id>/mute`）：把这一条从当前问题里彻底隐藏（不修代码、不改规则、不计入已豁免）；记录区新增「已删除的检查项」，每条可「恢复」（`mute_remove`）；引擎在 waiver 之后按 `mutes.json` 过滤 findings；
  - **督促 AI 修复**（`POST /api/v1/projects/<id>/nudge`）：记录 `nudges.json`（rule / file / message / fix），`supervision_status` 项目行与 `supervision_check` 返回 `pending_nudges`，Agent STOP/写后钩子也会因未处理督促项返回退出码 2 并把问题 + 怎么改回传；对应 finding 消失后督促项自动标记已修复；
  - 问题卡片动作顺序：督促 AI 修复 / 先不管… / 删除（待确认项另有 我来确认）；MCP 指令新增 3b 条要求优先处理 `pending_nudges`。
- **解绑后旧提示不再残留 + 「先不管」不强制填日期**：解绑最后一个规则包 / 方法论 / 策略后，旧通道的 state 与报告自动归档到 `lanes-archive/`（页面不再显示旧 findings；无通道时 `POST /check` 返回空结果而不是 400，自动可交付判定显示「还没绑定任何检查内容」）；「先不管」弹框：原因可留空（默认「手动忽略」）、期限默认「一直不管（直到我恢复）」（可选 14 天 / 30 天 / 自定义日期），记录区每条可点「恢复检查」（`POST /api/v1/projects/<id>/waiver_remove`）取消；CLI `waive --expires` 可选（不填 = 长期）。
- **开机自启 / 后台常驻开关（设置页，需授权）**：设置页新增「后台常驻与开机自启」（`#sec-daemon`）——显示服务状态（已开启·后台运行中 / 未开启 / 当前系统不支持）+ 一个按钮；**开启前弹确认框授权**（写入当前用户的开机启动项：macOS `RunAtLoad + KeepAlive` / Linux systemd `--user` `Restart=always`，登录后自动在后台运行看板 + 盯文件检查，只监听 127.0.0.1）；**随时可关闭**（确认后停止并移除服务，不删任何数据）。新增 `GET/POST /api/v1/daemon`（`install` 缺 `consent:true` 直接 400 拒绝）。
- **更新已有规则包 / 方法论的流程写进指令与文档**：`id` 是身份、`version` 是版本——`MCP initialize.instructions`（5f）、Skill、README、`docs/mcp.md`、`docs/authoring-methodology.md` 与相关工具描述都写明：先 `*_list` 看现有 id → 保持 id、升 version、改内容 → 重新导入即可替换旧副本（已绑定项目不用重绑，下次 check 自动用新版；不要先 remove）；方法论已 apply 的程序脚本只补缺失、不覆盖已有文件。
- **未装 AI 钩子的项目有提醒**：`/api/v1/projects` 每行带 `hooks`（installed / global / agents）；首页卡片给没装钩子的项目显示黄色「AI 钩子未装」标签，详情页顶部出现黄色提示条 + 一键「给 AI 装钩子」按钮（装好后自动消失）；Agent 连接弹框写明未装的项目名。
- **暂停监理加确认；「立即重查」不再与「启动监理」并排**：点「暂停监理」弹确认框说明影响（看板不盯、钩子不拦、可随时恢复）；暂停状态下右上只留「启动监理 / 删除登记」；备用「立即重查」只在**没暂停且看板没在盯文件**时出现（正常开着看板永远看不到）。
- **零手动：撤掉「检查一下 / 做一次验收」按钮，可交付全自动**：首页卡片只留「最新结论 + ✓ 可交付 / ✗ 还不能交付 + 检查次数 / 发现问题 / 已解决 + 进入 →」；详情页新增**自动可交付判定**（`#p-deliver` 绿「✓ 现在可以交付」/ 红「✗ 还不能交付 + 原因」，只读 `deliverability`：最新检查覆盖当前代码 + 未豁免 block 清零 + 要求人工确认的已签核，不写日志不计数），删掉「发布前验收」区块、「次发布前验收」指标与手动按钮；只在自动监理没在运行时才在详情页显示备用「立即重查」；`supervision gate` / MCP `supervision_gate` 保留给 pre-push 钩子、CI 与 Agent 交付前出口。
- **写操作面板审批（强制闸门，MCP）**：AI 通过 MCP 发起的全部写操作（登记或删除项目、绑定、导入/创建/卸载规则包与方法论、装钩子、放行命令、豁免、签核、改基线、重定位、启停、demo、doctor fix、改全局配置）在未确认前**不执行**——返回 `needs_approval: true` + `approval_id`（按工具 + 参数指纹绑定，一次性、15 分钟有效）；看板**任意页面顶部弹确认条**（「AI 请求修改监理配置（尚未执行）」+ 摘要，点「允许 / 拒绝」），允许后 AI 带 `approval_id` 重试才真正执行；拒绝 / 过期 / 参数不一致都不执行。只读工具（status/check/report/gate/列表/brief/guidance）不受影响；无面板时 `supervision approvals list|allow|deny`。新增 `approvals.py`、`GET /api/v1/approvals`、`POST /api/v1/approvals/<id>`。
- **Agent 接通后主动提议建立门禁**：MCP `initialize.instructions`（5c / 5d）、`supervision` Skill（4 个入口同步）、设置页「复制给 AI 助手」话术都要求 AI 接通后先看项目、主动建议 2-3 条监理门禁规则，并**说清「通用级」还是「项目级」**、经用户确认再导入 / 绑定；MCP 与 CLI 的导入 / 列表 / 详情输出都带 `scope_label`（通用级 / 项目级）；点击导入会打印「层级：通用级 / 项目级」。README 新增「给 AI Agent 的阅读指南」「接通后：Agent 主动提议建立监理门禁规则」「自己立规矩：规则类型、内置原子与项目级规则包」三节。
- **指导型方法论（「怎么做」的指南，不是门禁）**：方法论新增 `topics` 主题词与按需取用——`supervision guide` / MCP `supervision_guidance`（按主题搜 / 按 id 取 / `--file` 单篇 / `--full` 全文）；自带示例 **`rpg-design`（RPG 游戏设计指南）**并随 demo 导入。配套可选底线规则包 **`rpg.design-baseline`**：只把最硬的 5 份设计文档（概念含核心循环 / 世界观 / 地图 / 角色 / 数值）列为提醒（warn，不拦发布）+ 1 条提示词规则（缺文档时对照指南补齐）。
- **自带通用方法论**：
  - `steel-frame` v1.0.0（通用软件工程 · 架构钢架 + 工程监理：9 条门禁 / 10 条红线 / 零依赖门禁程序，六段 CONFIG）；
  - `game-engineering-methodology` v2.0（通用游戏研发：26 条门禁 / 10 条红线 / 3 个零依赖脚本模板 / 踩坑复盘手册）；
  - `export-kit` 示例方法论与 5 个示例规则包（含 `rpg.design-baseline`）。
- **工程**：仅 Python 3.10+ 标准库；三平台 CI（ubuntu 3.10/3.11/3.12 + macos 3.11 + windows 3.11）；CI 门禁：测试矩阵 + 示例校验 + 仓库卫生 + Skill 入口一致。
