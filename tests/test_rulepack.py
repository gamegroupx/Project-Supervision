import json
import zipfile
from pathlib import Path

import pytest

from supervision import rulepack as rp


def _minimal_pack(manifest, tmp_path, files=None, name="pack"):
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in (files or {}).items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return base


def _good_pack(tmp_path, name="demo.pack", severity="block", kind="builtin", check=None, fixtures=True):
    manifest = {
        "schema": "rulepack/v0",
        "id": "demo.pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "demo.no_debug",
                "title": "禁止调试输出",
                "severity": severity,
                "kind": kind,
                "check": check or {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "when": {"include": ["**/*.ts"]},
                "message": "不许 console.log",
                "fix": "删除 console.log",
            }
        ],
    }
    files = {}
    if fixtures:
        manifest["fixtures"] = {"good": ["fixtures/good"], "bad": ["fixtures/bad"]}
        files = {
            "fixtures/good/src/ok.ts": "export const x = 1;\n",
            "fixtures/bad/src/bad.ts": "console.log(1);\n",
        }
    return _minimal_pack(manifest, tmp_path, files, name=name)


# ---------------------------------------------------------------- P0-1 schema validation


def test_schema_errors_carry_field_paths(tmp_path):
    bad = {
        "schema": "rulepack/v9",
        "id": "Bad ID",
        "name": "",
        "version": "1.0",
        "targets": ["art", "paintings"],
        "rules": [
            {"id": "r.one", "severity": "fatal", "kind": "builtin", "check": {}},
            {"id": "r.two", "kind": "builtin", "check": {}},
        ],
    }
    pack = _minimal_pack(bad, tmp_path)
    data, fixtures, errors = rp.validate_rulepack(pack)
    assert data is None
    joined = "\n".join(errors)
    for field in ("schema", "id", "name", "version", "targets[1]", "rules[0].severity", "rules[1].severity"):
        assert any(e.startswith(field + ":") for e in errors), f"missing field path {field} in:\n{joined}"


def test_duplicate_rule_ids_and_fixtures_field_paths(tmp_path):
    manifest = {
        "schema": "rulepack/v0",
        "id": "dup.pack",
        "name": "Dup",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {"id": "dup.a", "severity": "block", "kind": "builtin", "check": {"type": "exists", "paths": ["x"]}},
            {"id": "dup.a", "severity": "warn", "kind": "builtin", "check": {"type": "exists", "paths": ["y"]}},
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["../escape"]},
    }
    pack = _minimal_pack(manifest, tmp_path)
    _, _, errors = rp.validate_rulepack(pack)
    assert any(e.startswith("rules[1].id:") and "重复" in e for e in errors)
    assert any(e.startswith("fixtures.good[0]:") for e in errors)
    assert any(e.startswith("fixtures.bad[0]:") and "逃逸" in e for e in errors)


def test_missing_rulepack_json(tmp_path):
    _, _, errors = rp.validate_rulepack(tmp_path)
    assert errors and errors[0].startswith("rulepack.json:")


def test_schema_file_shipped_and_examples_valid(examples_dir):
    schema_path = Path(__file__).resolve().parent.parent / "schemas" / "rulepack.schema.json"
    assert schema_path.is_file()
    json.loads(schema_path.read_text(encoding="utf-8"))
    for pack in (examples_dir / "rulepacks").iterdir():
        data, fixtures, errors = rp.validate_rulepack(pack)
        assert errors == [], f"{pack.name}: {errors}"
        assert fixtures is not None and fixtures["good"] and fixtures["bad"]


