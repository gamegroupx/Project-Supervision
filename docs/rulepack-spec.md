# Rulepack v0 规范

> **2026-12-30 概念更新**：规则可被任意规则包引用复用（组合包 `ref`）；**「策略」已并入规则包**（组合规则包，见 rulepack-spec §22）；文内 `strategies` / `strategy set` 等为兼容保留的旧版能力，新用法一律走规则包。

> 本文件是 Rulepack v0 的完整规范（可独立阅读），明确全部语义：
> 字段、glob 匹配、内置原子参数、fixtures 自证、导入导出、豁免、报告/门禁协议。
> 机器可读的字段约束见 `schemas/rulepack.schema.json`；字段名（Finding / report / stamp）是冻结协议，改动需升 `schema`。

## 1. 规则包结构

```
<pack>/
├─ rulepack.json        # 必需：规则包清单
├─ fixtures/            # 必需（否则 unverified）：自证样例
│  ├─ good/             #   正例：必须 0 条 block 级 fail、0 条 error
│  └─ bad/              #   反例：必须命中 ≥1 条 fail
└─ scripts/             # 可选：script 规则脚本（P1 执行）
```

规则包可以是目录，也可以是这些文件的 zip。`rulepack.json`：

| 字段 | 必需 | 约束 |
| --- | --- | --- |
| `schema` | 是 | 固定 `"rulepack/v0"` |
| `id` | 是 | 小写点分：`^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)*$`（例 `art.pixel-basics`） |
| `name` | 是 | 非空字符串 |
| `version` | 是 | semver（`1.0.0`、`1.2.3-beta.1`）；升级后旧结果不继承 |
| `author` / `description` | 否 | 字符串 |
| `scope` / `project` | 否 | `scope`: `generic`（通用级，任何项目可绑）或 `project`（项目级，必须配 `project: "<项目 id>"`）；只写 `project` 也按项目级。项目级只属于那个项目：别的项目不能绑定 / 引用 / 勾选（见 §22.4） |
| `targets` | 是 | 非空且不重复，取值 `art / prd / code / arch / data / audio / any` |
| `rules` | 是 | 非空数组，见 §2；规则 `id` 包内唯一 |
| `fixtures` | 否 | `{ "good": [相对路径…], "bad": [相对路径…] }`，每边 ≥1 项且路径必须存在于包内 |

- **未知字段保留但不执行**（向前兼容）。
- 校验失败时错误带字段路径，例：`rules[0].severity: 取值必须是 ['block', 'warn', 'review'] 之一，实际为 'fatal'`、`fixtures.bad[0]: 路径逃逸出项目根：../x`。

## 2. 规则（rule）

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `id` | 是 | 小写点分，包内唯一（建议 `<pack-id>.<rule>`） |
| `severity` | 是 | `block`（阻断）｜`warn`（警告）｜`review`（需人工签核） |
| `kind` | 是 | `builtin`｜`command`｜`script`｜`llm`｜`prompt`（提示词规则：不是检查，见 §3.3） |
| `check` | 是 | 检查参数对象；`builtin` 时含 `type` |
| `title` | 否 | 标题 |
| `when` | 否 | 文件过滤，见 §4；缺省作用于全部受管文件 |
| `message` | 否 | 失败提示（与原子给出的细节拼接成 Finding.message） |
| `fix` | 否 | 修复建议，写入每条 Finding 的 `fix` |

**降级规则（不可绕过）**

- `kind: "llm"` 的规则即使写 `severity: "block"` 也强制降级为 `warn`。
- 规则包为 `unverified`（无 fixtures）时，所有 `block` 规则在检查时强制降级为 `warn`。
- 未知 `kind` 或未知 `check.type`：**不是** schema 错误，加载不崩；检查时该规则输出一条 `status: "error"` 的 Finding（不算 block，但该规则不通过）。
- 单条规则参数错误（如非法正则、缺参数、路径逃逸、读文件失败）同样记 `error` Finding，不拖垮其它规则。

## 3. 五类规则（可信度分层）

| kind | 执行方式 | 可信度 | 可阻断 | 状态 |
| --- | --- | --- | --- | --- |
| `builtin` | 平台内置原子（§5），进程内确定性检查 | 确定性 | 是 | 已实现 11 个原子 |
| `command` | 在项目根执行白名单命令（`commands.allow`：bin + args 前缀；`shell=False`；超时强杀；输出截断 2 KB）；任意可执行文件/语言；允许命令：`supervision allow-command` / MCP `supervision_allow_command` | 受信 | 是 | 已实现（P1-1） |
| `script` | 运行规则包自带脚本（`.py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua` 按解释器；其它语言首行 `#!` 或可执行文件直接跑），stdout 输出 JSON Lines（Finding[]） | 受信（创作者代码） | 默认不启用，需 `--trust-script` 或项目 `trust.scripts: true` | 已实现（P1-2） |
| `llm` | `prompt` + `rubric` + 命中文件文本送模型 | 建议性 | 否（只 `warn`/`review`，Finding 带 `advisory: true`） | 已实现（P2-1） |
| `prompt` | **不执行**（不是检查）；`check.prompt` 是写给 Agent 的指引正文 | — | 否（不进统计、不产生 Finding） | 已实现：按需出现在 brief / MCP 资源的「提示词/指引」段 |

> `kind: "builtin"` 在 fixtures 试跑中执行；`command/script/llm` 不在 fixtures 试跑中执行（试跑不运行外部命令/模型）；`prompt` 永远不执行。

### 3.3 `prompt` 规则（提示词：写给 Agent 的指引）

```json
{ "id": "my-pack.agent-guide", "title": "给 AI 的施工须知", "severity": "warn", "kind": "prompt",
  "check": { "prompt": "改动前先读 docs/架构.md；不要动 public API；修完跑一遍 npm test。" } }
```

- **不是检查**：`check` 时跳过（不计入 `pass`/`skipped`，不影响状态，不产生 Finding）；`severity` 只占位（schema 必填，写 `warn` 即可）。
- **什么时候写**：规则包/方法论需要跟 Agent 互动（交代「怎么做」的规范摘要、注意事项、提示词）时才写；不需要就不写；纯脚本就是 `script` 规则。由规则包作者自行决定。
- **怎么给到 Agent**：随规则包绑定生效——`supervision brief` / MCP `supervision_brief` / MCP 资源 `supervision://projects/<id>/brief` 的「提示词/指引」段会列出（按需拉取，不自动注入上下文）。
- 可以被组合规则包 `ref` 引用（同其它规则）。

### 3.1 `command` 规则（P1-1）

```json
{ "kind": "command",
  "check": { "cmd": ["npm", "run", "gates"], "cwd": ".", "timeout_sec": 120,
             "expect_exit": 0, "parse": "exit_code" } }
```

- **白名单**：项目 `.supervision/project.json` 的 `commands.allow[]` 每项 `{ "bin": "npm", "args_prefix": ["run", "gates"] }`。匹配规则：`cmd[0]`（或 basename）等于 `bin`，且 `cmd[1..]` 以 `args_prefix` 逐项开头。不在白名单 → 该规则记 `error` Finding（**不执行**，message 里直接给出可加进 commands.allow 的条目）。加白名单：`supervision allow-command --project <id> --bin python3 --prefix tools/check.py`（`-` 开头参数写成 `--prefix=-q`）/ MCP `supervision_allow_command` / HTTP `POST /api/v1/projects/<id>/commands`。
- `cwd` 必须是项目根内的相对路径（逃逸拒绝）；`subprocess.run(..., shell=False)`；超时（`timeout_sec`，默认 120）强杀并记 `error`。
- 失败/错误信息里附 stdout+stderr 尾部，**截断到 2 KB**。
- `parse` 模式（默认 `exit_code`）：
  - `exit_code`：退出码 == `expect_exit`（默认 0）→ pass；否则一条 `block/warn`（按规则 severity）`fail` Finding，message 含退出码与输出尾部；
  - `json`：退出码须等于 `expect_exit`，stdout 解析为 `{ "findings": Finding[] }`、单个 Finding 对象或 JSON Lines；逐条校验 `file`(str|null)/`line`(非负 int|null)/`severity`(block|warn|review|null)/`message`/`fix` 后并入报告（rule_id/rulepack 默认取当前规则，`severity` 缺省用规则生效 severity；`block` 在未验证包/llm 仍会被降级）；解析失败 → `error`；
  - `json_file`：从 `json_file` 指定路径（相对项目根，如 `reports/supervision.json`）读取同格式内容。
  - `sarif`：退出码须等于 `expect_exit`，stdout 解析为 **SARIF 2.1.0** JSON（`eslint --format @microsoft/eslint-formatter-sarif` / `semgrep --sarif` / `ruff --output-format sarif` 等外部 linter 的标准输出）：`runs[].results[]` 逐条并入报告——`message.text` 作为 message（有 `ruleId` 时加 `[ruleId]` 前缀）、`locations[0].physicalLocation.artifactLocation.uri` 归一为项目相对路径、`region.startLine` 作为行号；`kind=informational/notApplicable` 与带 `suppressions` 的结果跳过；`severity` 用规则生效级别（SARIF level 不参与定级）。解析失败 → `error`。
