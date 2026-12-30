"""Item 1 (P3): review sign-off flow + gate stage policy (require_review)."""

import datetime
import json

FUTURE = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
PAST = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()


def _setup(run_cli, home, tmp_path):
    base = tmp_path / "pack"
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "rev.pack",
        "name": "Review Pack",
        "version": "1.0.0",
        "targets": ["prd", "any"],
        "rules": [
            {
                "id": "rev.human_gate",
                "severity": "review",
                "kind": "builtin",
                "when": {"include": ["**/*.txt"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
                "message": "需要人工确认的命名",
                "fix": "重命名或人工签核",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in {
        "fixtures/good/ok_name.txt": "ok\n",
        "fixtures/bad/BadName.txt": "bad\n",
    }.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    assert run_cli("rulepack", "import", str(base))[0] == 0

    game = tmp_path / "game"
    game.mkdir()
    (game / "BadNote.txt").write_text("x", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "rev.pack")[0] == 0
    return game


def test_review_finding_signed_flow_and_gate_policy(run_cli, home, tmp_path):
    game = _setup(run_cli, home, tmp_path)

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["status"] == "yellow"
    assert set(report["summary"].keys()) == {"block", "warn", "review", "pass", "waived", "baselined", "error"}
    assert report["summary"]["review"] == 1
    finding = report["findings"][0]
    assert finding["severity"] == "review" and "signed" not in finding

    # 默认策略：gate 不因 review 阻断
    code, out, _ = run_cli("gate", "--project", str(game), "--format", "json", "--verify-only")
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True and payload["review_required"] is False

    # 强制要求签核：未签核 → 拒绝并列清单
    code, out, _ = run_cli("gate", "--project", str(game), "--require-review", "--format", "json", "--verify-only")
    assert code == 1
    payload = json.loads(out)
    assert payload["ok"] is False and payload["review_required"] is True
    assert [r["code"] for r in payload["reasons"]] == ["unsigned_review"]
    assert payload["unsigned_reviews"][0]["rule_id"] == "rev.human_gate"
    assert "签核" in payload["reasons"][0]["message"]

    code, out, _ = run_cli("gate", "--project", str(game), "--require-review", "--verify-only")
    assert code == 1
    assert "未签核 review 清单" in out and "rev.human_gate" in out

    # 签核 → 重新 check 标注 signed → gate 放行
    code, out, _ = run_cli(
        "signoff", "rev.human_gate", "--glob", "*.txt", "--reason", "命名规范已人工复核",
        "--owner", "lead", "--project", str(game),
    )
    assert code == 0 and "已记录签核" in out
    stored = json.loads((home / "projects" / "game" / "signoffs.json").read_text(encoding="utf-8"))
    assert stored["signoffs"][0]["rule"] == "rev.human_gate"
    assert stored["signoffs"][0]["expires"] is None
    assert stored["signoffs"][0]["manifest_hash"]

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    finding = report["findings"][0]
    assert finding["signed"] is True
    assert finding["signoff"]["owner"] == "lead"
    assert finding["signoff"]["reason"] == "命名规范已人工复核"
    assert report["summary"]["review"] == 1  # summary 结构不变

    from supervision.state import list_reports

    md_path = list_reports(home, "game")[-1].with_suffix(".md")
    md = md_path.read_text(encoding="utf-8")
    assert "已签核" in md and "命名规范已人工复核" in md

    code, out, _ = run_cli("gate", "--project", str(game), "--require-review", "--format", "json", "--verify-only")
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True and payload["unsigned_reviews"] == []

    # 签核台账
    code, out, _ = run_cli("signoffs", "--project", str(game), "--json")
    rows = json.loads(out)["signoffs"]
    assert rows[0]["status"] == "active" and rows[0]["days"] is None
    code, out, _ = run_cli("signoffs", "--project", str(game))
    assert "生效（长期）" in out


def test_config_require_review_per_stage(run_cli, home, tmp_path):
    game = _setup(run_cli, home, tmp_path)
    assert run_cli("check", "--project", str(game))[0] == 0

    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text('[gate]\nrequire_review = ["release", "export"]\n', encoding="utf-8")

    # pack 阶段不要求；release 要求 → 未签核被拒
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "pack", "--format", "json", "--verify-only")
    assert code == 0 and json.loads(out)["review_required"] is False
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "release", "--format", "json", "--verify-only")
    assert code == 1
    payload = json.loads(out)
    assert payload["review_required"] is True
    assert [r["code"] for r in payload["reasons"]] == ["unsigned_review"]

    # 签核后 release 通过
    assert run_cli(
        "signoff", "rev.human_gate", "--reason", "已复核", "--project", str(game), "--json"
    )[0] == 0
    assert run_cli("check", "--project", str(game))[0] == 0
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "release", "--format", "json", "--verify-only")
    assert code == 0 and json.loads(out)["ok"] is True


def test_expired_signoff_and_waiver_interplay(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path, tmp_path)
    # 过期签核不生效
    code, out, _ = run_cli(
        "signoff", "rev.human_gate", "--reason", "旧签核", "--expires", PAST, "--project", str(game), "--json"
    )
    assert code == 0
    assert json.loads(out)["signoff"]["expires"] == PAST
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert "signed" not in json.loads(out)["findings"][0]
    code, out, _ = run_cli("gate", "--project", str(game), "--require-review", "--verify-only")
    assert code == 1

    code, out, _ = run_cli("signoffs", "--project", str(game), "--expired")
    assert "已过期 2 天" in out

    # 豁免 review 项 → 不再出现在 findings → 无需签核即可过 gate
    assert run_cli(
        "waive", "rev.human_gate", "--glob", "*.txt", "--reason", "临时接受", "--expires", FUTURE, "--project", str(game)
    )[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert report["findings"] == [] and report["summary"]["waived"] == 1
    code, out, _ = run_cli("gate", "--project", str(game), "--require-review", "--format", "json", "--verify-only")
    assert code == 0 and json.loads(out)["ok"] is True


def test_signoff_validation_errors(run_cli, tmp_path):
    game = _setup(run_cli, tmp_path, tmp_path)
    code, out, err = run_cli(
        "signoff", "rev.human_gate", "--reason", "x", "--expires", "2030/01/01", "--project", str(game)
    )
    assert code == 2 and "YYYY-MM-DD" in err
    code, out, err = run_cli("signoff", "rev.human_gate", "--reason", "   ", "--project", str(game))
    assert code == 2
    stray = tmp_path / "stray"
    stray.mkdir()
    code, out, err = run_cli("signoff", "rev.human_gate", "--reason", "x", "--project", str(stray))
    assert code == 2 and "尚未登记" in err
