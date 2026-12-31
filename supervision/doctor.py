"""supervision doctor — setup diagnostics with actionable fixes."""

from pathlib import Path

from . import envcheck
from . import methodology as meth
from . import rulepack as rp
from . import strategies as strat
from .config import (
    ConfigError,
    config_path,
    find_project_entry,
    load_config_text,
    load_project_config,
    load_registry,
    validate_toml_text,
)
from .state import (
    list_reports,
    load_state,
    merged_signoff_rows,
    merged_waiver_rows,
)


def _item(level, text, fix=None):
    return {"level": level, "text": text, "fix": fix}


def diagnose_global(home):
    items = [_item("ok", f"平台数据目录：{home}")]
    text, existed = load_config_text(home)
    if existed:
        errs = validate_toml_text(text)
        if errs:
            items.append(
                _item("error", f"config.toml 语法错误：{errs[0]}", f"修正 {config_path(home)}，或使用 GUI 状态页底部的「全局配置」。")
            )
        else:
            items.append(_item("ok", "config.toml 有效"))
    else:
        items.append(
            _item(
                "warn",
                "尚未创建 config.toml，可选配置项包括 LLM、端口、gate require_review。",
                "运行 supervision config 查看示例。",
            )
        )
    packs = rp.list_installed(home)
    if packs:
        shown = ", ".join(p["id"] for p in packs[:8])
        tail = f"；另有 {len(packs) - 8} 个未列出" if len(packs) > 8 else ""
        items.append(_item("ok", f"已安装规则包 {len(packs)} 个：{shown}{tail}"))
    else:
        items.append(
            _item(
                "warn",
                "尚未安装规则包",
                "运行 supervision rulepack import examples/rulepacks/art.pixel-basics，或 rulepack pull --dir <分享目录>。",
            )
        )
    meths = meth.list_methodologies(home)
    strats = strat.list_strategies(home)
    items.append(_item("ok" if meths else "info", f"已导入方法论模板 {len(meths)} 个" + (f"：{', '.join(m['id'] for m in meths[:6])}" if meths else "")))
    items.append(_item("ok" if strats else "info", f"策略 {len(strats)} 个" + (f"：{', '.join(s['id'] for s in strats[:6])}" if strats else "")))
    env = envcheck.env_report(home)
    if not env["requirements"]:
        items.append(_item("info", "运行环境：当前检查内容仅使用内置检查，无需额外工具。"))
    else:
        for r in env["requirements"]:
            if r["found"]:
                who = "、".join(f"{n['kind']}《{n['id']}》" for n in r["needed_by"][:3])
                items.append(_item("ok", f"运行环境：{r['tool']} 已安装，{who} 需要。"))
        for m in env["missing"]:
            who = "、".join(f"{n['kind']}《{n['id']}》" for n in m["needed_by"][:3])
            spec = m.get("install") or {}
            if spec.get("can_auto"):
                fix = f"一键安装：运行 supervision doctor --fix，或在设置页的运行环境区块一键安装，命令 {spec.get('command', '')}。"
            else:
                fix = f"手动安装：{spec.get('command', '')}，{spec.get('hint', '')}；安装完成后重新运行 doctor。"
            items.append(
                _item("warn", f"运行环境缺 {m['tool']}，{who} 需要，依赖该工具的检查程序无法执行。", fix)
            )
    known_ids = {e.get("id") for e in load_registry(home).get("projects", [])}
    state_root = Path(home) / "projects"
    if state_root.is_dir():
        orphans = sorted(d.name for d in state_root.iterdir() if d.is_dir() and d.name not in known_ids)
        if orphans:
            items.append(
                _item(
                    "warn",
                    f"有 {len(orphans)} 个状态目录没有对应的登记项目：{', '.join(orphans)}",
                    f"确认无需保留后可删除目录 {state_root}/<id>；supervision remove <id> 仅清理已登记项目。",
                )
            )
    return {"items": items, "ok": not any(i["level"] == "error" for i in items)}


