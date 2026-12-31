"""P3 GUI/API: project management, report view, gate verify, waivers, methodology page APIs."""

import json
import shutil
import threading
import urllib.error
import urllib.request
import datetime

import pytest

from supervision.server import create_server

FUTURE = (datetime.date.today() + datetime.timedelta(days=15)).isoformat()


def _http(port, method, path, payload=None, headers=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype:
                return resp.status, json.loads(raw.decode("utf-8"))
            return resp.status, raw.decode("utf-8")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return e.code, raw.decode("utf-8", errors="replace")


@pytest.fixture
def env(home, tmp_path, examples_dir, run_cli):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield {"port": srv.server_address[1], "home": home, "examples_dir": examples_dir, "tmp": tmp_path}
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


# ---------------------------------------------------------------- GUI pages


def test_pages_render_gui_controls(env):
    port = env["port"]
    code, html = _http(port, "GET", "/")
    assert code == 200
    for token in ('id="new-project-btn"', 'id="list"', "我的项目", 'id="agent-panel"', "Agent 连接", "/register", "/rulepacks", "/settings", "可交付", "/api/v1/projects"):
        assert token in html, token

    code, html = _http(port, "GET", "/register")
    assert code == 200
    for token in ('id="add-path"', 'id="add-btn"', 'id="add-detect"', 'id="pick-btn"', "登记新项目", "规则包", "方法论"):
        assert token in html, token

    code, html = _http(port, "GET", "/settings")
    assert code == 200
    for token in ('id="llm-save"', 'id="gate-save"', 'id="mcp-copy"', "模型设置", "require_review"):
        assert token in html, token

    code, html = _http(port, "GET", "/rulepacks")
    assert code == 200
    for token in ("导出 zip", "导入规则包", "已验证", "信任", "监理库", "rp-detail"):
        assert token in html, token

    code, html = _http(port, "GET", "/methodologies")
    assert code == 200
    for token in ('id="m-path"', 'id="m-import-btn"', 'id="m-drop"', "导入方法论", "已导入的方法论", "绑定到项目"):
        assert token in html, token


# ---------------------------------------------------------------- project management via API


def test_add_and_remove_project_via_api(env):
    port = env["port"]
    game = env["tmp"] / "external-game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")

    # 登记（等价于 CLI add）→ 随后 check 能直接跑
    code, data = _http(port, "POST", "/api/v1/projects", {"path": str(game), "name": "外部项目"})
    assert code == 200 and data["ok"] is True and data["created"] is True
    pid = data["project"]["id"]
    assert data["project"]["name"] == "外部项目"

    code, data2 = _http(port, "POST", "/api/v1/projects", {"path": str(game)})
    assert code == 200 and data2["created"] is False  # 按路径幂等

    code, err = _http(port, "POST", "/api/v1/projects", {"path": str(env["tmp"] / "nope")})
    assert code == 400 and err["ok"] is False
    code, err = _http(port, "POST", "/api/v1/projects", {})
    assert code == 400

    # 挂载规则包并检查（POST check 带 rulepacks 覆盖）
    code, report = _http(port, "POST", f"/api/v1/projects/{pid}/check", {"rulepacks": ["common.anti-patterns"]})
    assert code == 200 and report["status"] == "red"
    assert any(f["rule_id"] == "common.no_debug_leftover" for f in report["findings"])

    code, rows = _http(port, "GET", "/api/v1/projects")
    row = [p for p in rows["projects"] if p["id"] == pid][0]
    assert row["status"] == "red" and row["findings"]

    # 移除：删登记 + 平台状态，不动项目文件
    assert (env["home"] / "projects" / pid).is_dir()
    code, removed = _http(port, "DELETE", f"/api/v1/projects/{pid}")
    assert code == 200 and removed["ok"] is True and removed["removed_state"] is True
    assert (game / "src" / "app.ts").is_file()
    assert not (env["home"] / "projects" / pid).exists()
    code, err = _http(port, "DELETE", f"/api/v1/projects/{pid}")
    assert code == 404

    # 跨域写操作被拒
    code, err = _http(port, "POST", "/api/v1/projects", {"path": str(game)}, headers={"Origin": "http://evil.example"})
    assert code == 403


# ---------------------------------------------------------------- report.md / gate / waivers