- 退出码 ≠ `expect_exit` 且 parse 为 json/json_file/sarif → `error` Finding（无法采用其输出）。

### 3.2 `script` 规则（P1-2）

```json
{ "kind": "script", "check": { "entry": "scripts/check.py", "timeout_sec": 60 } }
```

- 信任：导入时 `--trust-script`（记录在 `~/.supervision/rulepacks/index.json` 的 `trusted_scripts`，并展示脚本清单 + `sha256`，存 `scripts[]`）**或**项目配置 `trust.scripts: true`。未受信任 → **跳过**（不执行，见 §10 `skipped`），原因写明「未受信任」。
- 解释器按扩展名：`.py` → 当前 Python；`.js/.mjs/.cjs` → `node`；`.sh` → `sh`。`entry` 必须是包内相对路径（逃逸拒绝）。
- 执行环境：`cwd` = 项目根；环境变量 `SUPERVISION_PROJECT_ROOT`、`SUPERVISION_PACK_DIR`、`SUPERVISION_RULE_ID`；`shell=False`；超时强杀；非 0 退出码 → `error`（附输出尾部 2 KB）。
- stdout：JSON Lines，每行一个 Finding 对象（字段校验同 command 的 json 模式）；解析失败 → `error`。
- 卸载规则包（`rulepack remove`）同时删除安装目录（含脚本）与索引记录。

### 3.3 `llm` 规则（P2-1）

```json
{ "kind": "llm", "severity": "warn", "check": { "prompt": "评审重点…", "rubric": "评分要点…" } }
```

- 全局配置 `~/.supervision/config.toml`：

```toml
[llm]
enabled = false          # 默认关；必须显式 true
protocol = "openai"      # openai | anthropic
base_url = "https://api.example.com/v1"
api_key = "…"
model = "…"
timeout_sec = 60
max_input_chars = 24000  # 单规则输入上限（每文件先截断到 8000 字符）
max_calls = 4            # 单次 check 的 LLM 调用预算（按批：每条规则一次调用）
```

