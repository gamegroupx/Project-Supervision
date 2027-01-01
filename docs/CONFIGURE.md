# 配置项目指南（项目接入流程）

> **2026-12-30 概念更新**：规则可被任意规则包引用复用（组合包 `ref`）；**「策略」已并入规则包**（组合规则包，见 rulepack-spec §22）；文内 `strategies` / `strategy set` 等为兼容保留的旧版能力，新用法一律走规则包。

> 面向即需配置项目的用户：3 条命令或 1 个网页表单即可完成；本文给出 `project.json` 全字段、常见项目配置模板、自动探测规则、常见报错与修复。

## 1. 最快路径（任选其一）

### A. 一条命令（推荐）

```bash
# 自动探测目录 → 生成 .supervision/project.json → 导入示例规则包 → 登记 → 首次检查 → 打印下一步
supervision quickstart /path/to/your-game --examples
# 自带通用规则包 / 方法论逐条说明与选用建议：docs/rules-catalog.md
```

不带 `--examples` 时：仅执行「自动探测 + 生成 project.json + 登记 +（已绑定规则包才）首次检查」，随后通过 `--rulepacks` 或策略 / 方法论模板绑定。

### B. 只自动探测配置，再自行绑定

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

- 空看板显示「快速上手」3 步引导：点击 **生成示例项目**（等价 `supervision demo`）可立刻生成示例工作区；或点击 **📁 选择项目文件夹**；
- 「登记项目」：点击 **📁 选择文件夹**（目录浏览器，只列主目录内的文件夹，带「像项目」标记）选中项目；规则包以标签点选（可先留空）；勾选 **自动生成项目配置**（默认勾选：缺失时生成 `.supervision/project.json`，已存在则不覆盖）；点击 **登记并检查**（自动执行首次检查）；
- 项目卡片为大色块状态（红「有阻断」/ 黄「有提醒」/ 绿「通过」）+ 数字大块；展开 **项目配置** 可直接编辑 `.supervision/project.json`（带校验与字段路径报错）后保存；
- 规则包 / 方法论在 `/rulepacks`、`/methodologies` 页**拖拽或点击批量上传 zip**，也可「导出全部」备份；策略在 `/strategies` 页以标签选择规则包创建后绑定到项目；
- **无需操作页面**：将首页「复制给 AI 助手」话术发送给已接入 supervision MCP / Skill 的 AI 编码助手，该助手可代为登记项目、绑定规则包、安装钩子、执行检查并汇报；豁免 / 签核需用户确认。
- **自动监理（无需手动操作）**：AI 自动检查钩子使 AI 每次写入文件后自动检查，存在拦截项时将问题与修复建议回传给 AI，拦截项未处理完成前不允许结束回复（写入项目本地 `.qoder/settings.local.json` / `.claude/settings.local.json`）。登记时联动安装钩子：网页登记页默认勾选「为 AI 安装自动检查钩子」，登记完成后弹出平台选择框（本机检测到的平台默认全选，可自行取消勾选）；MCP `supervision_add_project` 默认只安装调用方 Agent 自己所在平台的钩子（`hooks:false` 可关闭）；`supervision quickstart` 默认安装（`--no-hooks` 可跳过）。安装与撤销入口：网页「设置 → 自动监理」或项目详情页「安装 AI 自动检查钩子」；网页安装前会弹出平台选择框（列出本机检测到的 AI 平台，默认全选，可取消不需要的平台）；CLI（手动）：`supervision agent-hooks install [--scope global] [--agent qoder|claude|workbuddy|trae|codex|all]` / `status` / `uninstall`，默认 all（本机检测到的全部平台），`--agent` 可指定单个或逗号分隔多个（uninstall 默认 all）。MCP `supervision_agent_hooks`：Agent 调用 install 且未指定 `agent` 时，只安装调用方 Agent 自己所在平台的钩子（由 initialize 的 clientInfo 识别，识别不到回退 Qoder CN）；显式传 agent 优先；写入走确认条审批（允许即执行）。支持 Qoder CN / Claude Code / WorkBuddy·CodeBuddy / Trae / Codex（按本机已安装项自动识别；WorkBuddy 与 Codex 需在 `/hooks` 面板信任一次，Trae 在设置 → Hooks 选「本地自动运行」）。看板运行时（`supervision start`）或后台常驻（`supervision daemon install`）时，文件修改后约 4 秒内也会自动复查；MCP 的 `supervision_status` 会先自动补检有改动的项目。

### D. 预览效果：一键示例工作区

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
| `rulepacks` | string[] | 绑定到 **default 通道** 的规则包 id | `["art.pixel-basics", "common.anti-patterns"]` |
| `strategies` | string[] | 绑定为独立通道的**策略** id（可多条；见 §3） | `["art-strict"]` |
| `methodologies` | string[] | 绑定的**方法论模板** id（配置即加载；见 §3） | `["game-engineering-methodology"]` |
| `commands.allow` | object[] | `command` 规则白名单：`{"bin": "npm", "args_prefix": ["run", "gates"]}` | 见 §4 示例 |
| `trust.scripts` | bool | 信任所有 `script` 规则（默认 false；也可导入时 `--trust-script`） | `false` |
| `trust.llm` | bool | 允许 `llm` 规则（还需全局 `~/.supervision/config.toml [llm].enabled=true`） | `false` |
| `waivers` | object[] | 豁免：`{rule, glob, reason, owner, expires?}`（`expires` 可省略 = 长期有效直到手动恢复） | 见 §4 示例 |