def test_report_md_gate_and_waivers_endpoints(env):
    port = env["port"]
    quest = env["tmp"] / "pixel-quest"
    shutil.copytree(env["examples_dir"] / "games" / "pixel-quest", quest)
    assert _http(port, "POST", "/api/v1/projects", {"path": str(quest)})[0] == 200

    # 尚无报告
    code, err = _http(port, "GET", "/api/v1/projects/pixel-quest/report.md")
    assert code == 404
    code, gate = _http(port, "GET", "/api/v1/projects/pixel-quest/gate?stage=pack")
    assert code == 200 and gate["ok"] is False
    assert [r["code"] for r in gate["reasons"]] == ["no_report"]
    assert gate["verify_only"] is True

    # 检查 → report.md 可读
    code, report = _http(port, "POST", "/api/v1/projects/pixel-quest/check")
    assert code == 200 and report["status"] == "red"
    code, md = _http(port, "GET", "/api/v1/projects/pixel-quest/report.md")
    assert code == 200 and "# 评审卡 — pixel-quest" in md and "art.naming.snake_case" in md

    # 门禁验证（坏项目 → ok false + blocks）
    code, gate = _http(port, "GET", "/api/v1/projects/pixel-quest/gate?stage=export")
    assert code == 200 and gate["ok"] is False and gate["stage"] == "export"
    assert any(b["rule_id"] == "art.naming.snake_case" for b in gate["blocks"])
    code, err = _http(port, "GET", "/api/v1/projects/pixel-quest/gate?stage=bogus")
    assert code == 400

    # 豁免通过 API 添加 → 台账进入 projects 行 → 重新检查 waived 生效
    code, w = _http(
        port, "POST", "/api/v1/projects/pixel-quest/waivers",
        {"rule": "common.no_debug_leftover", "glob": "src/*.ts", "reason": "下批清理", "owner": "me", "expires": FUTURE},
    )
    assert code == 200 and w["ok"] is True and w["status"] == "active" and w["days"] == 15
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = [p for p in rows["projects"] if p["id"] == "pixel-quest"][0]
    assert row["waivers"][0]["rule"] == "common.no_debug_leftover"
    assert row["waivers"][0]["status"] == "active" and row["waivers"][0]["source"] == "waivers.json"

    code, report2 = _http(port, "POST", "/api/v1/projects/pixel-quest/check")
    assert report2["summary"]["waived"] == 1 and report2["summary"]["block"] == 2

    # 非法豁免 → 400
    code, err = _http(
        port, "POST", "/api/v1/projects/pixel-quest/waivers",
        {"rule": "x", "glob": "*", "reason": "r", "expires": "2030/01/01"},
    )
    assert code == 400
    code, err = _http(
        port, "POST", "/api/v1/projects/ghost/waivers",
        {"rule": "x", "glob": "*", "reason": "r", "expires": FUTURE},
    )
    assert code == 404


# ---------------------------------------------------------------- methodology API


def test_methodology_api_import_show_apply_remove(env):
    port = env["port"]
    src = env["examples_dir"] / "methodologies" / "export-kit"

    code, data = _http(port, "POST", "/api/v1/methodologies/import", {"path": str(src)})
    assert code == 200 and data["ok"] is True
    assert data["methodology"]["id"] == "export-kit"
    assert data["methodology"]["rulepacks"] == ["export-kit.gates"]

    code, listed = _http(port, "GET", "/api/v1/methodologies")
    assert [m["id"] for m in listed["methodologies"]] == ["export-kit"]

    code, shown = _http(port, "GET", "/api/v1/methodologies/export-kit")
    assert code == 200 and shown["methodology"]["programs"][0]["run"] == ["python3", "scripts/check_export.py"]
    assert len(shown["methodology"]["gates"]) == 2

    code, err = _http(port, "GET", "/api/v1/methodologies/ghost")
    assert code == 404

    # 登记项目 → apply → check 触发其程序
    game = env["tmp"] / "kit-game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "temp.tmp").write_text("x", encoding="utf-8")
    assert _http(port, "POST", "/api/v1/projects", {"path": str(game), "id": "kit-game"})[0] == 200

    code, applied = _http(port, "POST", "/api/v1/methodologies/apply", {"id": "export-kit", "project": "kit-game"})
    assert code == 200 and applied["ok"] is True
    assert applied["programs"][0]["status"] == "copied"
    assert applied["mounted"] == ["export-kit.gates"]
    assert applied["allowed"] == [{"bin": "python3", "args_prefix": ["scripts/check_export.py"]}]
    assert (game / "scripts" / "check_export.py").is_file()

    code, report = _http(port, "POST", "/api/v1/projects/kit-game/check")
    assert report["status"] == "red"
    assert any(f["rule_id"] == "export-kit.gates.program.check_export.run" for f in report["findings"])

    (game / "export" / "temp.tmp").unlink()
    code, report = _http(port, "POST", "/api/v1/projects/kit-game/check")
    assert report["status"] == "green"
    code, gate = _http(port, "GET", "/api/v1/projects/kit-game/gate?stage=export")
    assert gate["ok"] is True

    # 移除方法论 → 同时卸载规则包
    code, removed = _http(port, "POST", "/api/v1/methodologies/remove", {"id": "export-kit"})
    assert code == 200 and removed["removed_rulepacks"] == ["export-kit.gates"]
    code, listed = _http(port, "GET", "/api/v1/methodologies")
    assert listed["methodologies"] == []
    code, err = _http(port, "POST", "/api/v1/methodologies/remove", {"id": "export-kit"})
    assert code == 404


