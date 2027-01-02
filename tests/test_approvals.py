"""写操作审批（面板确认）：MCP 写工具未确认前挂起；用户允许后平台按原参数直接执行（允许即执行）并记录结果；拒绝 / 错配 / 过期不执行。"""

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from supervision import approvals
from supervision import rulepack as rp
from supervision import service
from supervision.mcp_server import APPROVAL_TOOL_NAMES, TOOL_DEFS, approval_summary, call_tool
from supervision.pages import INDEX_HTML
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
def approvals_on(home, monkeypatch):
    monkeypatch.setenv("SUPERVISION_APPROVALS", "on")
    return home


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def _registry_ids(home):
    f = home / "projects.json"
    if not f.is_file():
        return []
    return [p["id"] for p in json.loads(f.read_text(encoding="utf-8")).get("projects", [])]


def test_pending_is_stored_then_panel_allow_executes_immediately(approvals_on, server, tmp_path):
    home = approvals_on
    game = tmp_path / "game"
    game.mkdir()
    (game / "README.md").write_text("# hi\n", encoding="utf-8")

    r = call_tool(home, "supervision_add_project", {"path": str(game)})
    assert r["ok"] is False and r["needs_approval"] is True and r["executed"] is False
    aid = r["approval_id"]
    assert aid.startswith("apr_")
    assert _registry_ids(home) == []  # 未确认：没有执行

    # 请求参数暂存在审批记录里（允许后由平台直接执行）
    store = json.loads((home / "approvals.json").read_text(encoding="utf-8"))
    assert store["requests"][aid]["args"] == {"path": str(game)}

    # 同一调用再次不带 approval_id → 复用同一条 pending（不刷屏）
    r2 = call_tool(home, "supervision_add_project", {"path": str(game)})
    assert r2["approval_id"] == aid

    code, body = _http(server, "GET", "/api/v1/approvals")
    assert code == 200
    row = next(a for a in body["approvals"] if a["id"] == aid)
    assert row["tool"] == "supervision_add_project" and str(game) in row["summary"]
    assert row["status"] == "pending"

    # 用户在面板点「允许」→ 平台当场按原参数执行，AI 无需重试
    code, body = _http(server, "POST", f"/api/v1/approvals/{aid}", {"action": "allow"})
    assert code == 200 and body["ok"] is True
    assert body["result_ok"] is True and body["request"]["status"] == "consumed"
    assert _registry_ids(home) == ["game"]

    # 已执行后参数被清除、结果保留；待批准列表清空
    store = json.loads((home / "approvals.json").read_text(encoding="utf-8"))
    assert "args" not in store["requests"][aid]
    assert store["requests"][aid]["result"]["ok"] is True
    code, body = _http(server, "GET", "/api/v1/approvals")
    assert body["approvals"] == []

    # AI 仍带同一 approval_id 重试 → 返回已记录的结果，不重复执行
    r3 = call_tool(home, "supervision_add_project", {"path": str(game), "approval_id": aid})
    assert r3["ok"] is True and r3.get("already_executed") is True
    assert _registry_ids(home) == ["game"]

    # 同一 id 换参数 → 不匹配，不执行
    other = tmp_path / "other"
    other.mkdir()
    r4 = call_tool(home, "supervision_add_project", {"path": str(other), "approval_id": aid})
    assert r4["ok"] is False and "不匹配" in r4["error"] and _registry_ids(home) == ["game"]


def test_failed_execution_is_recorded_and_not_rerun(approvals_on, server):
    home = approvals_on
    r = call_tool(home, "supervision_attach", {"project": "ghost", "rulepacks": ["x.pack"]})
    aid = r["approval_id"]

    code, body = _http(server, "POST", f"/api/v1/approvals/{aid}", {"action": "allow"})
    assert code == 200 and body["ok"] is True
    assert body["result_ok"] is False
    assert body["request"]["status"] == "consumed" and body["request"]["result"]["ok"] is False
    assert "未找到项目" in (body["result"] or {}).get("error", "")

    # 重试只读回失败结果，不会再次执行
    r2 = call_tool(home, "supervision_attach", {"project": "ghost", "rulepacks": ["x.pack"], "approval_id": aid})
    assert r2["ok"] is False and r2.get("already_executed") is True
    assert "未找到项目" in r2["error"]


