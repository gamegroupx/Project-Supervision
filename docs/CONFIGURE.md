# 配置项目指南（怎么把一个项目配进来）

> **2026-12-30 概念更新**：规则可被任意规则包引用复用（组合包 `ref`）；**「策略」已并入规则包**（组合规则包，见 rulepack-spec §22）；文内 `strategies` / `strategy set` 等为兼容保留的旧版能力，新用法一律走规则包。

> 面向"我现在就想配置项目"：3 条命令或 1 个网页表单即可完成；本文给出 `project.json` 全字段、常见项目配置模板、自动探测规则、常见报错与修复。

## 1. 最快路径（任选其一）

### A. 一条命令（推荐）

```bash
# 自动探测目录 → 生成 .supervision/project.json → 导入示例规则包 → 登记 → 首次检查 → 打印下一步
supervision quickstart /path/to/your-game --examples
# 自带通用规则包 / 方法论逐条说明与选用建议：docs/rules-catalog.md
```

不带 `--examples` 时：只做「自动探测 + 生成 project.json + 登记 + （已挂规则包才）首次检查」，然后用 `--rulepacks` 或策略/模板挂载。

### B. 只自动探测配置，再自己挂

```bash
supervision init /path/to/your-game --detect          # 自动探测 assets/docs/source/ignore 写入 project.json
supervision add /path/to/your-game \
  --rulepacks art.pixel-basics,common.anti-patterns   # 挂到 default 通道（可省，改用 use / methodology use）
supervision check --project your-game
```

### C. 网页里配（localhost）

```bash
supervision start          # 启动看板 + 监听 + 自动开浏览器（http://127.0.0.1:9211/）
```

- 空看板会显示「第一次使用？」3 步引导：点 **一键体验示例**（等价 `supervision demo`）立刻生成示例工作区；或点 **📁 选择项目文件夹**；
- 「登记项目」：点 **📁 选择文件夹**（目录浏览器，只列主目录内的文件夹，带「像项目」标记）选中项目 → 规则包用标签点选（可先留空）→ 勾选 **自动生成项目配置**（默认勾选：缺失时生成 `.supervision/project.json`，已有不覆盖）→ 点 **登记并检查**（自动首次检查）；
- 项目卡片 = 大色块状态（红 有阻断 / 黄 有提醒 / 绿 通过）+ 数字大块；展开 **项目配置** 可直接编辑 `.supervision/project.json`（带校验与字段路径报错）→ 保存；
- 规则包 / 方法论在 `/rulepacks`、`/methodologies` 页**拖拽或点击批量上传 zip**，也可「导出全部」备份；策略在 `/strategies` 页用标签选规则包创建后挂到项目；
- **不想点页面**：把首页「复制给 AI 助手」那段话发给已接好 supervision MCP / Skill 的 AI 编码助手，它会替你登记项目、挂规则包、装钩子、跑检查并汇报；豁免/签核需你确认。
- **自动监理（不用你点任何东西）**：网页登记项目 / `supervision quickstart` 默认给 AI 装上「自动检查钩子」——AI 每次写完文件自动检查，有「拦截」立即把问题 + 怎么改回传给 AI 修，拦截没修完不让它结束回复（写入项目本地 `.qoder/settings.local.json` / `.claude/settings.local.json`）。一键装 / 撤：网页「设置 → 自动监理」或项目详情页「给 AI 装自动检查钩子」；CLI：`supervision agent-hooks install [--scope global] [--agent all|qoder|claude|workbuddy|trae|codex]` / `status` / `uninstall`。支持 Qoder CN / Claude Code / WorkBuddy·CodeBuddy / Trae / Codex（按本机装了的自动识别；WorkBuddy 与 Codex 需在 `/hooks` 面板信任一次，Trae 设置 → Hooks 选「本地自动运行」）。看板开着（`supervision start`）或后台常驻（`supervision daemon install`）时，改完文件约 4 秒内也会自动复查；MCP 的 `supervision_status` 会先自动补检有改动的项目。

### D. 先看效果：一键示例工作区

```bash
supervision demo           # 或 supervision start --demo（先建示例再启动）
```

在 `~/.supervision/demo/` 生成 2 个示例项目（pixel-quest：default + 策略通道 + 示例豁免；tiny-farm：default + 方法论模板通道，程序已 apply），导入 5 个示例规则包与 4 个方法论模板，跑首次检查；**不动任何外部项目**。重复执行会重置示例区（用户自己的项目/规则包不受影响）。

## 2. `.supervision/project.json` 全字段

放在被监理项目内（平台除 `init`/`apply` 外只读；`.supervision/` 不进快照）。全部字段可省略：

