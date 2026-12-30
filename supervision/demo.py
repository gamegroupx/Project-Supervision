"""Demo workspace (第一次使用的一键体验).

`supervision demo` / 网页「一键体验示例」/ `supervision start --demo`:
在 ~/.supervision/demo 下生成两个示例项目（pixel-quest / tiny-farm），安装示例规则包与
策略，导入示例方法论模板并绑定/接入程序，跑首次检查——让 localhost 看板一开始就有
真实的多通道数据可看（默认通道 + 策略通道 + 方法论模板通道 + 豁免台账）。
只在平台目录（~/.supervision）内读写；不碰任何已登记的外部项目。
"""

import datetime
import json
import shutil
from pathlib import Path

from . import methodology as meth
from . import rulepack as rp
from . import strategies as strat
from .config import ConfigError, find_project_entry, load_registry
from .service import (
    add_project,
    attach_methodology,
    attach_strategy,
    perform_checks,
    remove_project,
)
from .state import add_waiver

DEMO_PROJECTS = ("demo-pixel-quest", "demo-tiny-farm")

DEMO_STRATEGY = {
    "schema": "strategy/v0",
    "id": "demo-art-strict",
    "name": "美术严格监理（示例策略）",
    "description": "示例：把超尺寸/超体积从 warn 升为 block；发布/导出阶段要求 review 已签核",
    "rulepacks": ["art.pixel-basics"],
    "severity_overrides": {"art.png.max_size": "block", "art.file.max_kb": "block"},
    "gate": {"require_review": ["release", "export"]},
}

DEMO_WAIVER = {
    "project": "demo-pixel-quest",
    "rule": "art.naming.snake_case",
    "glob": "assets/Hero.png",
    "reason": "示例豁免：历史素材保留原名，下批重命名",
    "owner": "demo",
}


def _demo_entries(home, demo_root):
    out = []
    for e in load_registry(home).get("projects", []):
        try:
            p = Path(e.get("path", "")).resolve()
        except OSError:
            continue
        if p == demo_root or demo_root in p.parents:
            out.append(e)
    return out


