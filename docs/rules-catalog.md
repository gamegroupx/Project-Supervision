# 通用规则总览（自带规则包与方法论）

> 本文件由 `scripts/gen_rules_catalog.py` 从仓库清单**自动生成**，请勿手改；
> 改动自带规则包 / 方法论后运行 `python scripts/gen_rules_catalog.py` 重新生成，
> `python scripts/gen_rules_catalog.py --check` 校验是否同步（CI 会跑）。

## 清单范围

- 收录仓库自带的**全部通用规则资源**：规则包 **5 个**、方法论 **4 个**（门禁型 3 + 指导型 1），以及平台内置的 **11 个检查原子**与 5 种规则类型。
- 它们**全部是通用级（`scope: "generic"`）**：任何项目都能绑定；**不含任何具体项目的数据、路径、脚本或私有信息**。
- **项目级**（`scope: "project"` + `project: <项目 id>`）由使用方针对单个项目创建：仅归属于该项目，其它项目无法绑定或引用，不包含在本仓库内。

### 通用级与项目级

| | 通用级 generic | 项目级 project |
| --- | --- | --- |
| 可绑定范围 | 任何项目 | 仅 `project` 指定的项目 |
| 内容 | 跨项目可复用的规则（命名、禁用词、体积、文档、基线清单等） | 针对该项目文档、脚本、命令的检查规则 |
| 本仓库自带 | 全部 5 个规则包 + 4 个方法论 | 无（由使用方在本地创建） |
| 声明方式 | `"scope": "generic"` | `"scope": "project", "project": "<项目 id>"` |
| 跨项目引用 | 允许 | 拒绝（绑定、组合引用、方法论继承均校验归属关系） |

## 验收标准与结果

每个自带规则包 / 方法论入库前都要过下面这些检查（`scripts/check_examples.py`、`scripts/gen_rules_catalog.py --check`、`scripts/check_repo_hygiene.py`、`tests/test_generic_catalog.py`）：

- **层级干净**：清单显式写 `"scope": "generic"`，不得出现 `project` 字段；
- **规则包完整**：schema 校验通过、带 fixtures 且试跑通过（`verified`）；规则 id 全局唯一；每条检查规则都有标题 / 消息 / 修复建议，内置原子必须是已实现的 11 个之一，提示词规则必须有 `check.prompt`；
- **方法论可导入**：可解析；带程序的门禁型方法论导入后会生成 `<id>.gates` 规则包（每个检查程序两条：已接入项目 `*.installed` + 运行通过 `*.run`，均为 `block`）；
- **卫生干净**：仓库内没有本机绝对路径、私钥 / 云密钥、私有项目信息；
- **本清单与仓库同步**：`scripts/gen_rules_catalog.py --check` 无差异。

复验命令：

```bash
python scripts/check_examples.py
python scripts/gen_rules_catalog.py --check
python scripts/check_repo_hygiene.py
python -m pytest -q tests/test_generic_catalog.py
```

### 一览

| 资源 | id | 名称 | 版本 | 内容 | 验证 |
| --- | --- | --- | --- | --- | --- |
| 规则包 | `art.export-budget` | 导出物预算与色板 | 1.0.0 | 3 条规则（拦截 1 · 提醒 2 · 人工确认 0） | fixtures 通过（verified） |
| 规则包 | `art.pixel-basics` | 像素美术基础规范 | 1.0.0 | 4 条规则（拦截 2 · 提醒 2 · 人工确认 0） | fixtures 通过（verified） |
| 规则包 | `common.anti-patterns` | 通用反模式 | 1.0.0 | 4 条规则（拦截 2 · 提醒 2 · 人工确认 0） | fixtures 通过（verified） |
| 规则包 | `prd.docs` | 文档与真值表 | 1.0.0 | 5 条规则（拦截 0 · 提醒 5 · 人工确认 0） | fixtures 通过（verified） |
| 规则包 | `rpg.design-baseline` | RPG 设计底线（配合 rpg-design 指南） | 1.0.0 | 7 条规则（拦截 0 · 提醒 6 · 人工确认 0 · 提示词 1） | fixtures 通过（verified） |
| 方法论（门禁型） | `export-kit` | 导出卫生检查套件 | 1.0.0 | 门禁型：2 门禁 · 2 红线 · 1 程序 | 导入生成 `export-kit.gates` |
| 方法论（门禁型） | `game-engineering-methodology` | 游戏研发工程与监理方法论（通用版） | 2.0.0 | 门禁型：26 门禁 · 10 红线 · 1 程序 | 导入生成 `game-engineering-methodology.gates` |
| 方法论（指导型） | `rpg-design` | RPG 游戏设计指南（通用版） | 1.0.0 | 指导型（不是门禁）：1 篇文档，主题词 9 个 | 可检索（`supervision guide`） |
| 方法论（门禁型） | `steel-frame` | 架构钢架 · 工程监理方法论（通用版） | 1.0.0 | 门禁型：9 门禁 · 10 红线 · 1 程序 | 导入生成 `steel-frame.gates` |

