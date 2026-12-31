"""通用规则整理与验收：自带规则包 / 方法论全部通用级、无项目信息、规则完整、目录同步；Agent 主动引导文案。"""

import json
import subprocess
import sys
from pathlib import Path

from supervision import methodology as meth
from supervision import rulepack as rp
from supervision.checks import REGISTRY
from supervision.mcp_server import call_tool

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "docs" / "rules-catalog.md"
GEN = ROOT / "scripts" / "gen_rules_catalog.py"
EXAMPLES = ROOT / "examples"


def _example_rulepacks():
    out = []
    for d in sorted((EXAMPLES / "rulepacks").iterdir()):
        mf = d / "rulepack.json"
        if mf.is_file():
            out.append((d, json.loads(mf.read_text(encoding="utf-8"))))
    return out


def _example_methodologies():
    dirs = sorted((EXAMPLES / "methodologies").iterdir()) + [ROOT / "docs" / "methodology"]
    return [(d, meth.parse_methodology(d)) for d in dirs if d.is_dir() and (d / "methodology.json").is_file()]


def test_bundled_assets_are_explicit_generic_and_project_free():
    packs = _example_rulepacks()
    meths = _example_methodologies()
    assert len(packs) >= 5 and len(meths) >= 4
    for _d, m in packs:
        assert m.get("scope") == "generic", m.get("id")
        assert "project" not in m, m.get("id")
    for _d, m in meths:
        assert m.get("scope") == "generic" and not m.get("project"), m.get("id")
    # 自带规则 id 全局唯一
    ids = [r["id"] for _d, m in packs for r in m["rules"]]
    assert len(ids) == len(set(ids))


def test_bundled_rules_are_complete_and_verified():
    for d, m in _example_rulepacks():
        for r in m["rules"]:
            assert r.get("title"), (m["id"], r.get("id"))
            assert r.get("severity") in ("block", "warn", "review")
            if r.get("kind") == "prompt":
                assert (r.get("check") or {}).get("prompt"), (m["id"], r.get("id"))
            else:
                assert r.get("message") and r.get("fix"), (m["id"], r.get("id"))
                if r.get("kind") == "builtin":
                    assert (r.get("check") or {}).get("type") in REGISTRY
        res = rp.test_rulepack(d)
        assert res["ok"] is True and res["status"] == "ok", (d.name, res.get("errors"))
    for d, draft in _example_methodologies():
        assert draft.get("scope") == "generic", draft["id"]
        for p in draft["programs"]:
            assert (d / p["source"]).is_file(), (draft["id"], p["source"])


def test_check_examples_script_passes():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_examples.py")],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "全部通用示例校验通过" in r.stdout


def test_bundled_methodologies_all_import_cleanly(home, run_cli):
    for d, draft in _example_methodologies():
        code, out, err = run_cli("methodology", "import", str(d), "--json")
        assert code == 0, (draft["id"], err or out)
        m = json.loads(out)["methodology"]
        assert m["scope"] == "generic"
        for pid in m.get("rulepacks") or []:
            meta = next(p for p in rp.list_installed(home) if p["id"] == pid)
            assert rp.installed_pack_scope(home, meta) == {"scope": "generic", "project": None}


def test_catalog_is_in_sync_and_covers_everything():
    r = subprocess.run([sys.executable, str(GEN), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    text = CATALOG.read_text(encoding="utf-8")
    assert "通用级" in text and "项目级" in text and "验收标准与结果" in text
    for _d, m in _example_rulepacks():
        assert f"`{m['id']}`" in text
        for r in m["rules"]:
            assert r["id"] in text
    for _d, draft in _example_methodologies():
        assert f"`{draft['id']}`" in text
        for g in draft["gates"]:
            assert g["id"] in text
        for p in draft["programs"]:
            assert f"{draft['id']}.gates.program.{p['slug']}.installed" in text
            assert f"{draft['id']}.gates.program.{p['slug']}.run" in text


def test_agent_onboarding_proactive_gate_and_scope_wording():
    from supervision.mcp_server import MCP_INSTRUCTIONS
    from supervision.pages import SETTINGS_HTML

    assert "主动向用户提议建立监理门禁规则" in MCP_INSTRUCTIONS
    assert "通用级" in MCP_INSTRUCTIONS and "项目级" in MCP_INSTRUCTIONS
    assert "scope_label" in MCP_INSTRUCTIONS
    assert "5f)" in MCP_INSTRUCTIONS and "升 version" in MCP_INSTRUCTIONS and "同一 id" in MCP_INSTRUCTIONS

    skill = (ROOT / "skills" / "supervision" / "SKILL.md").read_text(encoding="utf-8")
    assert "主动提议建立监理门禁规则" in skill
    assert "通用级" in skill and "项目级" in skill and "scope_label" in skill
    assert "更新已有的规则包 / 方法论" in skill and "semver" in skill and "不要先" in skill

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "AI Agent 阅读指引（优先阅读）" in readme
    assert "接入后：Agent 主动提议建立监理门禁规则" in readme
    assert "自定义规则：规则类型、内置原子与项目级规则包" in readme
    assert "docs/rules-catalog.md" in readme
    assert "更新已有的规则包 / 方法论" in readme and "升级 version" in readme

    ta = SETTINGS_HTML.split('id="ai-prompt"', 1)[1].split("</textarea>", 1)[0]
    assert "主动建议" in ta and "通用级" in ta and "项目级" in ta


def _mini_manifest(pid, rule_id):
    return {
        "schema": "rulepack/v0",
        "id": pid,
        "name": pid,
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": rule_id,
                "title": "必须有 README",
                "severity": "block",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": "缺 README",
                "fix": "补 README.md",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }


def test_mcp_responses_carry_scope_label(home):
    res = call_tool(home, "supervision_import_rulepack", {"path": str(EXAMPLES / "rulepacks" / "prd.docs")})
    assert res["ok"] is True and res["pack"]["scope"] == "generic" and res["pack"]["scope_label"] == "通用级"
    listed = call_tool(home, "supervision_rulepack_list", {})
    row = next(p for p in listed["packs"] if p["id"] == "prd.docs")
    assert row["scope_label"] == "通用级" and row["project"] is None

    res2 = call_tool(home, "supervision_import_methodology", {"path": str(EXAMPLES / "methodologies" / "rpg-design")})
    assert res2["ok"] is True and res2["methodology"]["scope_label"] == "通用级"
    mlist = call_tool(home, "supervision_methodology_list", {})
    mrow = next(m for m in mlist["methodologies"] if m["id"] == "rpg-design")
    assert mrow["scope_label"] == "通用级"

    res3 = call_tool(
        home,
        "supervision_rulepack_create",
        {
            "manifest": _mini_manifest("my-app.checks", "my-app.checks.readme"),
            "fixtures": {"good": {"README.md": "# ok\n"}, "bad": {"docs/x.md": "x\n"}},
            "scope": "project",
            "project": "my-app",
        },
    )
    assert res3["ok"] is True, res3
    assert res3["pack"]["scope"] == "project" and res3["pack"]["project"] == "my-app"
    assert res3["pack"]["scope_label"] == "项目级"