- 启用条件：全局 `enabled=true` + `base_url`/`model` 存在 + 项目 `trust.llm: true`；任一不满足 → **跳过并提示**（`skipped` 说明原因）。
- 输入：`when` 选中的文件文本（二进制跳过；**敏感文件永不在快照中**），按文件加 `### file: <path>` 头拼接，超长截断并标记 `…（截断）` / `…（其余文件已截断）`。
- 协议：`openai` → `POST {base_url}/chat/completions`（`Authorization: Bearer <api_key>`）；`anthropic` → `POST {base_url}/v1/messages`（`x-api-key`、`anthropic-version: 2023-06-01`）。系统提示要求只输出 Finding JSON 数组。
- 输出：`Finding[]` 或 `{findings: [...]}`（容忍 ```json 代码围栏）；每条仅保留 `warn`/`review`（`block` 强制降级 `warn`）；`file` 为绝对路径或含 `..` 时清空为 `null`；非法输出/HTTP 错误 → `error` Finding（不崩）。
- Findings 标注 `"advisory": true`，**永不作为 block**（即使规则写 `severity: "block"` 或模型输出 `block`）。
- 缓存：`~/.supervision/projects/<id>/llm-cache.json`，键 = 快照 `manifest_hash` + 规则 id + prompt + rubric + model + protocol + 输入文本 hash；同一快照重复检查不重复调用。缓存上限 200 条（超出裁旧）。
- 预算：每次 `check` 最多 `max_calls` 次真实调用；超出的规则在本次运行中跳过（原因「超出单次运行 LLM 调用预算」）；缓存命中不消耗预算。

## 4. `when` 过滤与 glob 语义

```json
"when": { "include": ["**/*.png"], "exclude": ["**/ui_icon_*.png"], "targets": ["art"] }
```

- `include`：缺省 `["**/*"]`（全部受管文件）；任一命中即入选。
- `exclude`：任一命中即剔除。
- `targets`：按文件类别过滤（`any` 恒真）。文件类别由扩展名 + 项目配置的 `assets/docs/source` 目录推断，一个文件可属于多个类别：

| 类别 | 扩展名 | 目录 |
| --- | --- | --- |
| `art` | `.png .jpg .jpeg .webp .gif .bmp .svg .tga .psd .aseprite` | `assets` 下 |
| `prd` | `.md .mdx .rst .txt .adoc` | `docs` 下 |
| `code` / `arch` | `.ts .tsx .js .jsx .mjs .cjs .py .java .kt .cs .c .h .cpp .hpp .go .rs .rb .php .lua .swift .gd .sh .html .css .vue .svelte` | `source` 下 |
| `data` | `.json .jsonl .csv .tsv .yaml .yml .toml .xml` | — |
| `audio` | `.mp3 .wav .ogg .m4a .aac .flac` | — |
| `arch` 额外 | 路径中含 `adr` 目录 | — |

**glob 语法**（`supervision/globs.py`，大小写敏感）：

- `**/` 匹配零或多层目录：`**/*.png` 同时命中 `a.png` 与 `x/y/a.png`。
- `**` 其它位置匹配任意字符；`*`、`?` 不跨 `/`；支持 `[abc]` / `[!abc]`。
- `legacy/*.png` 只命中 `legacy` 的直接子文件。
- **忽略表**（内置默认 + 敏感屏蔽 + 项目 `ignore`）里的**无 `/` 模式**按段匹配（gitignore 风格）：`node_modules`、`*.lock`、`.env*` 匹配任意层级。

**内置忽略（永远生效）**：`.git .svn .hg node_modules __pycache__ .supervision .DS_Store` 以及敏感屏蔽 `.env* *.pem *.key *.p12 *.pfx *.keystore .netrc .npmrc .pypirc id_rsa* id_dsa* id_ecdsa* id_ed25519* credentials.json secrets.json secrets.*`。敏感文件**不读、不哈希、不进快照、不进报告**。符号链接一律跳过；任何路径访问（规则参数、fixtures、schema_file）解析后必须仍在项目根/包根内，否则记 `error`。

## 5. 内置原子 v0（`builtin` 的 `check.type`）

| type | 参数 | 行为 | 失败条件 |
| --- | --- | --- | --- |
| `naming` | `pattern`（正则，必填）、`strip_ext?`（默认 `true`） | 对候选文件基名做 **fullmatch**；`strip_ext` 为真时去掉最后一个扩展名 | 不匹配 |
| `forbidden_regex` | `pattern`（必填）、`flags?`（`i/m/s/x` 组合）、`max_lines?`（每文件最多报告的命中行数） | 逐行正则扫描文本文件（含 NUL 的二进制跳过），返回 `file:line` | 行命中 |
| `exists` | `paths`（非空列表：字面路径、目录或 glob） | 每条都必须存在（glob 在受管文件集合上匹配） | 任一缺失 |
| `file_size` | `max_bytes` 或 `max_kb`（二选一） | 单文件体积预算 | 超过上限 |
| `png_size` | `max_width? max_height? min_width? min_height? must_be_power_of_two?`（至少 1 项） | 标准库解码 PNG IHDR（不依赖 PIL） | 越界 / 非 2 的幂 / PNG 头损坏（记 fail） |
| `png_palette` | `max_colors?`、`allowed_colors?`（相对项目根的色板文件：JSON 颜色数组/`{"colors":[...]}` 或逐行 `#rrggbb` 文本；至少 1 项） | 标准库解码 PNG 像素（8-bit、非隔行、色彩类型 0/2/3/4/6；>2,000,000 像素拒绝），统计唯一 RGB 色数并与色板比对 | 色数超限 / 存在色板外颜色 / PNG 解码失败（记 fail） |
| `glob_count` | `include`（glob 列表或单个 glob）、`min?`、`max?`（至少 1 项；`min ≤ max`） | 统计匹配的受管文件数 | 少于 `min` 或超过 `max`（规则级 Finding，`file=null`） |
| `json_schema` | `schema`（内联对象）或 `schema_file`（相对项目根，二选一） | 校验命中文件；支持子集：`type const enum required properties additionalProperties(bool) items minItems maxItems uniqueItems minLength maxLength pattern minimum maximum $ref(本地)` | 不符合 schema / JSON 解析失败（带行号） |
| `manifest_refs` | `manifest`（相对项目根的 JSON）、`fields`（字段路径列表，`.` 分隔，数字段为数组下标；值可为字符串或字符串数组）、`base_dir?`（相对项目根，默认 `.`） | 清单里登记的文件都必须存在 | 引用的文件不存在 / 路径逃逸（Finding 在 manifest 文件上）；字段缺失/类型错 → `error` |
| `text_contains` | `pattern`（正则必填）、`flags?`、`min_count?`（默认 1） | 命中的每个文本文件里 `pattern` 至少出现 `min_count` 次 | 出现次数不足（`file` 为该文档） |
| `asset_refs` | `code_globs`（非空）、`asset_dir`、`ref_regex?`（含 1 个捕获组） | 扫描代码文件中的素材 key，必须命中 `asset_dir` 下某文件（key 可为相对 `asset_dir` 的路径、去扩展名路径或基名） | 引用的 key 不存在（按行报告，每文件去重） |

- 所有原子：**零外部依赖、可单测、确定输出**；参数非法直接记该规则 `error`（不产生 fail）。
- `asset_refs` 缺省 `ref_regex`（不推荐依赖）：`['"]([a-z0-9_./]*[_/][a-z0-9_./]*)['"]`——只统计含 `_` 或 `/` 的引号内小写 key，避免把普通字符串当引用。建议像示例包一样显式给出 `loadAsset\\(\\s*['"]([a-z0-9_/-]+)['"]\\s*\\)` 之类的正则。
- 示例覆盖：`examples/rulepacks/art.pixel-basics`（naming/png_size/file_size/asset_refs）、`common.anti-patterns`（forbidden_regex/exists）、`art.export-budget`（glob_count/png_palette/manifest_refs）、`prd.docs`（text_contains/exists）、`rpg.design-baseline`（exists/text_contains + prompt 提示词，配合指导型方法论 rpg-design）。

## 6. fixtures 自证（`rulepack test` / `rulepack import`）

- 声明：`fixtures` 字段；或未声明字段时若包内存在 `fixtures/good` 与 `fixtures/bad` 两个目录则默认使用；两者都没有 → **unverified**。
- 试跑：把每个 fixture 目录当作合成项目根，只执行包内 `builtin` 规则（`command/script/llm` 不参与试跑）。
- 判定：
  - `good`：**0 条 `severity=block` 且 `status=fail`** 的 Finding、**0 条 `status=error`**（`warn`/`review` 允许）；
  - `bad`：**≥1 条 `status=fail`**（任意 severity）。
- 结果：
  - 通过 → 导入为 `verified`；
  - 不通过 → **拒绝导入**（退出码 2，列出问题）；
  - 无 fixtures → 允许导入但标记 `unverified`，检查时 `block` 降级为 `warn`（`unverified_reason` 记录在索引里）。
- `supervision rulepack test <dir|zip>` 只做校验 + 试跑，不安装；退出码 0 通过 / 1 fixtures 未通过或无 fixtures / 2 schema 无效。

## 7. 导入 / 导出 / 安装（P0-5）

- `supervision rulepack import <dir|zip> [--trust-script]`：
  1. zip 安全解包（拒绝绝对路径、`..`、盘符条目 → 路径穿越直接拒绝）；
  2. schema 校验（带字段路径）→ 失败退出 2；
  3. fixtures 试跑 → 失败拒绝导入；
  4. 列出 `command/script/llm` 声明；`script` 规则未传 `--trust-script` 时记录 `trusted_scripts: false` 并提示；
  5. 安装到 `~/.supervision/rulepacks/<id>@<version>/`（同 id 旧版本目录被替换，旧结果不继承）；
  6. 更新 `~/.supervision/rulepacks/index.json`：`id/name/version/dir/verified/unverified_reason/trusted_scripts/hash/imported_at/rule_count/scripts`。`hash` 为包目录内容哈希（`sha256:` + 排序后的 相对路径+文件sha256）；`scripts` 为 `script` 规则清单 `[{rule_id, entry, sha256}]`（sha256 缺省说明脚本文件缺失）。
- `supervision rulepack export <id> [-o out.zip]`：默认输出 `./<id>-<version>.zip`；**确定性打包**（条目排序、固定时间戳 `1980-01-01`、固定权限 `0644`、ZIP_DEFLATED）→ 同一包 `export → import → export` 字节一致。
- `rulepack list / show <id> / remove <id>`；`remove` 删除安装目录与索引项。
- 生效需**显式挂载**：项目挂载集合 = `projects.json` 该项目的 `rulepacks` ∪ 项目内 `.supervision/project.json` 的 `rulepacks`（`check --rulepacks a,b` 可临时覆盖）。挂载的包未安装 → 检查报错退出 2 并提示先 import。

## 8. 项目侧配置 `.supervision/project.json`（平台只读）

```json
{
  "schema": "project/v0",
  "assets": ["assets"], "docs": ["docs/PRD.md"], "source": ["src"],
  "ignore": ["dist"],
  "rulepacks": ["art.pixel-basics", "common.anti-patterns"],
  "commands": { "allow": [{ "bin": "npm", "args_prefix": ["run", "gates"] }] },
  "trust": { "scripts": false, "llm": false },
  "waivers": [{ "rule": "art.naming.snake_case", "glob": "legacy/*.png", "reason": "历史素材下批重命名", "owner": "me", "expires": "2027-01-15" }]
}
```

- 除 `supervision init <path>` 外平台不写项目目录；`.supervision/` 目录不进快照。
- 平台数据目录默认 `~/.supervision/`，可用环境变量 `SUPERVISION_HOME` 覆盖：
  `projects.json`、`rulepacks/`、`projects/<id>/{state.json,stamp.json,waivers.json,reports/<ts>.{json,md}}`。

## 9. 豁免（waiver）

- 来源：项目 `project.json` 的 `waivers[]` 与 `~/.supervision/projects/<id>/waivers.json`（P1 提供 `waive` 命令写入），两者合并。
- 生效条件：`rule` 与 `glob` 非空、`reason` 非空、`expires` 为 `YYYY-MM-DD` 且 **≥ 今日**（过期自动失效）。
- 匹配：Finding 为 `status=fail`、`rule_id == waiver.rule` 且 `glob` 匹配 `file`（规则级 Finding `file=null` 仅 `*`/`**`/`**/*` 可匹配）。
- 结果：Finding 移入 `report.waived[]`（附加 `waiver: {rule, glob, reason, owner, expires, source}`），不计入 block/warn/review 统计。`error` Finding 不可豁免。

## 10. 报告与退出码协议

**Finding（字段冻结）**：`rule_id / rulepack / severity / status / target / file / line / message / fix`

- `status`: `fail`（规则命中）｜`error`（规则未能执行：未知 kind/type、参数错、内部异常、P0 未启用的 kind）；
- `severity`: 生效 severity（可能已被降级）；`file` 为相对项目根、`/` 分隔，`line` 为 1-based 或 `null`；`fix` 优先取规则 `fix`。

**report.json（`report/v0`）**：

```json
{ "schema": "report/v0", "project": "my-game", "generated_at": "2026-12-28T21:30:00Z",
  "manifest_hash": "sha256:…", "status": "red|yellow|green",
  "rulepacks": [{ "id": "art.pixel-basics", "version": "1.0.0" }],
  "summary": { "block": 1, "warn": 2, "review": 0, "pass": 18, "waived": 1, "baselined": 0, "error": 0 },
  "findings": [ … ], "waived": [ … ], "baselined": [ … ], "skipped": [ { "rule_id": "…", "rulepack": "…", "reason": "…" } ] }
