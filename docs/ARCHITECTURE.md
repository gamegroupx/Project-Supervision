# 架构说明（面向维护者与贡献者）

本文是 Project Supervision 的**技术地图**：模块分层、单次检查的执行流程、状态存储位置、扩展点对应修改位置、不可破坏的约定。

## 1. 总体结构

- 纯 Python 3.10+ **标准库**的本地应用（`dependencies = []`），不依赖 git / 数据库 / 服务器。
- **四种入口共享同一核心**：CLI（`cli.py`）· localhost HTTP + 内嵌页面（`server.py` + `pages.py`）· MCP stdio（`mcp_server.py`）· Agent 钩子（`agenthooks.py`，经 `_hook_launcher.py hook …` 调用 `agenthooks.run_hook_event`）。
- **只读被监理项目**：数据、报告、台账均位于 `~/.supervision/`（`SUPERVISION_HOME` 可改）；写入项目的仅有项目自身的 `.supervision/project.json`（登记 / init / apply）与可选的 Agent 钩子配置。

## 2. 模块地图

| 层 | 文件 | 职责 |
| --- | --- | --- |
| 入口 | `cli.py` · `server.py` · `mcp_server.py` · `_hook_launcher.py` | 参数/路由/工具定义；把请求转给下面的核心 |
| 页面 | `pages.py` | 5 个 localhost 页面（内嵌 HTML/CSS/JS，原生 JS，无外部资源） |
| 触发 / 自动 | `agenthooks.py` · `autocheck.py` · `watcher.py` · `daemon.py` | Agent 钩子（写后 / 停止前 / 会话开始）· 状态自动补检 · 文件监听 · 常驻服务 |
| 编排 | `service.py` · `strategies.py` | `perform_checks`（加锁、全通道、写统计/日志）· `resolve_lanes`（default + 方法论通道）· 绑定/解绑/登记 |
| 执行 | `engine.py` · `exec_rules.py` · `checks/` · `llm.py` | `run_check`：规则分派（builtin / command / script / llm）；`checks/__init__.py` 的 `REGISTRY` 注册 11 个内置原子 |
| 规则包 | `rulepack.py` | 清单校验（schema + fixtures 试跑）· 安装/导出 · `ref` 展开与组合规则包 · 通用级/项目级 scope |
| 方法论 | `methodology.py` | 解析（manifest / SKILL.md / Markdown 表格 / scripts）并生成规则包与清单 · `apply` 拷贝检查程序 · 模板 ↔ 项目绑定 |
| 治理 | `gate.py` · `state.py` · `insights.py` · `sharing.py` · `approvals.py` | 发布前验收（stamp/snapshot/waiver/signoff）· 状态文件与日志/统计/台账 · 跨项目洞察 · 分享包 HMAC 签名 · 写操作面板审批队列（`approvals.json`） |
| 支撑 | `snapshot.py` · `globs.py` · `png.py` · `jsonschema_mini.py` · `reports.py` | 文件快照（path→sha256，不依赖 git）· glob 匹配 · PNG 解码 · 迷你 JSON Schema · `report.json` / `report.md` 渲染 |
| 配置 / 环境 | `config.py` · `envcheck.py` · `doctor.py` · `workflow.py` · `scaffold.py` · `demo.py` | `project.json` / `projects.json` / `config.toml` · 检查程序的运行环境检测 · 诊断 · 自动探测 · 真值表脚手架 · 示例工作区 |

## 3. 单次检查的执行流程

```
触发（手动 / 钩子 / 盯文件 / MCP 状态补检）
  → service.perform_checks（project_lock 串行；set_checking 标记「正在检查」）
    → strategies.resolve_lanes(entry + project.json)
         default 通道：直接绑定的规则包
         方法论通道：每个绑定的方法论模板 → 它生成的规则包（独立 lane）
    → rulepack.resolve_project_packs（未安装 / 项目级归属校验 / ref 展开 / 同 id 规则取最严去重）
    → engine.run_check：snapshot 快照（增量 cache）+ rulecache（跨进程规则缓存，签名没变直接复用）→ 逐条规则执行 → findings
         builtin（内置原子）| command（白名单 + cwd=项目根 + 超时）| script（包内脚本，需信任）| llm（仅建议）
         command / script 并发执行（最多 8 路，结果按规则顺序回填）；单条规则异常不拖垮整次检查
    → report.json / report.md（~/.supervision/projects/<id>/reports/）→ state.json（manifest_hash + snapshot）
  → 反馈：journal.jsonl / stats.json / checklog.json（自动检查只在变化或异常时记日志）/ live 面板
  → gate（发布前验收）：stamp.json + 最新 report + 快照是否最新 + 未豁免 block + 未签核 review → ok / 拒绝
```

## 4. 状态目录 `~/.supervision/`

