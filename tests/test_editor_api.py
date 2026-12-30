"""P2-2: rulepack editor / zip-import page APIs."""

import base64
import json
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from supervision.server import create_server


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
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return e.code, raw


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield {"port": srv.server_address[1], "home": home}
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def _draft_payload():
    manifest = {
        "schema": "rulepack/v0",
        "id": "demo.editor",
        "name": "编辑器草稿包",
        "version": "1.0.0",
        "description": "由页面表单创建",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "demo.editor.naming",
                "title": "文本文件名 snake_case",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.txt"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
                "message": "文件名必须小写 snake_case",
                "fix": "重命名为 snake_case",
            }
        ],
    }
    return {
        "manifest": manifest,
        "fixtures": {
            "good": {"docs/ok_name.txt": "ok\n"},
            "bad": {"docs/BadName.txt": "bad\n"},
        },
    }


def _make_zip(tmp_path, name, manifest, files):
    base = tmp_path / "packsrc" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    z = tmp_path / f"{name}.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in sorted(base.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(base).as_posix())
    return base, z


def test_editor_page_html(server):
    code, raw = _http(server["port"], "GET", "/rulepacks")
    html = raw.decode("utf-8")
    assert code == 200
    for token in ('id="rp-drop"', 'id="rp-files"', 'id="trust-script"', 'id="rp-export-all"', "rp-detail", "导出 zip", "导入规则包"):
        assert token in html, token
    # 手动建包表单与黑底 JSON 输出均已移除（规则包只通过导入 / Agent 生成；详情走统一弹框）
    assert 'id="p-id"' not in html and 'id="draft-out"' not in html and 'id="m-out"' not in html


def test_draft_save_trial_install_export_reimport_and_check(server, home, tmp_path, run_cli):
    port = server["port"]

    # 1) 保存草稿并试跑 fixtures
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft", _draft_payload())
    assert code == 200 and data["ok"] is True and data["stage"] == "fixtures"
    assert data["fixtures"]["good"]["block_fails"] == 0
    assert data["fixtures"]["bad"]["fails"] >= 1
    draft_dir = home / "rulepacks-drafts" / "demo.editor"
    assert (draft_dir / "rulepack.json").is_file()
    assert (draft_dir / "fixtures" / "good" / "docs" / "ok_name.txt").is_file()

    # 2) 安装草稿
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft/install", {"id": "demo.editor"})
    assert code == 200 and data["ok"] is True and data["installed"] is True
    assert data["pack"]["verified"] is True

    # 3) 导出 zip（字节可下载、可被再次导入）
    code, raw = _http(port, "GET", "/api/v1/rulepacks/demo.editor/export")
    assert code == 200 and raw[:2] == b"PK"
    zip_b64 = base64.b64encode(raw).decode("ascii")

    assert run_cli("rulepack", "remove", "demo.editor")[0] == 0
    code, data = _http(port, "POST", "/api/v1/rulepacks/import", {"zip_base64": zip_b64})
    assert code == 200 and data["ok"] is True
    assert data["pack"]["id"] == "demo.editor" and data["pack"]["verified"] is True

    # 4) 页面创建的包可直接被 check 使用
    game = tmp_path / "game"
    (game / "docs").mkdir(parents=True)
    (game / "docs" / "BadName.txt").write_text("x", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "demo.editor")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    assert report["findings"][0]["rule_id"] == "demo.editor.naming"
    assert report["findings"][0]["file"] == "docs/BadName.txt"


def test_draft_schema_error_and_bad_inputs(server):
    port = server["port"]

    bad = _draft_payload()
    del bad["manifest"]["name"]
    bad["manifest"]["rules"][0]["severity"] = "fatal"
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft", bad)
    assert code == 200 and data["ok"] is False and data["stage"] == "schema"
    joined = "\n".join(data["errors"])
    assert "name:" in joined and "rules[0].severity:" in joined

    # id 非法 / fixtures 路径逃逸 → 400
    evil = _draft_payload()
    evil["manifest"]["id"] = "../../etc"
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft", evil)
    assert code == 400

    evil2 = _draft_payload()
    evil2["fixtures"]["good"] = {"../escape.txt": "x"}
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft", evil2)
    assert code == 400 and "路径非法" in str(data["error"])

    # 草稿不存在时安装 → 400
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft/install", {"id": "ghost.pack"})
    assert code == 400

    # 跨域写操作 → 403
    code, data = _http(port, "POST", "/api/v1/rulepacks/draft", _draft_payload(), headers={"Origin": "http://evil.example"})
    assert code == 403


