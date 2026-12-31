# 接入你的方法论与规则包（作者 / Agent 指南）

> 这个平台的价值不在「自带多少方法论」——自带的是少量示例与通用骨架；**真正的价值是支持、文档、运行环境与运行机制**：把你自己的做法、别人的方法论、几十万字的文档、几百个脚本接进来，平台负责校验、试跑、打包、检查、拦截、验收。
>
> 配套阅读：[Rulepack 规范](rulepack-spec.md)（协议/原子/字段细节）· [自带通用规则总览](rules-catalog.md)（现成可用的通用规则包 / 方法论）· [MCP 与 Agent 接入](mcp.md) · [配置](CONFIGURE.md) · [操作手册](OPERATIONS.md)。

## 1. 三条路径：你手里有什么，就走哪条

| 你手里有什么 | 用哪条路 | 命令 / MCP |
| --- | --- | --- |
| 已有 / 想写一个**规则包**（Rulepack v0，可带脚本） | 规则包导入 | `supervision rulepack test <目录\|zip>` → `supervision rulepack import <目录\|zip>` · MCP `supervision_import_rulepack` / `supervision_rulepack_create` |
| 一整套**方法论**（Skill 目录 / `methodology.json` / 任意 zip / 单个 `.md`） | 方法论导入 | `supervision methodology import <目录\|zip\|md>` · MCP `supervision_import_methodology` |
| 只有**一份很长的说明文档**（几万到几十万字都行） | 直接当方法论导入：平台从 Markdown 表格抽 `G-*` 门禁 / `R*` 红线；能自动判的再逐步补脚本 / 规则 | `supervision methodology import 文档.md`，再用 `supervision guide --id <id>` 按页读 |
| 想**让 AI 帮你写**规则包 / 方法论 | 把 [Rulepack 规范](rulepack-spec.md) 与 [rules-catalog.md](rules-catalog.md) 给 AI，让它按第 6 节的话术做 | MCP `supervision_rulepack_create` / `supervision_import_methodology` |

> **层级先说清**：规则包 / 方法论分**通用级**（`scope: "generic"`，任何项目可绑）与**项目级**（`scope: "project"` + `project: "<项目 id>"`，只属于那个项目）。只查本项目自己的文档 / 脚本 / 命令 → 项目级；跨项目能复用 → 通用级。

## 2. 方法论目录怎么摆（支持哪些输入）

```
my-methodology/
├─ methodology.json              # 推荐：清单（id / name / version / gates[] / redlines[] / programs[] / rulepack_path / topics[]）
├─ SKILL.md 或 README.md         # 文档（任意 *.md 都会被保存为指南正文）
├─ docs/…、references/…          # 长文档按主题拆篇（guide 可 --file 只看某篇 / 按 offset 翻页）
├─ scripts/                      # 检查程序：.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua 或带 #! 的脚本
├─ rules/                        # 规则文件：*.json（完整 Rulepack 或规则片段 {rules:[...]}）
└─ rulepacks/<name>/rulepack.json + fixtures/   # 完整规则包（原样安装，走 schema + fixtures 试跑）
```

- **4 种输入**：
  1. `methodology.json` 清单（`schema: "methodology/v0"`，字段见 [rulepack-spec.md](rulepack-spec.md)）；
  2. `SKILL.md` 的 Skill 目录（frontmatter 的 `name`/`description`）；
  3. 单个 Markdown（文件名推导 id，可用 `--id` / `--version` 覆盖）；
  4. 任意 zip（目录内容打包；本地导入或网页「监理库」上传）。
- **自动发现**：
  - 规则文件不限量：任意目录的 `rulepack.json`、`*.rulepack.json`、`rules/` 下的 `*.json`（完整清单或片段）都会被收集（`fixtures/` `scripts/` `.git` `node_modules` 跳过）；`methodology.json` 的 `rulepack_path` 可显式指定；
  - 脚本：`scripts/` 下每个脚本**自动成为一个程序**（program）→ 导入时生成规则包 `<id>.gates`：每个程序两条规则（`*.installed`：检查程序是否已接入项目；`*.run`：运行程序并须退出码 0，均为 `block`）。`methodology.json` 的 `programs[]` 可显式指定 `install_to` / `run` / `allow`（任意语言用 `run` 或 `#!` 推导）。
