"""P6: 方法论模板 ↔ 项目 多对多 + 配置即加载（use 即加载规则通道与命令白名单）。"""

import http.client
import json
import threading

from supervision.server import create_server


def _http(port, method, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = None
    headers = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        return resp.status, json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return resp.status, raw.decode("utf-8", errors="replace")


def _fragment_template(tmp, mid):
    base = tmp / mid
    (base / "rules").mkdir(parents=True)
    (base / "methodology.json").write_text(
        json.dumps({"schema": "methodology/v0", "id": mid, "name": mid, "version": "1.0.0"}),
        encoding="utf-8",
    )
    rule = {
        "id": f"{mid}.no_console",
        "severity": "block",
        "kind": "builtin",
        "when": {"include": ["**/*.ts"]},
        "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
        "message": "禁止 console.log",
        "fix": "删除 console.log",
    }
    (base / "rules" / "a.json").write_text(json.dumps({"rules": [rule]}), encoding="utf-8")
    return base


def _pack_template(tmp, mid, pack_id, rule_id, pattern, bad_line):
    base = tmp / mid
    pack = base / "rulepacks" / pack_id
    (base).mkdir(parents=True, exist_ok=True)
    (base / "methodology.json").write_text(
        json.dumps({"schema": "methodology/v0", "id": mid, "name": mid, "version": "1.0.0"}),
        encoding="utf-8",
    )
    manifest = {
        "schema": "rulepack/v0",
        "id": pack_id,
        "name": pack_id,
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": rule_id,
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": pattern},
                "message": "命中",
                "fix": "修",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    files = {
        "rulepack.json": json.dumps(manifest, ensure_ascii=False),
        "fixtures/good/a.ts": "export const ok = 1;\n",
        "fixtures/bad/a.ts": bad_line,
    }
    for rel, content in files.items():
        p = pack / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


# ---------------------------------------------------------------- 配置即加载 + 程序白名单自动加载


def test_methodology_use_loads_rules_and_program_whitelist(run_cli, tmp_path, examples_dir):
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "kit-game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "shot.png").write_bytes(b"png")
    assert run_cli("add", str(game), "--id", "kit-game")[0] == 0

    # 配置即加载：只绑定模板（不抄规则包 id、不改项目 commands.allow）
    code, out, _ = run_cli("methodology", "use", "export-kit", "--project", "kit-game", "--json")
    assert code == 0 and json.loads(out)["methodologies"] == ["export-kit"]

    code, out, _ = run_cli("check", "--project", "kit-game", "--json")
    assert code == 1
    report = json.loads(out)
    assert report["lane"] == "export-kit"  # 单通道 → 直接输出该通道 report
    assert report["rulepacks"] == [{"id": "export-kit.gates", "version": "1.0.0"}]
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    installed = by_rule["export-kit.gates.program.check_export.installed"]
    assert installed["status"] == "fail" and installed["severity"] == "block"
    run_f = by_rule["export-kit.gates.program.check_export.run"]
    # 关键：命令被模板绑定的白名单自动放行并真正执行（脚本缺失 → python 退出码 2，状态是 fail 而非 error/白名单）
    assert run_f["status"] == "fail", run_f
    assert "白名单" not in run_f["message"]
    assert "退出码 2" in run_f["message"]

    # apply 把程序脚本写入项目（仅缺失时），之后全绿
    assert run_cli("methodology", "apply", "export-kit", "--project", "kit-game")[0] == 0
    assert (game / "scripts" / "check_export.py").is_file()
    code, out, _ = run_cli("check", "--project", "kit-game", "--json")
    assert code == 0 and json.loads(out)["status"] == "green"
    assert run_cli("gate", "--project", "kit-game", "--lane", "export-kit", "--verify-only")[0] == 0


# ---------------------------------------------------------------- 多对多矩阵与多通道


def test_many_to_many_templates_and_projects(run_cli, home, tmp_path, examples_dir):
    tpl_a = _fragment_template(tmp_path, "tpl-a")
    tpl_b = _pack_template(tmp_path, "tpl-b", "tpl.b.pack", "tpl.b.no_debugger", r"\bdebugger\b", "debugger;\n")
    assert run_cli("methodology", "import", str(tpl_a))[0] == 0
    assert run_cli("methodology", "import", str(tpl_b))[0] == 0

    p1 = tmp_path / "p1"
    p2 = tmp_path / "p2"
    p3 = tmp_path / "p3"
    for p, line in ((p1, "console.log(1);\ndebugger;\n"), (p2, "console.log(1);\n"), (p3, "export const ok = 1;\n")):
        (p / "src").mkdir(parents=True)
        (p / "src" / "a.ts").write_text(line, encoding="utf-8")
    for pid, p in (("p1", p1), ("p2", p2), ("p3", p3)):
        assert run_cli("add", str(p), "--id", pid)[0] == 0

    # 一个模板 → 多个项目；一个项目 → 多个模板
    assert run_cli("methodology", "use", "tpl-a", "tpl-b", "--project", "p1")[0] == 0
    assert run_cli("methodology", "use", "tpl-a", "--project", "p2")[0] == 0

    # 矩阵（多对多）
    code, out, _ = run_cli("methodology", "matrix", "--json")
    m = json.loads(out)
    assert m["projects"] == {"p1": ["tpl-a", "tpl-b"], "p2": ["tpl-a"], "p3": []}
    assert m["templates"] == {"tpl-a": ["p1", "p2"], "tpl-b": ["p1"]}
    code, out, _ = run_cli("methodology", "matrix")
    assert "模板 → 项目" in out and "tpl-a" in out and "p1, p2" in out

    # list / show 带绑定项目
    code, out, _ = run_cli("methodology", "list", "--json")
    rows = {r["id"]: r for r in json.loads(out)["methodologies"]}
    assert rows["tpl-a"]["projects"] == ["p1", "p2"]
    assert rows["tpl-b"]["projects"] == ["p1"]
    code, out, _ = run_cli("methodology", "list")
    assert "tpl-a" in out and "p1, p2" in out
    code, out, _ = run_cli("methodology", "show", "tpl-a")
    assert "绑定项目：p1, p2" in out

    # p1：两条模板通道（tpl-a 片段包 unverified→warn；tpl-b 完整包 verified→block）
    code, out, _ = run_cli("check", "--project", "p1", "--json")
    assert code == 1
    multi = json.loads(out)
    assert multi["schema"] == "multi-report/v0"
    lanes = multi["lanes"]
    assert set(lanes.keys()) == {"tpl-a", "tpl-b"}
    a_f = lanes["tpl-a"]["findings"][0]
    assert a_f["rule_id"] == "tpl-a.no_console" and a_f["severity"] == "warn"
    assert lanes["tpl-a"]["status"] == "yellow"
    b_f = lanes["tpl-b"]["findings"][0]
    assert b_f["rule_id"] == "tpl.b.no_debugger" and b_f["severity"] == "block"
    assert lanes["tpl-b"]["status"] == "red"
    assert (home / "projects" / "p1" / "lanes" / "tpl-a" / "state.json").is_file()
    assert (home / "projects" / "p1" / "lanes" / "tpl-b" / "state.json").is_file()

    # p2：单模板通道
    code, out, _ = run_cli("check", "--project", "p2", "--json")
    assert code == 0
    rep2 = json.loads(out)
    assert rep2["lane"] == "tpl-a" and rep2["status"] == "yellow"

    # p3：无任何绑定 → 退出 2 并提示模板机制
    code, out, err = run_cli("check", "--project", "p3")
    assert code == 2 and "方法论模板" in err

    # gate 聚合两条通道
    code, out, _ = run_cli("gate", "--project", "p1", "--format", "json", "--verify-only")
    assert code == 1
    g = json.loads(out)
    assert g["multi_lane"] is True and g["lanes"]["tpl-b"]["ok"] is False

    # 解绑 → 无通道
    assert run_cli("methodology", "unuse", "tpl-a", "--project", "p2", "--json")[0] == 0
    code, out, err = run_cli("check", "--project", "p2")
    assert code == 2

    # 通道 id 冲突：策略与方法论模板同名
    assert run_cli("rulepack", "import", str(tmp_path / "tpl-b" / "rulepacks" / "tpl.b.pack"))[0] == 0
    assert run_cli("strategy", "set", "tpl-b", "--rulepacks", "tpl.b.pack", "--require-review", "release")[0] == 0
    assert run_cli("use", "tpl-b", "--project", "p1")[0] == 0
    code, out, err = run_cli("check", "--project", "p1", "--lane", "tpl-b")
    assert code == 2 and "通道 id 冲突" in err
    assert run_cli("unuse", "tpl-b", "--project", "p1")[0] == 0

    # 删除方法论（彻底删）：自动解除所有绑定 + 删除生成的规则包
    code, out, _ = run_cli("methodology", "remove", "tpl-a", "--json")
    removed = json.loads(out)
    assert removed["unbound_from"] == ["p1"] and removed["bound_projects"] == ["p1"]
    assert "tpl-a.gates" in removed["removed_rulepacks"]
    code, out, _ = run_cli("methodology", "matrix", "--json")
    assert "tpl-a" not in json.loads(out)["templates"]
    code, out, _ = run_cli("check", "--project", "p1", "--json")
    rep_p1 = json.loads(out)
    assert rep_p1["lane"] == "tpl-b"


# ---------------------------------------------------------------- 浏览器接口与页面元素


def test_methodology_binding_api_and_gui(home, tmp_path, examples_dir, run_cli, monkeypatch):
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "api-game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "shot.png").write_bytes(b"png")
    assert run_cli("add", str(game), "--id", "api-game")[0] == 0

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # 绑定 API：不存在模板 → 400；正常绑定 → 行内出现
        code, err = _http(port, "POST", "/api/v1/projects/api-game/methodologies", {"add": ["ghost.tpl"]})
        assert code == 400
        code, res = _http(port, "POST", "/api/v1/projects/api-game/methodologies", {"add": ["export-kit"]})
        assert code == 200 and res["methodologies"] == ["export-kit"]
        code, rows = _http(port, "GET", "/api/v1/projects")
        row = [p for p in rows["projects"] if p["id"] == "api-game"][0]
        assert row["methodologies"] == ["export-kit"]

        # GET /methodologies 带 projects（多对多）
        code, mlist = _http(port, "GET", "/api/v1/methodologies")
        assert mlist["methodologies"][0]["projects"] == ["api-game"]

        # POST check → 模板通道自动加载；未 apply 前 script 缺失 → red
        code, rep = _http(port, "POST", "/api/v1/projects/api-game/check", {})
        assert code == 200 and rep["lane"] == "export-kit" and rep["status"] == "red"
        assert {f["rule_id"] for f in rep["findings"]} == {
            "export-kit.gates.program.check_export.installed",
            "export-kit.gates.program.check_export.run",
        }
        code, rep2 = _http(port, "GET", "/api/v1/projects/api-game/report?lane=export-kit")
        assert code == 200 and rep2["status"] == "red"

        # apply（CLI 同一 home）后 → 绿 + gate lane 通过
        assert run_cli("methodology", "apply", "export-kit", "--project", "api-game")[0] == 0
        code, rep3 = _http(port, "POST", "/api/v1/projects/api-game/check", {})
        assert code == 200 and rep3["status"] == "green"
        code, g = _http(port, "GET", "/api/v1/projects/api-game/gate?stage=pack&lane=export-kit")
        assert code == 200 and g["ok"] is True

        # 解绑最后一个通道后旧通道被归档；再请求 check 返回空结果（不是错误）
        code, res = _http(port, "POST", "/api/v1/projects/api-game/methodologies", {"remove": ["export-kit"]})
        assert code == 200 and res["methodologies"] == []
        code, err = _http(port, "POST", "/api/v1/projects/api-game/check", {})
        assert code == 200 and err.get("lanes") == {}

        # 页面元素：方法论页挂载 UI + 首页模板标记
        code, page = _http(port, "GET", "/methodologies")
        for token in ("m-bind", "m-detach", "绑定到项目", "bind-proj-modal"):
            assert token in page, token
        code, index = _http(port, "GET", "/")
        assert "方法论" in index
        code, detail = _http(port, "GET", "/project/api-game")
        assert "这个项目在查什么" in detail and 'id="checks-tree"' in detail
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)
