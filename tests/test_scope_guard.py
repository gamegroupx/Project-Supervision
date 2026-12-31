"""通用级 vs 项目级：归属字段校验 + 跨项目绑定/引用/勾选拦截。"""

import http.client
import json
import threading

import pytest

from supervision import methodology as meth
from supervision import rulepack as rp
from supervision.config import ConfigError, load_registry
from supervision.server import create_server
from supervision.service import add_project, attach_methodology, attach_rulepack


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


def _pack_manifest(pack_id, *, scope=None, project=None, rule_id=None):
    m = {
        "schema": "rulepack/v0",
        "id": pack_id,
        "name": pack_id,
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": rule_id or f"{pack_id}.readme",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["README.md"]},
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": "缺少 README",
                "fix": "补 README",
            }
        ],
    }
    if scope is not None:
        m["scope"] = scope
    if project is not None:
        m["project"] = project
    return m


def _add_proj(tmp_path, run_cli, pid):
    d = tmp_path / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("# x\n", encoding="utf-8")
    assert run_cli("add", str(d), "--id", pid)[0] == 0
    return d


# ---------------------------------------------------------------- manifest 校验


def test_scope_fields_validated_on_rulepack_import(home, tmp_path, write_pack, run_cli):
    bad1 = write_pack(tmp_path / "bad1", _pack_manifest("bad1.pack", scope="project"))
    code, _out, err = run_cli("rulepack", "import", str(bad1))
    assert code == 2 and "项目级" in err and "归属项目" in err

    bad2 = write_pack(tmp_path / "bad2", _pack_manifest("bad2.pack", scope="generic", project="proj-a"))
    code, _out, err = run_cli("rulepack", "import", str(bad2))
    assert code == 2 and "通用级" in err

    bad3 = write_pack(tmp_path / "bad3", _pack_manifest("bad3.pack", scope="weird"))
    code, _out, err = run_cli("rulepack", "import", str(bad3))
    assert code == 2 and "scope" in err

    ok1 = write_pack(tmp_path / "ok1", _pack_manifest("ok1.pack", scope="project", project="proj-a"))
    assert run_cli("rulepack", "import", str(ok1))[0] == 0
    # 只写 project 不写 scope 也按项目级处理
    ok2 = write_pack(tmp_path / "ok2", _pack_manifest("ok2.pack", project="proj-a"))
    assert run_cli("rulepack", "import", str(ok2))[0] == 0
    meta = next(p for p in rp.list_installed(home) if p["id"] == "ok2.pack")
    assert rp.installed_pack_scope(home, meta) == {"scope": "project", "project": "proj-a"}


# ---------------------------------------------------------------- 规则包跨项目拦截


def test_project_pack_blocked_for_other_projects(home, tmp_path, write_pack, run_cli):
    _add_proj(tmp_path, run_cli, "proj-a")
    _add_proj(tmp_path, run_cli, "proj-b")

    src = write_pack(
        tmp_path / "pa",
        _pack_manifest("proj-a.checks", scope="project", project="proj-a", rule_id="proj-a.checks.readme"),
    )
    assert run_cli("rulepack", "import", str(src))[0] == 0

    # 别的项目：绑定被拒
    with pytest.raises(ConfigError) as ei:
        attach_rulepack(home, "proj-b", "proj-a.checks")
    assert "项目级" in str(ei.value) and "proj-a" in str(ei.value)

    # 自己的项目：可以绑
    attach_rulepack(home, "proj-a", "proj-a.checks")

    # 解析期兜底：手工把 id 写进别的项目配置也跑不起来
    with pytest.raises(ConfigError) as ei:
        rp.resolve_project_packs(["proj-a.checks"], home, project_id="proj-b")
    assert "项目级" in str(ei.value)
    assert rp.resolve_project_packs(["proj-a.checks"], home, project_id="proj-a")

    # 登记新项目时带别人的项目级规则包也被拒，且不会留下脏登记
    d = tmp_path / "proj-c"
    d.mkdir()
    with pytest.raises(ConfigError) as ei:
        add_project(home, str(d), project_id="proj-c", rulepacks=["proj-a.checks"])
    assert "项目级" in str(ei.value)
    assert all(e["id"] != "proj-c" for e in load_registry(home).get("projects", []))


