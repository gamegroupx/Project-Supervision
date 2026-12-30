#!/usr/bin/env python3
"""Sync the canonical `skills/supervision/SKILL.md` into the project-level Agent skill entries.

Agent tools auto-discover project skills in different directories:
  .agents/skills/supervision/SKILL.md      (Codex)
  .claude/skills/supervision/SKILL.md      (Claude Code)
  .codebuddy/skills/supervision/SKILL.md   (CodeBuddy)
  .workbuddy/skills/supervision/SKILL.md   (WorkBuddy)

Usage:
  python3 scripts/sync_agent_skills.py            # copy canonical -> all 4 entries
  python3 scripts/sync_agent_skills.py --check    # verify all 4 entries match (exit 1 on drift)
"""

import argparse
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


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--check", action="store_true", help="只校验 4 个入口与源一致，不写入")
    args = ap.parse_args(argv)
    if not SOURCE.is_file():
        print(f"缺少源头文件：{SOURCE}", file=sys.stderr)
        return 1
    src = SOURCE.read_bytes()
    if args.check:
        drift = [t for t in TARGETS if not t.is_file() or t.read_bytes() != src]
        if drift:
            for t in drift:
                print(f"✗ 不一致或缺失：{t.relative_to(ROOT)}")
            print("修复：python3 scripts/sync_agent_skills.py")
            return 1
        print(f"✓ {len(TARGETS)} 个 Agent 入口一致（{SOURCE.relative_to(ROOT)}）")
        return 0
    for t in TARGETS:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(src)
    print(
        f"已同步 {len(TARGETS)} 个 Agent 入口：{SOURCE.relative_to(ROOT)} → "
        + "、".join(str(t.relative_to(ROOT)) for t in TARGETS)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