def diagnose_project(home, entry):
    pid = entry["id"]
    root = Path(entry["path"])
    items = []
    if not root.is_dir():
        items.append(
            _item(
                "error",
                f"项目目录不存在：{root}",
                f"目录已移动时运行 supervision relocate {pid} <新路径>；目录已删除时运行 supervision remove {pid} 后重新 add。",
            )
        )
        return {"project": pid, "path": str(root), "items": items, "ok": False}

    cfg_path = root / ".supervision" / "project.json"
    try:
        config = load_project_config(root)
        if cfg_path.exists():
            items.append(_item("ok", "项目配置 .supervision/project.json 有效"))
        else:
            items.append(_item("warn", "未创建 .supervision/project.json，该文件为可选项。", f"运行 supervision init --detect {root}。"))
    except ConfigError as e:
        items.append(_item("error", f"项目配置无效：{e}", f"修正 {cfg_path}，或运行 supervision init --force {root} 重置为最小模板。"))
        return {"project": pid, "path": str(root), "items": items, "ok": False}

    for field in ("assets", "docs", "source"):
        for rel in getattr(config, field):
            if not (root / rel).exists():
                items.append(
                    _item("warn", f"{field} 配置的路径不存在：{rel}", f"修正 project.json 的 {field}，或删除该条目。")
                )

    try:
        lanes = strat.resolve_lanes(home, entry, config)
        desc = ", ".join(f"{ln.lane}({ln.kind})" for ln in lanes)
        items.append(_item("ok", f"监理通道：{desc}"))
    except ConfigError as e:
        items.append(
            _item(
                "error",
                f"无法加载监理通道：{e}",
                f"绑定规则包需配置 project.json 的 rulepacks 或 add --rulepacks；"
                f"绑定方法论模板运行 supervision methodology use <模板id> --project {pid}。",
            )
        )
        return {"project": pid, "path": str(root), "items": items, "ok": False}

    missing = []
    for ln in lanes:
        for pack_id in ln.rulepacks:
            try:
                rp.get_installed(home, pack_id)
            except rp.PackError:
                if pack_id not in missing:
                    missing.append(pack_id)
    if missing:
        items.append(
            _item("error", f"规则包未安装：{', '.join(missing)}", "运行 supervision rulepack import <目录|zip>，或 rulepack pull。")
        )
    else:
        items.append(_item("ok", "已绑定的规则包均已安装"))

    for ln in lanes:
        lane_arg = None if ln.lane == "default" else ln.lane
        reports = list_reports(home, pid, lane=lane_arg)
        state = load_state(home, pid, lane=lane_arg)
        if state and reports:
            items.append(_item("ok", f"通道 {ln.lane}：最近状态 {state.get('status')}，共 {len(reports)} 份报告。"))
        else:
            items.append(
                _item("warn", f"通道 {ln.lane} 尚未执行检查", f"运行 supervision check --project {pid} --lane {ln.lane}。")
            )

    try:
        expired_w = [w for w in merged_waiver_rows(home, pid, config.waivers) if w["status"] == "expired"]
        if expired_w:
            items.append(
                _item("warn", f"{len(expired_w)} 条豁免已过期，自动失效。", f"运行 supervision waivers --project {pid} --expired 查看。")
            )
        expired_s = [s for s in merged_signoff_rows(home, pid) if s["status"] == "expired"]
        if expired_s:
            items.append(
                _item("warn", f"{len(expired_s)} 条签核已过期", f"运行 supervision signoffs --project {pid} --expired 查看。")
            )
    except Exception:  # noqa: BLE001 — ledger problems are reported by their own pages/commands
        pass

    if cfg_path.exists():
        text = cfg_path.read_text(encoding="utf-8", errors="replace")
        if '"strategies"' in text or '"methodologies"' in text or '"rulepacks"' in text:
            pass  # 已完成解析，无需额外提示
    ok = not any(i["level"] == "error" for i in items)
    return {"project": pid, "path": str(root), "items": items, "ok": ok}


def run_doctor(home, project_key=None):
    g = diagnose_global(home)
    registry = load_registry(home)
    if project_key:
        entry = find_project_entry(registry, project_key)
        if entry is None:
            raise ConfigError(f"未找到项目：{project_key}")
        targets = [entry]
    else:
        targets = registry.get("projects", [])
    projects = [diagnose_project(home, e) for e in targets]
    ok = g["ok"] and all(p["ok"] for p in projects)
    return {"ok": ok, "home": str(home), "global": g, "projects": projects}


def render_doctor_text(result):
    sym = {"ok": "✓", "warn": "!", "error": "✗", "info": "·"}
    lines = [f"== 全局（{result['home']}）=="]
    for it in result["global"]["items"]:
        lines.append(f"  {sym.get(it['level'], '·')} {it['text']}")
        if it.get("fix"):
            lines.append(f"      修复：{it['fix']}")
    if not result["projects"]:
        lines.append("== 项目 ==")
        lines.append("  · 尚未登记项目：运行 supervision quickstart <path> --examples，或在 GUI 状态页登记。")
    for p in result["projects"]:
        lines.append(f"== 项目 {p['project']} {p['path']} ==")
        for it in p["items"]:
            lines.append(f"  {sym.get(it['level'], '·')} {it['text']}")
            if it.get("fix"):
                lines.append(f"      修复：{it['fix']}")
    errs = sum(1 for it in result["global"]["items"] if it["level"] == "error") + sum(
        1 for p in result["projects"] for it in p["items"] if it["level"] == "error"
    )
    lines.append("环境健康：无阻断问题" if result["ok"] else f"发现 {errs} 个需要处理的问题，可按各条目的修复提示处理。")
    return "\n".join(lines)
