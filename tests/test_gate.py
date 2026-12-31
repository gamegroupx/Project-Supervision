import json

REPORT_DIR = "reports"


def _setup(run_cli, tmp_path, files=None, pack_files=None):
    """Import a tiny verified pack, register a game and return (game_dir, tmp)."""
    base = tmp_path / "pack"
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "gate.pack",
        "name": "Gate Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "gate.no_debug",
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
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in {
        "fixtures/good/src/ok.ts": "export const ok = 1;\n",
        "fixtures/bad/src/bad.ts": "console.log(1);\n",
        **(pack_files or {}),
    }.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    code, out, err = run_cli("rulepack", "import", str(base))
    assert code == 0, err

    game = tmp_path / "game"
    for rel, content in (files or {"src/app.ts": "export const ok = 1;\n"}).items():
        p = game / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    code, out, err = run_cli("add", str(game), "--rulepacks", "gate.pack")
    assert code == 0, err
    return game


def _gate_json(run_cli, game, *extra):
    code, out, _ = run_cli("gate", "--project", str(game), "--format", "json", *extra)
    return code, json.loads(out)


# ---------------------------------------------------------------- basic protocol


def test_gate_without_report_rejects(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    code, payload = _gate_json(run_cli, game)
    assert code == 1
    assert payload["ok"] is False
    assert [r["code"] for r in payload["reasons"]] == ["no_report"]
    assert not (home / "projects" / "game" / "stamp.json").exists()


def test_red_check_blocks_gate_and_lists_fixes(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path, files={"src/app.ts": "console.log('debug');\n"})
    assert run_cli("check", "--project", str(game))[0] == 1

    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "pack")
    assert code == 1
    assert "未通过，项目不可交付" in out
    assert "gate.no_debug" in out and "删除 console.log" in out

    code, payload = _gate_json(run_cli, game)
    assert code == 1
    codes = [r["code"] for r in payload["reasons"]]
    assert "block_findings" in codes
    assert "stale_stamp" not in codes  # 没有旧戳可对比
    assert payload["blocks"][0]["rule_id"] == "gate.no_debug"
    assert payload["blocks"][0]["fix"] == "删除 console.log"
    assert not (home / "projects" / "game" / "stamp.json").exists()


