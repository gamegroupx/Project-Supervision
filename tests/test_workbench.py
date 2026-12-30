"""工作台（看板 / 项目详情 / 设置）：设置 API、监理日志、启停、项目挂载规则包、规则包详情、MCP 心跳。"""

import json
import threading

import pytest

from supervision.server import create_server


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
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield {"port": srv.server_address[1], "home": home}
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def test_settings_api_and_journal_pause_flow(server, home, tmp_path, examples_dir, run_cli):
    port = server["port"]
    code, s = _http(port, "GET", "/api/v1/settings")
    assert code == 200 and s["ok"] is True
    assert s["llm"]["enabled"] is False and s["gate"]["require_review"] is False
    assert "mcp" in s and s["mcp"]["connected"] is False

    code, r = _http(
        port,
        "POST",
        "/api/v1/settings",
        {
            "llm": {
                "enabled": True,
                "protocol": "openai",
                "base_url": "https://api.example.com/v1",
                "api_key": "sk-x",
                "model": "m1",
                "max_calls": 3,
            }
        },
    )
    assert code == 200 and r["ok"] is True
    assert r["config"]["llm"]["enabled"] is True and r["config"]["llm"]["max_calls"] == 3
    code, r = _http(port, "POST", "/api/v1/settings", {"gate": {"require_review": "release,export"}})
    assert code == 200 and r["config"]["gate"]["require_review"] == ["release", "export"]
    assert (home / "config.toml").is_file()
    code, err = _http(port, "POST", "/api/v1/settings", {"llm": {"protocol": "bogus"}})
    assert code == 400
    code, err = _http(port, "POST", "/api/v1/settings", {})
    assert code == 400

    game = tmp_path / "wb-game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    code, res = _http(
        port,
        "POST",
        "/api/v1/projects",
        {"path": str(game), "name": "工作台", "rulepacks": ["common.anti-patterns"], "detect": True},
    )
    assert code == 200 and res["ok"] is True
    pid = res["project"]["id"]
    _http(port, "POST", f"/api/v1/projects/{pid}/check", {})
    _http(port, "GET", f"/api/v1/projects/{pid}/gate?stage=pack")
    code, p = _http(port, "POST", f"/api/v1/projects/{pid}/pause", {})
    assert code == 200 and p["paused"] is True
    code, rows = _http(port, "GET", "/api/v1/projects")
    assert [x for x in rows["projects"] if x["id"] == pid][0]["paused"] is True
    code, p = _http(port, "POST", f"/api/v1/projects/{pid}/resume", {})
    assert code == 200 and p["paused"] is False

    code, j = _http(port, "GET", f"/api/v1/projects/{pid}/journal")
    assert code == 200 and j["ok"] is True
    kinds = [e["kind"] for e in j["entries"]]
    for k in ("registered", "check", "gate", "paused", "resumed"):
        assert k in kinds, kinds
    texts = " ".join(e["text"] for e in j["entries"])
    assert "登记项目" in texts and "发布前验收" in texts and "暂停监理" in texts and "启动监理" in texts
    code, missing = _http(port, "GET", "/api/v1/projects/ghost/journal")
    assert code == 404


