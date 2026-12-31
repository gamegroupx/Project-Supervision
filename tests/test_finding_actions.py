"""问题卡片三个动作：先不管（豁免）/ 删除（mute）+ 督促 AI（nudge：MCP/钩子强制修复）。"""

import json

import pytest

from supervision import agenthooks
from supervision.pages import PROJECT_HTML
from supervision.mcp_server import call_tool


def _manifest(pid="w.pack", severity="block"):
    return {
        "schema": "rulepack/v0",
        "id": pid,
        "name": "W Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "w.no_debug",
                "title": "禁止 console.log",
                "severity": severity,
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "message": "不许 console.log",
                "fix": "删掉 console.log",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }


def _setup(run_cli, tmp_path, write_pack, severity="block"):
    pack = write_pack(
        tmp_path / f"pack-{severity}",
        _manifest(severity=severity),
        {"fixtures/good/src/ok.ts": "export const x = 1;\n", "fixtures/bad/src/bad.ts": "console.log(1);\n"},
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "w.pack")[0] == 0
    return game


def test_mute_hides_finding_completely_and_can_restore(run_cli, home, tmp_path, write_pack, server):
    _game = _setup(run_cli, tmp_path, write_pack, severity="block")
    code, out, _ = run_cli("check", "--project", str(_game), "--json")
    assert code == 1 and json.loads(out)["summary"]["block"] == 1

    port = server
    code, res = _http(port, "POST", "/api/v1/projects/game/mute", {"rule": "w.no_debug", "glob": "src/app.ts"})
    assert code == 200 and res["ok"] is True and len(res["mutes"]) == 1

    code, report = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert code == 200 and report["status"] == "green"
    # 删除 ≠ 豁免：不计入 block/warn/waived，findings 里也没有
    assert report["summary"]["block"] == 0 and report["summary"]["waived"] == 0
    assert report["findings"] == [] and report["waived"] == []

    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "game")
    assert [m["rule"] for m in row["mutes"]] == ["w.no_debug"]
    assert row["summary"]["block"] == 0 and row["deliverable"]["ok"] is True

    code, res = _http(port, "POST", "/api/v1/projects/game/mute_remove", {"rule": "w.no_debug", "glob": "src/app.ts"})
    assert code == 200 and res["removed"] is True
    code, report = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert report["status"] == "red" and report["summary"]["block"] == 1


def test_nudge_reaches_mcp_and_hooks_until_fixed(run_cli, home, tmp_path, write_pack, server):
    game = _setup(run_cli, tmp_path, write_pack, severity="warn")
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 0 and json.loads(out)["status"] == "yellow"

    port = server
    code, res = _http(
        port, "POST", "/api/v1/projects/game/nudge",
        {"rule": "w.no_debug", "file": "src/app.ts", "glob": "src/app.ts", "message": "不许 console.log", "fix": "删掉 console.log"},
    )
    assert code == 200 and res["ok"] is True
    assert res["nudge"]["id"].startswith("ndg_") and res["nudge"]["status"] == "pending"
    assert len(res["pending"]) == 1

    # 看板数据行带 pending_nudges
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "game")
    assert [n["rule"] for n in row["pending_nudges"]] == ["w.no_debug"]

    # MCP check 返回 pending_nudges；status 行也带
    res = call_tool(home, "supervision_check", {"project": "game"})
    assert res["ok"] is True and [n["rule"] for n in res["pending_nudges"]] == ["w.no_debug"]
    st = call_tool(home, "supervision_status", {})
    prow = next(p for p in st["projects"] if p["id"] == "game")
    assert [n["rule"] for n in prow["pending_nudges"]] == ["w.no_debug"]

    # Stop 钩子：哪怕只是提醒（无拦截），有督促项也不让结束，并把 fix 回传
    code, out, err = agenthooks.run_hook_event(home, "stop", {"cwd": str(game)})
    assert code == 2 and "督促" in err and "w.no_debug" in err and "删掉 console.log" in err

    # 修好 → 下次检查自动消除督促项
    (game / "src" / "app.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    code, report = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert code == 200 and report["status"] == "green" and report["pending_nudges"] == []
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "game")
    assert row["pending_nudges"] == []
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(game)})[0] == 0


def _http(port, method, path, payload=None):
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_finding_action_ui_tokens_and_mcp_instruction():
    for token in ('f-nudge', 'f-mute', 'f-waive', "督促 AI 修复", "已督促 AI", "删除这条检查项？",
                  'id="m-list"', "已删除的检查项", "m-restore"):
        assert token in PROJECT_HTML, token
    from supervision.mcp_server import MCP_INSTRUCTIONS

    assert "pending_nudges" in MCP_INSTRUCTIONS and "督促" in MCP_INSTRUCTIONS


@pytest.fixture
def server(home):
    import threading

    from supervision.server import create_server

    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)
