"""Batch 5 (P4): git hooks (gate enforcement), quickstart, CI template."""

import json
import os
import sys
import subprocess
from pathlib import Path

import pytest

from supervision import workflow


def _game(tmp_path, name="proj"):
    root = tmp_path / name
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (root / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    (root / ".git" / "hooks").mkdir(parents=True)
    return root


@pytest.mark.skipif(sys.platform == "win32", reason="git 钩子是 POSIX sh 脚本（Windows 由 Git Bash 提供，未验证）")
def test_hook_install_enforces_gate_end_to_end(run_cli, home, tmp_path, examples_dir):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    root = _game(tmp_path)
    assert run_cli("add", str(root), "--id", "hook-game", "--rulepacks", "common.anti-patterns")[0] == 0
    assert run_cli("check", "--project", "hook-game")[0] == 1  # red（console.log）

    code, out, _ = run_cli("hooks", "install", "--project", "hook-game")
    assert code == 0 and "pre-push 钩子" in out
    hook = root / ".git" / "hooks" / "pre-push"
    text = hook.read_text(encoding="utf-8")
    assert workflow.MARK_START in text and workflow.MARK_END in text
    assert "gate --verify-only --stage pack" in text
    if os.name == "posix":
        assert os.access(hook, os.X_OK)

    # 钩子本身可执行：红项目 → 阻止（exit 1）
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([str(hook)], cwd=str(root), env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "gate" in (r.stdout + r.stderr)

    # 修复 → check 绿 → 钩子放行（exit 0）
    (root / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    assert run_cli("check", "--project", "hook-game")[0] == 0
    r = subprocess.run([str(hook)], cwd=str(root), env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr

    # 改动后未重跑 check → 钩子再次阻止（stale stamp）
    (root / "docs" / "PRD.md").write_text("# PRD v2\n", encoding="utf-8")
    r = subprocess.run([str(hook)], cwd=str(root), env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1


def test_hook_preserves_existing_content_and_uninstall(run_cli, tmp_path, examples_dir):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    root = _game(tmp_path, "proj2")
    hook = root / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\necho custom-hook\n", encoding="utf-8")
    assert run_cli("add", str(root), "--id", "hook-game2", "--rulepacks", "common.anti-patterns")[0] == 0

    code, out, _ = run_cli("hooks", "install", "--project", "hook-game2", "--json")
    assert code == 0 and json.loads(out)["action"] == "appended"
    text = hook.read_text(encoding="utf-8")
    assert "echo custom-hook" in text and workflow.MARK_START in text

    # 幂等重装：只有一个标记块，且替换 stage 生效
    code, out, _ = run_cli("hooks", "install", "--project", "hook-game2", "--stage", "release", "--json")
    assert json.loads(out)["action"] == "updated"
    text = hook.read_text(encoding="utf-8")
    assert text.count(workflow.MARK_START) == 1
    assert "echo custom-hook" in text and "--stage release" in text

    # 卸载：保留原有自定义钩子内容
    code, out, _ = run_cli("hooks", "uninstall", "--project", "hook-game2", "--json")
    info = json.loads(out)
    assert info["removed"] is True and info["deleted_file"] is False
    text = hook.read_text(encoding="utf-8")
    assert "echo custom-hook" in text and workflow.MARK_START not in text
    code, out, _ = run_cli("hooks", "uninstall", "--project", "hook-game2", "--json")
    assert json.loads(out)["removed"] is False

    # 全新安装后卸载：文件被删除
    hook.unlink()
    assert run_cli("hooks", "install", "--project", "hook-game2")[0] == 0
    code, out, _ = run_cli("hooks", "uninstall", "--project", "hook-game2", "--json")
    assert json.loads(out)["deleted_file"] is True
    assert not hook.exists()


def test_hooks_require_git_repo(run_cli, tmp_path):
    root = tmp_path / "nogit"
    root.mkdir()
    (root / "a.txt").write_text("x", encoding="utf-8")
    assert run_cli("add", str(root), "--id", "nogit")[0] == 0
    code, out, err = run_cli("hooks", "install", "--project", "nogit")
    assert code == 2 and "git 仓库" in err


def test_quickstart_with_examples_and_idempotent(run_cli, home, tmp_path, examples_dir):
    root = tmp_path / "qs-game"
    root.mkdir()
    (root / "README.md").write_text("# my game\n", encoding="utf-8")
    code, out, _ = run_cli("quickstart", str(root), "--examples", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["ok"] is True
    steps = {s["step"]: s for s in data["steps"]}
    assert steps["init"]["status"] == "created"
    assert steps["add"]["status"] == "created"
    assert steps["check"]["status"] == "done"
    assert data["check"]["status"] == "yellow"  # 缺 docs/PRD.md → warn（非 block）
    assert (root / ".supervision" / "project.json").is_file()
    ids = [s.get("id") for s in data["steps"] if s["step"] == "import_rulepack"]
    example_packs = [d for d in (examples_dir / "rulepacks").iterdir() if (d / "rulepack.json").is_file()]
    assert len(ids) == len(example_packs) and all(
        s["status"] == "ok" for s in data["steps"] if s["step"] == "import_rulepack"
    )
    assert any("serve --open" in n for n in data["next"])
    assert any("mcp-config" in n for n in data["next"])
    # 已登记且挂载示例包
    registry = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    entry = [e for e in registry["projects"] if e["id"] == data["project"]["id"]][0]
    assert entry["rulepacks"] == ["art.pixel-basics", "common.anti-patterns"]

    # 幂等：init/add 变 exists
    code, out, _ = run_cli("quickstart", str(root), "--json")
    data2 = json.loads(out)
    steps2 = {s["step"]: s for s in data2["steps"]}
    assert steps2["init"]["status"] == "exists" and steps2["add"]["status"] == "exists"

    # 文本输出含下一步
    root3 = tmp_path / "qs3"
    root3.mkdir()
    code, out, _ = run_cli("quickstart", str(root3), "--no-check")
    assert code == 0 and "下一步" in out and "supervision serve --open" in out


def test_ci_template(run_cli, tmp_path):
    code, out, _ = run_cli("ci-template")
    assert code == 0
    for token in ("name: supervision", "setup-python", "supervision check --project .", "--stage pack", "upload-artifact"):
        assert token in out, token
    target = tmp_path / ".github" / "workflows" / "supervision.yml"
    code, out, _ = run_cli("ci-template", "--out", str(target), "--json")
    assert code == 0 and json.loads(out)["path"] == str(target)
    assert (target).is_file() and "supervision gate" in target.read_text(encoding="utf-8")
