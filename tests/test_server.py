"""P1-4 local HTTP server: status page + API; P1-7 report command."""

import http.client
import json
import shutil
import threading
import urllib.error
import urllib.request

import pytest

from supervision.server import create_server


def _copy_game(tmp_path, examples_dir, name):
    dest = tmp_path / name
    shutil.copytree(examples_dir / "games" / name, dest)
    return dest


def _http(port, method, path, payload=None, headers=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype:
                return resp.status, json.loads(body)
            return resp.status, body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, body


@pytest.fixture
def env(home, tmp_path, examples_dir, run_cli):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    quest = _copy_game(tmp_path, examples_dir, "pixel-quest")
    farm = _copy_game(tmp_path, examples_dir, "tiny-farm")
    assert run_cli("add", str(quest))[0] == 0
    assert run_cli("add", str(farm))[0] == 0

    server = create_server(home, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {"port": port, "home": home, "quest": quest, "farm": farm, "server": server}
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


# ---------------------------------------------------------------- API


def test_health_projects_and_check_api(env):
    port = env["port"]

    code, health = _http(port, "GET", "/api/v1/health")
    assert code == 200 and health["ok"] is True and health["name"] == "supervision"

    code, data = _http(port, "GET", "/api/v1/projects")
    assert code == 200
    rows = {p["id"]: p for p in data["projects"]}
    assert set(rows) == {"pixel-quest", "tiny-farm"}
    assert rows["pixel-quest"]["status"] == "unknown"
    assert sorted(rows["pixel-quest"]["rulepacks"]) == ["art.pixel-basics", "common.anti-patterns"]

    # 没有报告时 404
    code, err = _http(port, "GET", "/api/v1/projects/pixel-quest/report")
    assert code == 404 and err["ok"] is False
    code, err = _http(port, "GET", "/api/v1/projects/nope/report")
    assert code == 404

    # POST check → 返回 report（红项目 status red）
    code, report = _http(port, "POST", "/api/v1/projects/pixel-quest/check", payload={})
    assert code == 200
    assert report["project"] == "pixel-quest"
    assert report["status"] == "red"
    assert report["summary"]["block"] == 3

    code, report2 = _http(port, "POST", "/api/v1/projects/tiny-farm/check")
    assert code == 200 and report2["status"] == "green"

    # 报告落盘 + report 端点 + projects 状态同步
    reports = list((env["home"] / "projects" / "pixel-quest" / "reports").glob("*.json"))
    assert len(reports) == 1
    code, latest = _http(port, "GET", "/api/v1/projects/pixel-quest/report")
    assert code == 200 and latest["manifest_hash"] == report["manifest_hash"]
    code, data = _http(port, "GET", "/api/v1/projects")
    rows = {p["id"]: p for p in data["projects"]}
    assert rows["pixel-quest"]["status"] == "red"
    assert rows["tiny-farm"]["status"] == "green"
    assert rows["pixel-quest"]["findings"][0]["rule_id"]
    assert rows["pixel-quest"]["summary"]["block"] == 3

    # 未知项目 check → 404
    code, err = _http(port, "POST", "/api/v1/projects/ghost/check", payload={})
    assert code == 404


def test_cross_origin_and_host_guards(env):
    port = env["port"]
    # 跨域写操作：拒绝
    code, err = _http(
        port, "POST", "/api/v1/projects/tiny-farm/check", payload={}, headers={"Origin": "http://evil.example"}
    )
    assert code == 403 and "跨域" in err["error"]
    assert not list((env["home"] / "projects" / "tiny-farm" / "reports").glob("*.json"))

    # 同源写操作：允许
    code, report = _http(
        port,
        "POST",
        "/api/v1/projects/tiny-farm/check",
        payload={},
        headers={"Origin": f"http://127.0.0.1:{port}"},
    )
    assert code == 200 and report["status"] == "green"

    # 伪造 Host（DNS rebinding 防护）：拒绝
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/api/v1/health", headers={"Host": "evil.example"})
    resp = conn.getresponse()
    assert resp.status == 403
    resp.read()
    conn.close()

    # 未知路由
    code, err = _http(port, "GET", "/api/v1/nope")
    assert code == 404


def test_status_page_html(env):
    port = env["port"]
    code, html = _http(port, "GET", "/")
    assert code == 200
    assert "Project Supervision" in html
    assert "检查次数" in html and "可交付" in html
    assert "/rulepacks" in html
    assert "/api/v1/projects" in html

    code, html = _http(port, "GET", "/rulepacks")
    assert code == 200
    assert "规则包" in html and "自检通过" in html and "信任" in html

    code, packs = _http(port, "GET", "/api/v1/rulepacks")
    assert code == 200
    assert sorted(p["id"] for p in packs["packs"]) == ["art.pixel-basics", "common.anti-patterns"]


def test_serve_rejects_non_loopback_bind(run_cli):
    code, out, err = run_cli("serve", "--host", "0.0.0.0", "--port", "0")
    assert code == 2
    assert "回环" in err


# ---------------------------------------------------------------- P1-7 report command


def test_report_command_prints_latest(env, run_cli, monkeypatch):
    # 尚未检查 → 退出 2
    code, out, err = run_cli("report", "--project", "pixel-quest")
    assert code == 2 and "尚无报告" in err

    assert _http(env["port"], "POST", "/api/v1/projects/pixel-quest/check")[0] == 200

    code, out, _ = run_cli("report", "--project", "pixel-quest")
    assert code == 0
    assert "# 评审卡 — pixel-quest" in out
    assert "art.naming.snake_case" in out

    code, out, _ = run_cli("report", "--project", "pixel-quest", "--json")
    report = json.loads(out)
    assert report["schema"] == "report/v0" and report["status"] == "red"

    opened = {}
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", lambda url: opened.setdefault("url", url) or True)
    code, out, _ = run_cli("report", "--project", "pixel-quest", "--open")
    assert code == 0
    assert "已在浏览器打开" in out
    assert opened["url"].startswith("file://") and opened["url"].endswith(".md")