def test_panel_deny_and_argument_mismatch_block_execution(approvals_on, tmp_path):
    home = approvals_on
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    for d in (a, b, c):
        d.mkdir()

    # 拒绝 → 不执行
    r = call_tool(home, "supervision_add_project", {"path": str(a)})
    aid = r["approval_id"]
    ok, payload = approvals.decide(home, aid, "deny")
    assert ok is True and payload["request"]["status"] == "denied"
    r2 = call_tool(home, "supervision_add_project", {"path": str(a), "approval_id": aid})
    assert r2["ok"] is False and "拒绝" in r2["error"] and _registry_ids(home) == []

    # 允许的是 b（仅状态变更、未走自动执行）；拿同一个 id 去登记 c → 不匹配不执行；换成 b 才执行
    r3 = call_tool(home, "supervision_add_project", {"path": str(b)})
    aid3 = r3["approval_id"]
    ok, _ = approvals.decide(home, aid3, "allow")
    assert ok is True
    r4 = call_tool(home, "supervision_add_project", {"path": str(c), "approval_id": aid3})
    assert r4["ok"] is False and "不匹配" in r4["error"] and _registry_ids(home) == []
    r5 = call_tool(home, "supervision_add_project", {"path": str(b), "approval_id": aid3})
    assert r5["ok"] is True and _registry_ids(home) == ["b"]


