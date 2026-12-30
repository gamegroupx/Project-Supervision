#!/usr/bin/env python3
"""导出卫生检查（导出卫生检查套件的方法论程序）。

规则：
- G-EXP-1：export/ 下不得残留 *.tmp 临时文件。
退出码：0 = 通过；1 = 有阻断项并打印清单。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    export_dir = ROOT / "export"
    problems = []
    if export_dir.is_dir():
        for p in sorted(export_dir.rglob("*.tmp")):
            problems.append(f"临时文件未清理：{p.relative_to(ROOT).as_posix()}")
    if problems:
        for item in problems:
            print(f"✗ G-EXP-1 {item}")
        print(f"结果：{len(problems)} 项阻断 → 删除 export/ 下的 *.tmp 后重跑")
        return 1
    print("✓ G-EXP-1 导出目录无临时文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
