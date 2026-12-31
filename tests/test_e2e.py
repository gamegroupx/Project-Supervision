"""P0-8 / §10-2: examples end-to-end — bad project blocked → fixed → passes → gate closes the loop."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _copy_example_game(tmp_path, examples_dir, name):
    dest = tmp_path / name
    shutil.copytree(examples_dir / "games" / name, dest)
    return dest


def _import_example_packs(run_cli, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        code, out, err = run_cli("rulepack", "test", str(examples_dir / "rulepacks" / name))
        assert code == 0, out
        code, out, err = run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))
        assert code == 0, err


def test_examples_closed_loop_bad_to_fixed(run_cli, home, tmp_path, examples_dir):
    _import_example_packs(run_cli, examples_dir)
    game = _copy_example_game(tmp_path, examples_dir, "pixel-quest")

    # 1) add
    code, out, err = run_cli("add", str(game))
    assert code == 0, err
    assert "art.pixel-basics" in out and "common.anti-patterns" in out

    # 2) bad project → check returns 1, report has block findings with fix
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 1
    report = json.loads(out)
    assert report["status"] == "red"
    assert report["summary"] == {"block": 3, "warn": 3, "review": 0, "pass": 2, "waived": 0, "baselined": 0, "error": 0}
    blocks = [f for f in report["findings"] if f["severity"] == "block"]
    assert {f["rule_id"] for f in blocks} == {
        "art.naming.snake_case",
        "art.refs.exist",
        "common.no_debug_leftover",
    }
    for f in blocks:
        assert f["status"] == "fail"
        assert f["fix"], f"{f['rule_id']} must carry a fix"
    naming = next(f for f in blocks if f["rule_id"] == "art.naming.snake_case")
    assert naming["file"] == "assets/Hero.png"

    # report.json / report.md 落盘
    reports_dir = home / "projects" / "pixel-quest" / "reports"
    report_json = sorted(reports_dir.glob("*.json"))[-1]
    report_md = sorted(reports_dir.glob("*.md"))[-1]
    assert json.loads(report_json.read_text(encoding="utf-8")) == report
    md = report_md.read_text(encoding="utf-8")
    assert "art.naming.snake_case" in md and "重命名为小写" in md

    # 3) gate fails and lists block items with fixes
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "pack")
    assert code == 1
    assert "未通过，项目不可交付" in out and "存在未修复的拦截项" in out and "修复：" in out

    # 4) fix the project
    (game / "assets" / "Hero.png").rename(game / "assets" / "hero_idle.png")
    (game / "assets" / "huge_banner.png").unlink()
    (game / "assets" / "level_bg.png").unlink()
    (game / "src" / "main.ts").write_text(
        'declare function loadAsset(key: string): void;\n\n'
        'export function boot(): void {\n'
        '  loadAsset("item_sword");\n'
        '  loadAsset("hero_idle");\n'
        '  // TODO(me): 加入音效\n'
        '}\n',
        encoding="utf-8",
    )

    # 5) check passes → 0, green
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 0
    fixed = json.loads(out)
    assert fixed["status"] == "green"
    assert fixed["summary"] == {"block": 0, "warn": 0, "review": 0, "pass": 8, "waived": 0, "baselined": 0, "error": 0}

    # 6) gate passes and writes the stamp
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "pack")
    assert code == 0
    assert "通过" in out
    stamp = json.loads((home / "projects" / "pixel-quest" / "stamp.json").read_text(encoding="utf-8"))
    assert stamp["manifest_hash"] == fixed["manifest_hash"]

    # 7) modify a managed file → gate rejects and lists the change
    with open(game / "docs" / "PRD.md", "a", encoding="utf-8") as f:
        f.write("\n补充条款\n")
    code, out, _ = run_cli("gate", "--project", str(game), "--format", "json")
    assert code == 1
    payload = json.loads(out)
    assert payload["ok"] is False
    assert payload["changed_since_stamp"]["count"] == 1
    assert payload["changed_since_stamp"]["changed"] == ["docs/PRD.md"]

    # 8) re-run check → gate succeeds again
    assert run_cli("check", "--project", str(game))[0] == 0
    code, out, _ = run_cli("gate", "--project", str(game), "--stage", "release")
    assert code == 0


def test_examples_good_project_passes_directly(run_cli, tmp_path, examples_dir):
    _import_example_packs(run_cli, examples_dir)
    good = _copy_example_game(tmp_path, examples_dir, "tiny-farm")
    assert run_cli("add", str(good))[0] == 0
    code, out, _ = run_cli("check", "--project", "tiny-farm", "--json")
    assert code == 0
    report = json.loads(out)
    assert report["status"] == "green"
    assert report["summary"]["pass"] == 8
    assert run_cli("gate", "--project", "tiny-farm")[0] == 0


def test_python_m_supervision_stdlib_only_subprocess(tmp_path, examples_dir):
    """Acceptance §10-1: `python -m supervision` runs with stdlib only (-S disables site-packages)."""
    env = dict(os.environ)
    env["SUPERVISION_HOME"] = str(tmp_path / "sub-home")
    env["PYTHONPATH"] = str(ROOT)

    def run(*args):
        return subprocess.run(
            [sys.executable, "-S", "-m", "supervision", *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
        )

    p = run("--version")
    assert p.returncode == 0, p.stderr
    assert "supervision" in p.stdout

    for pack in ("art.pixel-basics", "common.anti-patterns"):
        p = run("rulepack", "import", str(examples_dir / "rulepacks" / pack))
        assert p.returncode == 0, p.stderr

    game = _copy_example_game(tmp_path, examples_dir, "tiny-farm")
    assert run("add", str(game)).returncode == 0
    p = run("check", "--project", str(game))
    assert p.returncode == 0, p.stderr + p.stdout
    p = run("gate", "--project", str(game), "--stage", "pack")
    assert p.returncode == 0, p.stderr + p.stdout