def test_compose_inherits_project_scope(home, tmp_path, write_pack, run_cli):
    _add_proj(tmp_path, run_cli, "proj-a")
    _add_proj(tmp_path, run_cli, "proj-b")

    pa = write_pack(
        tmp_path / "pa",
        _pack_manifest("proj-a.checks", scope="project", project="proj-a", rule_id="proj-a.checks.readme"),
    )
    pb = write_pack(
        tmp_path / "pb",
        _pack_manifest("proj-b.checks", scope="project", project="proj-b", rule_id="proj-b.checks.readme"),
    )
    gen = write_pack(tmp_path / "gen", _pack_manifest("gen.checks", rule_id="gen.checks.readme"))
    for p in (pa, pb, gen):
        assert run_cli("rulepack", "import", str(p))[0] == 0

    # 引用了项目级规则 → 组合包继承项目归属，只能绑同一个项目
    comp = rp.compose_rulepack(home, name="A 严格版", rules=[{"ref": "proj-a.checks.readme"}])
    assert comp["manifest"].get("scope") == "project"
    assert comp["manifest"].get("project") == "proj-a"
    comp_id = comp["pack"]["id"]
    with pytest.raises(ConfigError):
        attach_rulepack(home, "proj-b", comp_id)
    attach_rulepack(home, "proj-a", comp_id)

    # 纯通用规则 → 组合包仍是通用级，任何项目可绑
    gcomp = rp.compose_rulepack(home, name="通用严格版", rules=[{"ref": "gen.checks.readme"}])
    assert "scope" not in gcomp["manifest"] and "project" not in gcomp["manifest"]
    attach_rulepack(home, "proj-b", gcomp["pack"]["id"])

    # 不能把两个项目的项目级规则混进同一个组合包
    with pytest.raises(rp.PackError) as ei:
        rp.compose_rulepack(
            home,
            name="混合",
            rules=[{"ref": "proj-a.checks.readme"}, {"ref": "proj-b.checks.readme"}],
        )
    assert any("项目级" in x for x in ei.value.errors)


# ---------------------------------------------------------------- 项目级方法论


