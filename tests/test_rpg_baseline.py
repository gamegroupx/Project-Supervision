"""RPG 底线规则包：配合 rpg-design 指导的「可检查底线」——提醒不拦发布；缺文档被点名，补齐转绿。"""

import json
import shutil
from pathlib import Path

from supervision import rulepack as rp

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PACK = EXAMPLES / "rulepacks" / "rpg.design-baseline"
GOOD_DOCS = PACK / "fixtures" / "good" / "docs" / "design"

MISSING_IDS = {
    "rpg.design-baseline.concept_doc",
    "rpg.design-baseline.world_doc",
    "rpg.design-baseline.map_doc",
    "rpg.design-baseline.character_doc",
    "rpg.design-baseline.numbers_doc",
}


def test_pack_verified_all_warn_and_has_prompt(home):
    res = rp.test_rulepack(PACK)
    assert res["ok"] is True and res["status"] == "ok"
    imported = rp.import_rulepack(PACK, home)
    assert imported["pack"]["verified"] is True

    _meta, manifest = rp.read_installed_manifest(home, "rpg.design-baseline")
    check_rules = [r for r in manifest["rules"] if r["kind"] != "prompt"]
    assert check_rules and all(r["severity"] == "warn" for r in check_rules)  # 提醒，不搞成死拦
    assert any(r["kind"] == "prompt" for r in manifest["rules"])


def test_rpg_project_without_docs_is_flagged_but_not_blocked(run_cli, home, tmp_path):
    assert run_cli("rulepack", "import", str(PACK))[0] == 0
    game = tmp_path / "star-game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "main.js").write_text("export function start() { return 1; }\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "rpg.design-baseline")[0] == 0

    # 没看指南直接写代码：5 份设计文档全缺 → 提醒（yellow），不拦发布
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 0
    report = json.loads(out)
    assert report["status"] == "yellow"
    assert report["summary"]["block"] == 0 and report["summary"]["warn"] == 5
    assert {f["rule_id"] for f in report["findings"]} == MISSING_IDS
    assert all(f["severity"] == "warn" and f.get("fix") for f in report["findings"])
    assert run_cli("gate", "--project", str(game))[0] == 0

    # 配套提示词出现在 brief 里（按需取用）
    code, out, _ = run_cli("brief", "--project", str(game))
    assert code == 0 and "rpg.design-baseline.read_guide" in out


def test_following_guide_turns_green_and_catches_missing_core_loop(run_cli, home, tmp_path):
    assert run_cli("rulepack", "import", str(PACK))[0] == 0
    game = tmp_path / "star-game"
    docs = game / "docs" / "design"
    shutil.copytree(GOOD_DOCS, docs)
    assert run_cli("add", str(game), "--rulepacks", "rpg.design-baseline")[0] == 0

    # 按指南产出 5 份文档（放 docs/design/ 下也能找到）→ 全绿
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0 and report["status"] == "green"
    assert report["summary"]["pass"] == 6 and report["summary"]["warn"] == 0

    # 概念文档写了但没写「核心循环」→ 只点名这一条，其余仍过
    (docs / "01-概念.md").write_text("# 01 概念\n\n一句话概念：拾荒少女找哥哥。\n", encoding="utf-8")
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert report["status"] == "yellow"
    assert [f["rule_id"] for f in report["findings"]] == ["rpg.design-baseline.concept_loop"]