```

- `summary.block/warn/review` = 未豁免且不在基线内、`status=fail` 的 Finding 按生效 severity 计数；`error` = `status=error` 计数；`waived` = 已豁免条数；`baselined` = 存量基线内条数（旧问题，不阻断、不计入 block/warn/review，见 §22.5）；`pass` = 未产生任何 fail/error 的规则数（`skipped` 不计入 pass）。
- `skipped`（additive，始终存在）：未执行的规则及原因（未受信任的 script、LLM 未配置/未启用的项目 trust、超出 LLM 调用预算）。
- Finding 可选字段 `advisory: true`（additive）：来自 `llm` 规则的建议性发现，永不 block。
- `status`：未豁免 block > 0 → `red`；否则有 warn / review / error → `yellow`；否则 `green`。
- 每次 `check` 写 `reports/<ts>.json` 与 `reports/<ts>.md`（同内容人读版：按 severity 分组 + 修复建议）；`--json` 时 stdout 输出与文件相同的 report.json。

**退出码（`check`）**：`0` 无未豁免 block；`1` 有未豁免 block；`2` 用法/配置错误（未登记、无挂载规则包、project.json 非法、规则包未安装等）；`3` 引擎内部错误（仍写出已完成部分）。其它子命令用 `0/1/2`（规则包相关错误为 2）。

## 11. 快照、通过戳与门禁

- **快照**：按有效忽略表遍历项目文件（不跟随软链），`path → sha256`；`manifest_hash = "sha256:" + H(按路径排序的 "path\0sha256\n" 串)`。不依赖 git。`state.json`（`state/v0`）保存 `manifest_hash / snapshot / updated_at / status / last_report`。
- **通过戳 `stamp.json`**：`{project, manifest_hash, passed_at, rulepacks, status, snapshot, stage?}`（后两项为附加字段，用于列变更清单）。
  - `check` 在**未豁免 block 为 0** 时自动签发/更新戳（`status` 取报告状态）；`--no-snapshot` 不写 `state.json` 与 `stamp.json`。
  - `gate` 通过且非 `--verify-only` 时更新戳并记录 `stage`。
- **`supervision gate [--project P] [--stage pack|release|export] [--format text|json] [--verify-only]`** 拒绝条件：
  1. 当前 `manifest_hash` ≠ 戳的 `manifest_hash`（`stale_stamp`，列出 `changed_since_stamp: {count, added, changed, removed}`）；
  2. 最近报告不存在（`no_report`）或不覆盖当前工作区（`report_stale`）；
  3. 最近报告仍有未豁免 block（`block_findings`，输出 block 清单与 `fix`）。
  - 全部通过 → exit 0（并更新戳，`--verify-only` 除外）。
  - `--format json` 输出：`{ok, project, stage, manifest_hash, stamp_hash, verify_only, reasons[], changed_since_stamp, blocks[], report_status, report}`。
  - 损坏的 `state.json` 会被备份为 `*.corrupt-<ts>` 并重建；损坏的 `stamp.json` 备份后视为无戳（需最近报告覆盖当前工作区且无 block 才会重新通过，同时重写戳）。

## 12. 安全边界

- 项目默认只读；状态只写 `~/.supervision/`。
- 敏感文件永不读入（§4 列表）；报告/状态/快照中只有相对路径，不含敏感文件内容；LLM 输入只来自快照内文件文本。
- 符号链接跳过；`exists` / `json_schema.schema_file` / rulepack fixtures / zip 解包均做根内校验，逃逸直接拒绝或记 `error`。
- `command`：必须命中 `commands.allow`（bin + args 前缀），`shell=False`，`cwd` 限定项目根内，超时强杀，输出截断 2 KB；未命中白名单 → `error` 且不执行。
- `script`：未受信任不执行（跳过并提示）；脚本路径必须为包内相对路径；解释器白名单 `.py/.js/.mjs/.cjs/.sh`；超时强杀；导入时展示脚本清单与 `sha256`。
- `llm`：默认关（`[llm].enabled=false`）；只发送 `when` 命中的非敏感文件文本；有字符上限与单次调用预算；只产出 `warn/review`（`advisory: true`）；同一快照结果缓存不重复花钱。
- 本地 HTTP 服务只绑回环地址（拒绝 `0.0.0.0` 等）；校验 `Host`（仅 127.0.0.1/localhost/::1）；写操作校验同源 `Origin`（跨域拒绝）；无 `Access-Control-Allow-Origin` 头；请求体上限 16 MB；未知路由/异常不泄漏栈。
- MCP 为本地 stdio 传输，不监听端口；工具错误以 `isError` 返回，不崩溃。
- 规则包编辑器只在 `~/.supervision/rulepacks-drafts/<id>/` 写草稿（id 与 fixtures 相对路径均校验），安装仍走与 CLI 相同的校验 + fixtures 试跑 + 信任确认流程。

## 13. 监听与增量（P1-3）

- `supervision watch [--all] [--project P] [--interval 2] [--debounce 2] [--no-notify] [--debug]`：
  轮询 stat 签名（`path/size/mtime_ns`，不哈希内容）检测变更 → 防抖 `--debounce` 秒 → 重建 sha256 快照并**增量执行**规则 → 写报告/state/stamp → 状态变化时通知（macOS `osascript`，`--no-notify` / `SUPERVISION_NO_NOTIFY=1` 关闭；其它平台静默）。
- 增量复用：规则缓存键 `(pack.id, rule.id)`，签名 = 规则 JSON + 包元信息（verified/trusted_scripts/targets）+ 相关配置 + 依赖签名：
  - 文件类原子（naming/forbidden_regex/png_size/file_size/png_palette/json_schema/text_contains）：命中文件的 `path+sha256` 集合（`json_schema.schema_file`、`png_palette.allowed_colors` 文件内容也计入）；
  - 路径类（exists/glob_count）：受管路径集合；
  - asset_refs：素材目录路径集 + `code_globs` 命中文件的 `path+sha256`；
  - manifest_refs：manifest 文件 sha + 路径集合；
  - command/script/llm：整份快照（任意变更都重跑；llm 另有跨运行持久化缓存）。
- 日志行含统计：`执行 X / 复用 Y 条规则`。
- 默认参数（interval 2s + debounce 2s）下，文件变更到报告更新 ≤ 5s。

## 14. 其他命令（P1-5 / P1-7 / P2-3 / P2-4 / P2-5）

- `supervision waive <rule> --glob <glob> --reason <text> --expires YYYY-MM-DD [--owner X] [--project P]`：写入 `~/.supervision/projects/<id>/waivers.json`（同 rule+glob 覆盖）；日期非法/原因空白报错；已过期会给提示。
- `supervision waivers [--expired] [--project P] [--json]`：合并 project.json 与 waivers.json 的台账，显示 `生效（剩余 N 天）/ 已过期 N 天 / 无效`；`check` 文本输出在存在过期豁免时附提醒。
- `supervision report [--project P] [--open] [--json]`：打印最近一次 `report.md`（`--open` 先尝试在浏览器打开；`--json` 输出 report.json）。
- `supervision serve [--host 127.0.0.1] [--port 9211]`：本地状态页 `/`、规则包编辑器/导入页 `/rulepacks` 与 `/api/v1/*`（见 `supervision/server.py` 顶部路由表）；`[server].port` 可配默认端口。
- `supervision scaffold truth-table <PRD> [--out PATH]`：从 PRD 的 `- [ ]` 任务行与 `| P0-1 | … |` 需求行生成 `docs/generated/TRUTH-TABLE.md` 三态模板（确定性输出，可重复执行）。
- `supervision mcp`：MCP stdio 服务，工具 `supervision_status / supervision_check / supervision_report / supervision_rulepack_list`；自测脚本 `scripts/smoke_mcp.py`。
- 已知边界：`review` 级 Finding 目前只计入 `yellow` 并在报告中提示人工确认，**不阻断 `gate`**（尚未提供签核流程；`gate` 仅在启用 + 阶段要求时才会按 review 阻断，属后续扩展）。

## 15. 方法论导入（methodology/v0 模板）

> 目标：把**别人总结的方法论**接入平台，形成「可启动监理的模板」：门禁/红线/审计清单 + 由平台**管理的程序**（方法论指定的检查脚本/命令）。

### 15.1 支持的来源

| 来源 | 识别 | 提取内容 |
| --- | --- | --- |
| `methodology.json`（目录/zip 根） | `schema: "methodology/v0"`（必需）；`id`（必填，小写点分）、`name`（必填）、`version?`（semver，缺省 `1.0.0`）、`description?`、`topics?[]`（主题词，给指导型方法论按主题检索用，如 `["rpg"]`）、`gates?[]`、`redlines?[]`、`programs?[]`、`llm_review?`（bool）、`rulepack_path?`（相对路径，指向自带完整 Rulepack v0 目录） | 以清单为准；同目录 `.md` 仍作为 `docs[]` 收录 |
| Skill 目录（含 `SKILL.md`） | frontmatter `name`/`description`；首个 `#` 标题为显示名 | 目录内全部 `*.md` 作为文档 → 从 Markdown 表格提取门禁与红线；`scripts/` 下代码文件 → 自动程序 |
| 单个 `.md/.markdown/.txt` | 文件名 slug 为 id | 同上（表格提取）；版本从标题/正文 `vX.Y` 推断（`1.2` → `1.2.0`） |

- 表提取规则（确定性）：markdown 表格含 `编号`/`id` 列时，首格匹配 `^G-[A-Z0-9]+(-[A-Z0-9]+)*$` 的行 → 门禁；`类型/级别/level/type` 列取 `Block|Warn|Review|Audit|Redline`（容忍 ✅📋 标记）；`检查/命令`、`失败/怎么改/fix`、`章节` 列对应 `checker/fix/section`。表头含 `红线` 且首格匹配 `^R\d+$` 的行 → 红线（`text`/`why`）。无表头关键字时回退为按行内类型词识别。
- 程序（`programs[]`）：每个条目 `{name, file（方法论内相对路径，必填）, install_to?（缺省去 .template/.tmpl 后缀）, run?（缺省按扩展名：.py→python3 / .js/.mjs/.cjs→node / .sh→sh / .rb→ruby / .pl→perl / .php→php / .lua→lua；其它语言看首行 `#!` 推导；都不行则必须显式写 run，如 ["go","run","."]）, allow?（缺省 bin=run[0]、args_prefix=run[1:]）}`。`file`/`install_to` 均必须为包内相对路径，`..`/绝对路径直接拒绝。SKILL.md 风格目录的 `scripts/` 自动发现同样支持这些后缀与带 `#!` 的文件。
- 纯叙述型方法论（无程序、无自带规则包）：不生成规则包（不制造假门禁），模板 = 规范化清单 + `CHECKLIST.md` 审计清单；可传 `--with-llm-review` 生成 1 条 `llm` 审阅规则（`severity: review`、advisory、未配置 LLM 时自动跳过）。
- **指导型方法论**（没有 gates / programs / 规则文件、只有文档，如 `examples/methodologies/rpg-design`）：「怎么做」的指南，不是检查——不生成规则包、不能绑定；按主题检索与取用：CLI `supervision guide [query]` / `supervision guide --id <id> [--file 某篇] [--full]`，MCP `supervision_guidance {query? | id?, file?, full?}`（默认截断 6000 字，不自动注入上下文）。方法论的 `topics` 参与检索（另按 id/名称/说明/文档标题匹配）。

### 15.1a 一个模板配套「不限量」规则文件

方法论模板可携带**任意多份**规则文件，导入时全部被识别并安装（数量不限、路径不限）：

| 形式 | 识别规则（自动发现，除 `fixtures/ scripts/ .git/ node_modules` 外递归） | 结果 |
| --- | --- | --- |
| 完整 Rulepack v0 清单（目录） | 任意位置存在 `rulepack.json`（`pack_dir` = 其所在目录，`fixtures/` 相对该目录） | 逐份 `import_rulepack`：独立 schema 校验 + fixtures 试跑 + 信任流程；各自成为独立规则包（可分别 verified） |
| 完整 Rulepack v0 清单（文件） | 任意位置 `*.rulepack.json`（`schema == "rulepack/v0"`） | 同上（导入时暂存并把清单改名为 `rulepack.json`） |
| 完整清单或规则片段 | 名为 `rules/` 的目录下 `*.json`：内容 `schema=="rulepack/v0"` → 完整清单；`{"rules":[...]}` 或规则数组 → 规则片段 | 完整清单同上；规则片段合并进生成包 `<id>.gates` |
| 显式声明 | `methodology.json` 的 `rulepack_path`：字符串或字符串数组（目录须含 `rulepack.json`；文件按内容判定清单/片段） | 与自动发现合并去重（按清单/片段文件路径去重） |

- 规则片段校验：每条规则按 Rulepack `$defs/rule` schema 校验（错误带 `文件: rules[i]: 字段`）；片段之间/与生成规则保留 id（`<id>.gates.program.*`、`<id>.gates.llm.review`）冲突 → 拒绝导入。
- **fixtures 与 verified**：完整清单各自携带 fixtures（推荐方式，全部可 verified）；规则片段无法自证 → 含片段的生成包不附带 fixtures，导入为 `unverified`（block 降级 warn）并给出提示；若同时存在方法论程序，程序门禁的自动 fixtures 会被移除（避免片段规则破坏正例）。
- 其他无关 JSON（如根目录 `config.json`、`fixtures/` 内的数据 JSON）不会被误当规则文件。
- 导入后 `methodology.json`/`checklist`/`methodology show` 记录 `rule_files[]`（相对路径，数量不限）与 `rulepacks[]`（含生成包与全部清单包）；索引含 `rule_file_count`。
- 样例：`tests/test_methodology_multirules.py`（3 份完整清单：目录 `rulepack.json` / `*.rulepack.json` / `rules/` 内清单 + 2 份片段；显式 `rulepack_path` 列表；坏清单/重复 id/字段缺失/保留 id 冲突报错）。

### 15.2 生成的模板规则包 `<id>.gates`

- 每个检查程序两条规则（保证 verified：内置 exists 规则可跑 fixtures 正反例；**门禁 / 红线只是文字清单，不逐条生成规则**）：
  - `<id>.gates.program.<slug>.installed`：`builtin exists [install_to]`，`block` —— 程序尚未接入项目时阻断，`fix` 指向 `methodology apply`；
  - `<id>.gates.program.<slug>.run`：`command`，`cmd = run`，`cwd: "."`、`timeout_sec: 120`、`expect_exit: 0`、`parse: "exit_code"`，`block` —— 程序非 0 退出即阻断（message 带输出尾部 2 KB）。
  - fixtures：`good` 含程序占位文件（exists 通过；command 不参与试跑），`bad` 只有 `README.md`（exists 失败）→ 试跑通过 → verified。
- 可选 `<id>.gates.llm.review`：`kind: llm`、`severity: review`、`when` 覆盖 `**/*.md,*.py,*.ts,*.js,*.mjs`，`rubric` 为门禁摘要（最多 30 条）→ 无 fixtures（unverified 允许导入，llm 永不 block）。
- 方法论自带 `rulepack/`（或 `rulepack_path`）→ 额外原样安装（走完整 schema 校验 + fixtures + 信任流程）。

### 15.3 安装布局与 apply

```
~/.supervision/methodologies/
├─ index.json                        # {id: {name, version, dir, source_kind, gate_count, redline_count, program_count, rulepacks[], hash, imported_at}}
└─ <id>@<version>/
   ├─ methodology.json               # 规范化清单（含 gates/redlines/programs/docs/rulepacks）
   ├─ CHECKLIST.md                   # 人读审计清单（程序表 + 门禁一览 + 红线 + 用法）
   └─ source/                        # 方法论原文与脚本（支持 apply 拷贝，import 时整体复制）
