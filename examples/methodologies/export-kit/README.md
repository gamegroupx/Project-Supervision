# 导出卫生检查套件（方法论示例）

> 这是一份「别人总结的方法论」示例：包含自己的门禁表、红线和**指定的检查程序** `scripts/check_export.template.py`。
> 导入 `supervision methodology import examples/methodologies/export-kit` 后，平台会把它变成可启动监理的模板：
> 生成 `<id>.gates` 规则包（程序接入 + 白名单执行门禁）、审计清单 `CHECKLIST.md`，并用 `methodology apply` 把程序接入项目。

## 核心规则

1. 导出前必须跑 `scripts/check_export.py`，非 0 退出即禁止导出；
2. `export/` 下不得残留 `*.tmp`；
3. 红线 R1/R2 任何时候一票否决。

## 门禁

| 编号 | 名称 | 类型 | 检查方式 / 命令 | 失败怎么改 | 章节 |
| --- | --- | --- | --- | --- | --- |
| G-EXP-1 | 导出目录无临时文件 | Block | `python3 scripts/check_export.py` | 删除 export/ 下 *.tmp 后重跑 | §1 |
| G-EXP-2 | 导出物命名可发布 | Review | 人工评审 | 按发布检查单逐项确认 | §2 |

## 红线

| # | 红线 | 为什么 |
| --- | --- | --- |
| R1 | 导出物包含未授权素材 | 版权事故，一票否决 |
| R2 | 跳过门禁直接发布 | 门禁失效一次就会失效一百次 |
