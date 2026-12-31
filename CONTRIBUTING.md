# 参与贡献

欢迎一切形式的贡献：bug 报告、文档修正、新规则包、新方法论、核心代码、体验建议。

## 快速开始（开发环境）

```bash
# 需要 Python 3.10+，运行期零第三方依赖
pip install -e . pytest
python -m pytest -q -m "not slow"     # 与 CI 同款（ubuntu 3.10/3.11/3.12 + macos + windows）
```

提交前请本地完整执行以下命令（与 PR 门禁一致）：

```bash
python -m pytest -q -m "not slow"           # 测试（含示例规则包 / 方法论校验、浏览器走查——缺 Playwright 自动 skip）
python scripts/check_repo_hygiene.py        # 仓库卫生：无本机绝对路径 / 密钥模式
python scripts/sync_agent_skills.py --check # 4 个 Agent Skill 入口一致
python scripts/check_examples.py            # 自带通用规则包 / 方法论验收（显式通用级 / 规则完整 / id 唯一 / fixtures）
python scripts/gen_rules_catalog.py --check # docs/rules-catalog.md 与仓库同步（改了自带规则记得重新生成）
```

## 贡献类型

> 如需把自己的方法论、脚本集或长文档接入平台（不一定贡献到本仓库），见 **[docs/authoring-methodology.md](docs/authoring-methodology.md)**。

### 1) 新规则包（`examples/rulepacks/<id>/` 或单独发布）

- `rulepack.json`：`schema: "rulepack/v0"`、`id`（小写点分）、`name`、`version`（semver）、`targets`、`rules`、**`fixtures`**（`fixtures/good` 必须 0 条 block fail、`fixtures/bad` 至少 1 条 fail）。
- 规则能用内置原子（`exists` / `naming` / `forbidden_regex` / `file_size` / `png_size` 等）实现时，不要写脚本；需要运行命令 / 脚本 / LLM 审阅时遵守 [docs/rulepack-spec.md](docs/rulepack-spec.md)（`command` 需白名单与超时；`script` 需信任；`llm` 只作 advisory）。
- **层级**：能跨项目复用的写通用级（**显式** `"scope": "generic"`，仓库自带示例必须显式写）；只适合某个项目自身的检查写 `"scope": "project", "project": "<项目 id>"`——**不要把项目专属规则包作为通用示例提交**（自带清单不能出现 `project` 字段）。
- **修改后重新生成目录**：`python scripts/gen_rules_catalog.py` 更新 [docs/rules-catalog.md](docs/rules-catalog.md)（CI 用 `--check` 校验同步）。
- 规则内容变化即升级 `version`（semver）；修改 schema 字段需同步 `schemas/rulepack.schema.json`、`supervision/schemas/rulepack.schema.json` 两份副本与规范文档。

### 2) 新方法论（`examples/methodologies/<id>/` 或 `docs/methodology/` 风格）

- 目录至少包含 `methodology.json`（`schema: "methodology/v0"`，字段含 `id` / `name` / `version` / `gates` / `redlines` / `programs` 等，见 [docs/rulepack-spec.md](docs/rulepack-spec.md)）或 `SKILL.md` + Markdown 表格（`G-*` 门禁、`R*` 红线）。
- 自带的检查程序放 `scripts/`（模板脚本把可改项放顶部 `CONFIG`；零依赖优先）；导入后会生成 `<id>.gates` 规则包 + 审计清单。
- **门禁 / 红线编号只写在列表或 `methodology.json` 里，不要写进带编号表头的 Markdown 表格**——否则会被门禁抽取器重复抓取（`docs/methodology/规则与脚本详解.md` 即按此写法）。
- 更新规则 / 门禁后升级 `version`；修改后用 `supervision methodology import <目录>` 验证门禁数、红线数符合预期，再重新生成 `docs/rules-catalog.md`（`python scripts/gen_rules_catalog.py`）。
- 清单显式写 `"scope": "generic"`（自带通用方法论）；不要带 `project` 字段。
- 文案要求：中文、通俗明确（语体规范见 [docs/COPY_STYLE.md](docs/COPY_STYLE.md)）；每条门禁写清「如何检查 / 校验不通过如何修复」。

### 3) 核心代码（`supervision/`）

- **运行期只用 Python 标准库**（`pyproject.toml` 的 `dependencies = []` 不新增）；测试可用 `pytest`。
- 行为变化必须带测试；优先在 `tests/` 里补一个能复现问题的用例，再修代码。
- 不破坏已有协议：Rulepack v0 字段 / finding / report / stamp 是冻结协议，改动需先开 Issue 讨论并更新规范。
- 涉及界面（`supervision/pages.py` 内嵌 HTML/CSS/JS）时，保持「页面无外部资源、原生 JS」；运行 `pytest tests/test_gui_browser.py`（有 Chrome 时进行真浏览器走查，否则自动 skip）。
- 不要提交本机私有信息：绝对路径、密钥、个人目录、真实项目数据，`check_repo_hygiene.py` 会拦截此类提交。

### 4) 文档 / 翻译 / 体验

- 文档中的命令、路径必须可按原文执行；示例统一使用通用占位名（如 `my-app`、`/path/to/project`）。
- 行为变化时同批更新对应文档与 `skills/supervision/SKILL.md`（修改后运行 `python scripts/sync_agent_skills.py` 同步 4 个入口）。

## 提 Issue / PR

- **Bug**：用 Issue 模板，写清复现步骤、期望 / 实际、平台（macOS / Linux / Windows）与 Python 版本。
- **新规则包 / 方法论**：先开 Issue 说明定位（通用级还是某类项目）、门禁列表与检查方式，再提 PR。
- **PR**：保持小而聚焦；按 PR 模板填写「改了什么 / 为什么 / 怎么验证」；确认上述门禁全部通过。
- **审核与合并**：至少一位维护者 Approve + CI 全绿（审核标准见 [GOVERNANCE.md](GOVERNANCE.md)）。
- **提交信息**：说明「改了什么 + 为什么」；中英文皆可。
- **行为准则**：参与即表示遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
- **安全问题**：不要公开提 Issue，按 [SECURITY.md](SECURITY.md) 私下报告。