def _scoped_methodology_dir(base, mid, project):
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "methodology/v0",
        "id": mid,
        "name": mid,
        "version": "1.0.0",
        "scope": "project",
        "project": project,
    }
    (base / "methodology.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (base / "rules").mkdir(exist_ok=True)
    rule = {
        "id": f"{mid}.readme",
        "severity": "warn",
        "kind": "builtin",
        "when": {"include": ["README.md"]},
        "check": {"type": "exists", "paths": ["README.md"]},
        "message": "缺少 README",
        "fix": "补 README",
    }
    (base / "rules" / "a.json").write_text(json.dumps({"rules": [rule]}, ensure_ascii=False), encoding="utf-8")
    return base


def test_project_scoped_methodology_cannot_bind_other_projects(home, tmp_path, run_cli):
    a_dir = _add_proj(tmp_path, run_cli, "proj-a")
    b_dir = _add_proj(tmp_path, run_cli, "proj-b")

    src = _scoped_methodology_dir(tmp_path / "m-a", "m-a", "proj-a")
    res = meth.import_methodology(str(src), home)
    assert res["methodology"]["scope"] == "project"
    assert res["methodology"]["project"] == "proj-a"
    gate_pack = "m-a.gates"

    listed = {m["id"]: m for m in meth.list_methodologies(home)}
    assert listed["m-a"]["scope"] == "project" and listed["m-a"]["project"] == "proj-a"

    # 生成的门禁包随方法论继承项目级 → 别的项目不能绑/不能解析
    meta = next(p for p in rp.list_installed(home) if p["id"] == gate_pack)
    assert rp.installed_pack_scope(home, meta) == {"scope": "project", "project": "proj-a"}
    with pytest.raises(ConfigError):
        attach_rulepack(home, "proj-b", gate_pack)
    with pytest.raises(ConfigError):
        rp.resolve_project_packs([gate_pack], home, project_id="proj-b")

    # 方法论本身：别的项目绑不了，自己的项目可以
    with pytest.raises(ConfigError) as ei:
        attach_methodology(home, "proj-b", "m-a")
    assert "项目级" in str(ei.value)
    attach_methodology(home, "proj-a", "m-a")

    # apply 到别的项目同样被拒
    with pytest.raises(ConfigError) as ei:
        meth.apply_methodology(home, "m-a", b_dir)
    assert "项目级" in str(ei.value)

    # 清单校验：项目级必须写归属项目
    bad = tmp_path / "m-bad"
    bad.mkdir()
    (bad / "methodology.json").write_text(
        json.dumps({"schema": "methodology/v0", "id": "m-bad", "name": "m-bad", "version": "1.0.0", "scope": "project"}),
        encoding="utf-8",
    )
    with pytest.raises(rp.PackError) as ei:
        meth.import_methodology(str(bad), home)
    assert any("归属项目" in x for x in ei.value.errors)


# ---------------------------------------------------------------- HTTP：列表字段 + 绑定拒绝


def test_http_lists_expose_scope_and_reject_foreign_binding(home, tmp_path, write_pack, run_cli, monkeypatch):
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    _add_proj(tmp_path, run_cli, "proj-a")
    _add_proj(tmp_path, run_cli, "proj-b")
    pa = write_pack(
        tmp_path / "pa",
        _pack_manifest("proj-a.checks", scope="project", project="proj-a", rule_id="proj-a.checks.readme"),
    )
    gen = write_pack(tmp_path / "gen", _pack_manifest("gen.checks", rule_id="gen.checks.readme"))
    assert run_cli("rulepack", "import", str(pa))[0] == 0
    assert run_cli("rulepack", "import", str(gen))[0] == 0
    assert run_cli("methodology", "import", str(_scoped_methodology_dir(tmp_path / "m-a", "m-a", "proj-a")))[0] == 0

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        code, rows = _http(port, "GET", "/api/v1/rulepacks")
        assert code == 200
        by_id = {p["id"]: p for p in rows["packs"]}
        assert by_id["proj-a.checks"]["scope"] == "project"
        assert by_id["proj-a.checks"]["project"] == "proj-a"
        assert by_id["proj-a.checks"]["project_name"] == "proj-a"
        assert by_id["gen.checks"]["scope"] == "generic"
        assert by_id["gen.checks"]["project"] is None

        code, detail = _http(port, "GET", "/api/v1/rulepacks/proj-a.checks")
        assert code == 200 and detail["pack"]["scope"] == "project" and detail["pack"]["project"] == "proj-a"

        code, mlist = _http(port, "GET", "/api/v1/methodologies")
        mrow = next(m for m in mlist["methodologies"] if m["id"] == "m-a")
        assert mrow["scope"] == "project" and mrow["project"] == "proj-a"

        # 其它项目绑定 → 400，点名项目级
        code, res = _http(port, "POST", "/api/v1/projects/proj-b/rulepacks", {"add": ["proj-a.checks"]})
        assert code == 400 and "项目级" in res["error"]
        code, res = _http(port, "POST", "/api/v1/projects/proj-b/methodologies", {"add": ["m-a"]})
        assert code == 400 and "项目级" in res["error"]

        # 自己的项目 → 200
        code, res = _http(port, "POST", "/api/v1/projects/proj-a/rulepacks", {"add": ["proj-a.checks"]})
        assert code == 200 and "proj-a.checks" in res["rulepacks"]
        code, res = _http(port, "POST", "/api/v1/projects/proj-a/methodologies", {"add": ["m-a"]})
        assert code == 200 and res["methodologies"] == ["m-a"]

        # 通用包任何项目可绑
        code, res = _http(port, "POST", "/api/v1/projects/proj-b/rulepacks", {"add": ["gen.checks"]})
        assert code == 200 and "gen.checks" in res["rulepacks"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- 界面文案（库页区分两级）


def test_library_ui_distinguishes_generic_and_project_scopes():
    from supervision.pages import LIBRARY_HTML, PROJECT_HTML, REGISTER_HTML

    for token in ("通用级", "项目级", "任何项目均可绑定", "仅属于某个项目", "不能勾选", "也不能引用其规则"):
        assert token in LIBRARY_HTML, token
    # 通用级 / 项目级 用 tab 切换（不是平铺）
    for token in (
        'id="rp-scope-tabs"', 'id="m-scope-tabs"',
        'class="scope-tab on" data-scope="generic"', 'data-scope="project"',
        'id="rp-scope-note"', 'id="m-scope-note"',
    ):
        assert token in LIBRARY_HTML, token
    for token in ("仅本项目可用", "属于其他项目的项目级内容，不在此列出", "其他项目不能勾选"):
        assert token in PROJECT_HTML, token
    assert "项目级" in REGISTER_HTML


# ---------------------------------------------------------------- MCP / CLI：导入时的层级由 agent 决定


def test_mcp_import_and_create_accept_scope_choice(home, tmp_path, write_pack, run_cli):
    from supervision.mcp_server import call_tool

    _add_proj(tmp_path, run_cli, "proj-a")
    _add_proj(tmp_path, run_cli, "proj-b")

    # import_rulepack：清单没写层级 → agent 用 scope/project 参数决定为项目级
    src = write_pack(tmp_path / "mp", _pack_manifest("mcp-proj.pack", rule_id="mcp-proj.pack.readme"))
    res = call_tool(home, "supervision_import_rulepack", {"path": str(src), "scope": "project", "project": "proj-a"})
    assert res["ok"] is True, res
    assert res["pack"]["scope"] == "project" and res["pack"]["project"] == "proj-a"
    # 源目录的清单不被改写（只改安装副本）
    assert "scope" not in json.loads((src / "rulepack.json").read_text(encoding="utf-8"))
    with pytest.raises(ConfigError):
        attach_rulepack(home, "proj-b", "mcp-proj.pack")
    attach_rulepack(home, "proj-a", "mcp-proj.pack")

    # 不给 scope/project → 缺省通用级
    gen = write_pack(tmp_path / "mg", _pack_manifest("mcp-gen.pack", rule_id="mcp-gen.pack.readme"))
    res2 = call_tool(home, "supervision_import_rulepack", {"path": str(gen)})
    assert res2["ok"] is True and res2["pack"]["scope"] == "generic" and res2["pack"]["project"] is None
    attach_rulepack(home, "proj-b", "mcp-gen.pack")

    # scope=project 缺 project → 报错（不装）
    bad = write_pack(tmp_path / "mb", _pack_manifest("mcp-bad.pack", rule_id="mcp-bad.pack.readme"))
    res3 = call_tool(home, "supervision_import_rulepack", {"path": str(bad), "scope": "project"})
    assert res3["ok"] is False and "project" in res3["error"]
    assert all(p["id"] != "mcp-bad.pack" for p in rp.list_installed(home))

    # rulepack_create：agent 传 scope/project → 写进 manifest
    manifest = _pack_manifest("mcp-created.pack", rule_id="mcp-created.pack.readme")
    res4 = call_tool(home, "supervision_rulepack_create", {"manifest": manifest, "scope": "project", "project": "proj-a"})
    assert res4["ok"] is True and res4["pack"]["scope"] == "project" and res4["pack"]["project"] == "proj-a"
    with pytest.raises(ConfigError):
        attach_rulepack(home, "proj-b", "mcp-created.pack")
    attach_rulepack(home, "proj-a", "mcp-created.pack")
    manifest2 = _pack_manifest("mcp-created-gen.pack", rule_id="mcp-created-gen.pack.readme")
    res5 = call_tool(home, "supervision_rulepack_create", {"manifest": manifest2})
    assert res5["ok"] is True and res5["pack"]["scope"] == "generic"

    # 列表接口带 scope/project
    rows = {p["id"]: p for p in call_tool(home, "supervision_rulepack_list", {})["packs"]}
    assert rows["mcp-proj.pack"]["scope"] == "project" and rows["mcp-proj.pack"]["project"] == "proj-a"
    assert rows["mcp-gen.pack"]["scope"] == "generic" and rows["mcp-gen.pack"]["project"] is None

    # CLI 对齐：--scope/--project
    clip = write_pack(tmp_path / "mc", _pack_manifest("cli-proj.pack", rule_id="cli-proj.pack.readme"))
    code, _out, _err = run_cli("rulepack", "import", str(clip), "--scope", "project", "--project", "proj-a")
    assert code == 0
    meta = next(p for p in rp.list_installed(home) if p["id"] == "cli-proj.pack")
    assert rp.installed_pack_scope(home, meta) == {"scope": "project", "project": "proj-a"}
    code2, _o, err2 = run_cli("rulepack", "import", str(clip), "--scope", "project")
    assert code2 == 2 and "project" in err2


def test_mcp_import_methodology_accepts_scope_choice(home, tmp_path, run_cli):
    from supervision.mcp_server import call_tool

    _add_proj(tmp_path, run_cli, "proj-a")
    _add_proj(tmp_path, run_cli, "proj-b")

    rule = {
        "id": "m-plain.readme",
        "severity": "warn",
        "kind": "builtin",
        "when": {"include": ["README.md"]},
        "check": {"type": "exists", "paths": ["README.md"]},
        "message": "缺少 README",
        "fix": "补 README",
    }
    base = tmp_path / "m-plain"
    base.mkdir()
    (base / "methodology.json").write_text(
        json.dumps({"schema": "methodology/v0", "id": "m-plain", "name": "m-plain", "version": "1.0.0"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (base / "rules").mkdir()
    (base / "rules" / "a.json").write_text(json.dumps({"rules": [rule]}, ensure_ascii=False), encoding="utf-8")

    res = call_tool(home, "supervision_import_methodology", {"path": str(base), "scope": "project", "project": "proj-a"})
    assert res["ok"] is True, res
    assert res["methodology"]["scope"] == "project" and res["methodology"]["project"] == "proj-a"
    # 生成的门禁包继承项目级 → 别的项目绑不了
    meta = next(p for p in rp.list_installed(home) if p["id"] == "m-plain.gates")
    assert rp.installed_pack_scope(home, meta) == {"scope": "project", "project": "proj-a"}
    with pytest.raises(ConfigError):
        attach_methodology(home, "proj-b", "m-plain")
    with pytest.raises(ConfigError):
        attach_rulepack(home, "proj-b", "m-plain.gates")
    attach_methodology(home, "proj-a", "m-plain")

    rows = {m["id"]: m for m in call_tool(home, "supervision_methodology_list", {})["methodologies"]}
    assert rows["m-plain"]["scope"] == "project" and rows["m-plain"]["project"] == "proj-a"

    # scope=project 缺 project → 报错
    res2 = call_tool(home, "supervision_import_methodology", {"path": str(base), "scope": "project"})
    assert res2["ok"] is False and "project" in res2["error"]

    # CLI 对齐：--scope generic 覆盖清单里写的 scope=project
    src2 = tmp_path / "m-force"
    src2.mkdir()
    (src2 / "methodology.json").write_text(
        json.dumps(
            {
                "schema": "methodology/v0",
                "id": "m-force",
                "name": "m-force",
                "version": "1.0.0",
                "scope": "project",
                "project": "proj-a",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (src2 / "rules").mkdir()
    (src2 / "rules" / "a.json").write_text(json.dumps({"rules": [rule]}, ensure_ascii=False), encoding="utf-8")
    code, out, _ = run_cli("methodology", "import", str(src2), "--scope", "generic", "--json")
    assert code == 0
    assert json.loads(out)["methodology"]["scope"] == "generic"