**永远内置忽略（无需声明）**：`.git .svn .hg node_modules __pycache__ .supervision .DS_Store`；以及敏感屏蔽项（`.env* *.pem *.key *.p12 *.pfx *.keystore .netrc .npmrc .pypirc id_rsa* id_ed25519* credentials.json secrets.*`），这类文件永不读取、不哈希、不进快照 / 报告 / LLM 输入。软链接一律跳过。

**自动探测规则**（`init --detect` / `quickstart` / `doctor` 使用）：

| 字段 | 探测候选（存在即写入） |
| --- | --- |
| `assets` | `assets art public/assets public/assets/art static/assets resources audio public/assets/audio public/assets/vfx` |
| `docs` | 目录 `docs documentation design` + 文件 `README.md CHANGELOG.md HANDOFF.md PRD.md DESIGN.md` |
| `source` | `src scripts tools scenes web/src app server lib game` |
| `ignore` | `dist build out coverage .godot screenshots .screenshots .trae web/dist tmp` |

## 3. 三种绑定方式（可叠加；多对多）

| 方式 | 声明位置 | 语义 |
| --- | --- | --- |
| **规则包** `rulepacks` | project.json 或 `supervision add --rulepacks` | 直接绑定到 `default` 通道；规则包需先 `rulepack import` |
| **策略** `strategies` | `supervision use <策略id> --project P`（写注册表）或 project.json | 每条策略对应一条独立通道：规则包组合 + 升降级覆盖 + `gate.require_review`；经 `strategy set` 定义 |
| **方法论模板** `methodologies` | `supervision methodology use <模板id> --project P` 或 project.json | **配置即加载**：自动加载模板全部规则包（生成包 + 不限量规则文件）为独立通道，并自动带上模板程序的命令白名单（不改写项目文件）；同一模板可绑多个项目、一个项目可绑多个模板 |

- 绑定后无需把规则包 id 抄进 project.json；`supervision methodology matrix` 看模板 ↔ 项目矩阵。
- 模板自带检查程序时：`methodology apply <模板id> --project P` 将程序脚本写入项目（仅在缺失时写入；已绑定的模板不会重复绑定 default 通道）。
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

**④ 方法论驱动（直接以外部方法论作为监理配置）**
```json
{
  "schema": "project/v0",
  "assets": ["assets"],
  "source": ["src"],
  "methodologies": ["game-engineering-methodology", "export-kit"]
}
```
前提：`supervision methodology import docs/methodology`、`supervision methodology import examples/methodologies/export-kit`（另有 `examples/methodologies/steel-frame` 架构钢架 · 工程监理通用版：分层与模块归口、文档治理、变更分级 + 零依赖通用门禁脚本，按项目 CONFIG 启用六段检查）。绑定的模板自动成为通道（含其全部规则包与程序白名单）；带检查程序的再执行 `methodology apply <id> --project P` 拷入脚本。

**带豁免/签核的最小写法**：`waivers` 见 ①；签核走 `supervision signoff <rule> --reason ... [--expires]`（存 `~/.supervision/projects/<id>/signoffs.json`，也可在 GUI 卡片「签核台账」添加）。

## 5. 配置完成后的验证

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
| `项目未挂载任何规则包、策略或方法论模板`（check 退出 2） | project.json 与注册表均未绑定 | `add --rulepacks a,b` / `supervision use <策略>` / `supervision methodology use <模板>`，或在 project.json 写 `rulepacks`/`strategies`/`methodologies` |
| `规则包 X 未安装` | 已引用但未导入 | `supervision rulepack import <目录\|zip>`（或 `rulepack pull --dir <分享目录>`） |
| `方法论模板未导入：X` | 模板被移除或未导入 | `supervision methodology import <src>` 或 `methodology unuse X --project P` |
| `策略不存在或已损坏：X` | 策略未定义/已删 | `supervision strategy set X --rulepacks a,b ...` 或 `unuse X` |
| `项目配置无效：...（带字段路径）` | project.json JSON/类型错误 | 按字段路径改；或 `supervision init --force <path>` 重置后重填 |
| `通道 id 冲突：X 同时作为策略与方法论模板` | 同名策略与模板同时绑定 | 改名其一（`strategy set` 新 id / 重新 import 模板 `--id`） |
| `config.toml 语法错误：第 N 行` | 全局配置格式错 | 修 `~/.supervision/config.toml`（或 GUI 底部「全局配置」） |
| 检查全是 `error`：`命令不在 commands.allow 白名单中` | `command` 规则未授权 | 让 Agent 调用 `supervision_allow_command {project, bin, args_prefix}`，或运行 `supervision allow-command --project <id> --bin python3 --prefix tools/check.py`（`-` 开头参数写成 `--prefix=-q`）；等价于在 project.json `commands.allow` 加 `{bin, args_prefix}`（模板绑定的程序白名单会自动带入） |
| 检查报 `找不到解释器：node` / `命令不存在：…` | 缺运行环境 | 先 `supervision doctor` 确认缺失项，再 `supervision doctor --fix` 一键安装（或在网页「设置 → 运行环境」一键安装，或让 Agent 调用 `supervision_doctor {fix: true}`）；安装完成后重新检查 |
| 规则不生效（block 变 warn） | 规则包 `unverified`（无 fixtures） | `supervision rulepack test <包>` 查试跑；或改用带 fixtures 的完整 Rulepack 清单 |
| 项目路径变更 / 目录被调整 | 目录不存在 | `supervision remove <id>` 后重新 `add` |
| 改了文件但 gate 拒绝 `stale_stamp` | 工作区与通过戳不一致（预期行为） | 重跑 `supervision check` 再 `gate` |