def test_readonly_tools_ungated_and_attach_needs_approval(approvals_on, tmp_path):
    home = approvals_on
    pack = tmp_path / "pack"
    pack.mkdir()
    manifest = {
        "schema": "rulepack/v0",
        "id": "gate.pack",
        "name": "approval test pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "gate.pack.readme",
                "title": "有 README",
                "severity": "warn",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": "缺 README",
                "fix": "补 README.md",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    (pack / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (pack / "fixtures" / "good").mkdir(parents=True)
    (pack / "fixtures" / "good" / "README.md").write_text("# ok\n", encoding="utf-8")
    (pack / "fixtures" / "bad").mkdir(parents=True)
    (pack / "fixtures" / "bad" / "notes.md").write_text("bad\n", encoding="utf-8")
    assert rp.import_rulepack(pack, home)["pack"]["verified"] is True

    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "README.md").write_text("# hi\n", encoding="utf-8")
    _created, entry = service.add_project(home, str(proj))

    for tool in ("supervision_status", "supervision_rulepack_list", "supervision_methodology_list"):
        res = call_tool(home, tool, {})
        assert res.get("needs_approval") is None and res.get("ok") is True, (tool, res)

    r = call_tool(home, "supervision_attach", {"project": entry["id"], "rulepacks": ["gate.pack"]})
    assert r["ok"] is False and r["needs_approval"] is True
    reg = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    assert reg["projects"][0].get("rulepacks") == []

    aid = r["approval_id"]
    assert approvals.decide(home, aid, "allow")[0] is True
    r2 = call_tool(
        home, "supervision_attach", {"project": entry["id"], "rulepacks": ["gate.pack"], "approval_id": aid}
    )
    assert r2["ok"] is True
    reg = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    assert reg["projects"][0]["rulepacks"] == ["gate.pack"]


def test_legacy_request_without_args_is_flagged_and_cannot_auto_execute(approvals_on, server):
    """旧版本 MCP 连接创建的审批记录不含参数：列表标注 legacy，允许后不假装已执行。"""
    home = approvals_on
    now = time.time()
    legacy = {
        "schema": "approvals/v0",
        "requests": {
            "apr_legacy00000000": {
                "id": "apr_legacy00000000",
                "tool": "supervision_add_project",
                "args_hash": "deadbeef",
                "summary": "登记项目：legacy",
                "status": "pending",
                "created_at": "2027-01-01T00:00:00Z",
                "created_epoch": now,
                "expires_at": "2027-01-01T00:15:00Z",
                "expires_epoch": now + 900,
            }
        },
    }
    home.mkdir(parents=True, exist_ok=True)
    (home / "approvals.json").write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")

    code, body = _http(server, "GET", "/api/v1/approvals")
    row = next(a for a in body["approvals"] if a["id"] == "apr_legacy00000000")
    assert row.get("legacy") is True

    code, body = _http(server, "POST", "/api/v1/approvals/apr_legacy00000000", {"action": "allow"})
    assert code == 200 and body["ok"] is True and body["result_ok"] is False
    assert "旧版本" in (body["result"] or {}).get("error", "")

    # 保持 approved（旧客户端若带 approval_id 重试仍可完成），不会被标记为已执行
    store = json.loads((home / "approvals.json").read_text(encoding="utf-8"))
    rec = store["requests"]["apr_legacy00000000"]
    assert rec["status"] == "approved" and "result" not in rec


def test_approval_summary_conditional_and_tool_schema():
    assert approval_summary("supervision_baseline", {"project": "p", "action": "show"}) is None
    assert "存量基线" in approval_summary("supervision_baseline", {"project": "p", "action": "update"})
    assert approval_summary("supervision_agent_hooks", {"action": "status"}) is None
    assert "安装" in approval_summary("supervision_agent_hooks", {"action": "install", "scope": "global"})
    assert approval_summary("supervision_config", {}) is None
    assert approval_summary("supervision_config", {"text": "[llm]\n"}) is not None
    assert approval_summary("supervision_doctor", {"project": "p"}) is None
    assert approval_summary("supervision_doctor", {"fix": True}) is not None
    assert approval_summary("supervision_check", {"project": "p"}) is None
    assert approval_summary("supervision_waive", {"project": "p", "rule": "r", "glob": "**/*"}) is not None

    for tool in TOOL_DEFS:
        if tool["name"] in APPROVAL_TOOL_NAMES:
            assert "approval_id" in tool["inputSchema"]["properties"], tool["name"]
            assert "允许" in tool["description"], tool["name"]
    # 审批条由公共 JS 动态创建为吸顶条（所有页面一致，含首页；不依赖页面内占位）
    assert 'el.id = "approval-bar"' in INDEX_HTML and "position:sticky;top:0;z-index:70" in INDEX_HTML
    assert "/api/v1/approvals" in INDEX_HTML


def test_cli_approvals_list_allow_executes_and_expiry(approvals_on, tmp_path, run_cli):
    home = approvals_on
    g1 = tmp_path / "g1"
    g1.mkdir()
    r = call_tool(home, "supervision_add_project", {"path": str(g1)})
    aid = r["approval_id"]

    code, out, _ = run_cli("approvals", "list", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["count"] == 1 and data["approvals"][0]["id"] == aid

    # CLI 允许同样「允许即执行」
    code, out, _ = run_cli("approvals", "allow", aid)
    assert code == 0 and "已允许" in out and "已按请求执行完成" in out
    assert _registry_ids(home) == ["g1"]
    r2 = call_tool(home, "supervision_add_project", {"path": str(g1), "approval_id": aid})
    assert r2["ok"] is True and r2.get("already_executed") is True

    # 过期：把 pending 的过期时间改到过去 → 带 id 调用报过期；不带 id 会重新发起
    g2 = tmp_path / "g2"
    g2.mkdir()
    r3 = call_tool(home, "supervision_add_project", {"path": str(g2)})
    aid2 = r3["approval_id"]
    store = json.loads((home / "approvals.json").read_text(encoding="utf-8"))
    store["requests"][aid2]["expires_epoch"] = time.time() - 1
    (home / "approvals.json").write_text(json.dumps(store), encoding="utf-8")
    r4 = call_tool(home, "supervision_add_project", {"path": str(g2), "approval_id": aid2})
    assert r4["ok"] is False and "过期" in r4["error"]
    r5 = call_tool(home, "supervision_add_project", {"path": str(g2)})
    assert r5["needs_approval"] is True and r5["approval_id"] != aid2