| 字段 | 类型 | 作用 | 示例 |
| --- | --- | --- | --- |
| `schema` | string | 固定 `"project/v0"` | `"project/v0"` |
| `assets` | string[] | 素材根/目录（供 `art` 规则与 `targets` 分类） | `["assets", "public/assets"]` |
| `docs` | string[] | 文档路径（目录或文件） | `["docs", "README.md", "docs/PRD.md"]` |
| `source` | string[] | 源码根 | `["src", "scripts", "tools"]` |
| `ignore` | string[] | 追加忽略（与内置默认叠加） | `["dist", "build", ".godot", "screenshots"]` |
| `rulepacks` | string[] | 挂到 **default 通道** 的规则包 id | `["art.pixel-basics", "common.anti-patterns"]` |
| `strategies` | string[] | 挂成独立通道的**策略** id（多策略；见 §3） | `["art-strict"]` |
| `methodologies` | string[] | 绑定的**方法论模板** id（配置即加载；见 §3） | `["game-engineering-methodology"]` |
| `commands.allow` | object[] | `command` 规则白名单：`{"bin": "npm", "args_prefix": ["run", "gates"]}` | 见 §4 示例 |
| `trust.scripts` | bool | 信任所有 `script` 规则（默认 false；也可导入时 `--trust-script`） | `false` |
| `trust.llm` | bool | 允许 `llm` 规则（还需全局 `~/.supervision/config.toml [llm].enabled=true`） | `false` |
| `waivers` | object[] | 豁免：`{rule, glob, reason, owner, expires?}`（`expires` 可省略 = 长期有效直到手动恢复） | 见 §4 示例 |

**永远内置忽略（无需声明）**：`.git .svn .hg node_modules __pycache__ .supervision .DS_Store` 以及敏感屏蔽（`.env* *.pem *.key *.p12 *.pfx *.keystore .netrc .npmrc .pypirc id_rsa* id_ed25519* credentials.json secrets.*` —— 永不读、不哈希、不进快照/报告/LLM 输入）。软链接一律跳过。

**自动探测规则**（`init --detect` / `quickstart` / `doctor` 使用）：

| 字段 | 探测候选（存在即写入） |
| --- | --- |
| `assets` | `assets art public/assets public/assets/art static/assets resources audio public/assets/audio public/assets/vfx` |
| `docs` | 目录 `docs documentation design` + 文件 `README.md CHANGELOG.md HANDOFF.md PRD.md DESIGN.md` |
| `source` | `src scripts tools scenes web/src app server lib game` |
| `ignore` | `dist build out coverage .godot screenshots .screenshots .trae web/dist tmp` |

## 3. 三种挂载方式（可叠加；多对多）

| 方式 | 声明位置 | 语义 |
| --- | --- | --- |
| **规则包** `rulepacks` | project.json 或 `supervision add --rulepacks` | 直接挂到 `default` 通道；规则包需先 `rulepack import` |
| **策略** `strategies` | `supervision use <策略id> --project P`（写注册表）或 project.json | 每条策略一条独立通道：规则包组合 + 升降级覆盖 + `gate.require_review`；`strategy set` 定义 |
| **方法论模板** `methodologies` | `supervision methodology use <模板id> --project P` 或 project.json | **配置即加载**：自动加载模板全部规则包（生成包 + 不限量规则文件）为独立通道，并自动带上模板程序的命令白名单（不改写项目文件）；同一模板可绑多个项目、一个项目可绑多个模板 |

- 绑定后无需把规则包 id 抄进 project.json；`supervision methodology matrix` 看模板 ↔ 项目矩阵。
- 模板带程序时：`methodology apply <模板id> --project P` 把程序脚本写入项目（仅缺失时；已绑定模板不会重复挂 default）。
- 各通道独立报告/历史/通过戳（`~/.supervision/projects/<id>/lanes/<通道>/`）；`check` 默认跑全部通道，`--lane <id>` 只跑一条。

## 4. 常见项目配置模板（照抄改路径）

**① 美术素材型（Godot/Unity/小游戏素材）**
```json
{
  "schema": "project/v0",
  "assets": ["assets"],
  "docs": ["docs", "README.md"],
  "source": ["scripts", "tools"],
  "ignore": [".godot", "dist", "screenshots", ".import"],
  "rulepacks": ["art.pixel-basics", "art.export-budget"],
  "waivers": [
    { "rule": "art.naming.snake_case", "glob": "docs/store/*.png",
      "reason": "商店物料沿用平台命名", "owner": "me", "expires": "2027-01-31" }
  ]
}
```

**② 代码/通用项目（含 command 白名单与严格策略）**
```json
{
  "schema": "project/v0",
  "source": ["src", "server"],
  "docs": ["docs"],
  "ignore": ["dist", "node_modules"],
  "rulepacks": ["common.anti-patterns"],
  "strategies": ["release-strict"],
  "commands": {
    "allow": [
      { "bin": "npm", "args_prefix": ["run", "gates"] },
      { "bin": "node", "args_prefix": ["scripts/governance-gates.mjs"] }
    ]
  },
  "trust": { "scripts": false, "llm": false }
}
```
其中策略可先定义：`supervision strategy set release-strict --name "发布严格" --rulepacks common.anti-patterns --override common.todo_owner=block --require-review release,export`