def test_inspect_zip_declarations_and_trust(server, home, tmp_path):
    port = server["port"]
    manifest = {
        "schema": "rulepack/v0",
        "id": "mixed.pack",
        "name": "混合规则包",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "mixed.naming",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.txt"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
            },
            {
                "id": "mixed.cmd",
                "severity": "warn",
                "kind": "command",
                "check": {"cmd": ["npm", "run", "gates"], "parse": "exit_code"},
            },
            {
                "id": "mixed.script",
                "severity": "warn",
                "kind": "script",
                "check": {"entry": "scripts/check.py", "timeout_sec": 10},
            },
            {
                "id": "mixed.llm",
                "severity": "warn",
                "kind": "llm",
                "check": {"prompt": "p", "rubric": "r"},
            },
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    base, z = _make_zip(
        tmp_path,
        "mixed",
        manifest,
        {
            "fixtures/good/a.txt": "ok\n",
            "fixtures/bad/BAD.txt": "x\n",
            "scripts/check.py": "print('')\n",
        },
    )
    zip_b64 = base64.b64encode(z.read_bytes()).decode("ascii")

    # 检查声明清单（不安装）
    code, info = _http(port, "POST", "/api/v1/rulepacks/inspect", {"zip_base64": zip_b64})
    assert code == 200 and info["ok"] is True
    assert info["id"] == "mixed.pack" and info["verified"] is True
    kinds = [d["kind"] for d in info["declarations"]]
    assert kinds == ["command", "script", "llm"]
    assert info["needs_trust"] is True
    assert info["scripts"][0]["entry"] == "scripts/check.py"
    assert len(info["scripts"][0]["sha256"]) == 64
    cmd_decl = [d for d in info["declarations"] if d["kind"] == "command"][0]
    assert cmd_decl["cmd"] == ["npm", "run", "gates"]
    assert not (home / "rulepacks" / "mixed.pack@1.0.0").exists()  # inspect 不安装

    # 从服务器路径检查
    code, info2 = _http(port, "POST", "/api/v1/rulepacks/inspect", {"path": str(base)})
    assert code == 200 and info2["ok"] is True and info2["id"] == "mixed.pack"

    # 坏 schema zip：inspect 给出字段路径错误
    broken = json.loads(json.dumps(manifest))
    del broken["version"]
    _b2, z2 = _make_zip(tmp_path, "broken", broken, {"fixtures/good/a.txt": "x"})
    code, info3 = _http(
        port, "POST", "/api/v1/rulepacks/inspect",
        {"zip_base64": base64.b64encode(z2.read_bytes()).decode("ascii")},
    )
    assert code == 200 and info3["ok"] is False
    assert any(e.startswith("version:") for e in info3["schema_errors"])

    # 信任确认导入
    code, data = _http(
        port, "POST", "/api/v1/rulepacks/import",
        {"zip_base64": zip_b64, "trust_script": True},
    )
    assert code == 200 and data["ok"] is True
    assert data["pack"]["trusted_scripts"] is True
    index = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))
    assert index["packs"]["mixed.pack"]["scripts"][0]["entry"] == "scripts/check.py"
    assert len(index["packs"]["mixed.pack"]["scripts"][0]["sha256"]) == 64

    # 不信任导入（默认）→ trusted_scripts false
    assert _http(port, "POST", "/api/v1/rulepacks/import", {"zip_base64": zip_b64})[0] == 200
    index = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))
    assert index["packs"]["mixed.pack"]["trusted_scripts"] is False


def test_export_unknown_pack_404(server):
    code, data = _http(server["port"], "GET", "/api/v1/rulepacks/ghost.pack/export")
    assert code == 404