- **从文档表格自动抽取门禁 / 红线**：
  - 门禁表：`| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |`，`编号` 形如 `G-XXX-1`（类型 Block / Warn / Review / Audit / Redline）；
  - 红线表：首列 `R1`…、列名含「红线」「为什么」；
  - **注意**：`G-*` / `R*` 编号不要放进带「编号」表头的普通排期表，否则会被当门禁抽出来；`methodology.json` 显式写了的优先，文档表格只补不重复的。
- **fixtures 自证**：规则包（含 `rules/` 片段所在包）带 `fixtures/good` + `fixtures/bad` 才会 `verified`（good 0 条 block 失败且 0 条 error，bad ≥1 条失败）；没有 fixtures → 标 `unverified`，`block` 自动降级为「提醒」。方法论自动生成的 `<id>.gates` 自带占位 fixtures → verified。
- **脚本信任**：`script` 规则 / 方法论自带脚本默认**不执行**——导入规则包加 `--trust-script`，或项目配置 `trust.scripts: true`；`command` 规则需要项目 `commands.allow` 白名单（`methodology apply` 会自动写入方法论程序的条目）。
- **导入产出**：`~/.supervision/methodologies/<id>@<version>/`（`methodology.json` + `CHECKLIST.md` 审计清单 + `source/` 原始文档与脚本）；`supervision methodology show <id>` 看门禁 / 红线 / 程序 / 规则包 / 绑定项目。
- **接入项目**：`supervision methodology use <id> --project <项目>`（配置即加载：生成规则包自动成为一个独立监理通道 + 程序白名单）；`supervision methodology apply <id> --project <项目>`（把程序脚本复制进项目并加白名单；只写缺失文件、不覆盖）。

## 3. 从 0 到绑上：可照抄的流程（给 Agent 的剧本）

1. **摆目录**：文档 → `docs/`（或根目录 `.md`）；要自动跑的程序 → `scripts/`（会被自动发现为**检查程序**，每个生成 2 条规则：已接入项目 + 能跑通）；纯规则 → `rules/*.json`；门禁 / 红线文字（不自动逐条查）→ `methodology.json` 的 `gates` / `redlines` 或 Markdown 表格。
2. **导入并看结果**：`supervision methodology import <目录|zip|md> --json`（或 MCP `supervision_import_methodology`）。
   看返回：`gate_count` / `redline_count` / `program_count` / `rulepacks` / `warnings`（非 builtin 规则提示、脚本信任提示、指导型提示）。
3. **接入**：`supervision methodology apply <id> --project <项目>`（复制程序 + 写白名单）→ `supervision methodology use <id> --project <项目>`（挂载为通道）。
4. **查 → 修 → 验收**：`supervision check --project <项目>` → 按 `findings[].fix` 修到没有未豁免 block → `supervision gate --project <项目> --stage pack|release|export`。
5. **直接写规则包**（不走方法论）：MCP `supervision_rulepack_create {manifest, fixtures, scope?, project?}`，或写好目录后 `supervision rulepack test <目录>` → `supervision rulepack import <目录>`；再用 `supervision_attach {project, rulepacks: [...]}` 绑定。

> 常见报错与对应动作见第 5 节；每条门禁写清「怎么查 / 怎么改」。

## 3.5 更新已有的规则包 / 方法论（不是新建）

**`id` 是身份，`version` 是版本。** 升级已有内容不要新建 id，也不要先删：

