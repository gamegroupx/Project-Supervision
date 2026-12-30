"""指导型方法论（「怎么做」的指南，不是门禁）：rpg-design 示例的检索与取用。"""

import json
from pathlib import Path

from supervision.mcp_server import call_tool

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_import_rpg_design_guidance_and_search(home, tmp_path, run_cli):
    src = EXAMPLES / "methodologies" / "rpg-design"
    code, out, err = run_cli("methodology", "import", str(src), "--json")
    assert code == 0, err
    m = json.loads(out)["methodology"]
    assert m["id"] == "rpg-design" and m["gate_count"] == 0 and m["program_count"] == 0
    assert m["rulepacks"] == []
    assert "rpg" in [t.lower() for t in (m.get("topics") or [])]

    # CLI：按主题搜
    code, out, _ = run_cli("guide", "RPG", "--json")
    data = json.loads(out)
    assert code == 0 and data["count"] >= 1
    hit = data["guidance"][0]
    assert hit["id"] == "rpg-design" and hit["kind"] == "guidance"
    assert any(d["path"] == "RPG设计指南.md" for d in hit["docs"])

    # 空 query = 目录
    code, out, _ = run_cli("guide", "--json")
    assert json.loads(out)["count"] == 1

    # 取内容（单篇）
    code, out, _ = run_cli("guide", "--id", "rpg-design", "--file", "RPG设计指南.md", "--json")
    res = json.loads(out)
    assert "世界观" in res["text"] and "地图" in res["text"] and "角色" in res["text"]
    assert res["docs"] == ["RPG设计指南.md"]

    # 指定不存在的文档 → 报错
    code, _out, err = run_cli("guide", "--id", "rpg-design", "--file", "nope.md")
    assert code == 2 and "不在方法论" in err


def test_mcp_guidance_search_and_read(home, tmp_path, run_cli):
    assert run_cli("methodology", "import", str(EXAMPLES / "methodologies" / "rpg-design"))[0] == 0

    res = call_tool(home, "supervision_guidance", {"query": "rpg"})
    assert res["ok"] is True and res["count"] >= 1 and res["guidance"][0]["id"] == "rpg-design"

    res = call_tool(home, "supervision_guidance", {"id": "rpg-design"})
    assert res["ok"] is True and "世界观" in res["text"] and res["docs"] == ["RPG设计指南.md"]

    res = call_tool(home, "supervision_guidance", {"id": "rpg-design", "file": "RPG设计指南.md"})
    assert res["ok"] is True and "核心循环" in res["text"]

    res = call_tool(home, "supervision_guidance", {})
    assert res["ok"] is True and any(g["id"] == "rpg-design" for g in res["guidance"])

    bad = call_tool(home, "supervision_guidance", {"id": "ghost-method"})
    assert bad["ok"] is False