```

`supervision methodology apply <id> --project <id|path>`（幂等，**只写缺失项、不覆盖已有文件**）：
1. `programs[].source` → 项目 `install_to`（已存在则跳过并标 `exists`）；模板脚本原样拷贝，需使用者按项目改 CONFIG 区块；
2. `.supervision/project.json`：`rulepacks` 追加缺失的规则包 id；`commands.allow` 追加缺失的 `{bin, args_prefix}`（已存在不重复；文件不存在则用 `init` 同款默认结构）；
3. `docs/supervision/<id>-CHECKLIST.md` ← `CHECKLIST.md`（已存在跳过）。
之后 `supervision check` 即通过白名单真正执行检查程序；`gate` 与 `stamp` 照常因此阻断/放行。

`methodology remove <id>` 移除存储与索引并卸载其 `rulepacks[]`（`--keep-rulepacks` 保留）；重复导入同 id 替换旧版本目录（旧结果不继承）。

## 16. review 签核、gate 阶段策略、规则分享与全局配置（P3 增补）

### 16.1 review 人工签核（落地 PRD §6.4 第 3 条）

- `supervision signoff <rule> [--glob "**/*"] --reason <text> [--owner X] [--expires YYYY-MM-DD] [--project P]`：写入 `~/.supervision/projects/<id>/signoffs.json`（同 rule+glob 覆盖），记录 `signed_at` 与签核时快照 `manifest_hash`；`--expires` 可选（到期自动失效）。`supervision signoffs [--expired] [--json]` 为签核台账（生效（长期/剩余 N 天）/ 已过期 / 无效）。
- 报告：`check` 时有效的签核会命中 `severity=review` 的 `fail` Finding（按 rule_id + glob 匹配 file），在该 Finding 上附加 additive 字段 `"signed": true` 与 `"signoff": {owner, reason, signed_at, expires}`；`summary` 结构不变（`review` 计数照旧）；`report.md` 标注「已签核 · owner · reason」，CLI 摘要标 `REVIEW/SIGNED`。
- gate 策略：`config.toml` 的 `[gate] require_review = true | false | ["release","export"]`（布尔=所有阶段；列表=指定阶段），或单次强制 `supervision gate --require-review`（HTTP：`/gate?require_review=1`）。启用且存在未签核 review 项 → 拒绝，`reasons` 含 `{"code":"unsigned_review"}`，`payload.unsigned_reviews[]` 列出未签核项（rule_id/file/line/message/fix），`payload.review_required=true`。默认（未配置）保持不阻断。
- 与豁免的关系：被 waive 的 review 项从 `findings` 移除（进入 `waived`），不计入未签核。

### 16.2 规则包分享目录与来源校验

- `supervision keygen [--force]`：生成 HMAC-SHA256 签名密钥 `~/.supervision/signing.key`（0600，64 位 hex；也可用环境变量 `SUPERVISION_SIGNING_KEY` 覆盖）。
- `supervision rulepack share <id> [--dir D]`：把已安装规则包确定性导出到分享目录（默认 `~/.supervision/shared`，或 `--dir`），在 `<D>/index.json` 登记条目：`{id, version, name, description, file, hash(zip 的 sha256), pack_hash(内容哈希), verified, rule_count, trusted_scripts, shared_at, signature?, key_id?, sig_alg?}`。有签名密钥时 `signature = HMAC-SHA256(key, {"id","version","hash"})`、`key_id = sha256(key)[:8]`。
- `supervision rulepack browse [--dir D]`：列出分享目录条目（id/version/规则数/签名 key_id/哈希）。
- `supervision rulepack pull <id> [--dir D] [--trust-script]`：
  1. 取 id 匹配的条目（版本最大者），`file` 必须是分享目录内相对路径；
  2. **完整性校验**：zip 实际 sha256 必须等于索引 `hash`，否则拒绝（篡改/损坏）；
  3. **签名校验**：条目带 `signature` 且本地有密钥 → 重算 HMAC（`compare_digest`）并核对 `key_id`，不符则拒绝（来源不可信）；本地无密钥 → 跳过签名但输出警告；条目未签名 → 仅完整性校验并输出警告；
  4. 随后照常走 `import_rulepack`（schema 校验 + fixtures 试跑 + 脚本信任确认）。
- 结果 `signature` 取值：`verified / skipped_no_key / unsigned`（`--json` 输出）。

### 16.3 全局配置 `config.toml` 与可视编辑

- 解析器：`[section]`（支持 `a.b` 嵌套）+ `key = value`（引号字符串 / true|false / 数字 / `[..]` 数组 / 未加引号原样）；`config.py::parse_toml_text` 逐行校验并给出行号错误（`第 N 行…`）。
- 键位：
  - `[llm]`：`enabled`（默认 false）、`protocol`（openai|anthropic）、`base_url`、`api_key`、`model`、`timeout_sec`、`max_input_chars`、`max_calls`（见 §3.3）；
  - `[server]`：`port`（`serve` 默认端口 9211）；
  - `[gate]`：`require_review`（见 §16.1）；
  - `[notify]`：保留；通知仅 macOS `osascript`。
- CLI：`supervision config [--json]` 显示路径 / 是否存 / 原文 / 解析结果（不存在时打印示例模板 `EXAMPLE_CONFIG_TOML`）。
- GUI：状态页 `/` 底部「全局配置」——`GET /api/v1/config`（返回 path/exists/text/parsed/errors/example）；`POST /api/v1/config {text}` 语法校验（带行号 400）后原子写入 `config.toml`。

### 16.4 性能与基准（PRD §8）

- 快照层：`snapshot.py` 单次 `os.scandir` 遍历（跳过软链、目录剪枝）产出 `DirEntry`（stat 由入口缓存），ignore 模式预编译为 `Ignorer`（字面量集合 + 段通配正则 + 路径 glob 正则）。
- `build_snapshot_with_cache(root, ignores, stat_cache)`：`(size, mtime_ns)` 未变的文件复用上次 sha256；`CheckContext.read_bytes` 缓存已读文件（≤1 MB）并对快照内受信任文件走免 resolve 快速路径。
- watch 增量：watcher 复用检测到的 stat 签名作为检查前签名（避免重复遍历），并向 `run_check` 传入 `previous`（规则缓存）与 `stat_cache`（文件哈希缓存）。
- 基准：`python scripts/bench.py [--files 10000] [--json]`（`tests/test_perf.py` 同源）。10,000 文件实测（Apple arm64，2026-12-28）：首次快照 **0.27s**（<5s）、builtin 规则 p95 **0.032s**（<1s）、watch 增量（改 1 文件：签名+快照+2 条受影响规则+报告）**0.254s**（<0.5s），其余 6 条规则复用。

## 17. 本地深化（P4 增补）

### 17.1 并发与快照缓存

- **跨进程项目锁**：`~/.supervision/projects/<id>/.lock`（POSIX `flock` / Windows `msvcrt`）。`check`（`perform_check`）、watcher 的增量检查、`gate` 写入路径都在锁内；等待超时（check 30s / watcher 5s）→ `ConfigError`（watcher 本轮跳过，下一轮重试）。CLI / watch / serve 并发安全。
- **快照 stat 缓存持久化**：`~/.supervision/projects/<id>/filecache.json`（`{relpath: [size, mtime_ns, sha256]}`）。`perform_check` 成功后写入；下次 check / `gate` 用 `build_snapshot_with_cache` 对 `(size, mtime_ns)` 未变的文件复用 sha256（不重读内容）。语义与 watch 的内存缓存一致：同尺寸同 mtime 的内容改写不会触发重哈希（与 watch 同一权衡；编辑会更新 mtime）。
- **报告保留策略**：`config.toml [storage] keep_reports`（默认 200，最小 5）；`run_check` 写报告后裁剪最旧的 json+md。报告文件名改为微秒级单调时间戳（`YYYYMMDDTHHMMSS.ffffffZ`），裁剪后不会复用旧名。

### 17.2 SSE 实时与 `serve --watch`

- `serve --watch [--interval 2] [--debounce 2] [--no-notify]`：单个进程 = HTTP 服务 + 内嵌 `WatcherService`（对全部登记项目做初始检查并持续增量监听）。
- `GET /api/v1/events`（`text/event-stream`）：每次检查完成推送
  `event: update` + `data: {"type":"check","project":"<id>","reason":"initial|change","status":"red|yellow|green","stats":{"rules_total":N,"rules_executed":X,"rules_reused":Y,"skipped":0},"time":"ISO"}`；
  空闲每 15s 发送 `: ping`。
- 通过 `POST /api/v1/projects` 新登记的项目会自动加入监听；`DELETE` 会移除监听。
- 首页 `GET /api/v1/health` 增 `watch: bool`；GUI 检测到 `watch=true` 时连接 EventSource 自动刷新（并在刷新时保留打开的报表面板/历史选择/门禁结果/配置编辑草稿）。

### 17.3 常驻服务 `daemon`

- `supervision daemon install [--port] [--print] [--no-load] [--file PATH]`：生成并（默认）加载 `python -m supervision serve --watch --port N` 的用户服务。
  - macOS：`~/Library/LaunchAgents/com.supervision.serve.plist`（`RunAtLoad` + `KeepAlive`，日志 `~/.supervision/logs/serve*.log`；`launchctl bootout` + `bootstrap gui/<uid>`）。
  - Linux：`~/.config/systemd/user/supervision.service`（`Restart=always`；`systemctl --user daemon-reload && enable --now`）。
  - 其它平台：`ConfigError`。`--print` 只输出文件文本；`--file` 写指定路径且不加载。
- `daemon uninstall [--no-unload] [--file]`、`daemon status [--port] [--json]`（安装文件是否存在 + `GET /api/v1/health` 探测）。

### 17.4 治理视图 `insights` 与独立 HTML 评审卡

- `supervision insights [--json]` / `GET /api/v1/insights`，`insights/v0`：
  `{schema, generated_at, projects:[{id,name,path,status,latest,history:[{name,generated_at,status,block,warn,review,waived,error}(最近 60 份)],top_rules:[{rule_id,count}],waivers:[…ledger…],signoffs:[…],llm_usage:{calls,prompt_tokens,completion_tokens,by_model}}], top_rules:[Top 10], expiring_waivers:[≤14 天或已过期], expiring_signoffs:[…], llm_usage:{合计}}`。
- GUI `/insights`：项目历史状态条（红/黄/绿）、高频规则、到期台账（豁免/签核）、全局高频规则、LLM 用量。
- 独立评审卡：`render_report_html(report)` → 自包含 HTML（内联 CSS、可打印、所有文本 HTML 转义）；`GET /api/v1/projects/<id>/report.html[?ts=]`；`supervision report --html [--out PATH]`（默认写到报告同目录 `.html`）；首页报告面板提供「导出 HTML」链接。
- **LLM 用量**：`~/.supervision/projects/<id>/llm-usage.json` 累计 `{calls, prompt_tokens, completion_tokens, by_model{model:{...}}, updated_at}`；仅真实调用计入（缓存命中不计）；OpenAI 读 `usage.prompt_tokens/completion_tokens`，Anthropic 读 `usage.input_tokens/output_tokens`。

### 17.5 流程集成

- `supervision hooks install [--project P] [--hook pre-push|pre-commit] [--stage pack]`：在 `.git/hooks/<hook>` 追加标记块（`# >>> supervision gate hook >>>` …），执行 `gate --verify-only --stage <stage> --format text --project <root>`，非 0 阻止推送/提交；保留既有钩子内容；重复安装替换块。`hooks uninstall` 移除块（若文件仅剩 shebang 则删除）。要求 `.git` 目录；钩子块纯 ASCII（避免 shell/locale 编码问题）。
- `supervision quickstart [path] [--rulepacks a,b] [--examples] [--no-check] [--json]`：`init`（缺失时）→（`--examples` 导入 4 个示例包并挂载 `art.pixel-basics,common.anti-patterns`）→ `add` → 首次 `check` → 输出下一步（`serve --open` / `watch` / `gate` / `mcp-config`）；幂等。
- `supervision ci-template [--out PATH]`：GitHub Actions 工作流模板（setup-python → `pip install .` → 导入示例规则包 → `add .` → `check --json` → `gate --stage pack` → 上传报告 artifact）。

