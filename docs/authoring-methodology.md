# 方法论与规则包接入指南（作者 / Agent）

> 平台的价值不限于自带内容（自带部分为少量示例与通用骨架），核心在于对导入支持、文档、运行环境与运行机制的完善：自有做法、他人方法论、数十万字文档、数百个脚本均可接入，由平台负责校验、试跑、打包、检查、拦截、验收。
>
> 配套阅读：[Rulepack 规范](rulepack-spec.md)（协议 / 原子 / 字段细节）· [自带通用规则总览](rules-catalog.md)（现成可用的通用规则包 / 方法论）· [MCP 与 Agent 接入](mcp.md) · [配置](CONFIGURE.md) · [操作手册](OPERATIONS.md)。

## 1. 三条路径：按现有材料选择接入方式

| 现有材料 | 用哪条路 | 命令 / MCP |
| --- | --- | --- |
| 已有或准备编写一个规则包（Rulepack v0，可带脚本） | 规则包导入 | `supervision rulepack test <目录\|zip>` → `supervision rulepack import <目录\|zip>` · MCP `supervision_import_rulepack` / `supervision_rulepack_create` |
| 一整套方法论（Skill 目录 / `methodology.json` / 任意 zip / 单个 `.md`） | 方法论导入 | `supervision methodology import <目录\|zip\|md>` · MCP `supervision_import_methodology` |
| 仅有很长的一份说明文档（数万至数十万字均可） | 直接按方法论导入：平台从 Markdown 表格提取 `G-*` 门禁 / `R*` 红线；可自动判定的部分逐步补充脚本 / 规则 | `supervision methodology import 文档.md`，再用 `supervision guide --id <id>` 按页阅读 |
| 希望由 AI 协助编写规则包 / 方法论 | 将 [Rulepack 规范](rulepack-spec.md) 与 [rules-catalog.md](rules-catalog.md) 提供给 AI，让其按第 6 节的指令执行 | MCP `supervision_rulepack_create` / `supervision_import_methodology` |

> 层级说明：规则包 / 方法论分通用级（`scope: "generic"`，任何项目可绑定）与项目级（`scope: "project"` + `project: "<项目 id>"`，只属于对应项目）。仅检查本项目自身的文档 / 脚本 / 命令 → 项目级；跨项目可复用 → 通用级。

## 2. 方法论目录结构（支持的输入）

```
my-methodology/
├─ methodology.json              # 推荐：清单（id / name / version / gates[] / redlines[] / programs[] / rulepack_path / topics[]）
├─ SKILL.md 或 README.md         # 文档（任意 *.md 都会被保存为指南正文）
├─ docs/…、references/…          # 长文档按主题拆篇（guide 可 --file 只看某篇 / 按 offset 翻页）
├─ scripts/                      # 检查程序：.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua 或带 #! 的脚本
├─ rules/                        # 规则文件：*.json（完整 Rulepack 或规则片段 {rules:[...]}）
└─ rulepacks/<name>/rulepack.json + fixtures/   # 完整规则包（原样安装，走 schema + fixtures 试跑）
```

- 4 种输入：
  1. `methodology.json` 清单（`schema: "methodology/v0"`，字段见 [rulepack-spec.md](rulepack-spec.md)）；
  2. `SKILL.md` 的 Skill 目录（frontmatter 的 `name`/`description`）；
  3. 单个 Markdown（文件名推导 id，可用 `--id` / `--version` 覆盖）；
  4. 任意 zip（目录内容打包；本地导入或网页「监理库」上传）。
- 自动发现：
  - 规则文件不限量：任意目录的 `rulepack.json`、`*.rulepack.json`、`rules/` 下的 `*.json`（完整清单或片段）都会被收集（`fixtures/` `scripts/` `.git` `node_modules` 跳过）；`methodology.json` 的 `rulepack_path` 可显式指定；
  - 脚本：`scripts/` 下每个脚本自动成为一个程序（program）→ 导入时生成规则包 `<id>.gates`：每个程序两条规则（`*.installed`：检查程序是否已接入项目；`*.run`：运行程序并须退出码 0，均为 `block`）。`methodology.json` 的 `programs[]` 可显式指定 `install_to` / `run` / `allow`（任意语言用 `run` 或 `#!` 推导）。