1. 先看现有：`supervision rulepack list` / `supervision methodology list`（或 MCP `supervision_rulepack_list` / `supervision_methodology_list`）确认要改的 `id / version`；
2. 改内容（rules / fixtures 或文档 / scripts / 规则文件），保持 `id` 不变，`version` 按 semver 升（如 `1.0.0 → 1.1.0`）；
3. 重新导入：`supervision rulepack import <目录|zip>` / `supervision methodology import <目录|zip|md>`（MCP 同名工具；写操作会弹面板审批）——同一 id 会**替换它自己的旧安装副本**（`~/.supervision/rulepacks/<id>@<新版本>/` / `methodologies/<id>@<新版本>/`）并重新校验；
4. 已绑定的项目**不用解绑 / 重绑**（项目绑的是 id），下一次检查自动用新版；规则签名包含版本 / 规则内容，会自动重跑；
5. 方法论带的程序脚本且已经 `apply` 进项目：`apply` 是「只补缺失、不覆盖」——新增的程序再 apply 一次即可；**改了已有脚本内容需要显式更新项目里那个脚本**（或换 `install_to`），平台不会偷偷覆盖项目文件；
6. 层级（通用级 / 项目级）重新导入时保持一致（同样的 `scope` / `project`，或写进 manifest）。

> 只有做全新一套才换新 `id`；同一 `id` 不保留旧版并存。

## 4. 吃得多大：几十万字的方法论、几百个脚本的规则包

**能吃得下。** 实测（Apple arm64 · Python 3.10 · `SUPERVISION_HOME` 全新目录 · 合成压力样本）：

| 压力样本 | 导入 | 首次检查 | 说明 |
| --- | --- | --- | --- |
| 36 万字单个 Markdown（80 条 `G-*` 门禁表） | **0.05–0.06s** | — | 自动抽出 80 条门禁；不调用模型 |
| 32 万字文档 + 100 门禁 + 40 红线 + **300 个脚本**的方法论 | **0.24–0.4s** | 首次全量（600 条生成规则）~1.0–1.2s | 生成 `<id>.gates`（每脚本 2 条）；`methodology apply` 300 个程序 ~0.05–0.3s |
| 350 条规则的规则包（**300 条 script 规则** + 50 条 builtin） | **0.1–0.15s** | 首次 ~1.6–2s | fixtures 试跑通过 → verified |
| 950 条外部规则（350 + 600）全量重跑 | — | **~2.4–3.1s** | 外部规则并发（最多 8 路） |
| 没有改动时再查 | — | **~0.2–0.36s** | 命中跨进程规则缓存 `rulecache.json`，不重跑任何规则 |
| 读 36 万字指南 | — | 0.05s | 默认只返回前 6000 字 + `next_offset`；按页取，不爆上下文 |

### 为什么接得住（运行机制）

- **导入是线性解析**：Markdown 表格 / 清单 / 脚本扫描都是按字数 / 文件数线性处理；zip 流式解压并带安全上限（条目 ≤ 50,000、解压后总大小 ≤ 512MB，防 zip 炸弹）。
- **不把全文塞给模型**：导入默认不调用模型；可选的 `--extract-llm` 最多按 `max_input_chars`（默认 2.4 万字）截取；指南默认只给 6000 字。
- **规则自证**：几百条规则同样走 schema 校验 + fixtures 试跑（只跑内置原子，不跑外部脚本）。
- **外部规则并发执行**：`command` / `script`（各起一个子进程）最多 8 路并发（按 CPU 核数封顶），结果按规则原始顺序回填——`findings` 顺序、缓存、统计与串行完全一致；`builtin` 在进程内顺序执行（毫秒级）；`llm` 仍顺序执行并受单次调用预算约束。
- **跨进程规则缓存**：`~/.supervision/projects/<id>[/lanes/<lane>]/rulecache.json` 按「规则签名 + 依赖签名」缓存结果——**没变就复用**，CLI / Agent 钩子 / MCP / 看板都受益。内置规则按依赖文件粒度失效；`command` / `script` 规则依赖整份快照（脚本可能看整个项目），所以任何文件改动会让它们重跑——这是语义决定的，不是 bug。
- **单条规则隔离**：每条规则独立超时（`timeout_sec`，默认 command 120s / script 60s）、输出截断 2KB、报错只影响自己（`error` finding）；几十个脚本里有一个崩了不会拖垮整次检查。
- **指南分页**：`supervision guide --id <id> --offset <N> --max-chars <M>` 或 MCP `supervision_guidance {id, offset?, max_chars?}`；返回 `total_chars` / `next_offset` / `truncated`，可逐页读完几十万字。
- **上传上限**：网页 / HTTP 上传 zip 的请求体上限 64MB（本地目录 / CLI / MCP 路径导入没有额外大小限制）。

