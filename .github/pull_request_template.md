## 改了什么

<!-- 一两句说清：改了什么 + 为什么（关联 Issue 请写 #号） -->

## 怎么验证

<!-- 测试命令 / 手动复现步骤 / 示例输出 -->

## 清单（合并前必须全过）

- [ ] `python -m pytest -q -m "not slow"` 通过
- [ ] `python scripts/check_repo_hygiene.py` 通过（无本机路径 / 密钥 / 私人信息）
- [ ] `python scripts/check_examples.py` 通过
- [ ] `python scripts/gen_rules_catalog.py --check` 通过（改了自带规则包 / 方法论记得重新生成 `docs/rules-catalog.md`）
- [ ] `python scripts/sync_agent_skills.py --check` 通过（如果改了 Skill）
- [ ] 行为变化带测试；规则包 / 方法论带 fixtures 且版本号已升
- [ ] 规则包 / 方法论写清了层级（通用级 / 项目级），不含具体项目 / 业务信息
- [ ] 文档已同批更新（README / docs/ / SKILL）