- 从文档表格自动抽取门禁 / 红线：
  - 门禁表：`| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |`，`编号` 形如 `G-XXX-1`（类型 Block / Warn / Review / Audit / Redline）；
  - 红线表：首列为 `R1`、`R2` 形式，列名含「红线」「为什么」；
  - 注意：`G-*` / `R*` 编号不应放入带「编号」表头的普通排期表，否则会被识别为门禁提取；`methodology.json` 中显式声明的条目优先，文档表格仅补充未重复的条目。
- fixtures 自证：规则包（含 `rules/` 片段所在包）带 `fixtures/good` + `fixtures/bad` 才会 `verified`（good 0 条 block 失败且 0 条 error，bad ≥1 条失败）；没有 fixtures → 标 `unverified`，`block` 自动降级为「提醒」。方法论自动生成的 `<id>.gates` 自带占位 fixtures → verified。
- 脚本信任：`script` 规则 / 方法论自带脚本默认不执行——导入规则包加 `--trust-script`，或项目配置 `trust.scripts: true`；`command` 规则需要项目 `commands.allow` 白名单（`methodology apply` 会自动写入方法论自带程序的条目）。
- 导入产出：`~/.supervision/methodologies/<id>@<version>/`（`methodology.json` + `CHECKLIST.md` 审计清单 + `source/` 原始文档与脚本）；`supervision methodology show <id>` 查看门禁 / 红线 / 程序 / 规则包 / 绑定项目。
- 接入项目：`supervision methodology use <id> --project <项目>`（配置即加载：生成规则包自动成为一个独立监理通道 + 程序白名单）；`supervision methodology apply <id> --project <项目>`（把程序脚本复制进项目并加白名单；只写缺失文件、不覆盖）。

## 3. 从导入到绑定：完整流程（Agent 操作剧本）

1. 整理目录：文档放 `docs/`（或根目录 `.md`）；需要自动运行的程序放 `scripts/`（会被自动识别为检查程序，每个生成 2 条规则：已接入项目 + 运行通过）；纯规则放 `rules/*.json`；门禁 / 红线文字（不自动逐条检查）放 `methodology.json` 的 `gates` / `redlines` 或 Markdown 表格。
2. 导入并检查结果：`supervision methodology import <目录|zip|md> --json`（或 MCP `supervision_import_methodology`）。
   查看返回字段：`gate_count` / `redline_count` / `program_count` / `rulepacks` / `warnings`（非 builtin 规则提示、脚本信任提示、指导型提示）。
3. 接入：`supervision methodology apply <id> --project <项目>`（复制程序 + 写白名单）→ `supervision methodology use <id> --project <项目>`（绑定为独立通道）。
4. 检查 → 修复 → 验收：`supervision check --project <项目>` → 按 `findings[].fix` 修复至无未豁免 block → `supervision gate --project <项目> --stage pack|release|export`。
5. 直接写规则包（不走方法论）：MCP `supervision_rulepack_create {manifest, fixtures, scope?, project?}`，或写好目录后 `supervision rulepack test <目录>` → `supervision rulepack import <目录>`；再用 `supervision_attach {project, rulepacks: [...]}` 绑定。

> 常见报错与对应动作见第 5 节；每条门禁应写清「怎么查 / 怎么改」。

## 3.5 更新已有的规则包 / 方法论（不是新建）

`id` 是身份，`version` 是版本。 升级已有内容不得新建 id，也不得先删除：

1. 先查询现有：`supervision rulepack list` / `supervision methodology list`（或 MCP `supervision_rulepack_list` / `supervision_methodology_list`）确认目标 `id / version`；
2. 修改内容（rules / fixtures 或文档 / scripts / 规则文件），保持 `id` 不变，`version` 按 semver 升级（如 `1.0.0 → 1.1.0`）；
3. 重新导入：`supervision rulepack import <目录|zip>` / `supervision methodology import <目录|zip|md>`（MCP 同名工具；写操作需面板审批）——同一 id 会替换它自己的旧安装副本（`~/.supervision/rulepacks/<id>@<新版本>/` / `methodologies/<id>@<新版本>/`）并重新校验；
4. 已绑定的项目无需解绑或重绑（项目绑定的是 id），下一次检查自动使用新版；规则签名包含版本与规则内容，会自动重跑；
5. 方法论自带程序脚本且已 `apply` 进项目：`apply` 只补缺失文件、不覆盖——新增的程序再 apply 一次；修改已有脚本内容时需显式更新项目中的该脚本（或更换 `install_to`），平台不会覆盖项目中的既有文件；
6. 重新导入时层级（通用级 / 项目级）保持一致（相同的 `scope` / `project`，或写入 manifest）。

