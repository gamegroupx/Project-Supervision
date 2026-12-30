import datetime
import json

import pytest

from supervision.cli import main

REPORT_KEYS = {"schema", "project", "lane", "generated_at", "manifest_hash", "status", "rulepacks", "summary", "findings", "waived", "baselined", "skipped"}
SUMMARY_KEYS = {"block", "warn", "review", "pass", "waived", "baselined", "error"}
FINDING_KEYS = {"rule_id", "rulepack", "severity", "status", "target", "file", "line", "message", "fix"}

FUTURE = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
PAST = "2000-01-01"


DEFAULT_RULE = {
    "id": "demo.no_debug",
    "severity": "block",
    "kind": "builtin",
    "when": {"include": ["**/*.ts"]},
    "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
    "message": "不许 console.log",
    "fix": "删除 console.log 语句",
}


def _make_pack(tmp_path, name="demo.pack", rules=None, files=None, with_fixtures=True):
    base = tmp_path / "packs" / name
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "demo.pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": rules or [DEFAULT_RULE],
    }
    if files is None:
        files = {
            "fixtures/good/src/ok.ts": "export const ok = 1;\n",
            "fixtures/bad/src/bad.ts": "console.log(1);\n",
        }
    if with_fixtures:
        manifest["fixtures"] = {"good": ["fixtures/good"], "bad": ["fixtures/bad"]}
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


def _setup_game(run_cli, tmp_path, files, rulepacks, project_json=None, game_name="game"):
    game = tmp_path / game_name
    for rel, content in files.items():
        p = game / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if project_json is not None:
        (game / ".supervision").mkdir(parents=True, exist_ok=True)
        (game / ".supervision" / "project.json").write_text(
            json.dumps(project_json, ensure_ascii=False), encoding="utf-8"
        )
    code, out, err = run_cli("add", str(game), "--rulepacks", ",".join(rulepacks))
    assert code == 0, err
    return game


def _install_demo_pack(run_cli, tmp_path):
    pack = _make_pack(tmp_path)
    code, out, err = run_cli("rulepack", "import", str(pack))
    assert code == 0, err
    return pack


# ---------------------------------------------------------------- report protocol


def test_report_protocol_frozen_fields_and_files(run_cli, home, tmp_path):
    _install_demo_pack(run_cli, tmp_path)
    game = _setup_game(run_cli, tmp_path, {"src/app.ts": "console.log(1);\n"}, ["demo.pack"])

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 1
    report = json.loads(out)
    assert set(report.keys()) == REPORT_KEYS
    assert report["schema"] == "report/v0"
    assert set(report["summary"].keys()) == SUMMARY_KEYS
    assert report["summary"]["block"] == 1
    assert report["rulepacks"] == [{"id": "demo.pack", "version": "1.0.0"}]
    finding = report["findings"][0]
    assert set(finding.keys()) == FINDING_KEYS
    assert finding["rule_id"] == "demo.no_debug"
    assert finding["rulepack"] == "demo.pack"
    assert finding["severity"] == "block"
    assert finding["status"] == "fail"
    assert finding["target"] == "code"
    assert finding["file"] == "src/app.ts"
    assert finding["line"] == 1
    assert finding["fix"] == "删除 console.log 语句"

    reports_dir = home / "projects" / "game" / "reports"
    json_files = sorted(reports_dir.glob("*.json"))
    md_files = sorted(reports_dir.glob("*.md"))
    assert len(json_files) == 1 and len(md_files) == 1
    assert json.loads(json_files[0].read_text(encoding="utf-8")) == report
    md = md_files[0].read_text(encoding="utf-8")
    assert "Block" in md and "删除 console.log 语句" in md and "demo.no_debug" in md and "red" in md


def test_check_text_output_and_no_snapshot(run_cli, home, tmp_path):
    _install_demo_pack(run_cli, tmp_path)
    game = _setup_game(run_cli, tmp_path, {"src/app.ts": "console.log(1);\n"}, ["demo.pack"])
    code, out, _ = run_cli("check", "--project", str(game), "--no-snapshot")
    assert code == 1
    assert "[BLOCK] demo.no_debug" in out
    assert not (home / "projects" / "game" / "state.json").exists()
    assert not (home / "projects" / "game" / "stamp.json").exists()
    # reports still written
    assert list((home / "projects" / "game" / "reports").glob("*.json"))


# ---------------------------------------------------------------- isolation & downgrades


def test_rule_error_isolation_and_exit_code(run_cli, tmp_path):
    rules = [
        {
            "id": "demo.bad_regex",
            "severity": "block",
            "kind": "builtin",
            "when": {"include": ["**/*.ts"]},
            "check": {"type": "naming", "pattern": "["},
        },
        {
            "id": "demo.hits",
            "severity": "warn",
            "kind": "builtin",
            "when": {"include": ["**/*.ts"]},
            "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
        },
    ]
    pack = _make_pack(tmp_path, rules=rules, files={}, with_fixtures=False)
    assert run_cli("rulepack", "import", str(pack))[0] == 0  # 无 fixtures → unverified
    game = _setup_game(run_cli, tmp_path, {"src/app.ts": "console.log(1);\n"}, ["demo.pack"])
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0  # 无未豁免 block（坏规则记 error，不算 block）
    by_rule = {}
    for f in report["findings"]:
        by_rule.setdefault(f["rule_id"], f)
    assert by_rule["demo.bad_regex"]["status"] == "error"
    assert "正则无效" in by_rule["demo.bad_regex"]["message"]
    assert by_rule["demo.hits"]["status"] == "fail"
    assert report["summary"]["error"] == 1
    assert report["summary"]["warn"] == 1
    assert report["status"] == "yellow"