## 选用建议

| 场景 | 推荐（通用级） | 说明 |
| --- | --- | --- |
| 任意软件项目 · 默认起步 | `common.anti-patterns`、`prd.docs` | 反模式（调试输出 / 硬编码密钥 / 无主 TODO）+ PRD 与真值表 |
| 通用软件工程 · 整套做法 | 方法论 `steel-frame` | 9 门禁（文档指针 / 治理 / 反模式 / i18n / 分层 / 归属…）+ 10 红线 + 零依赖门禁程序 |
| 有美术素材的项目 / 游戏 | `art.pixel-basics`、`art.export-budget` | 素材命名 / 尺寸 / 体积 / 引用存在；导出数量 / 色板 / 清单引用 |
| 游戏研发 · 整套做法 | 方法论 `game-engineering-methodology` | 26 门禁（可玩空间 / 数值 / 回放 / 存档 / 美术 / 音频 / 触控…）+ 10 红线 + 3 个脚本模板 |
| 需要 RPG 设计指导 | 指导型 `rpg-design` + 可选 `rpg.design-baseline` | 先按设计指南推进（世界观、地图、角色等）；如需提示缺失的设计文档，可绑定底线包（提醒级，不阻断发布） |
| 导出 / 发布前卫生 | 方法论 `export-kit` | 示例：导出目录无临时文件 + 发布命名人工评审（演示 `methodology apply`） |
| 仅针对单个项目的检查 | **项目级**规则包（`scope: "project"` + `project: <项目 id>`） | 检查该项目自身的文档、脚本或命令；由使用方在本地创建，不纳入本仓库 |

> 建立检查规则前需先说明层级：本仓库自带资源均为**通用级**，任何项目均可绑定；若检查对象为某个项目自身的文档、脚本或命令，应新建**项目级**规则包（`scope: "project"` + `project: "<项目 id>"`）。

## 规则类型（`rulepack/v0`）

| kind | 含义 | 运行条件 |
| --- | --- | --- |
| `builtin` | 内置原子（进程内确定性检查，不依赖外部工具） | 11 个原子见下表；fixtures 试跑会执行 |
| `command` | 运行项目里的一条命令（`shell=False` + 超时 + 内容截断；先加进 `commands.allow` 白名单） | 需项目 `commands.allow` 白名单；支持 `exit_code` / `json` / `json_file` / `sarif` 解析 |
| `script` | 运行规则包自带的脚本（按扩展名用 python / node / sh 等解释器；需信任） | 需 `--trust-script` 或项目 `trust.scripts: true` |
| `llm` | 请 AI 模型审阅文件（只给 `warn` / `review` 建议，永不 `block`） | 需全局 `[llm]` 配置 + 项目 `trust.llm: true`，默认关 |
| `prompt` | 提示词规则：写给 AI 的指引，**不是检查**（不执行、不进统计、不产生 finding） | 按需出现在 `supervision brief` / MCP 资源的「提示词/指引」段 |

## 内置原子（11 个 · `kind: builtin`）

| type | 参数 | 行为 |
| --- | --- | --- |
| `naming` | `pattern`、`strip_ext?` | 文件名基名必须 fullmatch 正则（默认去扩展名） |
| `forbidden_regex` | `pattern`、`flags?`、`max_lines?` | 逐行扫文本文件，命中即失败（报告 `file:line`） |
| `exists` | `paths`（字面路径 / 目录 / glob 列表） | 每条都必须存在；glob 在受管文件集合上匹配 |
| `file_size` | `max_bytes` 或 `max_kb` | 单文件体积上限 |
| `png_size` | `max_width?` `max_height?` `min_width?` `min_height?` `must_be_power_of_two?`（至少 1 项） | PNG 尺寸约束（标准库解码 IHDR） |
| `png_palette` | `max_colors?`、`allowed_colors?`（色板文件） | PNG 唯一颜色数 / 颜色必须在色板内 |
| `glob_count` | `include`、`min?`、`max?` | 匹配的受管文件数必须在范围内 |
| `json_schema` | `schema` 或 `schema_file` | JSON 符合 Schema 子集（type / required / properties / items / enum / …） |
| `manifest_refs` | `manifest`、`fields`、`base_dir?` | 清单里登记的文件都必须存在 |
| `text_contains` | `pattern`、`flags?`、`min_count?` | 命中的每个文本文件里 pattern 至少出现 N 次 |
| `asset_refs` | `code_globs`、`asset_dir`、`ref_regex?` | 代码引用的素材 key 必须命中 `asset_dir` 下某文件 |

完整参数与语义见 [rulepack-spec.md §5](rulepack-spec.md)。

## 规则包（5 个 · 通用级）

### `art.export-budget` — 导出物预算与色板