```
config.toml                 # 全局：LLM、端口、gate.require_review（可缺省）
approvals.json              # 写操作审批队列（MCP 写操作待用户在面板确认；只存参数指纹 + 摘要）
projects.json               # 项目登记表（id / name / path / rulepacks / methodologies / strategies / paused）
rulepacks/<id>@<ver>/       # 已安装规则包（rulepack.json + fixtures/ + 脚本）
rulepacks/index.json        # 索引（verified / hash / dir …）
methodologies/<id>@<ver>/   # 已导入方法论模板（methodology.json / CHECKLIST.md / source/）
projects/<id>/              # 单个项目的平台状态：
  state.json / stamp.json   # 最近一次检查结论 / 通过戳（按通道）
  reports/                  # 历史报告（json + md，按数量裁剪）
  journal.jsonl             # 监理日志（事件流，分页读）
  stats.json                # 漏斗统计（检查次数 / 发现问题 / 已解决 / 验收）
  baseline.json             # 存量基线（旧问题允许存在、只减不增；基线内的不计入当前问题）
  checklog.json             # 自动检查日志去重状态（与上次记录的结果比较）
  autocheck.json            # 上次检查时的文件签名（判断「改过但没查」）
  checking.json             # 「正在检查」标记（>180s 视为陈旧）
  filecache.json            # 文件 stat 缓存
  rulecache.json            # 规则结果缓存（跨进程：签名没变的规则直接复用；lanes/<id>/ 下每通道一份）
  waivers.json / signoffs.json
```

所有 JSON 读取统一走 `read_json_lenient`（损坏文件改名为 `.corrupt-<ts>` 并降级处理，避免平台崩溃）。

## 5. 扩展点对应修改位置

| 扩展目标 | 修改位置 | 注意事项 |
| --- | --- | --- |
| **内置检查原子**（新 `check.type`） | `supervision/checks/<name>.py`：`run(ctx, params, files) -> [Issue]`；在 `checks/__init__.py` 的 `REGISTRY` 注册 | `docs/rulepack-spec.md` §4.3 补充参数表；`tests/test_atoms*.py` 补充用例；写入规则包并附 fixtures |
| **规则 kind**（builtin 之外的新执行方式） | `engine.KINDS_KNOWN` + `execute_rule` 分支 + 对应执行器 | schema / 规范文档 / 安全边界（信任、白名单、超时） |
| **Agent 钩子适配**（新 AI 工具） | `agenthooks.AGENTS` 增加条目（配置文件路径、事件名、匹配器） | `_cmd_sub` / `_cmd_targets_home` 兼容识别；`tests/test_auto_loop.py` |
| **MCP 工具** | `mcp_server.TOOL_DEFS` + `call_tool` 分支 | `docs/mcp.md` 工具表；`scripts/smoke_mcp.py`；`tests/test_mcp.py`（工具数量断言） |
| **HTTP 接口 / 页面** | `server.py` 路由 + `pages.py` 的 HTML/JS | `tests/test_gui_api.py`、`tests/test_server.py`、`tests/test_gui_browser.py`（真浏览器走查） |
| **规则包 / 方法论**（内容） | 纯数据，不改代码——见 [CONTRIBUTING.md](../CONTRIBUTING.md) | 附 fixtures；semver 版本号；显式 `scope`（自带示例为 `generic`）；运行 `python scripts/gen_rules_catalog.py` 重新生成 [docs/rules-catalog.md](rules-catalog.md) |
| **新层级 / 通道语义** | `rulepack.manifest_scope`、`service._assert_packs_usable`、`strategies.resolve_lanes` | 隔离测试位于 `tests/test_scope_guard.py` |

## 6. 约定与不变量（修改代码前必读）

- **运行期零第三方依赖**（`dependencies = []` 不新增）；测试用 `pytest`。
- **只读被监理项目**：状态只写 `~/.supervision/`；写项目仅 `.supervision/project.json` 与可选钩子配置。
- **协议冻结**：Rulepack v0 字段、finding、`report.json`、`stamp.json`、gate 退出码（0 通过 / 1 拒绝 / 2 用法配置错）——改协议先开 Issue 并升版本。
- **两份 schema 同步**：`schemas/rulepack.schema.json` 与 `supervision/schemas/rulepack.schema.json` 字节一致（有测试）。**4 个 Skill 入口同步**（`scripts/sync_agent_skills.py`）。
- **向前兼容**：未知字段保留不执行；未知 `kind` / `check.type` 记 error finding 而不崩。
- **安全边界**：HTTP 只绑回环（`127.0.0.1` / `localhost` / `::1`）＋ 写操作校验 Origin；`script` 需信任；`command` 走 `commands.allow` 白名单 + `shell=False` + 超时 + 输出截断；快照不读 `.env` 等敏感文件；密钥不落报告。
- **领域中立**：内置规则与页面不假设项目语言 / 类型；「项目专属」与「通用级」由 `scope` 声明并可被代码强制。
- **测试分层**：`tests/test_*.py` —— 原子 / 规则包协议 / 引擎 / CLI / API / MCP / 页面文案 / 浏览器走查 / 自动监理 / 作用域与隔离 / 仓库卫生。CI 门禁见 `GOVERNANCE.md`。

## 7. 已知技术债与演进方向

- **大文件**：`pages.py`（内嵌 HTML/CSS/JS）、`cli.py`、`server.py`、`mcp_server.py` 均为单文件；继续增大时可拆分（按页面 / 按路由表 / 按工具表），拆分必须保留现有测试。
- **状态无版本迁移**：`~/.supervision/` 的 JSON 没有 schema 字段与自动迁移；升级依赖读取兼容（`read_json_lenient` + `dict.get` 默认值）。
- **监理能力可扩展**（roadmap）：存量基线（只减不增的 baseline 计数）、按改动范围只检查相关文件、规则级历史趋势、洞察页与看板的趋势 / 规则命中排行展示。
- **看板**：已有项目漏斗 / 自动监理控制台 / 检查树 / 历史报告 / 分页日志 / 最近发布前验收；可继续增加趋势与规则命中排行。