> 仅在全新的一套内容时使用新 `id`；同一 `id` 不保留旧版本并存。

## 4. 大输入容量：数十万字方法论与数百个脚本的规则包

均可承载。实测（Apple arm64 · Python 3.10 · `SUPERVISION_HOME` 全新目录 · 合成压力样本）：

| 压力样本 | 导入 | 首次检查 | 说明 |
| --- | --- | --- | --- |
| 36 万字单个 Markdown（80 条 `G-*` 门禁表） | 0.05–0.06 秒 | — | 自动提取 80 条门禁；不调用模型 |
| 32 万字文档 + 100 门禁 + 40 红线 + 300 个脚本的方法论 | 0.24–0.4 秒 | 首次全量（600 条生成规则）约 1.0–1.2 秒 | 生成 `<id>.gates`（每个脚本 2 条）；`methodology apply` 300 个程序约 0.05–0.3 秒 |
| 350 条规则的规则包（300 条 script 规则 + 50 条 builtin） | 0.1–0.15 秒 | 首次约 1.6–2 秒 | fixtures 试跑通过 → verified |
| 950 条外部规则（350 + 600）全量重跑 | — | 约 2.4–3.1 秒 | 外部规则并发（最多 8 路） |
| 无改动时再次检查 | — | 约 0.2–0.36 秒 | 命中跨进程规则缓存 `rulecache.json`，不重跑任何规则 |
| 读取 36 万字指南 | — | 0.05 秒 | 默认仅返回前 6000 字 + `next_offset`；按页获取，不超出上下文窗口 |

### 支撑机制（运行机制）

- 导入为线性解析：Markdown 表格 / 清单 / 脚本扫描均按字数、文件数线性处理；zip 流式解压并带安全上限（条目 ≤ 50,000、解压后总大小 ≤ 512 MB，防 zip 炸弹）。
- 不将全文输入模型：导入默认不调用模型；可选的 `--extract-llm` 最多按 `max_input_chars`（默认 2.4 万字）截取；指南默认仅返回 6000 字。
- 规则自证：数百条规则同样执行 schema 校验 + fixtures 试跑（仅运行内置原子，不运行外部脚本）。
- 外部规则并发执行：`command` / `script`（各起一个子进程）最多 8 路并发（按 CPU 核数封顶），结果按规则原始顺序回填——`findings` 顺序、缓存、统计与串行完全一致；`builtin` 在进程内顺序执行（毫秒级）；`llm` 仍顺序执行并受单次调用预算约束。
- 跨进程规则缓存：`~/.supervision/projects/<id>[/lanes/<lane>]/rulecache.json` 按「规则签名 + 依赖签名」缓存结果——未变更即复用，CLI / Agent 钩子 / MCP / 看板均受益。内置规则按依赖文件粒度失效；`command` / `script` 规则依赖整份快照（脚本可能读取整个项目），因此任何文件改动都会使其重跑——此行为由检查语义决定，并非缺陷。
- 单条规则隔离：每条规则独立超时（`timeout_sec`，默认 command 120 秒 / script 60 秒）、输出截断 2 KB、报错仅影响自身（`error` finding）；单个脚本失败不影响其余规则执行。
- 指南分页：`supervision guide --id <id> --offset <N> --max-chars <M>` 或 MCP `supervision_guidance {id, offset?, max_chars?}`；返回 `total_chars` / `next_offset` / `truncated`，可逐页读完数十万字。
- 上传上限：网页 / HTTP 上传 zip 的请求体上限 64 MB（本地目录 / CLI / MCP 路径导入无额外大小限制）。

### 大输入的写法建议（作者）

