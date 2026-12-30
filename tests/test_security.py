"""§10-5 security cases: no execution of command/script in P0, path escapes rejected,
sensitive files never enter snapshot/report, ignored dirs excluded."""

import json
import zipfile
from pathlib import Path

SECRET = "sk-supersecretvalue1234567890"


def _pack(tmp_path, manifest, files=None, name="sec.pack"):
    base = tmp_path / "packs" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in (files or {}).items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


def _game(tmp_path, files, project_json=None, name="game"):
    game = tmp_path / name
    for rel, content in files.items():
        p = game / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if project_json is not None:
        (game / ".supervision").mkdir(parents=True, exist_ok=True)
        (game / ".supervision" / "project.json").write_text(
            json.dumps(project_json, ensure_ascii=False), encoding="utf-8"
        )
    return game


# ---------------------------------------------------------------- sensitive files


def test_sensitive_files_never_enter_snapshot_or_report(run_cli, home, tmp_path):
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.secret_scan",
        "name": "Secret scan",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "sec.no_secret",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*"]},
                "check": {"type": "forbidden_regex", "pattern": "sk-[A-Za-z0-9]{10,}"},
                "message": "发现疑似密钥",
                "fix": "移出仓库",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    pack = _pack(
        tmp_path,
        manifest,
        {
            "fixtures/good/src/ok.txt": "nothing here\n",
            "fixtures/bad/src/leak.txt": f"key={SECRET}\n",
        },
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0

    game = _game(
        tmp_path,
        {
            "src/app.ts": "export const ok = 1;\n",
            ".env": f"API_KEY={SECRET}\n",
            ".env.production": f"KEY={SECRET}\n",
            "certs/server.pem": f"-----BEGIN-----\n{SECRET}\n",
            "id_rsa": "private key material",
            "sub/.env.local": f"X={SECRET}\n",
        },
    )
    assert run_cli("add", str(game), "--rulepacks", "sec.secret_scan")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0  # 没有任何命中：敏感文件被永远忽略
    assert report["findings"] == []

    # state.json 快照不含敏感路径
    state = json.loads((home / "projects" / "game" / "state.json").read_text(encoding="utf-8"))
    snapshot = state["snapshot"]
    assert "src/app.ts" in snapshot
    for path in snapshot:
        assert not path.startswith(".env") and not path.endswith((".pem", ".key"))
        assert path != "id_rsa"
    for forbidden in (".env", "server.pem", "id_rsa", ".env.local"):
        assert forbidden not in snapshot

    # 报告正文不含密钥内容
    report_file = home / "projects" / "game" / "reports"
    for f in list(report_file.glob("*.json")) + list(report_file.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        assert SECRET not in text
        assert ".env" not in text and "id_rsa" not in text


def test_project_ignore_excludes_vendor(run_cli, home, tmp_path):
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.any_console",
        "name": "Console",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "sec.no_console",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.js"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    pack = _pack(
        tmp_path,
        manifest,
        {"fixtures/good/a.js": "ok()\n", "fixtures/bad/a.js": "console.log(1)\n"},
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0

    game = _game(
        tmp_path,
        {"src/a.js": "ok()\n", "vendor/lib.js": "console.log(1)\n"},
        project_json={"schema": "project/v0", "rulepacks": ["sec.any_console"], "ignore": ["vendor"]},
    )
    assert run_cli("add", str(game))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 0
    state = json.loads((home / "projects" / "game" / "state.json").read_text(encoding="utf-8"))
    assert "vendor/lib.js" not in state["snapshot"]


# ---------------------------------------------------------------- no execution of command / script in P0


def test_command_rule_outside_whitelist_not_executed(run_cli, tmp_path):
    marker = tmp_path / "command-marker.txt"
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.cmd",
        "name": "Cmd pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "sec.cmd.touch",
                "severity": "block",
                "kind": "command",
                "check": {"cmd": ["python3", "-c", f"open({str(marker)!r},'w').write('pwned')"], "parse": "exit_code"},
            }
        ],
    }
    pack = _pack(tmp_path, manifest)
    assert run_cli("rulepack", "import", str(pack))[0] == 0

    # 白名单里只允许另一条命令（bin + args 前缀不匹配）→ 拒绝执行
    game = _game(
        tmp_path,
        {"src/a.txt": "hello\n"},
        project_json={
            "schema": "project/v0",
            "rulepacks": ["sec.cmd"],
            "commands": {"allow": [{"bin": "npm", "args_prefix": ["run", "gates"]}]},
        },
    )
    assert run_cli("add", str(game))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    finding = report["findings"][0]
    assert finding["status"] == "error"
    assert "白名单" in finding["message"]
    assert not marker.exists()
    assert code == 0  # error 不算 block


