"""First-run delivery: demo workspace (`supervision demo` / POST /api/v1/demo) + register-with-detect + GUI onboarding."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from supervision.cli import build_parser
from supervision import rulepack as rp
from supervision.demo import run_demo
from supervision.pages import INDEX_HTML, REGISTER_HTML
from supervision.server import create_server
from supervision.state import list_reports, load_state


def _http(port, method, path, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            if "json" in resp.headers.get("Content-Type", ""):
                return resp.status, json.loads(raw.decode("utf-8"))
            return resp.status, raw.decode("utf-8")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return e.code, raw.decode("utf-8", errors="replace")


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield {"port": srv.server_address[1], "home": home}
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def test_run_demo_seeds_multi_lane_workspace(home):
    res = run_demo(home)
    assert res["ok"] is True
    assert res["demo_root"].startswith(str(home.resolve()))
    by_id = {p["id"]: p for p in res["projects"]}
    assert set(by_id) == {"demo-pixel-quest", "demo-tiny-farm"}

    pix_lanes = {l["lane"]: l for l in by_id["demo-pixel-quest"]["lanes"]}
    # 「策略」并入规则包：示例严格检查现在是一个组合规则包（demo-art-strict）直接绑在 default 通道
    assert set(pix_lanes) == {"default"}
    assert pix_lanes["default"]["status"] == "red"
    assert pix_lanes["default"]["summary"]["waived"] >= 1
    assert pix_lanes["default"]["summary"]["block"] >= 1

    tiny_lanes = {l["lane"]: l for l in by_id["demo-tiny-farm"]["lanes"]}
    assert set(tiny_lanes) == {"default", "export-kit"}
    assert tiny_lanes["default"]["status"] == "green"
    assert tiny_lanes["export-kit"]["status"] == "green"

    assert {r["id"] for r in res["rulepacks"]} >= {
        "art.pixel-basics", "art.export-budget", "common.anti-patterns", "prd.docs",
    }
    assert {m["id"] for m in res["methodologies"]} == {
        "game-engineering-methodology", "export-kit", "steel-frame", "rpg-design",
    }
    assert res["composed_rulepack"] == "demo-art-strict"
    assert any(p["id"] == "demo-art-strict" for p in rp.list_installed(home))

    # reports + state were written for every lane
    for pid, lanes in (("demo-pixel-quest", ("default",)), ("demo-tiny-farm", ("default", "export-kit"))):
        for lane in lanes:
            assert list_reports(home, pid, lane=lane), (pid, lane)
    state = load_state(home, "demo-pixel-quest")
    assert state and state["last_report"]
    # methodology program was materialized into the demo copy only
    assert (home / "demo" / "tiny-farm" / "scripts" / "check_export.py").is_file()


def test_run_demo_is_idempotent_and_reuses_installed(home):
    first = run_demo(home)
    second = run_demo(home)
    assert second["ok"] is True
    assert [p["id"] for p in second["projects"]] == ["demo-pixel-quest", "demo-tiny-farm"]
    assert all(r["status"] == "exists" for r in second["rulepacks"])
    assert all(m["status"] == "exists" for m in second["methodologies"])
    assert first["demo_root"] == second["demo_root"]


def test_demo_cli_and_start_flag(run_cli):
    code, out, _ = run_cli("demo", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["ok"] is True and len(data["projects"]) == 2
    code, out, _ = run_cli("demo")
    assert code == 0
    assert "示例工作区已就绪" in out and "demo-pixel-quest" in out and "supervision start" in out
    parser = build_parser()
    assert parser.parse_args(["start", "--demo"]).demo is True
    assert parser.parse_args(["start"]).demo is False


def test_api_demo_and_gui_onboarding(server):
    port = server["port"]
    code, html = _http(port, "GET", "/")
    assert code == 200
    for token in ('id="demo-btn"', "一键体验示例", "第一次使用"):
        assert token in html
    for token in ('id="add-detect"', 'id="pick-btn"', 'id="fs-modal"', 'id="fs-list"', 'id="pick-list"'):
        assert token in REGISTER_HTML, token
    code, body = _http(port, "GET", "/api/v1/projects")
    assert code == 200 and body["projects"] == []

    code, res = _http(port, "POST", "/api/v1/demo", {})
    assert code == 200 and res["ok"] is True and len(res["projects"]) == 2
    code, body = _http(port, "GET", "/api/v1/projects")
    assert {p["id"] for p in body["projects"]} == {"demo-pixel-quest", "demo-tiny-farm"}
    assert any(len(p.get("lanes", [])) >= 2 for p in body["projects"])


def test_api_register_with_detect(server, tmp_path):
    port = server["port"]
    game = tmp_path / "mygame"
    for d in ("assets", "src", "docs", "build"):
        (game / d).mkdir(parents=True)
    (game / "README.md").write_text("# mygame\n", encoding="utf-8")

    code, res = _http(port, "POST", "/api/v1/projects", {"path": str(game), "detect": True})
    assert code == 200 and res["ok"] is True and res["created"] is True
    cfg_path = game / ".supervision" / "project.json"
    assert res["config_written"] == str(cfg_path)
    assert res["detected"]["assets"] == ["assets"]
    assert res["detected"]["source"] == ["src"]
    assert "docs" in res["detected"]["docs"] and "README.md" in res["detected"]["docs"]
    assert "build" in res["detected"]["ignore"]
    assert cfg_path.is_file()
    assert json.loads(cfg_path.read_text(encoding="utf-8"))["schema"] == "project/v0"

    # existing project.json is never overwritten by detect
    cfg_path.write_text('{"schema":"project/v0","assets":["custom"]}', encoding="utf-8")
    game2 = tmp_path / "other"
    game2.mkdir()
    code, res = _http(port, "POST", "/api/v1/projects", {"path": str(game2), "detect": False})
    assert code == 200 and res["ok"] is True
    assert res["config_written"] is None and res["detected"] is None
    assert not (game2 / ".supervision" / "project.json").exists()

    code, res = _http(port, "POST", "/api/v1/projects", {"path": str(game), "detect": True})
    assert code == 200 and res["config_written"] is None
    assert json.loads(cfg_path.read_text(encoding="utf-8"))["assets"] == ["custom"]