- 长文档按主题拆篇（`docs/*.md`），在 `methodology.json` 写入 `topics` 主题词与关键 `gates` 摘要——`supervision guide` 才能按主题检索、按页读取；不应期望一次性将 30 万字输入模型上下文。
- 数百个检查优先使用 `rules/` 片段 + 内置原子（毫秒级、可携带 fixtures、增量粒度细）；必须运行外部程序时才使用 `script`（规则包自带脚本）或 `command`（项目内已有命令）。
- 脚本应快速、只读、与执行顺序无关：外部规则会并发执行；不要写共享临时文件（需要时使用唯一文件名）；不要依赖其它规则先行执行；为慢脚本设置合理的 `timeout_sec`。
- 耗时的外部检查合并为一次调用：一条 `command` 运行一个聚合脚本（一次启动完成 N 项检查），比 N 条独立 `script` 规则快一个数量级。
- 使用 `when.include` 圈定文件范围：大仓库中全仓扫描会被整份快照依赖放大；应按目录、扩展名收窄。
- id 使用前缀、message 明确描述、fix 给出动作：`<pack>.<topic>.<n>`；`message` 讲清问题所在，`fix` 给出可执行的改法。
- 只将可自动判定的条件写进门禁：无法判定的保留为文档（指导型）或 `review`（人工签核）；不要强行编造检查器。
- 大规则包 / 大方法论导入耗时较长的处理：先检查 `when` 是否过宽；合并串行的小脚本；无改动时第二次检查应命中缓存（`rulecache.json`）。

## 5. 常见问题 / 排错

| 现象 | 原因与处理 |
| --- | --- |
| `未发现方法论内容` | 目录内没有 `methodology.json` / `SKILL.md` / 任何 `.md` |
| `fixtures/good 命中 N 条 block 级 fail` | good 样例本身违规：修改 good 样例，或将该规则降级为 warn / 移出 |
| `fixtures/bad 未命中任何 fail` | bad 样例未触发规则：补充一个可产生违规的 bad 样例，证明规则确实能拦截 |
| 规则包 `unverified` | 未携带 fixtures：`block` 会被降级为 `warn`；补充 `fixtures/good` + `fixtures/bad` 后重新导入 |
| `命令不在 commands.allow 白名单` | 运行 `methodology apply <id> --project <项目>` 自动写入；或执行 `supervision allow-command --project <项目> --bin <bin> --prefix <前缀>` |
| `script 规则未受信任`（skipped） | 导入时加 `--trust-script`，或项目配置 `trust.scripts: true`（信任后将执行脚本，仅信任已审阅的脚本） |
| 方法论的门禁数不符 / 未提取到 | 表格表头需包含「编号 / 名称 / 类型 / 检查 / 失败（怎么改）」；`G-*` 编号不要放入排期表；最直接的方式是在 `methodology.json` 的 `gates[]` 显式声明 |
| 门禁是「清单」但不会自动判定 | 门禁描述本身不可执行：可自动判定的写入 `scripts/`（程序）或 `rules/*.json`（规则），其余进入 `CHECKLIST.md` 人工核对 |
| `zip 条目过多 / 解压后总大小超过上限 / 路径非法` | 触发 zip 安全上限或路径穿越防护；精简 zip 或改用本地目录导入 |
| `id: 无法从来源推导合法规则包 id` | 用 `--id my.method` 指定（小写点分，字母数字开头） |
| 方法论 gates 较多且检查耗时较长 | 见第 4 节「大输入的写法建议」；或拆分为多个规则包按需绑定 |

## 6. 供 Agent 使用的指令文本（可直接转发）

```text
用户在把一份方法论 / 一堆脚本 / 一份长文档接进 Project Supervision 时：
1) 先读 docs/authoring-methodology.md 和 docs/rulepack-spec.md；
2) 文档放 docs/（按主题拆篇），脚本放 scripts/，能自动判的写成 rules/*.json 或 methodology.json 的 gates[]；
3) `supervision methodology import <目录|zip|md> --json` → 看 gate_count / redline_count / program_count / rulepacks / warnings；
4) `supervision methodology apply <id> --project <项目>`（复制程序 + 白名单）→ `supervision methodology use <id> --project <项目>` → `supervision check` → 按 findings[].fix 修 → `supervision gate`；
5) 层级说清楚（通用级 scope:generic / 项目级 scope:project + project）；大文档用 `supervision guide --id <id>` 按 offset 翻页，默认只取 6000 字，不要把几十万字一次塞进上下文；
6) 直接写规则包用 `supervision_rulepack_create {manifest, fixtures, scope?, project?}`；写完先 `supervision rulepack test <目录>` 确认 fixtures 试跑通过。
```

---

相关：[Rulepack 规范](rulepack-spec.md) · [自带通用规则总览](rules-catalog.md) · [MCP 与 Agent 接入](mcp.md) · [操作手册](OPERATIONS.md) · [README](../README.md)