def test_green_check_then_gate_passes_and_writes_stamp(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    assert run_cli("check", "--project", str(game))[0] == 0

    code, payload = _gate_json(run_cli, game, "--stage", "release")
    assert code == 0
    assert payload["ok"] is True
    assert payload["stage"] == "release"
    assert payload["manifest_hash"] == payload["stamp_hash"]
    assert payload["report_status"] == "green"

    stamp = json.loads((home / "projects" / "game" / "stamp.json").read_text(encoding="utf-8"))
    assert stamp["project"] == "game"
    assert stamp["manifest_hash"] == payload["manifest_hash"]
    assert stamp["status"] == "green"
    assert stamp["rulepacks"] == [{"id": "gate.pack", "version": "1.0.0"}]
    assert stamp["stage"] == "release"
    assert "passed_at" in stamp and isinstance(stamp["snapshot"], dict)
    assert "src/app.ts" in stamp["snapshot"]


def test_gate_verify_only_does_not_write_stamp(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    assert run_cli("check", "--project", str(game))[0] == 0
    stamp_path = home / "projects" / "game" / "stamp.json"
    # check 通过时已写戳；删掉它来验证 verify-only 不会重新创建
    assert stamp_path.exists()
    stamp_path.unlink()

    code, payload = _gate_json(run_cli, game, "--verify-only")
    assert code == 0
    assert payload["ok"] is True
    assert payload["verify_only"] is True
    assert not stamp_path.exists()


# ---------------------------------------------------------------- change detection


def test_modifying_managed_file_fails_gate_with_change_list(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path, files={"src/app.ts": "export const ok = 1;\n", "docs/note.md": "v1\n"})
    assert run_cli("check", "--project", str(game))[0] == 0
    assert _gate_json(run_cli, game)[0] == 0

    # changed + added + removed
    (game / "src" / "app.ts").write_text("export const ok = 2;\n", encoding="utf-8")
    (game / "docs" / "new.md").write_text("new\n", encoding="utf-8")
    (game / "docs" / "note.md").unlink()

    code, payload = _gate_json(run_cli, game)
    assert code == 1
    assert payload["ok"] is False
    codes = [r["code"] for r in payload["reasons"]]
    assert "stale_stamp" in codes
    assert "report_stale" in codes
    changed = payload["changed_since_stamp"]
    assert changed["count"] == 3
    assert changed["changed"] == ["src/app.ts"]
    assert changed["added"] == ["docs/new.md"]
    assert changed["removed"] == ["docs/note.md"]

    # 文本输出也列出变更
    code, out, _ = run_cli("gate", "--project", str(game))
    assert code == 1
    assert "修改：src/app.ts" in out and "新增：docs/new.md" in out
    assert "src/app.ts" in out and "docs/new.md" in out

    # 重跑 check 通过后 gate 成功
    assert run_cli("check", "--project", str(game))[0] == 0
    code, payload = _gate_json(run_cli, game)
    assert code == 0
    assert payload["ok"] is True
    assert payload["changed_since_stamp"]["count"] == 0


def test_ignored_and_sensitive_files_do_not_affect_gate(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    assert run_cli("check", "--project", str(game))[0] == 0
    assert _gate_json(run_cli, game)[0] == 0

    (game / "node_modules").mkdir()
    (game / "node_modules" / "lib.js").write_text("console.log('ignored');\n", encoding="utf-8")
    (game / ".env").write_text("API_KEY=sk-should-not-count\n", encoding="utf-8")
    (game / "server.pem").write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")

    code, payload = _gate_json(run_cli, game, "--verify-only")
    assert code == 0
    assert payload["ok"] is True

    state = json.loads((home / "projects" / "game" / "state.json").read_text(encoding="utf-8"))
    assert "node_modules/lib.js" not in state["snapshot"]
    assert ".env" not in state["snapshot"]
    assert "server.pem" not in state["snapshot"]


def test_corrupt_stamp_is_backed_up_and_reverified(run_cli, home, tmp_path):
    game = _setup(run_cli, tmp_path)
    assert run_cli("check", "--project", str(game))[0] == 0
    stamp_path = home / "projects" / "game" / "stamp.json"
    stamp_path.write_text("{broken json", encoding="utf-8")

    code, payload = _gate_json(run_cli, game)
    assert code == 0  # 戳损坏 → 备份后按最近报告重验（当前工作区无 block）
    backups = list(stamp_path.parent.glob("stamp.json.corrupt-*"))
    assert len(backups) == 1
    assert json.loads(stamp_path.read_text(encoding="utf-8"))["manifest_hash"] == payload["manifest_hash"]


def test_waived_findings_do_not_block_gate(run_cli, home, tmp_path):
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / ".supervision").mkdir()
    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    (game / ".supervision" / "project.json").write_text(
        json.dumps(
            {
                "schema": "project/v0",
                "rulepacks": ["gate.pack"],
                "waivers": [
                    {
                        "rule": "gate.no_debug",
                        "glob": "src/*.ts",
                        "reason": "下批清理",
                        "owner": "me",
                        "expires": "2099-01-01",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert run_cli("add", str(game))[0] == 0

    base = tmp_path / "pack"
    base.mkdir()
    manifest = {
        "schema": "rulepack/v0",
        "id": "gate.pack",
        "name": "Gate Pack",
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": "gate.no_debug",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
            }
        ],
    }
    (base / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert run_cli("rulepack", "import", str(base))[0] == 0

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0 and report["summary"]["waived"] == 1 and report["summary"]["block"] == 0
    assert _gate_json(run_cli, game)[0] == 0


def test_deliverability_auto_verdict_is_readonly(run_cli, home, tmp_path):
    """页面自动「可交付」判定：只读（不写日志/不涨 gate 计数）、文件改后自动变「还不能交付」。"""
    from supervision.config import load_registry
    from supervision.gate import deliverability

    game = _setup(run_cli, tmp_path)
    entry = next(e for e in load_registry(home)["projects"] if e["id"] == "game")

    d0 = deliverability(home, entry)
    assert d0["ok"] is False and any(r["code"] == "no_report" for r in d0["reasons"])

    assert run_cli("check", "--project", str(game))[0] == 0
    d1 = deliverability(home, entry)
    assert d1["ok"] is True and d1["reasons"] == []

    st = json.loads((home / "projects" / "game" / "stats.json").read_text(encoding="utf-8"))
    assert not st.get("gate_runs")
    jp = home / "projects" / "game" / "journal.jsonl"
    assert not any(json.loads(ln).get("kind") == "gate" for ln in jp.read_text(encoding="utf-8").splitlines() if ln.strip())

    (game / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    d2 = deliverability(home, entry)
    assert d2["ok"] is False
    codes = {r["code"] for r in d2["reasons"]}
    assert "report_stale" in codes or "stale_stamp" in codes