def test_project_rulepacks_attach_detach_and_rulepack_detail(server, tmp_path, examples_dir, run_cli):
    port = server["port"]
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    game = tmp_path / "rp-game"
    (game / "src").mkdir(parents=True)
    code, res = _http(
        port,
        "POST",
        "/api/v1/projects",
        {"path": str(game), "rulepacks": ["art.pixel-basics"], "detect": False},
    )
    pid = res["project"]["id"]
    code, r = _http(port, "POST", f"/api/v1/projects/{pid}/rulepacks", {"add": ["common.anti-patterns"]})
    assert code == 200 and r["rulepacks"] == ["art.pixel-basics", "common.anti-patterns"]
    code, r = _http(port, "POST", f"/api/v1/projects/{pid}/rulepacks", {"remove": ["art.pixel-basics"]})
    assert code == 200 and r["rulepacks"] == ["common.anti-patterns"]
    code, err = _http(port, "POST", f"/api/v1/projects/{pid}/rulepacks", {"add": ["ghost.pack"]})
    assert code == 400

    code, d = _http(port, "GET", "/api/v1/rulepacks/art.pixel-basics")
    assert code == 200 and d["ok"] is True and d["manifest"]["id"] == "art.pixel-basics"
    assert d["manifest"].get("description") and d["manifest"].get("rules")
    code, err = _http(port, "GET", "/api/v1/rulepacks/ghost.pack")
    assert code == 404
    code, packs = _http(port, "GET", "/api/v1/rulepacks")
    assert any(p.get("description") for p in packs["packs"])


def test_mcp_heartbeat_and_pause_journal_tools(home, tmp_path):
    from supervision.mcp_server import call_tool, handle_request, mcp_status

    game = tmp_path / "hb-game"
    game.mkdir()
    res = call_tool(home, "supervision_add_project", {"path": str(game), "detect": False, "check": False})
    assert res["ok"] is True
    pid = res["project"]["id"]
    res = call_tool(home, "supervision_set_paused", {"project": pid, "paused": True})
    assert res["ok"] is True and res["paused"] is True
    res = call_tool(home, "supervision_journal", {"project": pid})
    assert res["ok"] is True
    kinds = [e["kind"] for e in res["entries"]]
    assert "registered" in kinds and "paused" in kinds

    assert mcp_status(home)["connected"] is False
    handle_request(home, "initialize", {})
    st = mcp_status(home)
    assert st["connected"] is True and st["count"] >= 1 and st["last_method"] == "initialize"


def test_strategy_auto_id_and_rulepack_delete_guards(server, tmp_path, examples_dir, run_cli):
    port = server["port"]
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0

    # 不填 id：后端按名字自动生成
    code, r = _http(
        port,
        "POST",
        "/api/v1/strategies",
        {"name": "UI 严格策略", "rulepacks": ["art.pixel-basics"], "severity_overrides": {"art.png.max_size": "block"}, "gate": {"require_review": True}},
    )
    assert code == 200 and r["ok"] is True
    sid = r["strategy"]["id"]
    assert sid and sid != "UI 严格策略" and sid == sid.lower()
    code, err = _http(port, "POST", "/api/v1/strategies", {"name": "", "rulepacks": ["art.pixel-basics"]})
    assert code == 400
    code, err = _http(port, "POST", "/api/v1/strategies", {"name": "空包策略", "rulepacks": []})
    assert code == 400

    # 被策略引用的规则包不能删（409，中文提示）
    code, err = _http(port, "DELETE", "/api/v1/rulepacks/art.pixel-basics")
    assert code == 409 and "策略" in err["error"]

    # 未被策略引用的规则包可以删，且自动从项目解绑并返回 unbound_from
    game = tmp_path / "del-game"
    (game / "src").mkdir(parents=True)
    code, res = _http(port, "POST", "/api/v1/projects", {"path": str(game), "rulepacks": ["common.anti-patterns"], "detect": False})
    pid = res["project"]["id"]
    code, rm = _http(port, "DELETE", "/api/v1/rulepacks/common.anti-patterns")
    assert code == 200 and rm["ok"] is True and rm["unbound_from"] == [pid]
    code, rows = _http(port, "GET", "/api/v1/projects")
    assert [p for p in rows["projects"] if p["id"] == pid][0]["rulepacks"] == []

    # 删除策略自动从项目解绑
    code, at = _http(port, "POST", f"/api/v1/projects/{pid}/strategies", {"add": [sid]})
    assert code == 200 and at["strategies"] == [sid]
    code, d = _http(port, "DELETE", f"/api/v1/strategies/{sid}")
    assert code == 200 and d["ok"] is True and d["unbound_from"] == [pid]