- 版本：1.0.0 · 层级：**通用级**（`scope: "generic"`） · 目标类别：art、data
- 规则数：3（fixtures 试跑：通过，导入即 verified） · 来源：[`examples/rulepacks/art.export-budget/`](../examples/rulepacks/art.export-budget/)
- 说明：检查导出 sprites 数量预算、色板收敛与 manifest 引用完整性，使用 glob_count、png_palette、manifest_refs 三类原子
- 导入：`supervision rulepack import examples/rulepacks/art.export-budget`

| 规则 id | 标题 | 级别 | 类型 | 检查内容 | 修复方式 |
| --- | --- | --- | --- | --- | --- |
| `art.export.max_sprites` | 导出 sprites 数量预算 | warn | `builtin` | 全部受管文件 → 匹配 `export/sprites/*.png` 的文件数在 1–2 | 合并为图集，或拆分导出目录 |
| `art.export.palette` | 导出图只允许使用项目色板 | warn | `builtin` | 仅 `export/sprites/*.png` → PNG 颜色数 ≤ 4，颜色必须在色板 `export/palette.json` 内 | 重新量化到 export/palette.json 中登记的色板颜色 |
| `art.export.manifest_refs` | manifest 登记的文件必须存在 | block | `builtin` | 全部受管文件 → 清单 `export/manifest.json` 中 `sprites`、`atlas` 登记的文件都必须存在（base_dir=`export`） | 重新生成导出物并同步 export/manifest.json |

### `art.pixel-basics` — 像素美术基础规范

- 版本：1.0.0 · 层级：**通用级**（`scope: "generic"`） · 目标类别：art
- 规则数：4（fixtures 试跑：通过，导入即 verified） · 来源：[`examples/rulepacks/art.pixel-basics/`](../examples/rulepacks/art.pixel-basics/)
- 说明：检查素材命名、尺寸、文件体积与引用完整性
- 导入：`supervision rulepack import examples/rulepacks/art.pixel-basics`

| 规则 id | 标题 | 级别 | 类型 | 检查内容 | 修复方式 |
| --- | --- | --- | --- | --- | --- |
| `art.naming.snake_case` | 文件名需符合 snake_case 规范 | block | `builtin` | 仅 `**/*.png`；排除 `**/ui_icon_*.png` → 文件名匹配 `^[a-z0-9_]+$`（去扩展名） | 重命名为小写字母与下划线组合，示例 item_sword.png |
| `art.png.max_size` | 单图像素尺寸上限 | warn | `builtin` | 仅 `**/*.png` → PNG 尺寸：max_width=512，max_height=512，must_be_power_of_two=False | 缩放至不超过 512×512，或拆分为多个素材文件 |
| `art.file.max_kb` | 单图文件体积预算 | warn | `builtin` | 仅 `**/*.png` → 单文件 ≤ 32 KB | 压缩 PNG，减少颜色数或做无损优化，或拆分为多个素材文件 |
| `art.refs.exist` | 代码引用的素材必须存在 | block | `builtin` | 全部受管文件 → 代码（`**/*.ts`、`**/*.js`）引用的素材 key 必须在 `assets` 下存在 | 补充对应素材文件，或修正 loadAsset 的 key，示例 item_sword |

### `common.anti-patterns` — 通用反模式

- 版本：1.0.0 · 层级：**通用级**（`scope: "generic"`） · 目标类别：code、any
- 规则数：4（fixtures 试跑：通过，导入即 verified） · 来源：[`examples/rulepacks/common.anti-patterns/`](../examples/rulepacks/common.anti-patterns/)
- 说明：将常见事故固化为检查规则：调试输出、硬编码密钥、无负责人标注的 TODO、必备文档缺失
- 导入：`supervision rulepack import examples/rulepacks/common.anti-patterns`

| 规则 id | 标题 | 级别 | 类型 | 检查内容 | 修复方式 |
| --- | --- | --- | --- | --- | --- |
| `common.no_debug_leftover` | 禁止遗留调试输出 | block | `builtin` | 仅 `**/*.ts`、`**/*.js`、`**/*.mjs`、`**/*.py` → 禁用正则 `console\.log\(\|\bdebugger\b` | 删除调试语句，或改用正式日志出口 |
| `common.no_hardcoded_secret` | 禁止硬编码密钥 | block | `builtin` | 仅 `**/*.ts`、`**/*.js`、`**/*.mjs`、`**/*.py`、`**/*.json` → 禁用正则 `(sk-[A-Za-z0-9]{16,}\|AKIA[0-9A-Z]{16})` | 改用环境变量或服务端密钥管理，并轮换已泄露的密钥 |
| `common.todo_owner` | TODO 必须标注负责人 | warn | `builtin` | 仅 `**/*.ts`、`**/*.js`、`**/*.mjs`、`**/*.py` → 禁用正则 `\b(TODO\|FIXME)\b(?!\()` | 改写为 TODO(owner): 说明格式，或直接完成该事项 |
| `common.prd.exists` | 项目必须存在 PRD 文档 | warn | `builtin` | 全部受管文件 → 必须存在：`docs/PRD.md` | 新建 docs/PRD.md，内容包含单页立项表与验收清单 |

