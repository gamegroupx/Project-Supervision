# 变更记录（Changelog）

本文件记录 Project Supervision 的显著变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] — 2026-12-30

首个公开版本。

### 新增

- **本地监理工作台**：localhost 网页看板（我的项目 / 项目详情 / 登记新项目 / 监理库 / 设置）+ CLI `supervision` + MCP（31 个工具）+ Agent Skill（4 个入口）。
- **自动监理**：Agent 钩子（写后自动检查、拦截回传、拦不完不让停；支持 Qoder CN / Claude Code / WorkBuddy / CodeBuddy / Trae / Codex）· 看板盯文件 · MCP 状态自动补检。
- **规则即数据**：Rulepack v0 规范 + 11 个内置原子 + `command` / `script` / `llm` 规则；fixtures 自证（verified / unverified）。
- **概念模型**：方法论 → 规则 → 规则包 → 项目；组合规则包（`ref` 规则复用 + 调严 + 要求发布前验收本人确认）；规则包 / 方法论分**通用级 / 项目级**（项目级只属于所属项目，跨项目绑定 / 引用会被拒）。
- **方法论导入**：Skill 目录 / `methodology.json` / Markdown 表格 / `scripts/` 程序 / 规则文件 → 生成规则包 + 审计清单；`methodology apply` 复制检查程序并加白名单。
- **发布前验收（gate）**：通过戳（stamp）+ 快照一致性 + block 清零校验；pre-push 钩子与 CI 模板。
- **存量基线（只减不增）**：`baseline show/update/clear`（MCP `supervision_baseline`）——旧问题记入基线后不阻断、新增照常拦截；扩大要 `--force`。
- **项目重定位 / 诊断**：`relocate`（MCP `supervision_relocate_project`）把搬走的项目重新定位；`doctor` 提示孤儿状态目录。
- **看板**：项目详情「趋势与规则排行」「上次验收结果」；洞察页纳入顶栏导航。
- **按需喂给 Agent（可选）**：`supervision brief` / MCP `supervision_brief`（一页项目简报）；MCP resources（规则包/方法论/项目简报）与 prompt `project-review`——拉取式，不自动注入上下文。
- **外部 linter 接入**：`command` 规则新增 `parse: "sarif"`（eslint / semgrep / ruff 等的 SARIF 输出直接变 findings）。
- **规则包里的提示词规则**：`kind: "prompt"`——写给 AI 的指引（不是检查，不阻断不进统计），需要跟 Agent 互动才写；按需出现在 brief / MCP 资源里。
- **指导型方法论（「怎么做」的指南，不是门禁）**：方法论新增 `topics` 主题词与按需取用——`supervision guide` / MCP `supervision_guidance`（按主题搜 / 按 id 取 / `--file` 单篇 / `--full` 全文）；自带示例 **`rpg-design`（RPG 游戏设计指南）**并随 demo 导入。配套可选底线规则包 **`rpg.design-baseline`**：只把最硬的 5 份设计文档（概念含核心循环 / 世界观 / 地图 / 角色 / 数值）列为提醒（warn，不拦发布）+ 1 条提示词规则（缺文档时对照指南补齐）。
- **自带通用方法论**：
  - `steel-frame` v1.0.0（通用软件工程 · 架构钢架 + 工程监理：9 条门禁 / 10 条红线 / 零依赖门禁程序，六段 CONFIG）；
  - `game-engineering-methodology` v2.0（通用游戏研发：26 条门禁 / 10 条红线 / 3 个零依赖脚本模板 / 踩坑复盘手册）；
  - `export-kit` 示例方法论与 5 个示例规则包（含 `rpg.design-baseline`）。
- **工程**：仅 Python 3.10+ 标准库；三平台 CI（ubuntu 3.10/3.11/3.12 + macos 3.11 + windows 3.11）；CI 门禁：测试矩阵 + 示例校验 + 仓库卫生 + Skill 入口一致。
