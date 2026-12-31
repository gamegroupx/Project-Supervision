"""P1-5: waive / waivers CLI + expiry reminder."""

import datetime
import json

FUTURE = (datetime.date.today() + datetime.timedelta(days=20)).isoformat()
PAST = (datetime.date.today() - datetime.timedelta(days=3)).isoformat()


def _setup(run_cli, tmp_path):
    base = tmp_path / "pack"
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "w.pack",
        "name": "W",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "w.no_debug",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "message": "不许 console.log",
                "fix": "删除 console.log",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    (base / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, content in {
        "fixtures/good/src/ok.ts": "export const ok = 1;\n",
        "fixtures/bad/src/bad.ts": "console.log(1);\n",
    }.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    assert run_cli("rulepack", "import", str(base))[0] == 0

    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "w.pack")[0] == 0
    return game


def test_waive_turns_block_into_waived_and_ledger_shows(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 1

    code, out, _ = run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "下批清理",
        "--owner", "me", "--expires", FUTURE, "--project", str(game),
    )
    assert code == 0
    assert "已写入豁免" in out
    waivers_file = home / "projects" / "game" / "waivers.json"
    assert waivers_file.is_file()
    stored = json.loads(waivers_file.read_text(encoding="utf-8"))
    assert stored["waivers"][0]["rule"] == "w.no_debug"
    assert stored["waivers"][0]["owner"] == "me"

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["status"] == "green"
    assert report["summary"]["block"] == 0 and report["summary"]["waived"] == 1
    assert report["waived"][0]["waiver"]["reason"] == "下批清理"

    code, out, _ = run_cli("waivers", "--project", str(game), "--json")
    rows = json.loads(out)["waivers"]
    assert len(rows) == 1
    assert rows[0]["status"] == "active"
    assert rows[0]["days"] == 20
    assert rows[0]["source"] == "waivers.json"

    code, out, _ = run_cli("waivers", "--project", str(game))
    assert "生效（剩余 20 天）" in out
    assert "w.no_debug" in out


def test_expired_waiver_restores_block_and_reminder_prints(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    assert run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "暂时",
        "--expires", FUTURE, "--project", str(game),
    )[0] == 0

    # 把持久化的豁免改成已过期（模拟时间流逝）
    waivers_file = home / "projects" / "game" / "waivers.json"
    data = json.loads(waivers_file.read_text(encoding="utf-8"))
    data["waivers"][0]["expires"] = PAST
    waivers_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    code, out, _ = run_cli("check", "--project", str(game))
    assert code == 1  # block 恢复
    assert "提醒：1 条豁免已过期" in out

    code, out, _ = run_cli("waivers", "--project", str(game), "--expired")
    assert "已过期 3 天" in out and "过期自动失效" not in out
    code, out, _ = run_cli("waivers", "--project", str(game), "--expired", "--json")
    rows = json.loads(out)["waivers"]
    assert len(rows) == 1 and rows[0]["status"] == "expired" and rows[0]["days"] == 3

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert report["summary"]["block"] == 1 and report["summary"]["waived"] == 0


def test_waive_past_date_and_validation(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path)
    code, out, _ = run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "已过期提交",
        "--expires", PAST, "--project", str(game),
    )
    assert code == 0
    assert "不会生效" in out
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert json.loads(out)["summary"]["block"] == 1

    code, out, err = run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "x",
        "--expires", "2026/01/01", "--project", str(game),
    )
    assert code == 2 and "YYYY-MM-DD" in err

    # 非空白 reason 必填（argparse 拦截空字符串值）
    code, out, err = run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "   ",
        "--expires", FUTURE, "--project", str(game),
    )
    assert code == 2


def test_waive_replaces_same_rule_and_glob(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path)
    for reason, expires in (("第一次", FUTURE), ("第二次", FUTURE)):
        assert run_cli(
            "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", reason,
            "--expires", expires, "--project", str(game), "--json",
        )[0] == 0
    code, out, _ = run_cli("waivers", "--project", str(game), "--json")
    rows = json.loads(out)["waivers"]
    assert len(rows) == 1 and rows[0]["reason"] == "第二次"


def test_waivers_merges_project_json_waivers(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path)
    cfg = {
        "schema": "project/v0",
        "rulepacks": ["w.pack"],
        "waivers": [
            {"rule": "w.no_debug", "glob": "src/*.ts", "reason": "项目侧豁免", "expires": FUTURE}
        ],
    }
    (game / ".supervision").mkdir(exist_ok=True)
    (game / ".supervision" / "project.json").write_text(json.dumps(cfg), encoding="utf-8")
    code, out, _ = run_cli("waivers", "--project", str(game), "--json")
    rows = json.loads(out)["waivers"]
    assert len(rows) == 1 and rows[0]["source"] == "project.json" and rows[0]["status"] == "active"
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert json.loads(out)["summary"]["waived"] == 1


def test_waive_without_expires_is_long_term(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path)
    code, out, _ = run_cli(
        "waive", "w.no_debug", "--glob", "src/*.ts", "--reason", "长期不管",
        "--project", str(game), "--json",
    )
    assert code == 0
    data = json.loads(out)
    assert data["status"] == "active" and data["days"] is None
    assert data["waiver"]["expires"] == ""
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    rep = json.loads(out)
    assert rep["summary"]["block"] == 0 and rep["summary"]["waived"] == 1
    code, out, _ = run_cli("waivers", "--project", str(game), "--json")
    rows = json.loads(out)["waivers"]
    assert rows[0]["expires"] == "" and rows[0]["status"] == "active" and rows[0]["days"] is None
    code, out, _ = run_cli("waivers", "--project", str(game))
    assert "生效（长期）" in out and "到期：长期" in out
