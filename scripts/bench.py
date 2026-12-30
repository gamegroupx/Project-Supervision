#!/usr/bin/env python3
"""Performance benchmark for Project Supervision against PRD §8 targets.

Targets (default 10,000 files):
  1. first snapshot (walk + ignore + sha256)            < 5.0 s
  2. builtin rule execution p95 (8 rules, 5 rounds)     < 1.0 s
  3. watch incremental (sig + snapshot + rules + report)< 0.5 s  (excluding subprocess command rules)

Usage:
    python scripts/bench.py [--files 10000] [--json] [--keep]
Exit code 0 when every target passes.
"""

import argparse
import json
import math
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervision.checks import CheckContext  # noqa: E402
from supervision.config import ProjectConfig  # noqa: E402
from supervision.engine import PackMeta, run_check, run_rule, select_files  # noqa: E402
from supervision.snapshot import (  # noqa: E402
    build_snapshot,
    effective_ignores,
    quick_signature,
)

THRESHOLDS = {"snapshot_sec": 5.0, "builtin_p95_sec": 1.0, "watch_incremental_sec": 0.5}


def _make_project(root, n_files):
    """Create a synthetic project of n_files across assets/src/data/docs."""
    n_assets = int(n_files * 0.4)
    n_src = int(n_files * 0.4)
    n_data = (n_files - n_assets - n_src) // 2
    n_docs = n_files - n_assets - n_src - n_data
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 56
    for i in range(n_assets):
        d = root / "assets" / f"group_{i // 100:02d}"
        if not d.exists():
            d.mkdir(parents=True)
        (d / f"img_{i:05d}.png").write_bytes(png)
    for i in range(n_src):
        d = root / "src" / f"mod_{i // 100:02d}"
        if not d.exists():
            d.mkdir(parents=True)
        body = f"// module {i}\nexport function f{i}() {{\n  return {i};\n}}\n"
        if i % 97 == 0:
            body += "console.log('debug');\n"
        (d / f"module_{i:05d}.ts").write_text(body, encoding="utf-8")
    d = root / "data"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n_data):
        (d / f"item_{i:05d}.json").write_text(
            json.dumps({"id": f"item_{i}", "level": 1, "kind": "weapon"}), encoding="utf-8"
        )
    d = root / "docs"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n_docs):
        body = f"# Doc {i}\n\n## 验收清单\n\n- [x] ok\n"
        if i % 101 == 0:
            body = f"# Doc {i}\n\n（缺少验收清单）\n"
        (d / f"doc_{i:05d}.md").write_text(body, encoding="utf-8")


def _bench_pack():
    data = {
        "schema": "rulepack/v0",
        "id": "bench.pack",
        "name": "Bench Pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "bench.naming",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["**/*.png"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
            },
            {
                "id": "bench.no_debug",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
            },
            {
                "id": "bench.file_size",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["**/*.png"]},
                "check": {"type": "file_size", "max_kb": 64},
            },
            {
                "id": "bench.json_schema",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["**/*.json"]},
                "check": {
                    "type": "json_schema",
                    "schema": {
                        "type": "object",
                        "required": ["id", "level", "kind"],
                        "properties": {
                            "id": {"type": "string", "minLength": 1},
                            "level": {"type": "integer", "minimum": 1},
                            "kind": {"enum": ["weapon", "armor"]},
                        },
                    },
                },
            },
            {
                "id": "bench.docs_acceptance",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["**/*.md"]},
                "check": {"type": "text_contains", "pattern": "## 验收清单", "min_count": 1},
            },
            {
                "id": "bench.exists",
                "severity": "warn",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["docs/doc_00000.md"]},
            },
            {
                "id": "bench.glob_count",
                "severity": "warn",
                "kind": "builtin",
                "check": {"type": "glob_count", "include": ["assets/**/*.png"], "min": 1, "max": 1000000},
            },
            {
                "id": "bench.asset_refs",
                "severity": "block",
                "kind": "builtin",
                "check": {
                    "type": "asset_refs",
                    "code_globs": ["src/**/*.ts"],
                    "asset_dir": "assets",
                    "ref_regex": r"loadAsset\(\s*['\"]([a-z0-9_/-]+)['\"]\s*\)",
                },
            },
        ],
    }
    return PackMeta(id="bench.pack", version="1.0.0", verified=True, data=data)


