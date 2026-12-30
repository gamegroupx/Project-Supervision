# 治理与维护机制（Governance）

本文件说明这个开源项目**怎么被一起维护**：谁负责什么、改动按什么标准审核、怎么合并、怎么发版。

## 角色

| 角色 | 职责 |
| --- | --- |
| **维护者 Maintainers** | 审核并合并 PR、把关发布（打 tag / Release / CHANGELOG）、裁定争议、维护本文件与行为准则。名单以 GitHub 仓库的协作者权限为准（可在 Issue 里 @ 维护者） |
| **贡献者 Contributors** | 提 Issue、提交规则包 / 方法论 / 代码 / 文档的 PR；任何人（包括用 AI 助手代写的贡献）都要走同一套审核 |
| **使用者 Users** | 提交 bug 报告、规则包 / 方法论提案与反馈 |

想让项目变好但没有合并权限：直接提 PR 或 Issue 即可；活跃贡献者可被邀请成为维护者。

## 决策与审核

- **小改动**（bug 修复、文档、示例、单个规则包）：PR + CI 全绿 + 至少 1 位维护者 Approve 即可合并（lazy consensus，无异议即通过）。
- **大改动**（Rulepack schema / 报告与门禁协议 / 核心架构 / 钩子协议 / 新方法论）：先开 Issue 讨论，达成一致后再提 PR；需至少 1 位维护者 Approve 并在 PR 描述里链接讨论结论。
- **破坏性改动**：必须说明迁移路径，并按 semver 升 **主版本**（见「版本号」）。

### 审核标准（维护者怎么判）

| 维度 | 要求 |
| --- | --- |
| 正确性 | 改动有测试或可验证方式；不破坏已有协议（Rulepack v0 / finding / report / stamp / gate 退出码） |
| 门禁 | CI 全绿（三平台测试矩阵 + 示例校验 + 仓库卫生 + Skill 入口一致） |
| 规则包 / 方法论 | 带 **fixtures**（good 过 / bad 拦）；写清**层级**（通用级 / 项目级）与适用对象（进仓库的示例必须显式 `scope: "generic"`）；版本号按 semver 升；门禁写「怎么查 / 怎么改」；重新生成 `docs/rules-catalog.md` |
| 通用性 | 进仓库的规则包 / 方法论必须**不含任何具体项目 / 业务 / 私人信息**；项目专属检查标 `scope: "project"`，不作为通用示例 |
| 依赖约束 | 运行期只用 Python 标准库（`dependencies = []` 不新增） |
| 文档一致 | 行为改动同批更新文档与 `skills/supervision/SKILL.md`（4 个 Agent 入口一致） |
| 可维护性 | 小而聚焦、命名清晰、不过度设计；不引入无必要的抽象 |
| 安全与隐私 | 无绝对用户路径、密钥、个人数据；不提交真实项目产物 |

### 合并条件（全部满足才合并）

1. CI 全绿；
2. 至少 1 位维护者 Approve，无未解决的审核讨论；
3. PR 模板清单已勾（测试 / 文档 / 版本号 / 层级 / 无隐私信息）；
4. 版本策略正确（见下）。

## 版本号

- **主程序（`project-supervision`）**：semver `MAJOR.MINOR.PATCH`（见 `pyproject.toml`）；对应 git tag `vX.Y.Z`。
- **规则包 / 方法论**：各自独立 semver（`rulepack.json` / `methodology.json` 的 `version`）。规则、门禁、红线一旦变化必须升版本——旧检查结果不继承到新版本。
- **Rulepack schema**：`rulepack/v0` 是冻结协议；字段增量兼容时补规范文档，不兼容变更升 `v1` 并写迁移说明。

## 发版流程（Release）

1. 更新 `CHANGELOG.md`（新增 / 变更 / 修复 / 弃用），确认主程序与内置方法论版本号。
2. 打 tag：`vX.Y.Z` 并推送。
3. GitHub Release 由 `.github/workflows/release.yml` 自动创建：附 **`supervision-methodology-packs-vX.Y.Z.zip`**（`steel-frame` + 游戏方法论 v2 + `export-kit` + `rpg-design` 指导 + 示例规则包），供不克隆仓库的人**下载 zip → 监理库拖入导入**。
4. 源码（规则包 / 方法论 / 脚本）始终以 **Git 仓库为准**：可 diff、可审阅、可提 PR；Release 只是随 tag 的打包快照。

## 内置内容的质量门

以下检查每次 PR 都自动跑（`.github/workflows/ci.yml`）：

- **三平台测试矩阵**：ubuntu 3.10 / 3.11 / 3.12 + macos 3.11 + windows 3.11，`pytest -q -m "not slow"`。
- **示例验收**：`scripts/check_examples.py`——全部自带规则包 fixtures 试跑通过、方法可解析；自带清单显式 `"scope": "generic"` 且无 `project` 字段；规则 id 全局唯一、每条规则有标题 / 消息 / 修复建议（提示词规则有 `check.prompt`）。
- **通用规则目录同步**：`scripts/gen_rules_catalog.py --check`——[docs/rules-catalog.md](docs/rules-catalog.md) 与仓库清单一致（改规则 / 方法论后必须重新生成）。
- **仓库卫生**：`scripts/check_repo_hygiene.py`——禁止把本机用户目录的绝对路径（macOS / Linux 用户主目录、Windows 盘符用户目录）、私钥 / 云密钥、系统临时目录路径写进仓库。
- **Skill 入口一致**：`scripts/sync_agent_skills.py --check`——4 个 Agent Skill 入口与 `skills/supervision/SKILL.md` 同字节。
- **CLI 冒烟**：`python -m supervision --version`。

## 行为准则与安全

- 参与者遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)；违规由维护者处理（警告 / 移出讨论）。
- 安全漏洞按 [SECURITY.md](SECURITY.md) 私下报告，修复后再公开披露。
- 本文件的修改走普通 PR，需维护者 Approve。
