# 架构钢架 · 工程监理方法论（通用版）`steel-frame`

从长期实战项目沉淀的「架构钢架 + 工程监理（质量门禁 / 三挂点 / 变更分级）」体系抽象出的**通用版**：
把一套被真实项目验证过的架构纪律，去掉业务与框架专属内容，变成**任何软件项目都能导入**的方法论模板。

- 适用：有服务端 / 前端 / 文档的软件项目，尤其是用 AI 编码、改动量大、需要「每次改完自动查 + 出口不放行」的项目。
- 不带过来的（具体项目专属）：具体模块与表、具体不变量条目、VI token 名、提交六区块文案、L3 冻结路径清单、决策台账格式。
- 不是「零配置体检包」：完整用法要按自己项目改 `CONFIG`（六段可按需启用 / 留空跳过）。

## 文件

| 文件 | 作用 |
| --- | --- |
| `methodology.json` | 方法论清单：9 条门禁（G-SF-1~9）、10 条红线、1 个通用门禁程序 |
| `docs/规则与脚本详解.md` | **完整清单**：9 条门禁逐条（怎么查 / 怎么改）、10 条红线、`steel_frame_gates.py` 六段的 CONFIG 详解与完整示例 |
| `docs/架构钢架.md` | 通用版架构规范：架构原则、分层与依赖方向、模块归口契约、文档治理、变更分级 L1/L2/L3 |
| `docs/工程监理.md` | 写时 / 出口两个时机 + 三个挂点（pre-push / CI / 部署前）的通用做法 |
| `scripts/steel_frame_gates.template.py` | 零依赖通用门禁程序（Python 3.10+ 标准库）→ 接入项目后落在 `scripts/steel_frame_gates.py` |

## 怎么用

1. 导入方法论（已随仓库附带本示例）：

   ```bash
   supervision methodology import examples/methodologies/steel-frame
   ```

2. 绑到项目并接入程序：

   ```bash
   supervision methodology use steel-frame --project <项目>
   supervision methodology apply steel-frame --project <项目>   # 拷 scripts/steel_frame_gates.py + 命令白名单（不覆盖已有文件）
   ```

   之后 AI 每改完一次文件自动跑门禁（Agent 钩子 / 盯文件），拦截会回传给 AI；也可手动 `python3 scripts/steel_frame_gates.py`。

3. 按项目改 `scripts/steel_frame_gates.py` 顶部的 `CONFIG`（见下表），再把它接进 pre-push / CI / 部署前（见 `docs/工程监理.md` §2）。

> 注：`methodology apply` 会在项目 `docs/supervision/steel-frame-CHECKLIST.md` 写审计清单；启用了 ② 文档治理门时，把它登记进 `current_docs`（或加进 `doc_ignore`），否则会被判「未归类文档」。

## CONFIG 六段（`steel_frame_gates.py` 顶部）

| 段 | 启用方式 | 默认 | 查什么 |
| --- | --- | --- | --- |
| ① 文档指针门 | 默认开 | `README.md` 必须存在；`*.md`、`docs/**/*.md` 的相对链接不悬空 | 关键文档 + 死链接 |
| ② 文档治理门 | 设 `doc_registry` 为登记表路径 | 关 | `doc-registry/v1`：现行/历史归类、索引覆盖 |
| ③ 不变量门 | 默认开（可改 `forbidden_patterns`） | 私钥入库 / Python 调试断点 / JS `debugger` | 正则 + `allow` 白名单 + `only` 限定；把事故固化成规则 |
| ④ i18n 对齐门 | 设 `i18n_locales` | 关 | 多语言 JSON 的键集合一致 |
| ⑤ 分层方向门 | 设 `layers` | 关 | Python import 级：`from` 目录不得 import `forbid` 前缀（低层不得依赖高层） |
| ⑥ 模块归属门 | 设 `ownership` | 关 | `modules.json` 数据驱动：一模块一 owner/DAO；跨模块只能走 owner；DAO 不互调 |

- 每段独立执行：未配置打印 `[SKIP]`；失败打印 `[FAIL]` 明细并以退出码 1 结束。
- `ownership` 的 `modules.json` 形状见 `docs/架构钢架.md` §3.1；`doc_registry` 形状见 §4。
- ⑤⑥ 是 Python 参考实现；别的语言按同一 CONFIG 口径让 AI 改写（其余四段与技术栈无关）。

## 从实战体系抽象了什么（原物 → 通用版）

| 实战体系原物 | 通用版去处 |
| --- | --- |
| `架构钢架.md`（分层、归口、事务、变更分级） | `docs/架构钢架.md`（去业务、去框架名） |
| `工程监理.md` + 只读监理程序（三挂点） | `docs/工程监理.md` + 平台自动监理 / `supervision gate` |
| 文档指针 / i18n 检查脚本 | `steel_frame_gates.py` 段 ①④ |
| 文档同步检查（doc_registry） | `steel_frame_gates.py` 段 ② |
| 不变量 / 反模式检查机制 | `steel_frame_gates.py` 段 ③（规则内容换成通用种子，按项目加） |
| 分层 / 模块归属 / DAO 不变量检查 | `steel_frame_gates.py` 段 ⑤⑥ |
| AGENTS.md 红线、质量门、提交规范 | `methodology.json` 的 `redlines` / `gates` |
| 任务卡、L1/L2/L3、受控路径、决策台账 | `docs/架构钢架.md` §5（流程约定，非可执行门） |