**③ 文档/PRD 项目**
```json
{
  "schema": "project/v0",
  "docs": ["docs/PRD.md", "docs/generated/TRUTH-TABLE.md"],
  "rulepacks": ["prd.docs"]
}
```

**④ 方法论驱动（别人总结的方法论直接当监理）**
```json
{
  "schema": "project/v0",
  "assets": ["assets"],
  "source": ["src"],
  "methodologies": ["game-engineering-methodology", "export-kit"]
}
```
前提：`supervision methodology import docs/methodology`、`supervision methodology import examples/methodologies/export-kit`（另有 `examples/methodologies/steel-frame` 架构钢架 · 工程监理通用版：分层与模块归口、文档治理、变更分级 + 零依赖通用门禁脚本，按项目 CONFIG 启用六段检查）。绑定的模板自动成为通道（含其全部规则包与程序白名单）；带程序的再 `methodology apply <id> --project P` 拷入脚本。

**带豁免/签核的最小写法**：`waivers` 见 ①；签核走 `supervision signoff <rule> --reason ... [--expires]`（存 `~/.supervision/projects/<id>/signoffs.json`，也可在 GUI 卡片「签核台账」添加）。

## 5. 配好之后怎么验证

```bash
supervision doctor                     # 全环境 + 所有项目逐项 ✓/!/✗，每条带修复命令
supervision doctor --project my-game   # 只看一个项目
supervision check --project my-game   # 检查（多通道并列；--json / --lane）
supervision gate  --project my-game --stage pack --verify-only
supervision start                      # 打开 localhost 看板看状态/报告/门禁/豁免/签核/配置
```

`doctor` 会检查：项目目录、project.json 是否有效、assets/docs/source 路径存在性、可加载的通道（default / 策略 / 模板）、规则包是否已安装、各通道最近状态、过期豁免/签核；全局检查 `config.toml` 语法、已装规则包/模板/策略数量。有 `✗` 时退出码 1，按每条 `→` 的修复命令处理。

## 6. 常见报错与修复

| 现象 | 原因 | 修复 |
| --- | --- | --- |
| `项目未挂载任何规则包、策略或方法论模板`（check 退出 2） | project.json 与 registry 都没有挂载 | `add --rulepacks a,b` / `supervision use <策略>` / `supervision methodology use <模板>`，或在 project.json 写 `rulepacks`/`strategies`/`methodologies` |
| `规则包 X 未安装` | 挂了但没导入 | `supervision rulepack import <目录\|zip>`（或 `rulepack pull --dir <分享目录>`） |
| `方法论模板未导入：X` | 模板被移除或未导入 | `supervision methodology import <src>` 或 `methodology unuse X --project P` |
| `策略不存在或已损坏：X` | 策略未定义/已删 | `supervision strategy set X --rulepacks a,b ...` 或 `unuse X` |
| `项目配置无效：...（带字段路径）` | project.json JSON/类型错误 | 按字段路径改；或 `supervision init --force <path>` 重置后重填 |
| `通道 id 冲突：X 同时作为策略与方法论模板` | 同名策略与模板同时绑定 | 改名其一（`strategy set` 新 id / 重新 import 模板 `--id`） |
| `config.toml 语法错误：第 N 行` | 全局配置格式错 | 修 `~/.supervision/config.toml`（或 GUI 底部「全局配置」） |
| 检查全是 `error`：`命令不在 commands.allow 白名单中` | `command` 规则未授权 | 让 AI 调 `supervision_allow_command {project, bin, args_prefix}`，或运行 `supervision allow-command --project <id> --bin python3 --prefix tools/check.py`（`-` 开头参数写成 `--prefix=-q`）；等价于在 project.json `commands.allow` 加 `{bin, args_prefix}`（模板绑定的程序白名单会自动带入） |
| 检查报 `找不到解释器：node` / `命令不存在：…` | 缺运行环境 | `supervision doctor` 看缺什么 → `supervision doctor --fix` 一键装（或网页「设置 → 运行环境」点一键安装、或让 AI 调 `supervision_doctor {fix: true}`）；装好后重新检查 |
| 规则不生效（block 变 warn） | 规则包 `unverified`（无 fixtures） | `supervision rulepack test <包>` 查试跑；或改用带 fixtures 的完整 Rulepack 清单 |
| 项目路径改了/魔改目录 | 目录不存在 | `supervision remove <id>` 后重新 `add` |
| 改了文件但 gate 拒绝 `stale_stamp` | 工作区与通过戳不一致（预期行为） | 重跑 `supervision check` 再 `gate` |