### 17.6 浏览器实测与截图

- `tests/test_gui_browser.py`：① 对 4 个页面的 `<script>` 做 `node --check` 静态语法校验；② Playwright（优先本机 Chrome `channel="chrome"`，无则回退内置 Chromium，缺失则 skip）真实浏览器走查：表单登记项目 → SSE 自动检查变红 → 重新检查 → 报告 Markdown 渲染/历史下拉/导出 HTML → 门禁验证 → 表单加豁免 → 项目配置编辑器落盘 → 全局配置保存 → 规则包建包/试跑/安装 → 方法论导入 + apply → `/insights`；全程断言无未捕获 JS 错误与浏览器控制台错误。
- 截图（由该用例真实产出，`SUPERVISION_SHOT_DIR=docs/screenshots`）：`docs/screenshots/{home,rulepacks,methodologies,insights}.png`。

## 18. 多策略 · 多监理 · 多项目（P5 增补）

> 面向单人本地使用：不引入账号/团队，把「多项目 × 多策略 × 多监理」做到位。

### 18.1 策略 `strategy/v0`

存于 `~/.supervision/strategies/<id>.json`，可复用到任意多个项目：

```json
{
  "schema": "strategy/v0",
  "id": "art-strict",
  "name": "美术严格监理",
  "description": "...",
  "rulepacks": ["art.pixel-basics", "art.export-budget"],
  "severity_overrides": { "art.png.max_size": "block" },
  "gate": { "require_review": false }
}
```