def run_demo(home):
    home = Path(home)
    repo = Path(__file__).resolve().parent.parent
    examples = repo / "examples"
    if not (examples / "games" / "pixel-quest").is_dir():
        raise ConfigError("未找到 examples/games（当前安装不含示例；请在仓库内运行或 pip install -e .）")
    demo_root = (home / "demo").resolve()
    steps = []
    warnings = []

    for e in _demo_entries(home, demo_root):
        remove_project(home, e["id"])
        steps.append({"step": "reset", "removed": e["id"]})
    if demo_root.exists():
        shutil.rmtree(demo_root)
    demo_root.mkdir(parents=True)

    existing_ids = {e.get("id") for e in load_registry(home).get("projects", [])}
    for pid in DEMO_PROJECTS:
        if pid in existing_ids:
            raise ConfigError(f"项目 id 已被占用：{pid}（demo 需要该 id；请先 supervision remove {pid}）")

    for name in ("pixel-quest", "tiny-farm"):
        shutil.copytree(examples / "games" / name, demo_root / name)
    steps.append({"step": "copy_games", "dir": str(demo_root), "projects": ["pixel-quest", "tiny-farm"]})

    installed = {p["id"] for p in rp.list_installed(home)}
    packs = []
    for d in sorted((examples / "rulepacks").iterdir()):
        manifest = d / "rulepack.json"
        if not manifest.is_file():
            continue
        try:
            pack_id = json.loads(manifest.read_text(encoding="utf-8")).get("id") or d.name
        except (OSError, json.JSONDecodeError):
            pack_id = d.name
        if pack_id in installed:
            packs.append({"id": pack_id, "status": "exists"})
            continue
        res = rp.import_rulepack(d, home)
        installed.add(res["pack"]["id"])
        packs.append({"id": res["pack"]["id"], "status": "imported"})
    steps.append({"step": "rulepacks", "packs": packs})

    demo_strict_id = DEMO_STRATEGY["id"]
    composed_ok = False
    try:
        _meta, art_manifest = rp.read_installed_manifest(home, "art.pixel-basics")
        ov = DEMO_STRATEGY.get("severity_overrides") or {}
        items = []
        for r in art_manifest.get("rules") or []:
            rid = r.get("id")
            if not rid:
                continue
            it = {"ref": rid}
            if ov.get(rid) in ("block", "warn", "review"):
                it["severity"] = ov[rid]
            items.append(it)
        if demo_strict_id not in {p["id"] for p in rp.list_installed(home)}:
            rp.compose_rulepack(
                home,
                name="美术严格监理（示例 · 组合规则包）",
                description=DEMO_STRATEGY.get("description") or "",
                rules=items,
                require_review=(DEMO_STRATEGY.get("gate") or {}).get("require_review"),
                pack_id=demo_strict_id,
            )
        composed_ok = True
    except Exception as e:  # noqa: BLE001
        warnings.append(f"示例组合规则包创建失败：{e}")
    steps.append({"step": "composed_rulepack", "id": demo_strict_id})

    meth_sources = [
        ("game-engineering-methodology", repo / "docs" / "methodology"),
        ("export-kit", examples / "methodologies" / "export-kit"),
        ("steel-frame", examples / "methodologies" / "steel-frame"),
        ("rpg-design", examples / "methodologies" / "rpg-design"),
    ]
    existing_meth = {m["id"] for m in meth.list_methodologies(home)}
    meth_status = []
    for expected_id, src in meth_sources:
        if expected_id in existing_meth:
            meth_status.append({"id": expected_id, "status": "exists"})
            continue
        if not src.is_dir():
            warnings.append(f"示例方法论缺失：{src}")
            continue
        res = meth.import_methodology(src, home)
        existing_meth.add(res["methodology"]["id"])
        meth_status.append({"id": res["methodology"]["id"], "status": "imported"})
    steps.append({"step": "methodologies", "methodologies": meth_status})

    add_project(
        home,
        str(demo_root / "pixel-quest"),
        project_id="demo-pixel-quest",
        name="Pixel Quest（示例 · 组合规则包）",
        rulepacks=[demo_strict_id] if composed_ok else None,
    )
    expires = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    add_waiver(
        home,
        DEMO_WAIVER["project"],
        DEMO_WAIVER["rule"],
        DEMO_WAIVER["glob"],
        DEMO_WAIVER["reason"],
        expires,
        owner=DEMO_WAIVER["owner"],
    )

    add_project(
        home,
        str(demo_root / "tiny-farm"),
        project_id="demo-tiny-farm",
        name="Tiny Farm（示例 · 方法论模板）",
    )
    if "export-kit" in existing_meth:
        attach_methodology(home, "demo-tiny-farm", "export-kit")
        applied = meth.apply_methodology(home, "export-kit", demo_root / "tiny-farm")
        steps.append(
            {
                "step": "apply_methodology",
                "id": "export-kit",
                "programs": [p.get("install_to") for p in applied.get("programs", [])],
            }
        )
    else:
        warnings.append("export-kit 模板不可用：跳过方法论绑定")

    projects_out = []
    for pid in DEMO_PROJECTS:
        entry = find_project_entry(load_registry(home), pid)
        _lanes, outcomes = perform_checks(home, entry)
        projects_out.append(
            {
                "id": pid,
                "name": entry.get("name"),
                "path": entry.get("path"),
                "lanes": [
                    {
                        "lane": o.lane,
                        "status": o.report.get("status"),
                        "summary": o.report.get("summary"),
                    }
                    for o in outcomes
                ],
            }
        )

    return {
        "ok": True,
        "demo_root": str(demo_root),
        "projects": projects_out,
        "rulepacks": packs,
        "composed_rulepack": demo_strict_id if composed_ok else None,
        "methodologies": meth_status,
        "waiver": {
            "project": DEMO_WAIVER["project"],
            "rule": DEMO_WAIVER["rule"],
            "glob": DEMO_WAIVER["glob"],
            "expires": expires,
        },
        "warnings": warnings,
        "steps": steps,
    }