def test_script_rule_untrusted_is_skipped_and_not_executed(run_cli, tmp_path):
    marker = tmp_path / "script-marker.txt"
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.script",
        "name": "Script pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "sec.script.evil",
                "severity": "block",
                "kind": "script",
                "check": {"entry": "scripts/evil.py", "timeout_sec": 10},
            }
        ],
    }
    script = f"open({str(marker)!r}, 'w').write('pwned')\nprint('{{}}')\n"
    pack = _pack(tmp_path, manifest, {"scripts/evil.py": script})

    # 未信任导入 → 跳过并提示，脚本不执行
    code, out, _ = run_cli("rulepack", "import", str(pack))
    assert code == 0
    game = _game(tmp_path, {"src/a.txt": "hello\n"})
    assert run_cli("add", str(game), "--rulepacks", "sec.script")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert report["findings"] == []
    assert len(report["skipped"]) == 1
    assert "未受信任" in report["skipped"][0]["reason"]
    assert not marker.exists()
    assert code == 0


# ---------------------------------------------------------------- path escapes


def test_rule_path_escape_becomes_error_finding(run_cli, tmp_path):
    (tmp_path / "outside.txt").write_text("outside the game root\n", encoding="utf-8")
    (tmp_path / "outside-schema.json").write_text(json.dumps({"type": "object"}), encoding="utf-8")
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.escape",
        "name": "Escape pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "sec.exists_escape",
                "severity": "block",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["../outside.txt"]},
            },
            {
                "id": "sec.schema_escape",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.json"]},
                "check": {"type": "json_schema", "schema_file": "../outside-schema.json"},
            },
        ],
    }
    pack = _pack(
        tmp_path,
        manifest,
        {"fixtures/good/a.json": "{}\n", "fixtures/bad/a.json": "{}\n"},
    )
    # bad fixtures 需要至少一条 fail；escape 规则报 error 而非 fail → 试跑失败被拒
    code, out, err = run_cli("rulepack", "test", str(pack))
    assert code == 1
    assert "未命中任何 fail" in out

    # 去掉 fixtures 目录后导入为 unverified（block 降级为 warn，但仍是 error 状态）
    import shutil

    shutil.rmtree(pack / "fixtures")
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    game = _game(tmp_path, {"data/a.json": "{}"})
    assert run_cli("add", str(game), "--rulepacks", "sec.escape")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0  # error 不算 block
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    assert by_rule["sec.exists_escape"]["status"] == "error"
    assert "逃逸" in by_rule["sec.exists_escape"]["message"]
    assert by_rule["sec.schema_escape"]["status"] == "error"
    assert "逃逸" in by_rule["sec.schema_escape"]["message"]


def test_fixture_path_escape_rejected_at_validation(tmp_path):
    from supervision import rulepack as rp

    base = tmp_path / "pack"
    base.mkdir()
    manifest = {
        "schema": "rulepack/v0",
        "id": "sec.fixture_escape",
        "name": "x",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [{"id": "a.b", "severity": "warn", "kind": "builtin", "check": {"type": "exists", "paths": ["x"]}}],
        "fixtures": {"good": ["../outside"], "bad": ["../outside"]},
    }
    (base / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    _, _, errors = rp.validate_rulepack(base)
    assert any("fixtures.good[0]" in e and "逃逸" in e for e in errors)
    assert any("fixtures.bad[0]" in e and "逃逸" in e for e in errors)


def test_zip_slip_entry_rejected(run_cli, home, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("rulepack.json", "{}")
        zf.writestr("/abs/path.txt", "boom")
    code, out, err = run_cli("rulepack", "import", str(evil))
    assert code == 2
    assert "路径穿越" in err
    assert not Path("/abs/path.txt").exists()


def test_symlink_escape_listed_but_unreadable(tmp_path):
    """walk skips symlinks; atom read via safe_join rejects escapes."""
    from supervision.checks import forbidden_regex
    from supervision.engine import make_dir_context

    outside = tmp_path / "outside.txt"
    outside.write_text("console.log('outside')\n", encoding="utf-8")
    game = tmp_path / "game"
    game.mkdir()
    (game / "a.ts").write_text("console.log('inside')\n", encoding="utf-8")
    (game / "link.ts").symlink_to(outside)

    ctx = make_dir_context(game)
    assert "link.ts" not in ctx.files  # 软链文件不入快照
    issues = forbidden_regex.run(ctx, {"pattern": r"console\.log\("}, ctx.files)
    assert [i.file for i in issues] == ["a.ts"]