### `prd.docs` — 文档与真值表

- 版本：1.0.0 · 层级：**通用级**（`scope: "generic"`） · 目标类别：prd
- 规则数：5（fixtures 试跑：通过，导入即 verified） · 来源：[`examples/rulepacks/prd.docs/`](../examples/rulepacks/prd.docs/)
- 说明：检查 PRD 必备章节与真值表三态，使用 text_contains 与 exists 两类原子
- 导入：`supervision rulepack import examples/rulepacks/prd.docs`

| 规则 id | 标题 | 级别 | 类型 | 检查内容 | 修复方式 |
| --- | --- | --- | --- | --- | --- |
| `prd.docs.has_acceptance` | PRD 必须有验收清单 | warn | `builtin` | 仅 `**/PRD.md` → 文档里必须出现 /## 验收清单/ 至少 1 次 | 在 PRD 中增加「## 验收清单」章节，逐条列出可验证的验收项 |
| `prd.docs.truth_table_exists` | 必须存在真值表 | warn | `builtin` | 全部受管文件 → 必须存在：`docs/generated/TRUTH-TABLE.md` | 运行 supervision scaffold truth-table docs/PRD.md 生成真值表模板，并逐条填写 |
| `prd.docs.truth_table_implemented` | 真值表需包含「已实现」状态条目 | warn | `builtin` | 仅 `**/TRUTH-TABLE.md` → 文档里必须出现 /✅ 已实现/ 至少 1 次 | 已实现条目标注为「✅ 已实现（测试名 / 文件）」 |
| `prd.docs.truth_table_planned` | 真值表需包含「未实现」状态条目 | warn | `builtin` | 仅 `**/TRUTH-TABLE.md` → 文档里必须出现 /⏳ 未实现/ 至少 1 次 | 未实现条目标注为「⏳ 未实现（计划批次 Px）」 |
| `prd.docs.truth_table_deprecated` | 真值表需包含「废弃」状态条目 | warn | `builtin` | 仅 `**/TRUTH-TABLE.md` → 文档里必须出现 /❌ 已废弃/ 至少 1 次 | 废弃条目标注为「❌ 已废弃（原因）」；确实无废弃项时，可保留示例行并注明原因 |

### `rpg.design-baseline` — RPG 设计底线（配合 rpg-design 指南）

- 版本：1.0.0 · 层级：**通用级**（`scope: "generic"`） · 目标类别：prd
- 规则数：7（fixtures 试跑：通过，导入即 verified） · 来源：[`examples/rulepacks/rpg.design-baseline/`](../examples/rulepacks/rpg.design-baseline/)
- 说明：可选配套「RPG 游戏设计指南」：仅将概念（含核心循环）、世界观、地图、角色、数值 5 份核心设计文档列为提醒，不拦截发布。文档缺失表示项目未按指南执行；剧情、经济、美术音频等内容保持建议。
- 导入：`supervision rulepack import examples/rulepacks/rpg.design-baseline`

| 规则 id | 标题 | 级别 | 类型 | 检查内容 | 修复方式 |
| --- | --- | --- | --- | --- | --- |
| `rpg.design-baseline.concept_doc` | 存在概念文档 01-概念.md | warn | `builtin` | 全部受管文件 → 必须存在：`**/01-概念*.md` | 按指南第 0 节新建 docs/01-概念.md：平台与体量、一句话概念、核心循环 |
| `rpg.design-baseline.concept_loop` | 概念文档包含「核心循环」 | warn | `builtin` | 仅 `**/01-概念*.md` → 文档里必须出现 /核心循环/ 至少 1 次 | 补充核心循环说明，写清玩家反复执行的动作：探索、战斗或抉择、获取奖励与成长、解锁新区域、再次探索 |
| `rpg.design-baseline.world_doc` | 存在世界观文档 02-世界观.md | warn | `builtin` | 全部受管文件 → 必须存在：`**/02-世界观*.md` | 按指南第 1 节新建 docs/02-世界观.md：主题基调、时间地域、阵营冲突、卖点 |
| `rpg.design-baseline.map_doc` | 存在地图文档 03-地图.md | warn | `builtin` | 全部受管文件 → 必须存在：`**/03-地图*.md` | 按指南第 2 节新建 docs/03-地图.md：地图名、区域、推荐等级、产出、入口至出口；先完成 1 张新手村与 1 张核心野外 |
| `rpg.design-baseline.character_doc` | 存在角色文档 04-角色.md | warn | `builtin` | 全部受管文件 → 必须存在：`**/04-角色*.md` | 按指南第 3 节新建 docs/04-角色.md：主角卡、NPC 表、怪物表 |
| `rpg.design-baseline.numbers_doc` | 存在数值文档 06-数值.md | warn | `builtin` | 全部受管文件 → 必须存在：`**/06-数值*.md` | 按指南第 5 节新建 docs/06-数值.md：属性表、经验表、敌人表与 10 场模拟结论 |
| `rpg.design-baseline.read_guide` | 缺少设计文档时对照 RPG 指南补齐 | — | `prompt` | 全部受管文件 → **提示词（不是检查）**：若「RPG 设计底线」提示缺少某份设计文档，需先按《RPG 游戏设计指南》（指导型方法论 rpg-design：supervision guide --id rpg-design / MCP supervision_guidance）对应章节补齐 01-概念.md、02-世界观.md、03-地图.md、04-角色.md、06-数值.md，再继续编写玩法代码。 | 随 brief 按需交给 Agent |

