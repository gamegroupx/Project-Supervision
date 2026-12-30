#!/usr/bin/env python3
"""校验仓库自带的全部规则包 / 方法论（贡献门禁：新加的示例必须能导入、fixtures 通过、门禁可解析）。

用法：python scripts/check_examples.py   （退出码 0 通过 / 1 有问题）
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervision import methodology as meth  # noqa: E402
from supervision import rulepack as rp  # noqa: E402


def main():
    problems = []
    for d in sorted((ROOT / "examples" / "rulepacks").iterdir()):
        if not (d / "rulepack.json").is_file():
            continue
        res = rp.test_rulepack(d)
        ok = bool(res.get("ok"))
        detail = "" if ok else f" — {(res.get('errors') or [''])[0]}"
        print(("✓" if ok else "✗"), "rulepack", d.name, "|", res.get("status"), detail)
        if not ok:
            problems.append(f"rulepack {d.name}: {res.get('errors')}")

    meth_dirs = sorted((ROOT / "examples" / "methodologies").iterdir()) + [ROOT / "docs" / "methodology"]
    for d in meth_dirs:
        if not d.is_dir():
            continue
        try:
            draft = meth.parse_methodology(d)
        except Exception as e:  # noqa: BLE001 — report every broken example
            print("✗", "methodology", d.name, "|", e)
            problems.append(f"methodology {d.name}: {e}")
            continue
        gates, redlines, programs = draft["gates"], draft["redlines"], draft["programs"]
        kind = "门禁型" if (gates or programs) else "指导型"
        ok = bool(gates or programs or draft["docs"])
        print(
            ("✓" if ok else "✗"),
            "methodology", draft["id"], f"v{draft['version']}",
            f"| {kind} · gates {len(gates)} · redlines {len(redlines)} · programs {len(programs)} · docs {len(draft['docs'])}",
        )
        if not ok:
            problems.append(f"methodology {d.name}: 既没有门禁/程序，也没有文档")

    if problems:
        print("失败：")
        for p in problems:
            print("  -", p)
        return 1
    print("全部示例与自带方法论校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
