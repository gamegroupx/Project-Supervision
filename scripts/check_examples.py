#!/usr/bin/env python3
"""验收仓库自带的全部通用规则包与方法论（贡献 / 发布门禁）。

检查项：
  - 层级干净：每个清单显式 `"scope": "generic"`，且不能出现 `project` 字段（自带内容不得含项目信息）；
  - 规则包：fixtures 试跑通过（verified）；rule id 全局唯一；每条检查规则有标题 / 消息 / 修复建议，
    内置原子必须是已实现的 11 个之一；`prompt` 规则必须有 check.prompt；
  - 方法论：可解析（门禁 / 红线 / 程序 / 文档）；程序模板文件真实存在；指导型方法论必须有主题词与文档；
  - 自带资源 id 不重复。

用法：python scripts/check_examples.py   （退出码 0 通过 / 1 有问题）
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervision import methodology as meth  # noqa: E402
from supervision import rulepack as rp  # noqa: E402
from supervision.checks import REGISTRY  # noqa: E402

RULE_KINDS = {"builtin", "command", "script", "llm", "prompt"}
SEVERITIES = {"block", "warn", "review"}


def _check_generic_scope(manifest, where, problems):
    if manifest.get("scope") != "generic":
        problems.append(f'{where}: 自带通用资源必须在清单里显式写 "scope": "generic"（当前 {manifest.get("scope")!r}）')
    if "project" in manifest:
        problems.append(f"{where}: 通用级资源不能带 project 字段（不得包含项目信息）")
    sc = rp.manifest_scope(manifest)
    if sc["scope"] != "generic" or sc["project"]:
        problems.append(f"{where}: 解析出的层级不是通用级：{sc}")


def _check_rule(rule, where, problems):
    rid = rule.get("id") or "?"
    kind = rule.get("kind")
    if kind not in RULE_KINDS:
        problems.append(f"{where}/{rid}: 未知 kind={kind!r}")
    if rule.get("severity") not in SEVERITIES:
        problems.append(f"{where}/{rid}: severity 非法：{rule.get('severity')!r}")
    if not (isinstance(rule.get("title"), str) and rule["title"].strip()):
        problems.append(f"{where}/{rid}: 缺少 title")
    check = rule.get("check") if isinstance(rule.get("check"), dict) else {}
    if kind == "prompt":
        if not (isinstance(check.get("prompt"), str) and check["prompt"].strip()):
            problems.append(f"{where}/{rid}: prompt 规则必须有 check.prompt 正文")
        return
    if not (isinstance(rule.get("message"), str) and rule["message"].strip()):
        problems.append(f"{where}/{rid}: 缺少 message（失败时给用户看的话）")
    if not (isinstance(rule.get("fix"), str) and rule["fix"].strip()):
        problems.append(f"{where}/{rid}: 缺少 fix（怎么改）")
    if kind == "builtin":
        if check.get("type") not in REGISTRY:
            problems.append(f"{where}/{rid}: 未知内置原子 check.type={check.get('type')!r}")
    elif kind == "command":
        if not (isinstance(check.get("cmd"), list) and check["cmd"]):
            problems.append(f"{where}/{rid}: command 规则缺少 check.cmd")
    elif kind == "script":
        if not check.get("entry"):
            problems.append(f"{where}/{rid}: script 规则缺少 check.entry")
    elif kind == "llm":
        if not check.get("prompt"):
            problems.append(f"{where}/{rid}: llm 规则缺少 check.prompt")


def check_rulepacks(problems):
    seen_ids = {}
    for d in sorted((ROOT / "examples" / "rulepacks").iterdir()):
        manifest_path = d / "rulepack.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        where = f"rulepack {d.name}"
        _check_generic_scope(manifest, where, problems)
        rules = manifest.get("rules") or []
        for rule in rules:
            _check_rule(rule, where, problems)
            rid = rule.get("id")
            if rid:
                if rid in seen_ids:
                    problems.append(f"{where}: rule id 与 {seen_ids[rid]} 重复：{rid}")
                seen_ids[rid] = where
        res = rp.test_rulepack(d)
        ok = bool(res.get("ok"))
        detail = "" if ok else f" — {(res.get('errors') or [''])[0]}"
        print(("✓" if ok else "✗"), "rulepack", d.name, "|", res.get("status"), f"· {len(rules)} 条规则 · 通用级", detail)
        if not ok:
            problems.append(f"rulepack {d.name}: {res.get('errors')}")
    return len(seen_ids)


def check_methodologies(problems):
    seen_ids = {}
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
        where = f"methodology {draft['id']}"
        if draft["id"] in seen_ids:
            problems.append(f"{where}: id 与 {seen_ids[draft['id']]} 重复")
        seen_ids[draft["id"]] = where
        _check_generic_scope(
            {"scope": draft.get("scope"), **({"project": draft["project"]} if draft.get("project") else {})},
            where,
            problems,
        )
        gates, redlines, programs = draft["gates"], draft["redlines"], draft["programs"]
        for g in gates:
            for key in ("id", "name", "checker", "fix"):
                if not (isinstance(g.get(key), str) and g[key].strip()):
                    problems.append(f"{where}: 门禁 {g.get('id') or '?'} 缺少 {key}")
        for r in redlines:
            if not (isinstance(r.get("id"), str) and r.get("text")):
                problems.append(f"{where}: 红线 {r.get('id') or '?'} 缺少 id / text")
        for p in programs:
            src = d / str(p.get("source") or "")
            if not p.get("source") or not src.is_file():
                problems.append(f"{where}: 程序 {p.get('name') or '?'} 的模板文件不存在：{p.get('source')}")
            if not (isinstance(p.get("run"), list) and p["run"]) or not p.get("install_to"):
                problems.append(f"{where}: 程序 {p.get('name') or '?'} 缺少 run / install_to")
        kind = "门禁型" if (gates or programs) else "指导型"
        ok = bool(gates or programs or draft["docs"])
        if kind == "指导型" and not (draft.get("topics") and draft["docs"]):
            problems.append(f"{where}: 指导型方法论必须有 topics 主题词与文档")
        print(
            ("✓" if ok else "✗"),
            "methodology", draft["id"], f"v{draft['version']}",
            f"| {kind} · gates {len(gates)} · redlines {len(redlines)} · programs {len(programs)}"
            f" · docs {len(draft['docs'])} · 通用级",
        )
        if not ok:
            problems.append(f"methodology {d.name}: 既没有门禁/程序，也没有文档")
    return len(seen_ids)


def main():
    problems = []
    n_rules = check_rulepacks(problems)
    n_meth = check_methodologies(problems)
    if problems:
        print("失败：")
        for p in problems:
            print("  -", p)
        return 1
    print(f"全部通用示例校验通过：{n_rules} 条规则 · {n_meth} 个方法论（均为通用级、无项目信息）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
