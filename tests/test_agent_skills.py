"""Agent 接入：项目级 Skill 4 入口一致（Codex/Claude Code/CodeBuddy/WorkBuddy）+ README 的 AI 安装指令。"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "skills" / "supervision" / "SKILL.md"
TARGETS = [
    ROOT / ".agents" / "skills" / "supervision" / "SKILL.md",
    ROOT / ".claude" / "skills" / "supervision" / "SKILL.md",
    ROOT / ".codebuddy" / "skills" / "supervision" / "SKILL.md",
    ROOT / ".workbuddy" / "skills" / "supervision" / "SKILL.md",
]


def test_agent_skill_entries_match_source():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sync_agent_skills.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "4 个 Agent 入口一致" in r.stdout
    src = SOURCE.read_text(encoding="utf-8")
    assert src.startswith("---\n")
    front = src.split("---", 2)[1]
    assert "name: supervision" in front and "description:" in front
    for needle in ("supervision check", "supervision gate", "supervision signoff", "supervision waive", "不得声称"):
        assert needle in src, needle
    for t in TARGETS:
        assert t.is_file() and t.read_bytes() == SOURCE.read_bytes()


def test_readme_ai_install_prompt_and_skill_integration():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "通过 AI 助手完成安装" in readme
    assert "supervision start --demo" in readme
    assert "supervision` Skill" in readme
    assert "supervision mcp-config" in readme
    assert ".mcp.json" in readme
    for entry in (
        ".agents/skills/supervision/",
        ".claude/skills/supervision/",
        ".codebuddy/skills/supervision/",
        ".workbuddy/skills/supervision/",
        "scripts/sync_agent_skills.py",
    ):
        assert entry in readme, entry