## 方法论（4 个 · 通用级）

### `export-kit` — 导出卫生检查套件

- 版本：1.0.0
- 类型：**门禁型**（2 门禁 · 2 红线 · 1 程序） · 层级：**通用级**（`scope: "generic"`） · 来源：[`examples/methodologies/export-kit/`](../examples/methodologies/export-kit/)
- 说明：外部方法论接入示例：自带检查程序 scripts/check_export.py，并提供门禁清单与红线清单
- 导入：`supervision methodology import examples/methodologies/export-kit`
- 绑定 / 接入：`supervision methodology use <id> --project <项目>`（配置即加载）；`supervision methodology apply <id> --project <项目>`（复制检查程序进项目 + 加命令白名单）。

**门禁（2）**

| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |
| --- | --- | --- | --- | --- |
| `G-EXP-1` | 导出目录无临时文件 | Block | scripts/check_export.py（扫描 export/**/*.tmp） | 删除 export/ 下未清理的 *.tmp 文件，然后重新运行 supervision check |
| `G-EXP-2` | 导出物命名可发布 | Review | 人工评审：核对导出清单与命名规范 | 按发布检查单逐项确认 |

**红线（2）**

| 编号 | 内容 | 为什么 |
| --- | --- | --- |
| `R1` | 导出物包含未授权素材 | 构成版权事故，直接否决发布 |
| `R2` | 跳过门禁直接发布 | 门禁被绕过一次即失去约束效力 |

**检查程序（1）**

| 程序 | 模板 | 安装到 | 运行命令 |
| --- | --- | --- | --- |
| check_export | `scripts/check_export.template.py` | `scripts/check_export.py` | `python3 scripts/check_export.py` |

导入时自动生成规则包 `export-kit.gates`（每个检查程序两条，`block`；带 fixtures → verified）：

| 生成的规则 | 级别 / 类型 | 作用 |
| --- | --- | --- |
| `export-kit.gates.program.check_export.installed` | `block` / `builtin exists` | 检查程序 check_export 已接入项目（需要 `scripts/check_export.py`） |
| `export-kit.gates.program.check_export.run` | `block` / `command` | 运行 `python3 scripts/check_export.py` 并须退出码 0（检查程序运行通过） |

**文档**

- `README.md` — 导出卫生检查套件（方法论示例）

### `game-engineering-methodology` — 游戏研发工程与监理方法论（通用版）

- 版本：2.0.0
- 类型：**门禁型**（26 门禁 · 10 红线 · 1 程序） · 层级：**通用级**（`scope: "generic"`） · 来源：[`docs/methodology/`](methodology/)
- 说明：引擎与平台中立的游戏研发方法论，附可执行监理门禁：玩法与可玩空间，含真实物理可达性、自然输入、多套地图模板；数值仿真；客户端、服务端与存档；确定性输入录像回放；旧数据兜底；美术像素网格与尺寸契约；特效对齐；BGM 与 SFX 的响度及循环；触屏优先交互；测试与发布；踩坑复盘手册（Pitfall Playbook）。不含任何产品业务规则。
- 导入：`supervision methodology import docs/methodology`
- 绑定 / 接入：`supervision methodology use <id> --project <项目>`（配置即加载）；`supervision methodology apply <id> --project <项目>`（复制检查程序进项目 + 加命令白名单）。

**门禁（26）**

| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |
| --- | --- | --- | --- | --- |
| `G-ARCH-1` | 分层依赖方向 | Block | 门禁脚本（import 图扫描） | 把越界调用改为 hooks / Platform 接口 |
| `G-SSOT-1` | SSOT 结构完整（Owner+镜像+parity+镜像纯净） | Block | 门禁脚本 | 补 parity 测试；镜像文件去依赖 |
| `G-SSOT-2` | 常量唯一（禁止字面量重定义） | Block | 门禁脚本 | 改为引用 Owner（或经镜像别名 `const X = rules.X`） |
| `G-NOCOPY` | 历史反模式黑名单 | Block | 门禁脚本 | 按提示改；新增事故必须往黑名单加一条 |
| `G-ASSET` | 素材引用 0 缺失 | Block | 门禁脚本 | 补素材文件或删引用；重新生成并拷到运行时目录 |
| `G-ART-DIMS` | 像素资产尺寸契约（dims 清单 + 多目录镜像一致） | Block | 门禁脚本 `artDims`（PNG IHDR 读宽高 + md5 比对） | 按 `asset_dims.json` 修尺寸/补镜像；改尺寸先 grep 依赖 |
| `G-AUDIO-QA` | 音频质检（BGM 响度/循环、SFX 峰值、非静音） | Block | 门禁脚本 `audioQa`（校验 `audio_qa.json` 清单）+ `audio-qa` 工具生成 | 重跑音频生成/QC 脚本修到区间内；不留静音残片 |
| `G-TOUCH` | 触屏优先（无键盘专属提示文案） | Block | 门禁脚本 `touchCopy`（文案正则扫描） | 改成触屏语言（按住/点按/下划/按钮）；键盘只作静默兼容 |
| `G-SAVE` | 存档字段三端同步 | Block | 门禁脚本 | 在服务端 / 本地模拟补齐字段与夹取 |
| `G-TEST` | 必备守卫文件齐全 + 真浏览器 E2E | Block | 门禁脚本（`requiredFiles` 含 e2e 脚本） | 补测试/仿真/E2E 文件 |
| `G-PLAYABLE` | 可玩空间可达性（真实物理 BFS：全可站格 + 自然输入 + 目标） | Block | 项目校验器（`playability-bfs` 模板 → `customChecks`） | 按不可达/孤岛清单改地形或物理参数后重跑 |
| `G-REPLAY` | 确定性回放 / 自测机器人回归 | Block | 单测套件（输入录像往返、逐帧一致、全局态归还、副作用短路） | 修确定性三要素/快照归还/回放短路 |
| `G-LEGACY` | 旧数据兜底回归（旧档/旧快照/旧缓存/旧种子） | Block | 单测 + 三端入口审查（sanitize 单一入口） | 补 `sanitizeX` 与旧数据回归测试 |
| `G-TYPE` | 类型与未使用符号 | Block | `tsc --noEmit --noUnusedLocals` | 修类型/删死代码 |
| `G-UNIT` | 单测 + 云端 + 后端测试 | Block | `npm test` / `node --test cloud/tests/` / `node --test server/` | 修代码或（先确认规格）改断言 |
| `G-PARITY` | 数值同源全表 | Block | 含在 `npm test`（`parity.test.*`） | 先红后绿：同步两端 + 更新断言 |
| `G-SIM` | 经济仿真断言 | Block | `python3 tools/sim_*.py` | 回滚参数或重新校准并回写文档 |
| `G-BUILD` | 多端构建 + 包体预算 | Block | `npm run build` 等（按端） | 超限则裁资源/代码分割 |
| `G-DEPLOY` | 服务端与仓库同源 | Block | 发布脚本：复制 + restart + health 200 | 重传 `handler/rules` 后重启 |
| `G-OWNER` | Owner 登记表存在且新模块已登记 | Review | PR 模板「复用声明」必填 | 补登记表 + 说明 |
| `G-CATALOG` | 能力目录与导出一致 | Block | 生成脚本 diff 为空 | 重新生成提交 |
| `G-DUP` | 相似代码块 / 同名导出 | Warn | jscpd 阈值 15 行；导出清单去重 | 抽公共函数或合并 |
| `G-DOC` | 文档真值表（无「说了没做」） | Audit | 双周逐条对照设计文档 ↔ 代码 | 实现或改状态为「未实现(批次)」 |
| `G-EVENT` | 埋点目录 ↔ 代码一致 | Audit | grep 事件名对照表 | 统一命名并改文档 |
| `G-UI-IA` | 主场景入口层级 + 资源条独立 | Review | 截图走查 + 评审（主次/独立托盘/一入口一位置） | 按入口分层重排；货币与功能分离 |
| `G-REDLINE` | R1–R10 红线 | Redline | 评审 + 审计 | 停线修复，不可豁免 |

**红线（10）**

| 编号 | 内容 | 为什么 |
| --- | --- | --- |
| `R1` | 硬通货产出不封顶（按对方余额直接给/无上限） | 一次通胀毁掉全部长线 |
| `R2` | 同一奖励有两条发放入口（本地算一份、云端算一份且口径不同） | 必然漂移或双发 |
| `R3` | 概率不公开/无范围说明 | 被玩家举报与差评 |
| `R4` | 强制广告/打断主流程的广告 | 平台处罚 + 流失 |
| `R5` | 失败惩罚已拥有资产（扣库存/扣已有货币） | 差评；惩罚只能作用于「本局可得」 |
| `R6` | 密钥/凭据进客户端或提交到仓库/日志 | 安全事故 |
| `R7` | 破坏性迁移（清档/改表无回滚） | 用户数据不可逆丢失 |
| `R8` | 绕过门禁合并（`--no-verify`、删测试、改断言迁就实现） | 门禁失效一次就会失效一百次 |
| `R9` | 对外可见的验证数据造假（回放用假轨迹、统计/排行/录像非真实引擎产出） | 一次造假毁掉全部信任 |
| `R10` | 重画已验收的美术、或顺手重构已验收模块（未经负责人同意） | 真值被覆盖，回归之源 |

