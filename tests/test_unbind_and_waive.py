"""解绑规则后旧提示消失（通道归档）+ 先不管支持长期/免填日期 + 可恢复检查。"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from supervision import service
from supervision.config import load_registry, save_registry
from supervision.server import create_server


def _http(port, method, path, payload=None):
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


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def _manifest():
    return {
        "schema": "rulepack/v0",
        "id": "w.pack",
        "name": "W Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "w.no_debug",
                "title": "禁止 console.log",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "message": "不许 console.log",
                "fix": "删掉 console.log",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }


def _setup(run_cli, tmp_path, write_pack):
    pack = write_pack(
        tmp_path / "pack",
        _manifest(),
        {"fixtures/good/src/ok.ts": "export const x = 1;\n", "fixtures/bad/src/bad.ts": "console.log(1);\n"},
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "w.pack")[0] == 0
    return game


def test_unbind_last_rulepack_archives_default_lane_and_clears_old_findings(run_cli, home, tmp_path, write_pack, server):
    _game = _setup(run_cli, tmp_path, write_pack)
    code, out, _ = run_cli("check", "--project", str(_game), "--json")
    assert code == 1 and json.loads(out)["status"] == "red"

    port = server
    code, res = _http(port, "POST", "/api/v1/projects/game/rulepacks", {"remove": ["w.pack"]})
    assert code == 200 and res["ok"] is True and res["rulepacks"] == []
    code, _ = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert code == 200

    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "game")
    assert row["rulepacks"] == [] and row["lanes"] == []
    assert row["summary"] is None and row["findings"] == []
    assert row["deliverable"]["ok"] is False
    assert any(r["code"] == "no_rules" for r in row["deliverable"]["reasons"])
    # 旧 default 通道的 state/reports 被归档，不再被 discover 出来
    arch = home / "projects" / "game" / "lanes-archive"
    assert arch.is_dir() and any(p.name.startswith("default-") for p in arch.iterdir())
    assert not (home / "projects" / "game" / "state.json").exists()


def test_detach_methodology_archives_lane_and_strips_project_json(run_cli, home, tmp_path):
    game = tmp_path / "m-game"
    (game / ".supervision").mkdir(parents=True)
    (game / ".supervision" / "project.json").write_text(
        json.dumps({"schema": "project/v0", "methodologies": ["m1"], "rulepacks": []}), encoding="utf-8"
    )
    service.add_project(home, str(game), project_id="m-game")
    reg = load_registry(home)
    for e in reg["projects"]:
        if e["id"] == "m-game":
            e["methodologies"] = ["m1"]
    save_registry(reg, home)
    lane = home / "projects" / "m-game" / "lanes" / "m1"
    lane.mkdir(parents=True)
    (lane / "state.json").write_text('{"schema":"state/v0"}', encoding="utf-8")

    service.detach_methodology(home, "m-game", "m1")
    assert not lane.exists()
    arch = home / "projects" / "m-game" / "lanes-archive"
    assert any(p.name.startswith("m1-") for p in arch.iterdir())
    cfg = json.loads((game / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg["methodologies"] == []


def test_waive_long_term_no_reason_and_restore(run_cli, home, tmp_path, write_pack, server):
    _game = _setup(run_cli, tmp_path, write_pack)
    code, out, _ = run_cli("check", "--project", str(_game), "--json")
    assert code == 1

    port = server
    # 不填原因、不填日期 → 记为「手动忽略」+ 长期有效
    code, res = _http(
        port, "POST", "/api/v1/projects/game/waivers",
        {"rule": "w.no_debug", "glob": "src/*.ts", "reason": "", "expires": ""},
    )
    assert code == 200 and res["ok"] is True
    assert res["status"] == "active" and res["days"] is None
    assert res["waiver"]["reason"] == "手动忽略" and res["waiver"]["expires"] == ""

    code, report = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert code == 200 and report["status"] == "green"
    assert report["summary"]["block"] == 0 and report["summary"]["waived"] == 1

    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "game")
    assert row["waivers"][0]["status"] == "active" and row["waivers"][0]["expires"] == ""

    # 恢复检查：移除「先不管」记录 → 拦截重新出现
    code, res = _http(port, "POST", "/api/v1/projects/game/waiver_remove", {"rule": "w.no_debug", "glob": "src/*.ts"})
    assert code == 200 and res["ok"] is True and res["removed"] is True
    code, report = _http(port, "POST", "/api/v1/projects/game/check", {})
    assert code == 200 and report["status"] == "red"
    assert report["summary"]["block"] == 1 and report["summary"]["waived"] == 0
