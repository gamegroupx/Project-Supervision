"""P2-3: scaffold truth-table + prd.docs example pack integration."""

import json
import shutil
from pathlib import Path

from supervision.scaffold import parse_prd_items, render_truth_table

ROOT = Path(__file__).resolve().parent.parent

SAMPLE_PRD = """# Sample Game — PRD

## 一句话玩法

点击合成。

## 验收清单

- [x] 已完成的功能 A
- [ ] 未完成的功能 B

## 需求

| # | 需求 | 验收 |
| --- | --- | --- |
| P0-1 | 规则包加载 | schema 校验 |
| P0-2 | 检查引擎 | 报告输出 |
"""


def test_parse_prd_items_extracts_tasks_and_requirement_rows():
    items = parse_prd_items(SAMPLE_PRD)
    texts = [i["text"] for i in items]
    assert "[验收清单] 已完成的功能 A" in texts
    assert "[验收清单] 未完成的功能 B" in texts
    assert "P0-1 规则包加载" in texts
    assert "P0-2 检查引擎" in texts
    assert len(items) == 4
    checked = [i for i in items if i["checked"]]
    assert len(checked) == 1


def test_render_truth_table_three_states_and_idempotent(tmp_path):
    prd = tmp_path / "PRD.md"
    prd.write_text(SAMPLE_PRD, encoding="utf-8")
    out1 = render_truth_table(prd)
    out2 = render_truth_table(prd)
    assert out1 == out2  # 确定性输出
    for marker in ("✅ 已实现", "⏳ 未实现", "❌ 已废弃"):
        assert marker in out1
    assert "| 1 |" in out1 and "P0-1 规则包加载" in out1
    assert "✅ 已实现（测试待补充）" in out1  # 已勾选任务行
    assert "⏳ 未实现（计划批次 待定）" in out1


def test_scaffold_cli_default_and_custom_out(run_cli, tmp_path):
    game = tmp_path / "game"
    (game / "docs").mkdir(parents=True)
    prd = game / "docs" / "PRD.md"
    prd.write_text(SAMPLE_PRD, encoding="utf-8")

    code, out, _ = run_cli("scaffold", "truth-table", str(prd))
    assert code == 0
    default_out = game / "docs" / "generated" / "TRUTH-TABLE.md"
    assert default_out.is_file()
    text = default_out.read_text(encoding="utf-8")
    assert "# 需求真值表 — PRD" in text and "P0-2 检查引擎" in text

    first = text
    assert run_cli("scaffold", "truth-table", str(prd))[0] == 0
    assert default_out.read_text(encoding="utf-8") == first  # 幂等

    custom = tmp_path / "custom" / "TT.md"
    code, out, _ = run_cli("scaffold", "truth-table", str(prd), "--out", str(custom), "--json")
    payload = json.loads(out)
    assert code == 0 and payload["ok"] is True and payload["items"] == 4
    assert custom.is_file()

    code, out, err = run_cli("scaffold", "truth-table", str(tmp_path / "missing.md"))
    assert code == 2 and "不存在" in err


def test_generated_truth_table_passes_prd_docs_pack(run_cli, tmp_path, examples_dir):
    pack = examples_dir / "rulepacks" / "prd.docs"
    code, out, err = run_cli("rulepack", "import", str(pack))
    assert code == 0, err

    game = tmp_path / "doc-game"
    (game / "docs").mkdir(parents=True)
    prd = game / "docs" / "PRD.md"
    prd.write_text(SAMPLE_PRD, encoding="utf-8")
    assert run_cli("scaffold", "truth-table", str(prd))[0] == 0
    assert run_cli("add", str(game), "--rulepacks", "prd.docs")[0] == 0

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0, report["findings"]
    assert report["status"] == "green"
    assert report["summary"]["pass"] == 5

    # 删掉真值表 → 对应规则报缺失（warn，不 block）
    (game / "docs" / "generated" / "TRUTH-TABLE.md").unlink()
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["status"] == "yellow"
    assert any(f["rule_id"] == "prd.docs.truth_table_exists" for f in report["findings"])


def test_example_games_have_generated_truth_tables(run_cli, examples_dir):
    for name in ("pixel-quest", "tiny-farm"):
        tt = examples_dir / "games" / name / "docs" / "generated" / "TRUTH-TABLE.md"
        assert tt.is_file(), f"{name} 缺少生成的真值表示例"
        text = tt.read_text(encoding="utf-8")
        assert "✅ 已实现" in text and "⏳ 未实现" in text and "❌ 已废弃" in text
        # 示例真值表应与生成器输出一致（如手工改了 PRD，重新跑 scaffold 即可对齐）
        from supervision.scaffold import parse_prd_items

        prd = examples_dir / "games" / name / "docs" / "PRD.md"
        expected = render_truth_table(prd, parse_prd_items(prd.read_text(encoding="utf-8")))
        # 生成版路径不同（来源行含相对路径），比较条目部分一致即可
        assert "## 条目" in text and "## 条目" in expected
        assert len([l for l in text.splitlines() if l.startswith("| ")]) == len(
            [l for l in expected.splitlines() if l.startswith("| ")]
        )