def _percentile(values, q):
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def run_bench(n_files=10000, keep=False):
    tmp = Path(tempfile.mkdtemp(prefix="supervision-bench-"))
    root = tmp / "project"
    home = tmp / "home"
    try:
        t0 = time.perf_counter()
        _make_project(root, n_files)
        gen_sec = time.perf_counter() - t0

        config = ProjectConfig()
        ignores = config.effective_ignores
        pack = _bench_pack()

        # 1) first snapshot
        t0 = time.perf_counter()
        entries, manifest = build_snapshot(root, ignores)
        snapshot_sec = time.perf_counter() - t0

        # 2) builtin rules p95 (8 rules x 5 rounds)
        ctx = CheckContext(
            root=root,
            files=sorted(entries),
            sizes={rel: e.size for rel, e in entries.items()},
            config=config,
        )
        durations = []
        rounds = 5
        for _ in range(rounds):
            for rule in pack.data["rules"]:
                t0 = time.perf_counter()
                selected = select_files(ctx, rule)
                run_rule(rule, pack, ctx, selected)
                durations.append(time.perf_counter() - t0)
        p95 = _percentile(durations, 0.95)

        # 3) watch incremental: full check once, modify one file, incremental re-check
        first = run_check(home, "bench", root, config, [pack], write_snapshot=False)
        target = root / "src" / "mod_00" / "module_00000.ts"
        target.write_text(target.read_text(encoding="utf-8") + "console.log('changed');\n", encoding="utf-8")
        time.sleep(0.01)
        t0 = time.perf_counter()
        quick_signature(root, ignores)
        second = run_check(
            home,
            "bench",
            root,
            config,
            [pack],
            write_snapshot=False,
            previous=first.cache,
            stat_cache=first.stat_cache,
        )
        incremental_sec = time.perf_counter() - t0

        result = {
            "files": len(entries),
            "generate_sec": round(gen_sec, 3),
            "snapshot_sec": round(snapshot_sec, 3),
            "builtin_p95_sec": round(p95, 3),
            "builtin_samples": len(durations),
            "watch_incremental_sec": round(incremental_sec, 3),
            "incremental_rules_executed": second.stats["rules_executed"],
            "incremental_rules_reused": second.stats["rules_reused"],
            "thresholds": THRESHOLDS,
            "manifest": manifest,
        }
        result["ok"] = (
            snapshot_sec < THRESHOLDS["snapshot_sec"]
            and p95 < THRESHOLDS["builtin_p95_sec"]
            and incremental_sec < THRESHOLDS["watch_incremental_sec"]
        )
        return result
    finally:
        if keep:
            print(f"[bench] kept {tmp}", file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Project Supervision performance benchmark")
    parser.add_argument("--files", type=int, default=10000)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    result = run_bench(args.files, keep=args.keep)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"files: {result['files']}  (generated in {result['generate_sec']}s)")
        rows = [
            ("first snapshot", "snapshot_sec", "< 5.0 s"),
            ("builtin rule p95", "builtin_p95_sec", "< 1.0 s"),
            ("watch incremental", "watch_incremental_sec", "< 0.5 s"),
        ]
        ok_all = True
        for label, key, limit in rows:
            ok = result[key] < THRESHOLDS[key]
            ok_all = ok_all and ok
            print(f"  {'✓' if ok else '✗'} {label:<20} {result[key]:>7.3f}s   target {limit}")
        print(
            f"  incremental: 执行 {result['incremental_rules_executed']} / "
            f"复用 {result['incremental_rules_reused']} 条规则"
        )
        print("RESULT:", "PASS" if ok_all else "FAIL")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