- `rulepacks`（必填非空）：该通道要跑的规则包集合；`severity_overrides`：按规则 id 升降级（`block|warn|review`），**安全降级仍生效**（`llm` 规则 / 未验证包上的 `block` 仍降为 `warn`），并计入增量缓存签名（改覆盖即重算）；`gate.require_review`：`bool` 或阶段列表，与 `config.toml [gate].require_review` 取并（任一要求即要求）。
- CLI：`strategy set <id> [--name] [--description] [--rulepacks a,b] [--override rule=sev]... [--require-review all|none|release,export] [--file spec.json] [--json]`（更新时未传字段保留）、`strategy list/show <id>/remove <id>`。示例：`examples/strategies/art-strict.json`。

### 18.2 多监理通道（lanes）

- 项目可同时拥有多条通道：`default`（项目挂载的 `rulepacks`，兼容既有行为）+ 每个挂上的策略 id 一条通道。挂载来源：注册表 `projects.json` 的 `strategies[]`（`supervision use <策略>... --project P` / `unuse`）∪ 项目 `.supervision/project.json` 的 `strategies[]`（GUI 项目配置编辑器可改）。`check --rulepacks` 只覆盖 `default` 通道。
- 每条通道独立：`report.json`（顶层附加 `lane` 字段）、`report.md`（「监理通道」行）、历史、`state.json`、`stamp.json`（通过戳按通道分别签发/校验）。
  - `default`：沿用项目根 `state.json` / `stamp.json` / `reports/`；
  - 策略通道：`~/.supervision/projects/<id>/lanes/<strategy-id>/{state.json,stamp.json,reports/}`。
  - 共享（项目级）：`filecache.json`、`waivers.json`、`signoffs.json`、`llm-cache.json`、`llm-usage.json`、配置与快照。
- `supervision check [--lane default|<策略>] [--json]`：默认跑全部通道。单通道时 `--json` 输出该通道 `report/v0`（含 `lane`）；多通道时输出 `{"schema":"multi-report/v0","project":...,"lanes":{lane: report,...}}`；退出码取所有通道最差（3 内部错误 > 1 block > 0）。`--no-snapshot` 同前。
- `supervision gate [--lane ...] [--stage ...] [--format json] [--verify-only]`：单通道输出原 payload（含 `lane`）；多通道聚合 `{"ok","multi_lane":true,"lanes":{lane: payload},"reasons":[{lane,...failed}]}`，全部通道通过才 `ok`；`--lane` 只验指定通道并按需更新该通道通过戳。
- `supervision report [--lane] [--html]`：指定通道的报告；缺省优先 `default`，仅有一个有报告的通道时自动用它。
- 监听/看板/洞察：watcher 对每个项目跑全部通道（共享一次快照与 stat 缓存；每通道独立规则缓存），日志在多通道时追加 `· lanes: default=yellow, art-strict=red`，SSE 事件带 `"lanes": {lane: status}`；用 `use/attach` 动态挂策略后下一次检查即生效（watcher 每次检查前刷新注册表条目）。`/api/v1/projects` 每行带 `lanes[]`（lane/status/summary/generated_at）与 `strategies[]`，主行字段取最差通道；`/report`、`/report.md`、`/report.html`、`/reports`、`/gate` 支持 `?lane=`，`POST /check` 支持 `{"lane": ...}`（多通道时返回 `lanes` 结构）；`/api/v1/insights` 每项目带 `lanes[]`；GUI 卡片显示通道色块芯片，报告面板可选通道与历史，新增 `/strategies` 策略管理页（列表/编辑/删除，API：`GET/POST /api/v1/strategies`、`DELETE /api/v1/strategies/<id>`、`POST /api/v1/projects/<id>/strategies {add,remove}`）。
- 策略被删除但项目仍挂着：该项目的检查/门禁报 `ConfigError`（策略不存在或已损坏），按提示 `strategy set` 重建或 `unuse`。

### 18.3 多项目批量

- `supervision check --all [--json] [--no-snapshot]`：对所有已登记项目依次跑全部通道；文本按 `== 项目 <id> ==` 分组；`--json` 输出 `{"projects": {id: report|multi-report|{"error": ...}}}`；退出码取最差（任一内部错误 3 / 任一 block 1 / 任一配置错误 2 / 否则 0）。
- `supervision gate --all [--stage] [--verify-only] [--format json]`：逐项目逐通道校验，`{"ok","all":true,"stage","projects":{id: payload}}`，全部通过才 exit 0。

## 19. 方法论模板绑定：多对多 + 配置即加载（P6 增补）

> 模型：**模板（方法论模板 / 策略） ↔ 项目 是多对多**。一个模板可绑定任意多个项目；一个项目可同时绑定任意多个模板/策略。采用**配置即加载**：在项目配置里声明绑定，检查时自动加载，不复制规则、不手抄规则包 id。

### 19.1 绑定关系（多对多）

- 项目侧配置二选一或并用（合并去重）：注册表 `projects.json` 条目的 `methodologies: [模板id...]`（CLI `supervision methodology use <id>... --project P` / `unuse`）∪ 项目 `.supervision/project.json` 的 `"methodologies": [...]`（GUI 项目配置编辑器可改）。同一机制下 `strategies` 已有同样语义。
- 矩阵查询：`supervision methodology matrix [--json]`（`{projects: {pid: [tid]}, templates: {tid: [pid]}}`）；`methodology list` 增加 PROJECTS 列、`show <id>` 显示「绑定项目」；`methodology remove <id>` 输出 `bound_projects` 并提醒仍绑定的项目（下次检查报「方法论模板未导入」）。
- 网页：`/methodologies` 页每行新增「挂到项目（配置即加载）」——下拉选项目 + 绑定按钮 + 已绑项目芯片（✕ 解绑）；首页项目卡片 meta 显示「模板：…」。API：`POST /api/v1/projects/<id>/methodologies {add:[...], remove:[...]}`；`GET /api/v1/methodologies` 每项带 `projects[]`；`GET /api/v1/projects` 每行带 `methodologies[]`。