**检查程序（1）**

| 程序 | 模板 | 安装到 | 运行命令 |
| --- | --- | --- | --- |
| governance-gates | `scripts/governance-gates.template.mjs` | `scripts/governance-gates.mjs` | `node scripts/governance-gates.mjs` |

导入时自动生成规则包 `game-engineering-methodology.gates`（每个检查程序两条，`block`；带 fixtures → verified）：

| 生成的规则 | 级别 / 类型 | 作用 |
| --- | --- | --- |
| `game-engineering-methodology.gates.program.governance_gates.installed` | `block` / `builtin exists` | 检查程序 governance-gates 已接入项目（需要 `scripts/governance-gates.mjs`） |
| `game-engineering-methodology.gates.program.governance_gates.run` | `block` / `command` | 运行 `node scripts/governance-gates.mjs` 并须退出码 0（检查程序运行通过） |

**文档**

- `README.md` — docs/methodology — 通用游戏研发方法论（`game-engineering-methodology` v2.0）
- `SKILL.md` — Game Engineering & Supervision Methodology
- `references/engineering-methodology.md` — 游戏工程化方法论（Game Engineering Methodology · 通用版 v2.0）
- `references/pitfall-playbook.md` — 游戏研发踩坑复盘手册（Pitfall Playbook · 通用版 v2.0）
- `references/supervision-methodology.md` — 游戏工程监理方法论（Game Supervision Methodology · 通用版 v2.0）
- `规则与脚本详解.md` — 规则与脚本详解（`game-engineering-methodology` v2.0）

### `rpg-design` — RPG 游戏设计指南（通用版）

- 版本：1.0.0
- 类型：**指导型**（不是门禁：0 门禁 · 0 红线 · 0 程序） · 层级：**通用级**（`scope: "generic"`） · 来源：[`examples/methodologies/rpg-design/`](../examples/methodologies/rpg-design/)
- 说明：指导型方法论，不作为检查门禁：提供世界观、地图、场景、角色、剧情任务、战斗数值、经济、美术音频、界面引导、存档、测试发布的做法清单与产物建议，供缺少 RPG 开发经验时参照执行。
- 导入：`supervision methodology import examples/methodologies/rpg-design`
- 主题词：`rpg`、`角色扮演`、`rpg 游戏`、`游戏设计`、`游戏`、`世界观`、`剧情`、`地图`、`角色`
- 调用方式：`supervision guide <主题>` / `supervision guide --id rpg-design`（MCP `supervision_guidance`）；按需调用，不注入上下文，不生成规则包，不可绑定。
- 文档：
  - `RPG设计指南.md` — RPG 游戏设计指南（通用版）
- 配套可选底线规则包：`rpg.design-baseline`（见上方「规则包」：5 份设计文档提醒，不拦发布）。

### `steel-frame` — 架构钢架 · 工程监理方法论（通用版）

- 版本：1.0.0
- 类型：**门禁型**（9 门禁 · 10 红线 · 1 程序） · 层级：**通用级**（`scope: "generic"`） · 来源：[`examples/methodologies/steel-frame/`](../examples/methodologies/steel-frame/)
- 说明：由实战项目的「架构钢架 + 工程监理」体系抽象出的通用版：分层与模块归口、单一来源、文档治理、变更分级、质量门与红线。自带零依赖通用门禁程序 scripts/steel_frame_gates.py，六个检查段可按项目 CONFIG 启用。
- 导入：`supervision methodology import examples/methodologies/steel-frame`
- 绑定 / 接入：`supervision methodology use <id> --project <项目>`（配置即加载）；`supervision methodology apply <id> --project <项目>`（复制检查程序进项目 + 加命令白名单）。

**门禁（9）**

| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |
| --- | --- | --- | --- | --- |
| `G-SF-1` | 文档指针门 | Block | steel_frame_gates.py ①：required_docs 齐全，Markdown 相对链接不悬空 | 补齐关键文档并修正悬空链接，历史归档文档可加入 doc_ignore，然后重跑门禁 |
| `G-SF-2` | 文档治理门 | Block | steel_frame_gates.py ②：doc_registry 登记表，检查现行与历史归类及索引覆盖 | 创建或更新 doc_registry 与索引：现行文档需登记并列入索引，历史文档需归档或标注历史横幅 |
| `G-SF-3` | 不变量反模式门 | Block | steel_frame_gates.py ③：forbidden_patterns 正则清单，配合 allow 白名单，将事故固化为规则 | 按命中条目的 why 修改代码；不得为通过检查而放宽清单 |
| `G-SF-4` | i18n 对齐门 | Block | steel_frame_gates.py ④：多语言 JSON 键集合一致，需在配置 i18n_locales 后生效 | 补齐缺失键或删除多余键 |
| `G-SF-5` | 分层依赖方向门 | Block | steel_frame_gates.py ⑤：layers 分层配置，Python import 级检查，低层不得依赖高层 | 按依赖方向调整 import；下层不得反向依赖上层 |
| `G-SF-6` | 模块归属门 | Block | steel_frame_gates.py ⑥：modules.json 数据驱动，一个模块对应一个 owner 与 DAO，跨模块只能经 owner 访问 | 改为调用主 Owner 的公开入口；不得修改归属清单或添加例外绕过 |
| `G-SF-7` | 测试门 | Block | 项目自身的测试套件，如 pytest 或 npm test，需接入 pre-push 与 CI | 修复至全部用例通过；不得放宽断言 |
| `G-SF-8` | 真实流程验证 | Review | 人工执行，或用浏览器与接口探针验证：关键读写链路真实走通，数据可读回 | 按真实流程复验；未验证不视为完成 |
| `G-SF-9` | 变更分级与受控路径 | Review | 人工评审：改动不超出任务范围；触碰受控路径需按 L1/L2/L3 分级处理，L3 需记录决策台账 | 补充架构提案、批准记录与决策台账后再合并 |

**红线（10）**

| 编号 | 内容 | 为什么 |
| --- | --- | --- |
| `R1` | 密钥与凭据外置：密钥、连接串、令牌必须经环境变量或密钥管理下发，禁止写入代码、日志或提交历史 | 密钥泄漏后不可撤销 |
| `R2` | 数据唯一来源：每类数据只有一个权威来源，其他入口只能经它读写；执行器与 AI 不得直接写入权威数据 | 多处写入必然导致口径不一致 |
| `R3` | 一份信息只有一处出处：阈值、文案、常量只在一处定义，其他位置只引用指针，不复述数值 | 修改一处而遗漏其他处会引发事故 |
| `R4` | 破坏性操作必须确认：删除、回滚、重建数据或覆盖生产配置前必须经用户明确确认；禁止将 rm -rf 指向项目根目录或用户目录 | 误删后不可恢复 |
| `R5` | 权限判定只有一处：接口与页面按统一权限点判定，禁止分散的管理员特判分支 | 特判分支构成越权入口 |
| `R6` | 开发与生产分离：开发调试在本机完成；任何生产操作，包括部署、迁移、重启与改配置，必须经用户明确同意；汇报时不得将本机验证表述为已上线 | 混淆环境会引发事故 |
| `R7` | 门禁不可绕过：不得为通过检查而放宽门禁、删除测试、修改断言或添加例外；无法通过时停止并说明原因 | 门禁被绕过一次即失去约束效力 |
| `R8` | 文档与代码同步：代码删除、改名、接口或规则退场时，需在同批改动中更新受影响的现行文档，或归档失效文档 | 过期文档会误导后续改动 |
| `R9` | AI 产出必须可人工干预：AI 生成的内容与改动可编辑、可驳回、可重新生成；锁定内容不得被自动修改 | 人工保留最终控制权 |
| `R10` | 已验证模块冻结：通过测试与真实流程验证的模块只允许在扩展点增量修改，不得进行无关重构 | 无关重构容易引入回归 |

**检查程序（1）**

| 程序 | 模板 | 安装到 | 运行命令 |
| --- | --- | --- | --- |
| steel_frame_gates | `scripts/steel_frame_gates.template.py` | `scripts/steel_frame_gates.py` | `python3 scripts/steel_frame_gates.py` |

导入时自动生成规则包 `steel-frame.gates`（每个检查程序两条，`block`；带 fixtures → verified）：

| 生成的规则 | 级别 / 类型 | 作用 |
| --- | --- | --- |
| `steel-frame.gates.program.steel_frame_gates.installed` | `block` / `builtin exists` | 检查程序 steel_frame_gates 已接入项目（需要 `scripts/steel_frame_gates.py`） |
| `steel-frame.gates.program.steel_frame_gates.run` | `block` / `command` | 运行 `python3 scripts/steel_frame_gates.py` 并须退出码 0（检查程序运行通过） |

**文档**

- `README.md` — 架构钢架 · 工程监理方法论（通用版）`steel-frame`
- `docs/工程监理.md` — 工程监理（通用版）
- `docs/架构钢架.md` — 架构钢架（通用版）
- `docs/规则与脚本详解.md` — 规则与脚本详解（架构钢架 · 工程监理方法论 通用版 `steel-frame` v1.0.0）

---

相关：[Rulepack 规范](rulepack-spec.md) · [方法论与规则包编写指南](authoring-methodology.md) · [MCP 与 Agent 接入](mcp.md) · [操作手册](OPERATIONS.md) · [README](../README.md)