def test_llm_kind_unconfigured_is_skipped_and_block_never_blocks(run_cli, tmp_path):
    rules = [
        {
            "id": "demo.naming",
            "severity": "block",
            "kind": "builtin",
            "when": {"include": ["**/*.txt"]},
            "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
        },
        {
            "id": "demo.llm_review",
            "severity": "block",
            "kind": "llm",
            "check": {"prompt": "review", "rubric": "x"},
        },
    ]
    files = {"fixtures/good/ok_name.txt": "ok\n", "fixtures/bad/BadName.txt": "bad\n"}
    pack = _make_pack(tmp_path, rules=rules, files=files)
    code, out, err = run_cli("rulepack", "import", str(pack))
    assert code == 0, err
    assert "verified" in out

    game = _setup_game(run_cli, tmp_path, {"note.txt": "hello\n"}, ["demo.pack"])
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    # 未配置 [llm] → 跳过并提示，不产生 block / error
    assert report["findings"] == []
    assert report["summary"]["block"] == 0
    assert report["summary"]["error"] == 0
    assert report["summary"]["pass"] == 1
    assert len(report["skipped"]) == 1
    skipped = report["skipped"][0]
    assert skipped["rule_id"] == "demo.llm_review"
    assert "LLM 未启用" in skipped["reason"]
    assert code == 0

    code, out, _ = run_cli("check", "--project", str(game))
    assert "[SKIPPED] demo.llm_review" in out


# ---------------------------------------------------------------- waivers


def _waived_project(run_cli, tmp_path, waiver):
    _install_demo_pack(run_cli, tmp_path)
    project_json = {
        "schema": "project/v0",
        "rulepacks": ["demo.pack"],
        "waivers": [waiver],
    }
    return _setup_game(
        run_cli,
        tmp_path,
        {"src/app.ts": "console.log(1);\n"},
        ["demo.pack"],
        project_json=project_json,
    )


def test_active_waiver_moves_finding_to_waived(run_cli, tmp_path):
    game = _waived_project(
        run_cli,
        tmp_path,
        {"rule": "demo.no_debug", "glob": "src/*.ts", "reason": "历史代码下批清理", "owner": "me", "expires": FUTURE},
    )
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["status"] == "green"
    assert report["summary"]["block"] == 0
    assert report["summary"]["waived"] == 1
    assert report["findings"] == []
    waived = report["waived"][0]
    assert waived["rule_id"] == "demo.no_debug"
    assert waived["waiver"]["reason"] == "历史代码下批清理"
    assert waived["waiver"]["expires"] == FUTURE


def test_expired_waiver_does_not_apply(run_cli, tmp_path):
    game = _waived_project(
        run_cli,
        tmp_path,
        {"rule": "demo.no_debug", "glob": "src/*.ts", "reason": "过期豁免", "owner": "me", "expires": PAST},
    )
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    assert report["summary"]["block"] == 1
    assert report["waived"] == []


def test_waiver_without_reason_or_wrong_glob_ignored(run_cli, tmp_path):
    game = _waived_project(
        run_cli,
        tmp_path,
        {"rule": "demo.no_debug", "glob": "src/*.ts", "reason": "  ", "expires": FUTURE},
    )
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 1

    # wrong glob
    game2 = tmp_path / "game2"
    game2.mkdir()
    (game2 / "src").mkdir()
    (game2 / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    (game2 / ".supervision").mkdir()
    (game2 / ".supervision" / "project.json").write_text(
        json.dumps(
            {
                "schema": "project/v0",
                "rulepacks": ["demo.pack"],
                "waivers": [
                    {"rule": "demo.no_debug", "glob": "legacy/*.ts", "reason": "ok", "expires": FUTURE}
                ],
            }
        ),
        encoding="utf-8",
    )
    assert run_cli("add", str(game2), "--rulepacks", "demo.pack")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game2), "--json")
    assert json.loads(out)["summary"]["block"] == 1


def test_engine_internal_error_exits_3_and_still_writes_report(run_cli, home, tmp_path, monkeypatch):
    _install_demo_pack(run_cli, tmp_path)
    game = _setup_game(run_cli, tmp_path, {"src/app.ts": "export const ok = 1;\n"}, ["demo.pack"])

    import supervision.engine as eng

    def boom(rule, pack_meta, ctx, files=None, **kwargs):
        raise RuntimeError("simulated engine bug")

    monkeypatch.setattr(eng, "run_rule", boom)
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 3
    report = json.loads(out)
    assert report["summary"]["error"] == 1
    engine_findings = [f for f in report["findings"] if f["rule_id"].endswith(".engine")]
    assert len(engine_findings) == 1
    assert engine_findings[0]["status"] == "error"
    assert "simulated engine bug" in engine_findings[0]["message"]
    # 已完成部分仍写入报告文件
    reports = list((home / "projects" / "game" / "reports").glob("*.json"))
    assert len(reports) == 1
    assert json.loads(reports[0].read_text(encoding="utf-8")) == report


# ---------------------------------------------------------------- usage errors


def test_usage_errors_exit_2(run_cli, tmp_path):
    stray = tmp_path / "stray"
    stray.mkdir()
    code, out, err = run_cli("check", "--project", str(stray))
    assert code == 2 and "尚未登记" in err

    code, out, err = run_cli("add", str(tmp_path / "nope"))
    assert code == 2

    # registered but no rulepacks mounted
    code, out, err = run_cli("add", str(stray))
    assert code == 0
    code, out, err = run_cli("check", "--project", str(stray))
    assert code == 2 and "规则包" in err

    # mounted rulepack not installed
    code, out, err = run_cli("check", "--project", str(stray), "--rulepacks", "ghost.pack")
    assert code == 2 and "ghost.pack" in err


def test_argparse_unknown_command_exits_2(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["definitely-not-a-command"])
    assert exc.value.code == 2