# ---------------------------------------------------------------- P3 item 2: report history + config editor


def test_reports_history_and_config_editor_api(env):
    port = env["port"]
    game = env["tmp"] / "hist-game"
    (game / "src").mkdir(parents=True)
    (game / "docs").mkdir()
    (game / "docs" / "PRD.md").write_text("# PRD\n## 验收清单\n- [x] ok\n", encoding="utf-8")
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert _http(port, "POST", "/api/v1/projects", {"path": str(game), "id": "hist-game"})[0] == 200

    # 尚未检查：报告历史为空
    code, data = _http(port, "GET", "/api/v1/projects/hist-game/reports")
    assert code == 200 and data["ok"] is True and data["reports"] == []

    # 第一次检查（红）→ 修复 → 第二次（绿）
    code, _r1 = _http(port, "POST", "/api/v1/projects/hist-game/check", {"rulepacks": ["common.anti-patterns"]})
    assert _r1["status"] == "red"
    (game / "src" / "app.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    code, r2 = _http(port, "POST", "/api/v1/projects/hist-game/check", {"rulepacks": ["common.anti-patterns"]})
    assert r2["status"] == "green"

    code, data = _http(port, "GET", "/api/v1/projects/hist-game/reports")
    reports = data["reports"]
    assert len(reports) == 2
    assert reports[0]["status"] == "green" and reports[1]["status"] == "red"  # 新的在前
    old_ts = reports[1]["name"]
    code, md_old = _http(port, "GET", f"/api/v1/projects/hist-game/report.md?ts={old_ts}")
    assert code == 200 and "# 评审卡 — hist-game" in md_old and "red（" in md_old
    code, md_new = _http(port, "GET", "/api/v1/projects/hist-game/report.md")
    assert code == 200 and "green（" in md_new
    code, err = _http(port, "GET", "/api/v1/projects/hist-game/report.md?ts=../evilt")
    assert code == 404
    code, err = _http(port, "GET", "/api/v1/projects/hist-game/report.md?ts=nope")
    assert code == 404

    # 项目配置读取（未创建 → 返回默认模板）
    code, cfg = _http(port, "GET", "/api/v1/projects/hist-game/config")
    assert code == 200 and cfg["exists"] is False and cfg["errors"] == []
    assert cfg["config"]["schema"] == "project/v0" and cfg["config"]["rulepacks"] == []

    # 保存配置 → 落盘 .supervision/project.json → 项目行反映挂载
    new_cfg = {
        "schema": "project/v0",
        "assets": ["assets"],
        "docs": [],
        "source": ["src"],
        "ignore": ["dist"],
        "rulepacks": ["common.anti-patterns"],
        "commands": {"allow": []},
        "trust": {"scripts": False, "llm": False},
        "waivers": [],
    }
    code, saved = _http(port, "POST", "/api/v1/projects/hist-game/config", {"config": new_cfg})
    assert code == 200 and saved["ok"] is True
    assert (game / ".supervision" / "project.json").is_file()
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = [p for p in rows["projects"] if p["id"] == "hist-game"][0]
    assert "common.anti-patterns" in row["rulepacks"]
    code, cfg2 = _http(port, "GET", "/api/v1/projects/hist-game/config")
    assert cfg2["exists"] is True and cfg2["errors"] == [] and cfg2["config"]["assets"] == ["assets"]

    # 校验失败带字段路径
    code, err = _http(port, "POST", "/api/v1/projects/hist-game/config", {"config": {"schema": "project/v0", "rulepacks": "nope"}})
    assert code == 400 and "rulepacks" in json.dumps(err["errors"])
    code, err = _http(
        port, "POST", "/api/v1/projects/hist-game/config",
        {"config": {"schema": "project/v0", "waivers": [{"rule": "x"}]}},
    )
    assert code == 400 and any(e.startswith("waivers[0]") for e in err["errors"])
    code, err = _http(port, "POST", "/api/v1/projects/hist-game/config", {"config": "not-an-object"})
    assert code == 400

    # 页面元素存在（项目详情页：历史报告下拉 + 项目配置编辑器 + 监理日志）
    code, html = _http(port, "GET", "/project/hist-game")
    assert code == 200
    for token in ("历史报告", "mdToHtml", "toggleReport", "监理日志", "可交付", "自动判定", "豁免记录", "loadChecks", "refreshLive"):
        assert token in html, token


def test_signoffs_rulepack_uninstall_and_gui_tokens(env):
    port = env["port"]
    game = env["tmp"] / "ui-game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert _http(port, "POST", "/api/v1/projects", {"path": str(game), "id": "ui-game"})[0] == 200

    # 签核 API
    code, w = _http(
        port, "POST", "/api/v1/projects/ui-game/signoffs",
        {"rule": "x.review", "glob": "src/*.ts", "reason": "人工复核", "owner": "me"},
    )
    assert code == 200 and w["ok"] is True and w["status"] == "active" and w["days"] is None
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = [p for p in rows["projects"] if p["id"] == "ui-game"][0]
    assert row["signoffs"][0]["rule"] == "x.review" and row["signoffs"][0]["status"] == "active"
    code, err = _http(
        port, "POST", "/api/v1/projects/ui-game/signoffs",
        {"rule": "x", "reason": "r", "expires": "2030/01/01"},
    )
    assert code == 400
    code, err = _http(port, "POST", "/api/v1/projects/ui-game/signoffs", {"rule": "", "reason": ""})
    assert code == 400
    code, err = _http(port, "POST", "/api/v1/projects/ghost/signoffs", {"rule": "x", "reason": "r"})
    assert code == 404

    # 规则包卸载 API
    code, packs = _http(port, "GET", "/api/v1/rulepacks")
    target = sorted(p["id"] for p in packs["packs"])[0]
    code, rm = _http(port, "DELETE", f"/api/v1/rulepacks/{target}")
    assert code == 200 and rm["ok"] is True and rm["removed_dir"] is True
    code, packs = _http(port, "GET", "/api/v1/rulepacks")
    assert target not in {p["id"] for p in packs["packs"]}
    code, err = _http(port, "DELETE", "/api/v1/rulepacks/ghost.pack")
    assert code == 404

    # 页面元素：签核表单 / 门禁阶段在项目详情页；规则包卸载 / 策略挂载在监理库
    code, html = _http(port, "GET", "/project/ui-game")
    for token in ("p-deliver", "btn-bind", "f-waive", "f-confirm", "人工确认", "豁免记录"):
        assert token in html, token
    for gone in ('id="btn-gate"', 'id="btn-check"'):
        assert gone not in html, gone
    code, html = _http(port, "GET", "/rulepacks")
    assert "rp-rm" in html
    code, html = _http(port, "GET", "/strategies")
    for token in ("rp-compose", "compose-modal", "组合规则包", "绑定到项目", "bind-proj-modal", "规则 · 最小单元"):
        assert token in html, token

def test_project_rows_expose_hook_installed_flag(env, tmp_path):
    port = env["port"]
    game = tmp_path / "hookless-game"
    game.mkdir()
    code, res = _http(port, "POST", "/api/v1/projects", {"path": str(game), "id": "hookless-game"})
    assert code == 200 and res["ok"] is True
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "hookless-game")
    assert row["hooks"]["installed"] is False and row["hooks"]["agents"] == []

    code, r = _http(port, "POST", "/api/v1/agent-hooks", {"action": "install", "project": "hookless-game", "scope": "project"})
    assert code == 200 and r["ok"] is True
    code, rows = _http(port, "GET", "/api/v1/projects")
    row = next(p for p in rows["projects"] if p["id"] == "hookless-game")
    assert row["hooks"]["installed"] is True and row["hooks"]["agents"]