### 19.2 配置即加载的语义

- 绑定模板 = 自动新增一条**监理通道**（lane id = 模板 id，`lanes/<模板id>/` 独立 state/stamp/reports）；通道内加载该模板的**全部**已安装规则包（生成包 `<id>.gates` + 不限量规则文件包），并**自动把模板程序（`programs[]`）的命令白名单**并入该通道生效的 `commands.allow`（不改写项目文件）。
- 冲突与约束：模板 id 不得与已绑策略 id 重名（`通道 id 冲突`）；模板没有任何可执行规则包（仅审计清单）时绑定会报错并提示 `--with-llm-review` 或附带规则文件；未导入/损坏的模板 → `方法论模板未导入：<id>`。
- 程序脚本物料：`methodology apply <id> --project P` 仍负责把程序脚本（仅缺失时）拷入项目、写入审计清单；**若模板已绑定**（`bound_template: true`），apply 不再把其规则包重复挂到 `default` 通道（避免重复检查），只做脚本/白名单/清单写入；未绑定的项目 apply 行为不变（挂载 `rulepacks` + 写 `commands.allow`，兼容旧流程）。
- watcher / SSE / insights / gate / report 天然覆盖模板通道（与 `default`、策略通道同构）；`use` 后下一轮 watcher 检查生效。
- 验收：`tests/test_template_bindings.py`（配置即加载 + 程序白名单自动放行并真正执行；模板↔项目多对多矩阵与双通道/单通道检查；通道 id 冲突；移除带绑定模板提示与报错；绑定 API 与页面元素）；`tests/test_gui_browser.py` 增加网页绑定模板步骤。

## 22. 规则复用（ref）与组合规则包（2026-12-30 增补；「策略」并入规则包）

概念模型：**方法论 → 规则 → 规则包 → 项目**。规则是最小单元、可被任意规则包编入；规则包是唯一绑定单位（可绑多个，同一条规则命中多个包时按最严级别保留一条、不重复跑）；方法论只是导入来源（产出规则 + 自动打包成一个规则包）。

### 22.1 规则引用 `ref`

`rulepack.json` 的 `rules[]` 条目除完整规则外，也允许写成引用：

```json
{ "ref": "art.png.max_size", "severity": "block" }
```

- `ref` = 任一已安装规则包里**内联定义**的规则 id（`id` 全库唯一）；可选 `severity` 覆盖该规则在本包里的默认级别。
- 解析时机：`resolve_project_packs()` 执行检查前把 `ref` 展开为来源规则的完整定义（拷贝），并挂 `_src = {pack, dir, verified, trusted_scripts, targets}` —— 执行时按**来源包**的已验证/脚本信任/资源目录跑（组合包本身不复制脚本/规则定义）。
- 校验与展示：`GET /api/v1/rulepacks/<id>` 返回展开后的 `manifest.rules`（`_src` 仅保留 `{pack, verified}`）；引用不存在的规则 → 组合时报 `找不到规则`，检查时报 `ConfigError`（来源包被删）。
- 删除保护：`remove_pack` / `DELETE /api/v1/rulepacks/<id>` 发现别的规则包 `ref` 了它的规则 → 409/`PackError` 并点名那些组合包。

### 22.2 组合规则包

- 入口：`rulepack.compose_rulepack(home, name, description, rules=[{ref, severity?}], require_review, pack_id?)`；HTTP `POST /api/v1/rulepacks/compose`；MCP `supervision_compose_rulepack`；网页「监理库 → ＋ 组合规则包」。
- 产出：安装目录 `rulepacks/<combo-id>@1.0.0/rulepack.json`（`author: "compose"`，`rules` 全是 `{ref}` 条目，`gate.require_review` 可选），index 标 `composed: true`、`verified: true`。
- 行为等价性：组合包绑到项目后并入 `default` 通道；`severity` 覆盖生效；`gate.require_review` 由 `resolve_lanes()` 汇入 default 通道的 gate 策略（布尔或阶段数组）。
- 跨包同规则去重：`resolve_project_packs()` 对同 id 规则取最严级别（block > review > warn）保留一条。

### 22.3 旧「策略」迁移

`strategies.migrate_strategies_to_rulepacks(home)`（幂等）：每条 strategy → 一个组合规则包（id 同名；规则来自其 `rulepacks` 的全部内联规则 + `severity_overrides` 写成 `severity` + `gate.require_review` 保留）→ 项目 `strategies[]` 改绑 `rulepacks[]`（并同步 `.supervision/project.json`），旧策略 lane 目录 `lanes/<sid>` 归档到 `lanes-archive/<sid>`，策略文件移到 `strategies-migrated/` 备份后不再列出。`strategy/*` CLI/API 仅兼容保留，UI 已移除。

### 22.4 通用级 / 项目级（归属与隔离）

- 规则包（`rulepack.json`）与方法论（`methodology.json`）都可写 `scope: "generic" | "project"` + `project: "<项目 id>"`；缺省为通用级（只写 `project` 也按项目级）；`scope: "project"` 缺 `project` 导入报错。
- **项目级只属于那个项目**：`attach_rulepack` / `attach_methodology` / `add_project(rulepacks=...)` / `POST /api/v1/projects/<id>/{rulepacks,methodologies}` 对其它项目报错（错误含「项目级」并点名归属项目）；`resolve_project_packs(pack_ids, home, project_id=)` 在每次检查前兜底——手工改配置也跑不起来；`methodology apply` 到别的项目同样被拒。
- **组合规则包继承**：引用项目级规则 → 组合包自动带上该项目的 `scope/project`（只能绑那个项目）；同时引用多个项目的项目级规则 → `PackError`。方法论生成的规则包（`author: methodology:<id>`）继承方法论归属。
- 接口：`GET /api/v1/rulepacks` 每项、`GET /api/v1/rulepacks/<id>` 的 `pack`、`GET /api/v1/methodologies` 每项与详情都带 `scope` / `project`（规则包列表另带 `project_name`）。监理库按「通用级 / 项目级」分段 + 徽标；项目页「绑定检查内容」与登记页不列出其它项目的项目级内容；组合弹窗对项目级来源包标归属并提示组合包随之归该项目。

### 22.5 存量基线（baseline：只减不增）

- 数据：`~/.supervision/projects/<id>/baseline.json`（`{schema:"baseline/v0", entries:[{rule_id, file, count}]}`，按「规则 + 文件」计数）。
- 匹配：`engine.run_check` 在豁免之后应用——失败（非 advisory）Finding 命中基线条目且未超出计数 → 移入 `report.baselined[]`（每条带 `baseline: true`），`summary.baselined` 计数；不计入 block / warn / review / status，也不触发阻断；超出基线的（新增）照常报并拦截。
- 更新：`service.update_baseline(home, key, force=False)` 用各通道最近一份报告的失败 findings（含已基线内的）重建基线。**只减不增**：已有基线时，新条目比旧的多或计数扩大且 `force=False` → `ConfigError`（列出新增/扩大项）；修好的条目自然消失（收紧）；`force=True` 才能接受新增。
- 入口：CLI `supervision baseline show|update [--force]|clear [--project P]`；MCP `supervision_baseline {project, action, force?}`。
- 统计：`stats.json` 的 issues 集合仍含基线内条目（已发现的问题不会因为进基线而被算成「已解决」）；「当前问题」不计基线内。
- 界面：项目详情统计条显示「N 条基线内（存量）」，问题列表底部提示「另有 N 条在存量基线内」；日志写入 `journal`（kind `baseline`）。

### 22.6 项目重定位（relocate）

- `service.relocate_project(home, key, new_path)`：把登记的 path 改成新目录（只改 `projects.json`，不动项目文件）；新路径必须存在、且不能是别的已登记项目的目录；写 journal（kind `relocated`）。
- 入口：CLI `supervision relocate <project> <new_path>`；MCP `supervision_relocate_project {project, path}`。
- watcher 的 `_sync_projects` 发现项目 path 变化 → 换 root、清旧缓存并重做初始检查；`doctor` 对「项目目录不存在」的修复建议给出 relocate，并提示无对应登记的状态目录（孤儿）。
