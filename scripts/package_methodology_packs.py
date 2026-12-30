#!/usr/bin/env python3
"""构建 Release 附件：把自带方法论与示例规则包打成一个 zip（不克隆仓库的人下载后拖进监理库即可导入）。

用法：python scripts/package_methodology_packs.py [out.zip]
      （默认 dist/supervision-methodology-packs.zip；发布工作流会传带 tag 的文件名）
"""

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(out_path, include_rulepacks=True):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:

        def add(src, arc):
            src = Path(src)
            for p in sorted(src.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    z.write(p, f"{arc}/{p.relative_to(src).as_posix()}")

        add(ROOT / "examples/methodologies/steel-frame", "methodologies/steel-frame")
        add(ROOT / "docs/methodology", "methodologies/game-engineering-methodology")
        add(ROOT / "examples/methodologies/export-kit", "methodologies/export-kit")
        add(ROOT / "examples/methodologies/rpg-design", "methodologies/rpg-design")
        if include_rulepacks:
            for d in sorted((ROOT / "examples/rulepacks").iterdir()):
                if (d / "rulepack.json").is_file():
                    add(d, f"rulepacks/{d.name}")
    return out_path


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "dist" / "supervision-methodology-packs.zip")
    print("built", build(out))