### 大输入的写法建议（作者）

- **长文档按主题拆篇**（`docs/*.md`），`methodology.json` 写 `topics` 主题词 + 关键 `gates` 摘要——`supervision guide` 才能按主题搜到、按页读；不要指望一次把 30 万字塞进模型上下文。
- **几百个检查优先 `rules/` 片段 + 内置原子**（毫秒级、可 fixtures、增量粒度细）；必须跑外部程序才用 `script`（规则包自带脚本）/ `command`（项目里已有命令）。
- **脚本要快、只读、不依赖顺序**：外部规则会并发执行；不要写共享临时文件（需要就用唯一文件名），不要依赖其它规则先跑；给慢脚本设合理的 `timeout_sec`。
- **耗时的外部检查合并成一次调用**：一条 `command` 跑一个聚合脚本（一次启动完成 N 项检查），比 N 条独立 `script` 规则快一个数量级。
- **`when.include` 圈定文件范围**：大仓库里全仓扫描会被整份快照依赖放大；按目录 / 扩展名收窄。
- **id 有前缀、消息说人话、fix 写动作**：`<pack>.<topic>.<n>`；`message` 讲清哪里不对，`fix` 给出可执行的改法。
- **只把能自动判的写进门禁**：判断不了的留作文档（指导型）或 `review`（人工签核）——不要硬凑检查器。
- **大规则包 / 大方法论导入后如果觉得慢**：先看 `when` 是否过宽；把串行小脚本合并；确认没改时第二次检查应命中缓存（`rulecache.json`）。

## 5. 常见问题 / 排错

| 现象 | 原因 / 怎么办 |
| --- | --- |
| `未发现方法论内容` | 目录里没有 `methodology.json` / `SKILL.md` / 任何 `.md` |
| `fixtures/good 命中 N 条 block 级 fail` | good 样例里也违规了：改 good 样例，或把该规则降为 warn / 移出 |
| `fixtures/bad 未命中任何 fail` | bad 样例没触发规则：补一个能犯错的 bad 样例，证明规则真的会拦 |
| 规则包 `unverified` | 没带 fixtures：`block` 会被降级成 `warn`；补 `fixtures/good` + `fixtures/bad` 重新导入 |
| `命令不在 commands.allow 白名单` | 跑 `methodology apply <id> --project <项目>` 自动写入；或 `supervision allow-command --project <项目> --bin <bin> --prefix <前缀>` |
| `script 规则未受信任`（skipped） | 导入时加 `--trust-script`，或项目配置 `trust.scripts: true`（信任会执行脚本，请只信任你看过的脚本） |
| 方法论的门禁数不对 / 没抽到 | 表格表头要含「编号 / 名称 / 类型 / 检查 / 失败（怎么改）」；`G-*` 编号别放进排期表；最简单是在 `methodology.json` 的 `gates[]` 显式写 |
| 门禁是「清单」但不会自动判 | 门禁描述本身不可执行：能自动判的写进 `scripts/`（程序）或 `rules/*.json`（规则），其余进 `CHECKLIST.md` 人工核对 |
| `zip 条目过多 / 解压后总大小超过上限 / 路径非法` | 触发了 zip 安全上限或路径穿越防护；精简 zip 或改用本地目录导入 |
| `id: 无法从来源推导合法规则包 id` | 用 `--id my.method` 指定（小写点分，字母数字开头） |
| 方法论的 gates 很多但检查跑得慢 | 看第 4 节「大输入写法建议」；或把它们拆成多个规则包按需绑定 |

## 6. 给 Agent 的一段话（可直接转发）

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