def test_unknown_kind_and_check_type_are_error_findings_not_crashes(tmp_path, run_cli, write_files):
    pack = _minimal_pack(
        {
            "schema": "rulepack/v0",
            "id": "weird.pack",
            "name": "Weird",
            "version": "1.0.0",
            "targets": ["any"],
            "rules": [
                {"id": "weird.unknown_kind", "severity": "block", "kind": "telepathy", "check": {}},
                {
                    "id": "weird.unknown_type",
                    "severity": "block",
                    "kind": "builtin",
                    "check": {"type": "not_a_real_atom"},
                },
                {"id": "weird.ok", "severity": "warn", "kind": "builtin", "check": {"type": "exists", "paths": ["a.txt"]}},
            ],
        },
        tmp_path,
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0  # unverified,但可导入

    game = tmp_path / "game"
    write_files(game, {"a.txt": "hi"})
    assert run_cli("add", str(game), "--rulepacks", "weird.pack")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    assert by_rule["weird.unknown_kind"]["status"] == "error"
    assert "telepathy" in by_rule["weird.unknown_kind"]["message"]
    assert by_rule["weird.unknown_type"]["status"] == "error"
    assert "not_a_real_atom" in by_rule["weird.unknown_type"]["message"]
    # import 的是无 fixtures 包 → block 降级 warn
    assert by_rule["weird.unknown_kind"]["severity"] == "warn"
    assert report["summary"]["block"] == 0
    assert report["summary"]["error"] == 2
    assert report["summary"]["pass"] == 1
    assert code == 0


# ---------------------------------------------------------------- P0-5 rulepack test/import/export


def test_rulepack_test_examples(run_cli, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        code, out, _ = run_cli("rulepack", "test", str(examples_dir / "rulepacks" / name))
        assert code == 0, out
        assert "试跑通过" in out


def test_rulepack_test_failing_fixtures(run_cli, tmp_path):
    # bad fixture 不触发规则 → 试跑失败
    pack = _good_pack(tmp_path, name="fail-pack")
    bad = pack / "fixtures" / "bad" / "src" / "bad.ts"
    bad.write_text("export const clean = 1;\n", encoding="utf-8")
    code, out, _ = run_cli("rulepack", "test", str(pack))
    assert code == 1
    assert "fixtures/bad 未命中" in out


def test_rulepack_test_good_fixture_violating_block(run_cli, tmp_path):
    pack = _good_pack(tmp_path, name="good-bad")
    good = pack / "fixtures" / "good" / "src" / "ok.ts"
    good.write_text("console.log('oops');\n", encoding="utf-8")
    code, out, _ = run_cli("rulepack", "test", str(pack))
    assert code == 1
    assert "fixtures/good 命中" in out


def test_rulepack_import_rejects_bad_fixtures(run_cli, home, tmp_path):
    pack = _good_pack(tmp_path, name="reject-me")
    (pack / "fixtures" / "bad" / "src" / "bad.ts").write_text("export const clean = 1;\n")
    code, out, err = run_cli("rulepack", "import", str(pack))
    assert code == 2
    assert "fixtures 试跑失败，拒绝导入" in err
    index = json.loads((home / "rulepacks" / "index.json").read_text()) if (home / "rulepacks" / "index.json").exists() else {"packs": {}}
    assert "demo.pack" not in index["packs"]


def test_rulepack_import_no_fixtures_unverified_and_block_downgraded(run_cli, tmp_path, write_files):
    pack = _good_pack(tmp_path, name="unverified-pack", fixtures=False)
    code, out, _ = run_cli("rulepack", "import", str(pack))
    assert code == 0
    assert "unverified" in out

    index = json.loads((Path(rp.packs_index_file())).read_text())
    meta = index["packs"]["demo.pack"]
    assert meta["verified"] is False
    assert meta["unverified_reason"]
    assert (rp.packs_dir() / meta["dir"]) == rp.packs_dir() / "demo.pack@1.0.0"

    game = tmp_path / "game"
    write_files(game, {"src/app.ts": "console.log('x');\n"})
    assert run_cli("add", str(game), "--rulepacks", "demo.pack")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0  # block 已降级为 warn
    assert report["status"] == "yellow"
    assert report["findings"][0]["severity"] == "warn"
    assert report["summary"]["block"] == 0
    assert report["summary"]["warn"] == 1


def test_rulepack_import_verified_pack_blocks(run_cli, tmp_path, write_files):
    pack = _good_pack(tmp_path, name="verified-pack")
    code, out, _ = run_cli("rulepack", "import", str(pack))
    assert code == 0 and "verified" in out
    game = tmp_path / "game"
    write_files(game, {"src/app.ts": "console.log('x');\n"})
    assert run_cli("add", str(game), "--rulepacks", "demo.pack")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    assert report["status"] == "red"
    assert report["findings"][0]["severity"] == "block"
    assert report["findings"][0]["status"] == "fail"


def test_rulepack_export_import_roundtrip_bytes_identical(run_cli, home, tmp_path, examples_dir, monkeypatch):
    src = examples_dir / "rulepacks" / "art.pixel-basics"
    assert run_cli("rulepack", "import", str(src))[0] == 0
    out1 = tmp_path / "export1.zip"
    assert run_cli("rulepack", "export", "art.pixel-basics", "-o", str(out1))[0] == 0
    assert out1.is_file()

    # fresh home → import zip → export again → byte identical
    home2 = tmp_path / "home2"
    monkeypatch.setenv("SUPERVISION_HOME", str(home2))
    code, out, _ = run_cli("rulepack", "import", str(out1))
    assert code == 0 and "verified" in out

    out2 = tmp_path / "export2.zip"
    assert run_cli("rulepack", "export", "art.pixel-basics", "-o", str(out2))[0] == 0
    assert out1.read_bytes() == out2.read_bytes()

    # zip content matches source directory tree
    with zipfile.ZipFile(out1) as zf:
        names = sorted(zf.namelist())
    expected = sorted(
        p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file()
    )
    assert names == expected


def test_rulepack_list_show_remove(run_cli, home, tmp_path, examples_dir):
    src = examples_dir / "rulepacks" / "common.anti-patterns"
    assert run_cli("rulepack", "import", str(src))[0] == 0

    code, out, _ = run_cli("rulepack", "list", "--json")
    packs = json.loads(out)["packs"]
    assert [p["id"] for p in packs] == ["common.anti-patterns"]
    assert packs[0]["verified"] is True

    code, out, _ = run_cli("rulepack", "show", "common.anti-patterns", "--json")
    shown = json.loads(out)
    assert shown["rulepack"]["id"] == "common.anti-patterns"
    assert len(shown["rulepack"]["rules"]) == 4

    code, out, _ = run_cli("rulepack", "show", "common.anti-patterns")
    assert code == 0 and "禁止遗留调试输出" in out

    install_dir = home / "rulepacks" / "common.anti-patterns@1.0.0"
    assert install_dir.is_dir()
    code, out, _ = run_cli("rulepack", "remove", "common.anti-patterns")
    assert code == 0
    assert not install_dir.exists()
    code, out, _ = run_cli("rulepack", "list", "--json")
    assert json.loads(out)["packs"] == []
    # removing again → usage error
    assert run_cli("rulepack", "remove", "common.anti-patterns")[0] == 2


def test_rulepack_upgrade_replaces_old_version(run_cli, home, tmp_path):
    pack = _good_pack(tmp_path, name="v1")
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    manifest = json.loads((pack / "rulepack.json").read_text())
    manifest["version"] = "2.0.0"
    (pack / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    root = home / "rulepacks"
    dirs = sorted(p.name for p in root.iterdir() if p.is_dir())
    assert dirs == ["demo.pack@2.0.0"]


def test_rulepack_zip_traversal_rejected(run_cli, tmp_path):
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../evil.txt", "boom")
    code, out, err = run_cli("rulepack", "import", str(evil_zip))
    assert code == 2
    assert "路径穿越" in err
    assert not (tmp_path / "evil.txt").exists()


def test_rulepack_script_trust_recorded(run_cli, home, tmp_path):
    manifest = {
        "schema": "rulepack/v0",
        "id": "script.pack",
        "name": "Script Pack",
        "version": "1.0.0",
        "targets": ["code"],
        "rules": [
            {
                "id": "script.echo",
                "severity": "warn",
                "kind": "script",
                "check": {"entry": "scripts/echo.py", "timeout_sec": 30},
            }
        ],
    }
    pack = _minimal_pack(manifest, tmp_path, {"scripts/echo.py": "print('{}')\n"})
    code, out, _ = run_cli("rulepack", "import", str(pack))
    assert code == 0
    assert "--trust-script" in out
    index = json.loads((home / "rulepacks" / "index.json").read_text())
    assert index["packs"]["script.pack"]["trusted_scripts"] is False

    code, out, _ = run_cli("rulepack", "import", str(pack), "--trust-script")
    assert code == 0
    index = json.loads((home / "rulepacks" / "index.json").read_text())
    assert index["packs"]["script.pack"]["trusted_scripts"] is True


def test_reimport_same_id_updates_pack_without_rebind(run_cli, home, tmp_path):
    """更新已有规则包：同 id + 升 version 重新导入即替换旧副本；已绑定项目不用重绑。"""
    src = _good_pack(tmp_path, name="upd-src")  # demo.pack v1.0.0, block
    assert run_cli("rulepack", "import", str(src))[0] == 0
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "demo.pack")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 1 and json.loads(out)["status"] == "red"

    mpath = src / "rulepack.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["version"] = "1.1.0"
    manifest["rules"][0]["severity"] = "warn"
    mpath.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    assert run_cli("rulepack", "import", str(src))[0] == 0
    assert not (home / "rulepacks" / "demo.pack@1.0.0").exists()
    assert (home / "rulepacks" / "demo.pack@1.1.0").is_dir()
    code, out, _ = run_cli("rulepack", "list", "--json")
    pack = next(p for p in json.loads(out)["packs"] if p["id"] == "demo.pack")
    assert pack["version"] == "1.1.0"
    reg = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    entry = next(e for e in reg["projects"] if e["id"] == "game")
    assert entry["rulepacks"] == ["demo.pack"]

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0 and report["status"] == "yellow" and report["summary"]["warn"] == 1
