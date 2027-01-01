"""CLI: add / remove / list / init / check / gate / rulepack {test,import,export,list,show,remove}.

Exit codes (check): 0 no unwaived block, 1 unwaived block, 2 usage/config error,
3 rulepack/engine internal error. `gate` uses 0/1; other commands use 0/1/2.
"""

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

from . import __version__, rulepack as rp
from .config import (
    EXAMPLE_CONFIG_TOML,
    ConfigError,
    config_path,
    default_project_json,
    find_project_entry,
    get_home,
    load_config_text,
    load_global_config,
    load_project_config,
    load_registry,
    parse_toml_text,
    project_config_path,
    project_state_dir,
    save_registry,
    slugify_id,
    write_json_atomic,
)
from .gate import render_gate_text, run_gate
from .reports import render_summary_text
from .rulepack import PackError
from .state import (
    lane_dir,
    list_reports,
    load_project_waivers_file,
    load_state,
    load_waivers,
    save_project_waivers,
    waiver_status,
)


def _out(text=""):
    print(text)


def _emit_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _scope_label(scope):
    return "通用级" if scope == "generic" else "项目级"


def _scope_line(scope, project):
    if scope == "project":
        return f"项目级（只属于项目 {project or '未指定'}）"
    return "通用级（任何项目可绑定）"


def _split_ids(value):
    if value is None:
        return None
    return [x.strip() for x in value.replace(" ", ",").split(",") if x.strip()]


# ---------------------------------------------------------------- project resolution


def _resolve_project(key):
    """Return (entry, home, registry). key=None -> cwd must be registered."""
    home = get_home()
    registry = load_registry(home)
    if key:
        entry = find_project_entry(registry, key)
        if entry is None:
            candidate = Path(key).expanduser()
            hint = (
                "该目录尚未登记，需先运行 supervision add " + str(key)
                if candidate.is_dir()
                else f"未找到项目：{key}"
            )
            raise ConfigError(hint)
        return entry, home, registry
    cwd = str(Path.cwd().resolve())
    for entry in registry.get("projects", []):
        if entry.get("path") == cwd:
            return entry, home, registry
    raise ConfigError("当前目录未登记为项目，需先运行 supervision add . 或指定 --project <id>")


def _project_root(entry):
    root = Path(entry["path"])
    if not root.is_dir():
        raise ConfigError(
            f"项目目录不存在：{root}，需运行 supervision remove {entry['id']} 删除登记后重新登记"
        )
    return root


# ---------------------------------------------------------------- add / remove / list / init


def cmd_add(args):
    from .service import add_project

    home = get_home()
    rulepacks = _split_ids(args.rulepacks)
    created, entry = add_project(
        home, args.path, project_id=args.id, name=args.name, rulepacks=rulepacks
    )
    path = Path(entry["path"])
    cfg_rulepacks = []
    cfg_error = None
    try:
        cfg = load_project_config(path)
        cfg_rulepacks = list(cfg.rulepacks)
    except ConfigError as e:
        cfg_error = str(e)  # 仍然允许登记；问题留给 check / doctor 诊断
    if args.json:
        _emit_json({"ok": True, "created": created, "project": entry, "project_rulepacks": cfg_rulepacks, "config_error": cfg_error})
        return 0
    verb = "已登记" if created else "已更新（幂等）"
    _out(f"{verb}项目 {entry['id']}（{entry['name']}），路径 {entry['path']}")
    if cfg_error:
        _out(f"  注意：项目配置存在问题，登记已完成；可运行 supervision doctor --project {entry['id']} 诊断。详情：{cfg_error}")
    mounts = list(entry.get("rulepacks", []))
    if cfg_rulepacks:
        for p in cfg_rulepacks:
            if p not in mounts:
                mounts.append(p)
    _out(f"已绑定规则包：{', '.join(mounts) if mounts else '（无）'}")
    _out("下一步：运行 supervision rulepack import <目录|zip> 导入规则包，再运行 supervision check")
    return 0


def cmd_remove(args):
    from .service import remove_project

    entry, removed_state = remove_project(get_home(), args.project)
    if args.json:
        _emit_json({"ok": True, "removed": entry, "removed_state": removed_state})
        return 0
    _out(
        f"已删除项目登记 {entry['id']}（{entry['path']}）；项目文件未被改动；"
        f"平台状态{'已清理' if removed_state else '原本无记录'}"
    )
    return 0


def cmd_list(args):
    registry = load_registry(get_home())
    entries = registry.get("projects", [])
    if args.json:
        _emit_json({"projects": entries})
        return 0
    if not entries:
        _out("尚无登记项目，可运行 supervision add <path>")
        return 0
    _out(f"{'ID':<16} {'NAME':<16} {'PATH':<40} RULEPACKS")
    for e in entries:
        _out(
            f"{e.get('id', ''):<16} {e.get('name', ''):<16} {e.get('path', ''):<40} "
            f"{', '.join(e.get('rulepacks', [])) or '-'}"
        )
    return 0


def cmd_init(args):
    target = Path(args.path or ".").expanduser()
    if not target.is_dir():
        raise ConfigError(f"目录不存在：{target}")
    cfg_path = project_config_path(target)
    if cfg_path.exists() and not args.force:
        _out(f"配置已存在，未覆盖：{cfg_path}；如需覆盖使用 --force，如需自动探测使用 --detect")
        return 0
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    if getattr(args, "detect", False):
        from .workflow import detect_project_config

        cfg = detect_project_config(target)
        write_json_atomic(cfg_path, cfg)
        _out(
            f"已生成 {cfg_path}（自动探测：assets={cfg['assets']} · docs={cfg['docs']} · "
            f"source={cfg['source']} · ignore={cfg['ignore']}）"
        )
        return 0
    write_json_atomic(cfg_path, default_project_json())
    _out(f"已生成 {cfg_path}，内容为最小模板；可使用 --detect 自动探测 assets/docs/source/ignore")
    return 0


# ---------------------------------------------------------------- check / gate


def _multi_report_payload(outcomes):
    if len(outcomes) == 1:
        return outcomes[0].report
    return {
        "schema": "multi-report/v0",
        "project": outcomes[0].report.get("project"),
        "lanes": {o.lane: o.report for o in outcomes},
    }


def cmd_check(args):
    from .service import aggregate_exit, perform_checks

    home = get_home()
    if getattr(args, "all", False):
        entries = load_registry(home).get("projects", [])
        if not entries:
            raise ConfigError("没有已登记项目，需先运行 supervision add <path>")
        results = {}
        all_outcomes = []
        for entry in entries:
            try:
                lanes, outcomes = perform_checks(home, entry, write_snapshot=not args.no_snapshot)
                results[entry["id"]] = {"outcomes": outcomes}
                all_outcomes.extend(outcomes)
            except ConfigError as e:
                results[entry["id"]] = {"error": str(e)}
        has_internal = any(o.exit_code == 3 for o in all_outcomes)
        has_block = any(o.exit_code == 1 for o in all_outcomes)
        has_cfg = any("error" in r for r in results.values())
        code = 3 if has_internal else (1 if has_block else (2 if has_cfg else 0))
        if args.json:
            payload = {}
            for pid, r in results.items():
                payload[pid] = _multi_report_payload(r["outcomes"]) if "outcomes" in r else {"error": r["error"]}
            _emit_json({"projects": payload})
            return code
        for pid, r in results.items():
            _out(f"== 项目 {pid} ==")
            if "error" in r:
                _out(f"  错误：{r['error']}")
                continue
            for out in r["outcomes"]:
                if len(r["outcomes"]) > 1:
                    _out(f"── 监理通道 {out.lane} ──")
                _out(render_summary_text(out.report, out.report_json_path, out.report_md_path))
        return code

    entry, home, _registry = _resolve_project(args.project)
    config = load_project_config(_project_root(entry))
    override = _split_ids(args.rulepacks)
    lanes, outcomes = perform_checks(
        home,
        entry,
        rulepacks_override=override,
        lane_filter=getattr(args, "lane", None),
        write_snapshot=not args.no_snapshot,
    )
    code = aggregate_exit(outcomes)
    if args.json:
        _emit_json(_multi_report_payload(outcomes))
    else:
        for out in outcomes:
            if len(outcomes) > 1:
                _out(f"── 监理通道 {out.lane} ──")
            _out(render_summary_text(out.report, out.report_json_path, out.report_md_path))
        expired = _expired_waivers(home, entry["id"], config.waivers)
        if expired:
            _out(
                f"提醒：{len(expired)} 条豁免已过期并自动失效，可运行 supervision waivers --expired 查看"
            )
    return code


def cmd_strategy(args):
    from . import strategies as strat

    home = get_home()
    action = args.strategy_command
    if action == "set":
        if getattr(args, "file", None):
            try:
                spec = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise ConfigError(f"策略文件读取失败：{e}")
            if not isinstance(spec, dict):
                raise ConfigError("策略文件必须是 JSON 对象")
            spec.setdefault("schema", "strategy/v0")
            if args.id and spec.get("id") and spec["id"] != args.id:
                raise ConfigError("策略文件中的 id 与参数不一致")
            spec.setdefault("id", args.id)
            if not spec.get("id"):
                raise ConfigError("需提供策略 id，可通过参数或文件内 id 给出")
            spec.setdefault("name", spec["id"])
        else:
            if not args.id:
                raise ConfigError("strategy set 需提供 <id> 或 --file")
            try:
                existing = strat.load_strategy(home, args.id)
            except ConfigError:
                existing = None
            spec = dict(existing) if existing else {"schema": "strategy/v0", "id": args.id}
            if args.name:
                spec["name"] = args.name
            if args.description is not None:
                spec["description"] = args.description
            if args.rulepacks is not None:
                spec["rulepacks"] = _split_ids(args.rulepacks)
            if args.override:
                ov = dict(spec.get("severity_overrides") or {})
                for item in args.override:
                    if "=" not in item:
                        raise ConfigError(f"--override 需符合 rule=block|warn|review 格式：{item!r}")
                    rid, sev = item.split("=", 1)
                    ov[rid.strip()] = sev.strip()
                spec["severity_overrides"] = ov
            if args.require_review is not None:
                rr = args.require_review.strip().lower()
                gate_p = dict(spec.get("gate") or {})
                if rr in ("none", "false", "off", "no"):
                    gate_p.pop("require_review", None)
                elif rr in ("all", "true", "on", "yes"):
                    gate_p["require_review"] = True
                else:
                    gate_p["require_review"] = [
                        x.strip() for x in args.require_review.split(",") if x.strip()
                    ]
                if gate_p:
                    spec["gate"] = gate_p
                else:
                    spec.pop("gate", None)
            spec.setdefault("name", args.id)
        path = strat.save_strategy(home, spec)
        if args.json:
            _emit_json({"ok": True, "path": str(path), "strategy": spec})
            return 0
        _out(f"已保存策略 {spec['id']}（{spec.get('name')}）：规则包 {', '.join(spec.get('rulepacks', []))}")
        if spec.get("severity_overrides"):
            _out("  升降级覆盖：" + "、".join(f"{k}→{v}" for k, v in spec["severity_overrides"].items()))
        rr = (spec.get("gate") or {}).get("require_review")
        if rr:
            _out(f"  gate.require_review：{rr}")
        _out(
            f"绑定到项目：supervision use {spec['id']} --project <项目>；"
            "多个策略可同时绑定，各自拥有独立通道、报告与通过戳"
        )
        return 0
    if action == "list":
        rows = [strat.strategy_summary(x) for x in strat.list_strategies(home)]
        if args.json:
            _emit_json({"strategies": rows})
            return 0
        if not rows:
            _out("尚无策略，可运行 supervision strategy set <id> --name N --rulepacks a,b")
            return 0
        _out(f"{'ID':<24} {'NAME':<18} {'RULEPACKS':<44} OVERRIDES / REVIEW")
        for r in rows:
            extra = []
            if r["severity_overrides"]:
                extra.append("ov:" + ",".join(f"{k}={v}" for k, v in r["severity_overrides"].items()))
            if r["require_review"]:
                extra.append(f"review:{r['require_review']}")
            _out(f"{r['id']:<24} {r['name']:<18} {', '.join(r['rulepacks']):<44} {' '.join(extra)}")
        return 0
    if action == "show":
        spec = strat.load_strategy(home, args.id)
        if args.json:
            _emit_json({"ok": True, "strategy": spec})
            return 0
        _out(f"{spec.get('name')}（{spec['id']}）")
        if spec.get("description"):
            _out(f"  {spec['description']}")
        _out(f"  规则包：{', '.join(spec.get('rulepacks', []))}")
        if spec.get("severity_overrides"):
            _out("  升降级：" + "、".join(f"{k}→{v}" for k, v in spec["severity_overrides"].items()))
        _out(f"  gate.require_review：{(spec.get('gate') or {}).get('require_review', False)}")
        return 0
    if action == "remove":
        removed = strat.delete_strategy(home, args.id)
        if args.json:
            _emit_json({"ok": True, "removed": removed, "id": args.id})
            return 0
        _out(f"已删除策略 {args.id}" if removed else f"策略不存在：{args.id}")
        return 0
    raise ConfigError(f"未知 strategy 子命令：{action}")


def cmd_use(args):
    from .service import attach_strategy, detach_strategy

    entry, home, _registry = _resolve_project(args.project)
    is_use = getattr(args, "command", None) == "use"
    for sid in args.strategies:
        entry = attach_strategy(home, entry["id"], sid) if is_use else detach_strategy(home, entry["id"], sid)
    lanes = list(entry.get("strategies") or [])
    if args.json:
        _emit_json({"ok": True, "project": entry["id"], "strategies": lanes})
        return 0
    verb = "已绑定策略通道" if is_use else "已解绑策略通道"
    _out(f"{verb}：{', '.join(args.strategies)}；项目 {entry['id']} 当前策略：{', '.join(lanes) or '（无）'}")
    _out(
        f"下次运行 supervision check --project {entry['id']} 将对全部通道分别生成报告与通过戳，"
        "通道包含 default 与各策略"
    )
    return 0


def _expired_waivers(home, project_id, project_waivers):
    merged = load_waivers(home, project_id, project_waivers)
    return [(w, src) for (w, src) in merged if waiver_status(w)[0] == "expired"]


def cmd_waive(args):
    entry, home, _registry = _resolve_project(args.project)
    rule = (args.rule or "").strip()
    glob = (args.glob or "").strip()
    reason = (args.reason or "").strip()
    expires = (args.expires or "").strip()
    if not rule or not glob or not reason:
        raise ConfigError("waive 需提供非空的 <rule>、--glob、--reason；--expires 可选，缺省为长期有效")
    if expires:
        try:
            datetime.date.fromisoformat(expires)
        except ValueError:
            raise ConfigError(f"--expires 必须为 YYYY-MM-DD 格式，实际为 {expires!r}")
    from .state import add_waiver

    new_w = add_waiver(home, entry["id"], rule, glob, reason, expires, owner=args.owner or "")
    status, days = waiver_status(new_w)
    if args.json:
        from .state import load_project_waivers_file

        count = len(load_project_waivers_file(home, entry["id"])[0])
        _emit_json({"ok": True, "waiver": new_w, "status": status, "days": days, "count": count})
        return 0
    _out(
        f"已写入豁免：{rule} @ {glob}，"
        f"{'到期日 ' + expires if expires else '长期有效，直到手动恢复'}，"
        f"负责人 {new_w['owner'] or '未填写'}"
    )
    if status == "expired":
        _out(f"注意：该豁免已过期 {days} 天，不会生效")
    _out("下次 supervision check 起生效；台账可通过 supervision waivers 查看")
    return 0


def cmd_approvals_list(args):
    from . import approvals

    rows = approvals.list_pending(get_home())
    if getattr(args, "json", False):
        _emit_json({"ok": True, "approvals": rows, "count": len(rows)})
        return 0
    if not rows:
        _out("没有待批准的写操作。")
        return 0
    _out("待批准的写操作由 AI 通过 MCP 发起，需在看板选择允许，或通过以下命令放行：")
    for r in rows:
        mins = max(0, int((r.get("seconds_left") or 0) + 59) // 60)
        _out(f"  - {r['id']} · {r['tool']} · {r.get('summary') or ''}，剩余约 {mins} 分钟")
    _out("允许：supervision approvals allow <id> ｜ 拒绝：supervision approvals deny <id>")
    return 0


def cmd_approvals_decide(args):
    from . import approvals

    home = get_home()
    action = "allow" if getattr(args, "approvals_command", "") == "allow" else "deny"
    ok, payload = approvals.decide(home, args.id, action)
    exec_ok = None
    result = None
    if ok and action == "allow":
        # 允许即执行：由平台按请求时的参数直接执行，AI 无需再带 approval_id 重试
        from .mcp_server import execute_approval

        exec_ok, result = execute_approval(home, args.id)
    if getattr(args, "json", False):
        out = {"ok": ok, **payload}
        if ok and action == "allow":
            out["executed"] = True
            out["result_ok"] = bool(exec_ok)
            out["result"] = result
        _emit_json(out)
    elif ok:
        req = payload.get("request") or {}
        _out(f"已{'允许' if action == 'allow' else '拒绝'}：{req.get('id')}（{req.get('summary')}）")
        if action == "allow":
            if exec_ok:
                _out("已按请求执行完成，结果已记录；AI 可通过 supervision_status 查看结果。")
            else:
                err = result.get("error") if isinstance(result, dict) else ""
                _out(f"已允许，但执行未成功：{err or '未知原因'}")
    else:
        _out(f"✗ {payload.get('error')}")
    return 0 if ok else 2


def cmd_guide(args):
    from . import methodology as meth

    home = get_home()
    if args.id:
        res = meth.read_guidance(
            home,
            args.id,
            file=getattr(args, "file", None),
            full=bool(getattr(args, "full", False)),
            max_chars=getattr(args, "max_chars", 6000),
            offset=getattr(args, "offset", 0),
        )
        if args.json:
            _emit_json({"ok": True, **res})
            return 0
        _out(res["text"])
        return 0
    rows = meth.search_guidance(home, args.query)
    if args.json:
        _emit_json({"ok": True, "query": args.query or "", "count": len(rows), "guidance": rows})
        return 0
    if not rows:
        _out("未找到匹配的指导方法论。可先运行 supervision methodology import <目录> 导入，或更换主题词重新检索。")
        return 0
    for r in rows:
        tag = "指导型" if r["kind"] == "guidance" else f"门禁型（{r['gates']} 条门禁）"
        _out(f"- {r['id']}（{r['name']}）· {tag}" + (f" · 主题：{'、'.join(r['topics'])}" if r["topics"] else ""))
        if r["description"]:
            _out(f"    {r['description'][:110]}")
        if r["docs"]:
            _out("    文档：" + "；".join((d["title"] or d["path"]) for d in r["docs"][:6]))
    _out("查看内容：supervision guide --id <id> [--file 文档路径] [--full]")
    return 0


def cmd_brief(args):
    from .service import build_brief

    entry, home, _registry = _resolve_project(args.project)
    info = build_brief(home, entry["id"], full=bool(getattr(args, "full", False)))
    if args.json:
        _emit_json({"ok": True, **info})
        return 0
    _out(info["text"])
    return 0


def cmd_baseline(args):
    from .service import baseline_info, clear_baseline, update_baseline

    sub = getattr(args, "baseline_command", None)
    entry, home, _registry = _resolve_project(getattr(args, "project", None))
    if sub == "update":
        res = update_baseline(home, entry["id"], force=bool(getattr(args, "force", False)))
        if getattr(args, "json", False):
            _emit_json({"ok": True, **res})
            return 0
        _out(
            f"存量基线已更新：{res['count']} 条，原 {res['previous_count']} 条"
            + ("；已通过 --force 接受新增项" if res["forced"] else "")
        )
        _out("基线内的旧问题不再阻断，也不计入当前问题；新增的问题照常拦截。")
        return 0
    if sub == "clear":
        res = clear_baseline(home, entry["id"])
        if getattr(args, "json", False):
            _emit_json({"ok": True, **res})
            return 0
        _out(f"已清空存量基线，原 {res['previous_count']} 条；所有问题恢复拦截")
        return 0
    if sub == "show":
        info = baseline_info(home, entry["id"])
        if getattr(args, "json", False):
            _emit_json({"ok": True, **info})
            return 0
        if not info["entries"]:
            _out(f"项目 {info['project']} 尚无存量基线。基线用于接受旧问题、只拦截新增问题")
            return 0
        _out(f"存量基线（{info['project']}）：{info['count']} 条，只减不增")
        for e in info["entries"]:
            _out(f"  - {e['rule_id']} @ {e['file'] or '(项目级)'} × {e['count']}")
        return 0
    raise ConfigError("用法：supervision baseline show|update|clear [--project P]")


def cmd_relocate(args):
    from .service import relocate_project

    home = get_home()
    entry, changed = relocate_project(home, args.project, args.path)
    if args.json:
        _emit_json({"ok": True, "project": entry["id"], "path": entry["path"], "changed": changed})
        return 0
    if changed:
        _out(f"项目 {entry['id']} 已重新定位至：{entry['path']}；下次检查与监听将按新目录生效")
    else:
        _out(f"项目 {entry['id']} 的登记路径已是：{entry['path']}，未改动")
    return 0


def cmd_waivers(args):
    entry, home, _registry = _resolve_project(args.project)
    root = _project_root(entry)
    config = load_project_config(root)
    from .state import merged_waiver_rows

    rows = merged_waiver_rows(home, entry["id"], config.waivers)
    if args.expired:
        rows = [r for r in rows if r["status"] == "expired"]
    if args.json:
        _emit_json({"project": entry["id"], "waivers": rows})
        return 0
    if not rows:
        _out("无豁免记录" + ("（--expired）" if args.expired else ""))
        return 0
    for r in rows:
        if r["status"] == "active":
            desc = "生效（长期）" if r["days"] is None else f"生效（剩余 {r['days']} 天）"
        elif r["status"] == "expired":
            desc = f"已过期 {r['days']} 天"
        else:
            desc = "无效（原因缺失或到期日非法）"
        _out(
            f"[{desc}] {r['rule']} @ {r['glob']} — 原因：{r['reason'] or '（空）'}"
            f" · 负责人：{r['owner'] or '-'} · 到期：{r['expires'] or '长期'} · 来源：{r['source']}"
        )
    if not args.expired:
        expired_n = sum(1 for r in rows if r["status"] == "expired")
        if expired_n:
            _out(f"提醒：{expired_n} 条豁免已过期并自动失效，对应规则恢复生效")
    return 0


def cmd_demo(args):
    from .demo import run_demo

    res = run_demo(get_home())
    if args.json:
        _emit_json(res)
        return 0
    _out(f"示例工作区已就绪：{res['demo_root']}")
    for p in res["projects"]:
        lanes = "，".join(f"{l['lane']}={l['status']}" for l in p["lanes"])
        _out(f"  · {p['id']}（{p['name']}）：{lanes}")
    _out("  规则包：" + "，".join(f"{r['id']}({r['status']})" for r in res["rulepacks"]))
    _out(
        "  组合规则包："
        + (res.get("composed_rulepack") or "无")
        + " · 方法论："
        + "，".join(f"{m['id']}({m['status']})" for m in res["methodologies"])
    )
    w = res.get("waiver")
    if w:
        _out(f"  示例豁免：{w['rule']} @ {w['glob']}（到期 {w['expires']}，source=demo-pixel-quest）")
    for warning in res.get("warnings", []):
        _out(f"  提示：{warning}")
    _out("下一步：运行 supervision start，将打开看板 http://127.0.0.1:9211/，示例项目已载入")
    return 0


def cmd_start(args):
    """One-command start: localhost web console + embedded watcher (SSE) + browser open."""
    home = get_home()
    if getattr(args, "demo", False):
        from .demo import run_demo

        res = run_demo(home)
        _out(
            f"示例工作区已就绪：{res['demo_root']}（{len(res['projects'])} 个示例项目已登记并完成首次检查）"
        )
    elif not load_registry(home).get("projects"):
        _out(
            "提示：尚无登记项目。可在网页首页填写目录路径进行登记，"
            "或运行 supervision demo 生成示例工作区，start 亦支持 --demo。"
        )
    if not getattr(args, "no_auto_env", False):
        try:
            from . import envcheck

            fix = envcheck.auto_install_for_start(home)
            for r in fix["results"]:
                if r["ok"]:
                    note = (
                        ""
                        if r.get("now_found", True)
                        else "；工具已安装，但当前 PATH 未包含其目录，需重启终端或将安装目录加入 PATH"
                    )
                    _out(f"✓ 运行环境缺 {r['tool']}，启动时已自动安装：{r['command']}{note}")
                else:
                    _out(f"! 运行环境缺 {r['tool']}，自动安装失败：{r.get('error') or ''}；命令：{r['command']}")
        except Exception:  # noqa: BLE001 — env auto-install must never block startup
            pass
    args.watch = True
    args.open = not getattr(args, "no_open", False)
    args.no_notify = getattr(args, "no_notify", False)
    args.host = None
    return cmd_serve(args)


def cmd_doctor(args):
    from .doctor import render_doctor_text, run_doctor

    home = get_home()
    env_fix = None
    if getattr(args, "fix", False):
        from . import envcheck

        env_fix = envcheck.install_missing(home)
        if not args.json:
            if not env_fix["results"]:
                _out("运行环境完整，无需安装。")
            for r in env_fix["results"]:
                if r["ok"]:
                    note = (
                        ""
                        if r.get("now_found", True)
                        else "；工具已安装，但当前进程 PATH 未包含其目录，需重启看板或终端，或将安装目录加入 PATH"
                    )
                    _out(f"✓ 已安装 {r['tool']}：{r['command']}{note}")
                else:
                    extra = f" — {r.get('output', '')[-200:]}" if r.get("output") else ""
                    _out(f"! {r['tool']} 自动安装失败：{r.get('error') or ''}；命令：{r['command']}{extra}")
            _out("")
    result = run_doctor(home, project_key=args.project)
    if args.json:
        _emit_json({"ok": result["ok"], **({"env_fix": env_fix} if env_fix is not None else {}), **result})
        return 0 if result["ok"] else 1
    _out(render_doctor_text(result))
    return 0 if result["ok"] else 1


def cmd_watch(args):
    home = get_home()
    if args.all:
        registry = load_registry(home)
        entries = registry.get("projects", [])
        if not entries:
            raise ConfigError("没有已登记项目，需先运行 supervision add <path>")
    else:
        entry, home, _registry = _resolve_project(args.project)
        entries = [entry]
    if args.interval <= 0:
        raise ConfigError("--interval 必须大于 0")
    if args.debounce < 0:
        raise ConfigError("--debounce 不能为负")
    print(
        f"watch 已启动：{', '.join(e['id'] for e in entries)}"
        f"（interval={args.interval:g} 秒，debounce={args.debounce:g} 秒；按 Ctrl-C 退出）",
        flush=True,
    )
    from .watcher import watch_loop

    try:
        watch_loop(
            home,
            entries,
            interval=args.interval,
            debounce=args.debounce,
            notify_enabled=not args.no_notify,
            debug=args.debug,
            out=lambda s: print(s, flush=True),
        )
    except KeyboardInterrupt:
        print("watch 已停止", flush=True)
    return 0


def cmd_insights(args):
    from .insights import build_insights

    data = build_insights(get_home())
    if args.json:
        _emit_json(data)
        return 0
    if not data["projects"]:
        _out("尚无登记项目，可运行 supervision add <path>")
        return 0
    _out("== 项目总览 ==")
    for p in data["projects"]:
        hist = "".join({"red": "●", "yellow": "◐", "green": "○"}.get(h["status"], "·") for h in p["history"][-20:])
        _out(f"{p['id']:<24} {p['status']:<8} 历史[{hist or '无'}] 豁免 {len(p['waivers'])} 签核 {len(p['signoffs'])}")
        if len(p.get("lanes") or []) > 1:
            _out("    通道：" + " ".join(f"{l['lane']}={l['status']}" for l in p["lanes"]))
        if p["top_rules"]:
            _out("    高频规则：" + "、".join(f"{r['rule_id']}×{r['count']}" for r in p["top_rules"][:5]))
        if p["llm_usage"]["calls"]:
            u = p["llm_usage"]
            _out(f"    LLM：调用 {u['calls']} · 输入 {u['prompt_tokens']} tokens · 输出 {u['completion_tokens']} tokens")
    if data["top_rules"]:
        _out("\n== 全局高频规则 ==")
        for r in data["top_rules"]:
            _out(f"  {r['rule_id']} × {r['count']}")
    if data["expiring_waivers"] or data["expiring_signoffs"]:
        _out("\n== 到期提醒（≤14 天或已过期）==")
        for w in data["expiring_waivers"]:
            state = f"已过期 {w['days']} 天" if w["status"] == "expired" else f"剩余 {w['days']} 天"
            _out(f"  [豁免] {w['project']} · {w['rule']} @ {w['glob']} · 到期 {w['expires']}（{state}）")
        for s in data["expiring_signoffs"]:
            state = f"已过期 {s['days']} 天" if s["status"] == "expired" else f"剩余 {s['days']} 天"
            _out(f"  [签核] {s['project']} · {s['rule']} @ {s['glob']} · 到期 {s['expires']}（{state}）")
    return 0


def cmd_report(args):
    entry, home, _registry = _resolve_project(args.project)
    lane = getattr(args, "lane", None)
    if not lane and not list_reports(home, entry["id"]):
        lanes_root = project_state_dir(home, entry["id"]) / "lanes"
        lane_dirs = sorted(p.name for p in lanes_root.iterdir() if p.is_dir()) if lanes_root.is_dir() else []
        with_reports = [d for d in lane_dirs if list_reports(home, entry["id"], lane=d)]
        if len(with_reports) == 1:
            lane = with_reports[0]
    state = load_state(home, entry["id"], lane=lane)
    report_path = None
    if state and state.get("last_report"):
        jp = lane_dir(home, entry["id"], lane) / state["last_report"]
        if jp.exists():
            report_path = jp
    if report_path is None:
        reports = list_reports(home, entry["id"], lane=lane)
        if reports:
            report_path = reports[-1]
    if report_path is None:
        hint = f"（lane={lane}）" if lane else ""
        raise ConfigError(f"项目 {entry['id']} 尚无报告{hint}，需先运行 supervision check")

    if getattr(args, "html", False):
        from .insights import render_report_html

        report = json.loads(report_path.read_text(encoding="utf-8"))
        html_text = render_report_html(report)
        out_path = Path(args.out).expanduser() if args.out else report_path.with_suffix(".html")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_text, encoding="utf-8")
        if args.json:
            _emit_json({"ok": True, "html": str(out_path)})
        else:
            _out(f"已导出 HTML 评审卡：{out_path}")
        return 0

    if args.json:
        _emit_json(json.loads(report_path.read_text(encoding="utf-8")))
        return 0
    md_path = report_path.with_suffix(".md")
    if md_path.exists():
        text = md_path.read_text(encoding="utf-8")
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        text = render_summary_text(report, report_path, md_path)
    if args.open:
        opened = False
        try:
            import webbrowser

            opened = bool(webbrowser.open(md_path.resolve().as_uri()))
        except Exception:  # noqa: BLE001 — opening a browser is best-effort
            opened = False
        _out(
            f"报告：{md_path}；"
            + ("已在浏览器打开" if opened else "浏览器无法打开，以下内容直接输出")
        )
        _out("")
    _out(text.rstrip())
    return 0


def cmd_serve(args):
    home = get_home()
    cfg = load_global_config(home).get("server") or {}
    host = args.host if args.host is not None else "127.0.0.1"
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError(
            f"服务只允许绑定回环地址（127.0.0.1 / localhost / ::1），拒绝绑定 {host!r}"
        )
    if host == "localhost":
        host = "127.0.0.1"
    port = args.port if args.port is not None else int(cfg.get("port", 9211))
    if not (0 <= port <= 65535):
        raise ConfigError(f"--port 非法：{port}")
    from .server import create_server

    try:
        server = create_server(
            home,
            host=host,
            port=port,
            watch=bool(getattr(args, "watch", False)),
            interval=float(getattr(args, "interval", 2.0) or 2.0),
            debounce=float(getattr(args, "debounce", 2.0) or 0.0),
            notify_enabled=not getattr(args, "no_notify", False),
        )
    except OSError as e:
        raise ConfigError(
            f"无法监听 {host}:{port}（{e}）。若看板已在运行，直接访问 http://{host}:{port}/；"
            f"否则使用 --port 指定其它端口"
        ) from None
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    try:
        from . import envcheck

        for m in envcheck.env_report(home)["missing"]:
            who = "、".join(f"{n['kind']}《{n['id']}》" for n in m["needed_by"][:2])
            spec = m.get("install") or {}
            how = (
                f"一键安装：supervision doctor --fix（{spec.get('command', '')}）"
                if spec.get("can_auto")
                else f"手动安装：{spec.get('command', '')}（{spec.get('hint', '')}）"
            )
            print(f"⚠ 运行环境缺：{m['tool']}，{who} 需要。{how}", flush=True)
    except Exception:  # noqa: BLE001 — env check must never block startup
        pass
    watch_note = "；内置 watch 已启动（SSE 实时推送）" if getattr(args, "watch", False) else ""
    print(
        f"supervision 状态页：{url} "
        f"（规则包编辑器：/rulepacks；方法论：/methodologies；洞察：/insights{watch_note}；按 Ctrl-C 退出）",
        flush=True,
    )
    if getattr(args, "open", False):
        try:
            import webbrowser

            webbrowser.open(url)
        except Exception:  # noqa: BLE001 — opening a browser is best-effort
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    print("serve 已停止", flush=True)
    return 0


def cmd_mcp_config(args):
    """Print (or write) a ready-to-paste MCP client config for this installation."""
    from .mcp_server import client_config

    home = get_home()
    config = client_config(home, "vscode" if getattr(args, "client", "generic") == "vscode" else "generic")
    text = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"已写入 MCP 配置：{out_path}")
        print(
            "将其中的 mcpServers.supervision 合并至 MCP 客户端配置"
            "（Claude Desktop、Cursor、Qoder 等），重启客户端后生效"
        )
        return 0
    print(text.rstrip())
    return 0


def cmd_scaffold_truth_table(args):
    from .scaffold import scaffold_truth_table

    try:
        out, count = scaffold_truth_table(args.prd, out_path=args.out)
    except FileNotFoundError as e:
        raise ConfigError(str(e))
    if args.json:
        _emit_json({"ok": True, "out": str(out), "items": count})
    else:
        _out(f"已生成真值表：{out}，共 {count} 条条目；三态：✅ 已实现 / ⏳ 未实现 / ❌ 已废弃")
    return 0


def cmd_mcp(args):
    from .mcp_server import serve_stdio

    return serve_stdio(get_home())


def cmd_keygen(args):
    from .sharing import generate_signing_key

    path, kid = generate_signing_key(get_home(), force=args.force)
    if args.json:
        _emit_json({"ok": True, "path": str(path), "key_id": kid})
        return 0
    _out(f"已生成签名密钥：{path}，key_id={kid}，权限 0600；不得泄露或提交到仓库")
    _out("rulepack share 将自动使用该密钥签名；rulepack pull 在本地存在同一密钥时会校验签名")
    return 0


def cmd_config(args):
    home = get_home()
    text, existed = load_config_text(home)
    parsed, errors = parse_toml_text(text) if existed else ({}, [])
    if args.json:
        _emit_json(
            {"path": str(config_path(home)), "exists": existed, "text": text, "parsed": parsed, "errors": errors}
        )
        return 0
    _out(f"配置路径：{config_path(home)}（{'存在' if existed else '不存在，使用默认值'}）")
    if not existed:
        _out("可将以下示例写入该文件后生效；GUI 状态页底部的「全局配置」同样支持编辑：")
        _out(EXAMPLE_CONFIG_TOML.rstrip())
        return 0
    for e in errors:
        _out(f"✗ {e}")
    _out(f"解析结果：{json.dumps(parsed, ensure_ascii=False)}")
    return 0


def cmd_rulepack_share(args):
    from .sharing import share_rulepack

    res = share_rulepack(args.id, get_home(), to_dir=args.dir)
    if args.json:
        _emit_json({"ok": True, "signed": res["signed"], "path": res["path"], "dir": res["dir"], "entry": res["entry"]})
        return 0
    e = res["entry"]
    _out(f"已分享：{e['id']}@{e['version']} → {res['path']}")
    sig = f"已签名（key_id={e['key_id']}）" if res["signed"] else "未签名，可运行 supervision keygen 生成密钥"
    _out(f"  完整性哈希：{e['hash'][:16]}… · 签名：{sig}")
    _out(f"  分享索引：{res['dir']}/index.json；其它机器运行 supervision rulepack browse/pull --dir <该目录>")
    return 0


def cmd_rulepack_browse(args):
    from .sharing import browse_shared

    res = browse_shared(get_home(), from_dir=args.dir)
    if args.json:
        _emit_json({"ok": True, **res})
        return 0
    if not res["packs"]:
        _out(f"分享目录为空：{res['dir']}，可运行 supervision rulepack share <id> 写入")
        return 0
    _out(f"分享目录：{res['dir']}")
    _out(f"{'ID':<28} {'VERSION':<8} {'RULES':<6} {'SIGNED':<10} HASH")
    for p in res["packs"]:
        signed = f"key {p.get('key_id')}" if p.get("signature") else "-"
        _out(
            f"{str(p.get('id')):<28} {str(p.get('version')):<8} {p.get('rule_count', ''):<6} {signed:<10} "
            f"{str(p.get('hash', ''))[:16]}…  {p.get('name', '')}"
        )
    return 0


def cmd_rulepack_pull(args):
    from .sharing import pull_rulepack

    res = pull_rulepack(args.id, get_home(), from_dir=args.dir, trust_script=args.trust_script)
    if args.json:
        _emit_json({"ok": True, **res})
        return 0
    e = res["entry"]
    _out(f"已拉取并导入：{e['id']}@{e['version']}（完整性 ok · 签名：{res['signature']}）")
    for w in res.get("warnings", []):
        _out(f"  提示：{w}")
    pack = res["imported"]["pack"]
    _out(f"  安装位置：{rp.packs_dir(get_home()) / pack['dir']}（{'verified' if pack['verified'] else 'unverified'}）")
    return 0


def cmd_methodology_bind(args):
    from .service import attach_methodology, detach_methodology

    entry, home, _registry = _resolve_project(args.project)
    is_use = getattr(args, "methodology_command", None) == "use"
    for mid in args.id:
        entry = attach_methodology(home, entry["id"], mid) if is_use else detach_methodology(home, entry["id"], mid)
    ids = list(entry.get("methodologies") or [])
    if args.json:
        _emit_json({"ok": True, "project": entry["id"], "methodologies": ids})
        return 0
    verb = "已绑定方法论模板（配置即加载）" if is_use else "已解绑方法论模板"
    _out(f"{verb}：{', '.join(args.id)}；项目 {entry['id']} 当前模板：{', '.join(ids) or '（无）'}")
    if is_use:
        _out(
            f"下次运行 supervision check --project {entry['id']} 将自动把模板规则包加载为独立通道，"
            "并带上程序命令白名单；包含程序的模板需再运行 "
            f"methodology apply {args.id[0]} --project {entry['id']} 将脚本写入项目，仅补写缺失文件"
        )
    return 0


def cmd_methodology_matrix(args):
    from . import methodology as meth

    data = meth.template_projects(get_home())
    if args.json:
        _emit_json({"ok": True, **data})
        return 0
    ts, ps = data["templates"], data["projects"]
    if not ts and not ps:
        _out("尚无绑定，可运行 methodology use <模板id> --project P；模板与项目为多对多，配置即加载")
        return 0
    _out("== 模板 → 项目 ==")
    for tid in sorted(ts):
        _out(f"  {tid:<30} → {', '.join(ts[tid])}")
    _out("== 项目 → 模板 ==")
    for pid in sorted(ps):
        _out(f"  {pid:<24} → {', '.join(ps[pid]) or '（无）'}")
    return 0


def cmd_methodology_import(args):
    from . import methodology as meth

    try:
        result = meth.import_methodology(
            args.src,
            get_home(),
            id_override=args.id,
            version_override=args.version,
            with_llm_review=args.with_llm_review,
            trust_script=args.trust_script,
            extract_llm=getattr(args, "extract_llm", False),
            scope=getattr(args, "scope", None),
            project=getattr(args, "project", None),
        )
    except PackError as e:
        if args.json:
            _emit_json({"ok": False, "errors": e.errors})
            return 2
        raise
    m = result["methodology"]
    sc = {"scope": m.get("scope") or "generic", "project": m.get("project")}
    m = {**m, "scope_label": _scope_label(sc["scope"])}
    if args.json:
        _emit_json({"ok": True, **result, "methodology": m})
        return 0
    _out(f"已导入方法论 {m['id']}@{m['version']}（{m['name']}）")
    _out(f"  层级：{_scope_line(sc['scope'], sc['project'])}")
    _out(
        f"  来源：{m['source_kind']} · 门禁 {m['gate_count']} 条 · 红线 {m['redline_count']} 条 · 程序 {m['program_count']} 个"
    )
    _out(f"  已安装规则包：{', '.join(m['rulepacks']) or '（无）'}")
    _out(f"  审计清单：{result['checklist']}")
    for w in result.get("warnings", []):
        _out(f"  提示：{w}")
    if not m.get("gate_count") and not m.get("program_count"):
        _out(
            f"下一步：该方法论为指导型方法论，不构成门禁；可按主题运行 supervision guide <主题>，"
            f"或使用 --id {m['id']} 查看全文"
        )
    else:
        _out(
            f"下一步：supervision methodology apply {m['id']} --project <path>"
            " 接入程序与命令白名单，再运行 supervision add / check"
        )
    return 0


def cmd_methodology_list(args):
    from . import methodology as meth

    home = get_home()
    rows = meth.list_methodologies(home)
    bound = meth.template_projects(home)["templates"]
    for m in rows:
        m["projects"] = bound.get(m["id"], [])
        m["scope_label"] = _scope_label(m.get("scope"))
    if args.json:
        _emit_json({"methodologies": rows})
        return 0
    if not rows:
        _out("尚未导入方法论，可运行 supervision methodology import <dir|zip|md>")
        return 0
    _out(f"{'ID':<30} {'VERSION':<8} {'SCOPE':<6} {'GATES':<6} {'REDLINE':<8} {'PROG':<5} {'RULEPACKS':<44} PROJECTS")
    for m in rows:
        _out(
            f"{m['id']:<30} {m['version']:<8} {m.get('scope_label', ''):<6} {m.get('gate_count', 0):<6} "
            f"{m.get('redline_count', 0):<8} {m.get('program_count', 0):<5} "
            f"{', '.join(m.get('rulepacks', [])) or '-':<44} {', '.join(m.get('projects', [])) or '-'}"
        )
    return 0


def cmd_methodology_show(args):
    from . import methodology as meth

    meta, data, store = meth.read_methodology_store(get_home(), args.id)
    if args.json:
        _emit_json({"meta": meta, "methodology": data, "checklist": str(store / "CHECKLIST.md")})
        return 0
    _out(f"{data.get('name')}（{meta['id']}@{meta['version']}）")
    if data.get("description"):
        _out(f"  {data['description']}")
    _out(f"  来源：{data.get('source_kind')} · 文档 {len(data.get('docs', []))} 篇")
    _out(f"  规则包：{', '.join(data.get('rulepacks', [])) or '（无）'}")
    bound = meth.template_projects(get_home())["templates"].get(meta["id"], [])
    _out(f"  绑定项目：{', '.join(bound) or '（无）'}；可运行 methodology use {meta['id']} --project P 绑定，配置即加载")
    if data.get("rule_files"):
        _out(f"  规则文件（{len(data['rule_files'])}）：" + "、".join(data["rule_files"]))
    _out(f"  审计清单：{store / 'CHECKLIST.md'}")
    if data.get("programs"):
        _out("  检查程序（由平台管理）：")
        for p in data["programs"]:
            _out(
                f"    - {p['name']}：{p['source']} → {p['install_to']}；执行 {' '.join(p['run'])}"
                f"（白名单 bin={p['allow']['bin']} args_prefix={p['allow'].get('args_prefix', [])}）"
            )
    if data.get("gates"):
        _out(f"  门禁（{len(data['gates'])}）：")
        for g in data["gates"]:
            mark = "（由 LLM 抽取，待人工确认）" if g.get("proposed") else ""
            _out(f"    - [{g.get('type')}] {g['id']} {g.get('name', '')}{mark}")
    if data.get("redlines"):
        _out(f"  红线（{len(data['redlines'])}）：")
        for r in data["redlines"]:
            mark = "（由 LLM 抽取，待人工确认）" if r.get("proposed") else ""
            _out(f"    - {r['id']} {r.get('text', '')}{mark}")
    return 0


def cmd_methodology_remove(args):
    from . import methodology as meth

    home = get_home()
    bound = meth.template_projects(home)["templates"].get(args.id, [])
    removed = meth.remove_methodology(home, args.id, keep_rulepacks=args.keep_rulepacks)
    if args.json:
        _emit_json({"ok": True, **removed, "bound_projects": bound})
        return 0
    _out(f"已删除方法论 {args.id}（{removed['methodology'].get('version')}）")
    if removed.get("unbound_from"):
        _out(f"  已自动从项目解绑：{', '.join(removed['unbound_from'])}")
    if removed["removed_rulepacks"]:
        _out(f"  同时删除其生成的规则包：{', '.join(removed['removed_rulepacks'])}")
    return 0


def cmd_methodology_apply(args):
    from . import methodology as meth

    home = get_home()
    raw = Path(args.project).expanduser()
    if raw.is_dir():
        root = raw.resolve()
        registered = None
        for entry in load_registry(home).get("projects", []):
            if entry.get("path") == str(root):
                registered = entry
                break
    else:
        entry = find_project_entry(load_registry(home), args.project)
        if entry is None:
            raise ConfigError(f"--project 需为目录或已登记项目，实际均不符合：{args.project}")
        root = Path(entry["path"]).resolve()
        registered = entry
    actions = meth.apply_methodology(home, args.id, root)
    if args.json:
        _emit_json({"ok": True, **actions, "registered": registered is not None})
        return 0
    _out(f"方法论 {args.id} 已应用到项目：{root}")
    if actions["programs"]:
        for p in actions["programs"]:
            status = "已拷贝" if p["status"] == "copied" else "已存在（未覆盖）"
            _out(f"  程序 {p['name']}：{p['install_to']} → {status}")
    if actions["mounted"]:
        _out(f"  绑定规则包：{', '.join(actions['mounted'])}")
    if actions["allowed"]:
        for a in actions["allowed"]:
            _out(f"  写入命令白名单：bin={a['bin']} args_prefix={a['args_prefix']}")
    if actions["checklist"]:
        status = "已写入" if actions["checklist"]["status"] == "copied" else "已存在（未覆盖）"
        _out(f"  审计清单：{actions['checklist']['path']}（{status}）")
    for w in actions.get("warnings", []):
        _out(f"  提示：{w}")
    if not actions["programs"] and not actions["mounted"] and not actions["allowed"] and not actions["checklist"]:
        _out("  模板无可写入项")
    if registered is None:
        _out(f"下一步：supervision add {root} && supervision check --project {root.name}")
    else:
        _out(f"下一步：supervision check --project {registered['id']}")
    return 0


def cmd_signoff(args):
    entry, home, _registry = _resolve_project(args.project)
    rule = (args.rule or "").strip()
    glob = (args.glob or "").strip() or "**/*"
    reason = (args.reason or "").strip()
    expires = (args.expires or "").strip() or None
    if not rule or not reason:
        raise ConfigError("signoff 需提供非空的 <rule> 与 --reason")
    if expires is not None:
        try:
            datetime.date.fromisoformat(expires)
        except ValueError:
            raise ConfigError(f"--expires 必须为 YYYY-MM-DD 格式，实际为 {expires!r}")
    state = load_state(home, entry["id"])
    manifest_hash = state.get("manifest_hash") if state else None
    from .state import add_signoff

    try:
        entry_s = add_signoff(
            home, entry["id"], rule, glob, reason, owner=args.owner or "", expires=expires, manifest_hash=manifest_hash
        )
    except ValueError as e:
        raise ConfigError(f"签核参数非法：{e}")
    if args.json:
        _emit_json({"ok": True, "signoff": entry_s})
        return 0
    _out(f"已记录签核：{rule} @ {glob}，负责人 {entry_s['owner'] or '未填写'}，原因：{reason}")
    _out("下次 supervision check 起，匹配的 review 项将标注已签核；要求签核的阶段 gate 将放行")
    return 0


def cmd_signoffs(args):
    entry, home, _registry = _resolve_project(args.project)
    from .state import merged_signoff_rows

    rows = merged_signoff_rows(home, entry["id"])
    if args.expired:
        rows = [r for r in rows if r["status"] == "expired"]
    if args.json:
        _emit_json({"project": entry["id"], "signoffs": rows})
        return 0
    if not rows:
        _out("无签核记录" + ("（--expired）" if args.expired else ""))
        return 0
    for r in rows:
        if r["status"] == "active":
            if r["days"] is None:
                desc = "生效（长期）"
            else:
                desc = f"生效（剩余 {r['days']} 天）"
        elif r["status"] == "expired":
            desc = f"已过期 {r['days']} 天"
        else:
            desc = "无效（原因缺失或到期日非法）"
        exp = r.get("expires") or "长期"
        _out(
            f"[{desc}] {r['rule']} @ {r['glob']} — 原因：{r['reason']} · 负责人：{r['owner'] or '-'} · 到期：{exp} · 签核于 {r.get('signed_at') or '-'}"
        )
    return 0


def cmd_daemon(args):
    from . import daemon

    home = get_home()
    port = args.port if getattr(args, "port", None) is not None else daemon._default_port(home)
    action = args.daemon_command
    if action == "install":
        if getattr(args, "print", False):
            kind, text = daemon.render_service_text(home, port)
            print(text.rstrip())
            print(f"# ({kind}) 写入位置：{args.file or daemon.default_service_path()}", file=sys.stderr)
            return 0
        info = daemon.install_daemon(
            home, port=port, load=not args.no_load, file_path=args.file
        )
        if args.json:
            _emit_json({"ok": True, **info, "text": None})
            return 0
        _out(f"已生成 {info['kind']} 服务文件：{info['path']}（端口 {info['port']}）")
        if args.file or args.no_load:
            _out("未执行加载（--file / --no-load）。手动启用：")
            if info["kind"] == "launchd":
                _out(f"  launchctl bootstrap gui/$(id -u) {info['path']}")
            else:
                _out("  systemctl --user daemon-reload && systemctl --user enable --now supervision.service")
        elif info["loaded"]:
            _out(f"服务已加载并启动：{info['kind']} · 状态页 http://127.0.0.1:{info['port']}/（serve --watch + SSE）")
        else:
            _out(f"服务文件已写入，但加载失败：{info.get('load_error') or '未知错误'}")
            if info["kind"] == "launchd":
                _out(f"  手动启用：launchctl bootstrap gui/$(id -u) {info['path']}")
            else:
                _out("  手动启用：systemctl --user daemon-reload && systemctl --user enable --now supervision.service")
        _out("查看状态：supervision daemon status；删除服务：supervision daemon uninstall")
        return 0
    if action == "uninstall":
        info = daemon.uninstall_daemon(home, unload=not getattr(args, "no_unload", False), file_path=args.file)
        if args.json:
            _emit_json({"ok": True, **info})
            return 0
        _out(f"已停止并删除服务文件：{info['path']}" if info["removed"] else f"服务文件不存在：{info['path']}")
        return 0
    if action == "status":
        info = daemon.daemon_status(home, port=args.port)
        if args.json:
            _emit_json({"ok": True, **info})
            return 0
        _out(f"平台：{info['platform']} · 服务文件：{'已安装' if info['installed'] else '未安装'}（{info.get('path') or '不支持'}）")
        _out(f"健康检查：{'正常' if info['healthy'] else '未响应'}（{info['url']}）")
        return 0
    raise ConfigError(f"未知 daemon 子命令：{action}")


def cmd_hooks(args):
    from . import workflow

    entry, home, _registry = _resolve_project(args.project)
    root = Path(entry["path"])
    if args.hooks_command == "install":
        info = workflow.install_hook(root, hook=args.hook, stage=args.stage)
        if args.json:
            _emit_json({"ok": True, **info})
            return 0
        _out(f"已安装 {info['hook']} 钩子（{info['action']}）：{info['path']}")
        _out(f"  每次触发 {info['hook']} 时运行：supervision gate --verify-only --stage {info['stage']}，不通过则阻止")
        _out("  删除钩子：supervision hooks uninstall")
        return 0
    if args.hooks_command == "uninstall":
        info = workflow.uninstall_hook(root, hook=args.hook)
        if args.json:
            _emit_json({"ok": True, **info})
            return 0
        if info["removed"]:
            _out(f"已删除 supervision 钩子：{info['path']}" + ("（文件已删除）" if info["deleted_file"] else "（保留其它钩子内容）"))
        else:
            _out(f"未安装 supervision 钩子：{info.get('reason') or info['path']}")
        return 0
    raise ConfigError(f"未知 hooks 子命令：{args.hooks_command}")


def cmd_hook(args):
    """Agent hook runtime: read the event JSON from stdin, run auto-check, exit 0/2."""
    from . import agenthooks

    raw = ""
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
    except (OSError, ValueError):
        raw = ""
    payload = {}
    if raw.strip():
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                payload = loaded
        except json.JSONDecodeError:
            payload = {}
    code, out, err = agenthooks.run_hook_event(
        Path(args.home).expanduser().resolve() if getattr(args, "home", None) else get_home(),
        args.event,
        payload,
        cwd=str(Path.cwd()),
        project_key=getattr(args, "project", None),
    )
    if out:
        sys.stdout.write(out if out.endswith("\n") else out + "\n")
    if err:
        sys.stderr.write(err if err.endswith("\n") else err + "\n")
    return code


def cmd_agent_hooks(args):
    """Install / remove / inspect automatic supervision hooks for AI coding agents."""
    from . import agenthooks

    home = get_home()
    action = args.agent_hooks_command
    if action == "status":
        res = agenthooks.hooks_status(home)
    elif action in ("install", "uninstall"):
        # 默认 install 只装 Qoder CN；uninstall 默认 all（清掉各平台的钩子配置）
        raw = getattr(args, "agent", None) or ("qoder" if action == "install" else "all")
        parts = [x.strip() for x in str(raw).split(",") if x.strip()]
        valid = ("qoder", "claude", "workbuddy", "trae", "codex")
        if parts == ["all"]:
            agents = "all"
        else:
            bad = [x for x in parts if x not in valid]
            if bad or not parts:
                raise ConfigError(
                    f"--agent 取值无效：{'、'.join(bad) or raw}（可选 all / qoder / claude / workbuddy / trae / codex，可逗号分隔多个）"
                )
            agents = parts
        fn = agenthooks.install_hooks if action == "install" else agenthooks.uninstall_hooks
        res = fn(home, project_key=args.project, agents=agents, scope=args.scope)
    else:
        raise ConfigError(f"未知 agent-hooks 子命令：{action}")
    if args.json:
        _emit_json(res)
        return 0 if res.get("ok") else 1
    if action == "status":
        labels = res.get("labels", {})
        _out("自动监理钩子：AI 每次写完文件后自动检查，拦截项未修复前不会结束：")
        for a in res.get("supported", []):
            g = (res.get("global") or {}).get(a, {})
            _out(f"  {labels.get(a, a)}：用户级 {'已安装' if g.get('installed') else '未安装'}（{g.get('path')}）")
        projects = res.get("projects") or {}
        if not projects:
            _out("  尚无登记项目，可运行 supervision add <路径>")
        for pid, per in projects.items():
            bits = []
            for a in res.get("supported", []):
                bits.append(f"{labels.get(a, a)}={'已安装' if (per.get(a) or {}).get('installed') else '未安装'}")
            _out(f"  项目 {pid}：" + " · ".join(bits))
        for r in res.get("reminders") or []:
            _out(f"  待人工确认：{r}")
        _out("安装到项目：supervision agent-hooks install   ｜  全局：supervision agent-hooks install --scope global")
        return 0
    if action == "install":
        ok_targets = [t for t in res.get("targets", []) if t.get("installed")]
        for t in res.get("targets", []):
            mark = "✓" if t.get("installed") else ("!" if t.get("ok") else "✗")
            _out(f"  {mark} {t['agent']} · {t.get('project') or '全局'} → {t['path']}" + (f"（{t['error']}）" if t.get("error") else ""))
        _out(f"已安装自动监理钩子：{len(ok_targets)} 个配置，Agent 下次启动会话时生效")
        _out("效果：AI 每次写完文件将自动检查并回传拦截结果；拦截项未清零前不会结束回复。")
        for n in res.get("next") or []:
            _out(f"  → {n}")
        return 0 if res.get("ok") else 1
    removed = [t for t in res.get("targets", []) if not t.get("installed")]
    for t in res.get("targets", []):
        _out(f"  {'✓ 已删除' if not t.get('installed') else '· 原本未安装'} {t['agent']} · {t.get('project') or '全局'} → {t['path']}")
    _out(f"已删除自动监理钩子：{len(removed)} 个配置")
    return 0 if res.get("ok") else 1


def cmd_allow_command(args):
    from .service import allow_project_command

    entry, home, _registry = _resolve_project(getattr(args, "project", None))
    res = allow_project_command(home, entry, args.bin, list(args.prefix or []))
    if args.json:
        _emit_json({"ok": True, **res})
        return 0
    last = res["allow"][-1]
    shown = " ".join([last["bin"]] + list(last.get("args_prefix") or []))
    _out(("已允许" if res["added"] else "该命令已在白名单中") + f"：{shown}（项目 {entry['id']}）")
    return 0


def cmd_quickstart(args):
    from .workflow import quickstart

    res = quickstart(
        args.path or ".",
        rulepacks=_split_ids(args.rulepacks),
        examples=args.examples,
        run_check_flag=not args.no_check,
        install_hooks=not getattr(args, "no_hooks", False),
    )
    if args.json:
        _emit_json({"ok": True, **res})
        return 0
    for st in res["steps"]:
        if st["step"] == "check" and st["status"] == "done":
            r = st["result"]
            s = r["summary"]
            _out(f"首次检查：status {r['status']} · block {s['block']} warn {s['warn']} review {s['review']} pass {s['pass']}（exit {st['exit_code']}）")
        elif st["step"] == "hooks" and st["status"] == "installed":
            _out(
                f"✓ 自动监理钩子：已安装（{','.join(st.get('agents') or [])}）；"
                "AI 每次写完文件后自动检查，拦截项未修复前不会结束"
            )
        elif st["status"] in ("created", "ok", "exists", "done"):
            mark = {"created": "＋", "ok": "✓", "exists": "＝", "done": "✓"}.get(st["status"], "·")
            detail = st.get("path") or st.get("id") or ""
            _out(f"{mark} {st['step']}：{detail} {st['status']}")
            if st.get("detected"):
                d = st["detected"]
                _out(f"    自动探测配置：assets={d['assets']} · docs={d['docs']} · source={d['source']} · ignore={d['ignore']}")
        else:
            _out(f"· {st['step']}：{st.get('reason') or st.get('error')}")
    _out(f"项目 {res['project']['id']} 已就绪。下一步：")
    for n in res["next"]:
        _out(f"  {n}")
    return 0


def cmd_ci_template(args):
    from .workflow import ci_template_text

    text = ci_template_text()
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        if args.json:
            _emit_json({"ok": True, "path": str(out_path)})
        else:
            _out(f"已写入 CI 模板：{out_path}")
        return 0
    if args.json:
        _emit_json({"ok": True, "text": text})
        return 0
    _out(text.rstrip())
    return 0


def cmd_gate(args):
    from . import strategies as strat
    from .gate import render_gate_text, run_gate_lanes

    home = get_home()
    if getattr(args, "all", False):
        entries = load_registry(home).get("projects", [])
        if not entries:
            raise ConfigError("没有已登记项目，需先运行 supervision add <path>")
        out = {}
        ok_all = True
        for entry in entries:
            try:
                root = _project_root(entry)
                config = load_project_config(root)
                lanes = strat.resolve_lanes(home, entry, config, lane_filter=getattr(args, "lane", None))
                res = run_gate_lanes(
                    home,
                    entry,
                    root,
                    config,
                    lanes,
                    stage=args.stage,
                    verify_only=args.verify_only,
                    require_review=True if getattr(args, "require_review", False) else None,
                )
                out[entry["id"]] = res.payload
                ok_all = ok_all and res.ok
            except ConfigError as e:
                out[entry["id"]] = {"ok": False, "error": str(e)}
                ok_all = False
        payload = {"ok": ok_all, "all": True, "stage": args.stage, "projects": out}
        if args.format == "json":
            _emit_json(payload)
        else:
            for pid, p in out.items():
                _out(f"== 项目 {pid} ==")
                if "error" in p:
                    _out(f"  错误：{p['error']}")
                else:
                    _out(render_gate_text(p))
        return 0 if ok_all else 1

    entry, home, _registry = _resolve_project(args.project)
    root = _project_root(entry)
    config = load_project_config(root)
    lanes = strat.resolve_lanes(home, entry, config, lane_filter=getattr(args, "lane", None))
    result = run_gate_lanes(
        home,
        entry,
        root,
        config,
        lanes,
        stage=args.stage,
        verify_only=args.verify_only,
        require_review=True if getattr(args, "require_review", False) else None,
    )
    if args.format == "json":
        _emit_json(result.payload)
    else:
        _out(render_gate_text(result.payload))
    return 0 if result.ok else 1

def cmd_rulepack_test(args):
    result = rp.test_rulepack(args.target)
    if args.json:
        _emit_json(result)
    elif result["ok"]:
        fx = result["fixtures"]
        _out(
            f"fixtures 试跑通过：good（block fail {fx['good']['block_fails']} · warn/其它 {fx['good']['fails']} · error {fx['good']['errors']}）"
            f"，bad（命中 fail {fx['bad']['fails']}，其中 block {fx['bad']['block_fails']}）"
        )
    else:
        for err in result["errors"]:
            _out(f"✗ {err}")
    status = result.get("status")
    if status == "ok":
        return 0
    if status == "invalid":
        return 2
    return 1


def cmd_rulepack_import(args):
    try:
        result = rp.import_rulepack(
            args.src,
            get_home(),
            trust_script=args.trust_script,
            scope=getattr(args, "scope", None),
            project=getattr(args, "project", None),
        )
    except PackError as e:
        if args.json:
            _emit_json({"ok": False, "errors": e.errors})
            return 2
        raise
    home = get_home()
    sc = rp.installed_pack_scope(home, result["pack"])
    if args.json:
        scoped_pack = {
            **result["pack"],
            "scope": sc["scope"],
            "project": sc["project"],
            "scope_label": _scope_label(sc["scope"]),
        }
        _emit_json({"ok": True, **result, "pack": scoped_pack})
        return 0
    meta = result["pack"]
    _out(f"已安装规则包 {meta['id']}@{meta['version']}（{meta['name']}，{meta['rule_count']} 条规则）")
    _out(f"  层级：{_scope_line(sc['scope'], sc['project'])}")
    _out(f"  目录：{rp.packs_dir(home) / meta['dir']}")
    _out(f"  验证：{'verified' if meta['verified'] else 'unverified（block 将降级为 warn）'}")
    _out(f"  哈希：{meta['hash']}")
    for w in result.get("warnings", []):
        _out(f"  提示：{w}")
    for r in result.get("non_builtin_rules", []):
        extra = ""
        if r.get("kind") == "command" and isinstance(r.get("check"), dict):
            extra = " · cmd=" + " ".join(str(x) for x in r["check"].get("cmd", []))
        elif r.get("kind") == "script" and r.get("entry"):
            extra = f" · entry={r['entry']}"
            if r.get("sha256"):
                extra += f" · sha256={r['sha256'][:16]}…"
        _out(f"  声明规则：[{r['kind']}] {r['id']}{extra}")
    return 0


def cmd_rulepack_export(args):
    out = rp.export_rulepack(args.id, get_home(), out=args.out)
    if args.json:
        import hashlib

        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        _emit_json({"ok": True, "path": str(out), "sha256": digest})
    else:
        _out(f"已导出：{out}")
    return 0


def cmd_rulepack_list(args):
    home = get_home()
    packs = []
    for meta in rp.list_installed(home):
        sc = rp.installed_pack_scope(home, meta)
        packs.append({**meta, "scope": sc["scope"], "project": sc["project"], "scope_label": _scope_label(sc["scope"])})
    if args.json:
        _emit_json({"packs": packs})
        return 0
    if not packs:
        _out("尚未安装规则包，可运行 supervision rulepack import <目录|zip>")
        return 0
    _out(f"{'ID':<24} {'VERSION':<10} {'VERIFIED':<11} {'RULES':<6} {'SCOPE':<6} HASH")
    for p in packs:
        _out(
            f"{p['id']:<24} {p['version']:<10} {'yes' if p['verified'] else 'unverified':<11} "
            f"{p.get('rule_count', ''):<6} {p.get('scope_label', ''):<6} {p.get('hash', '')[:19]}…"
        )
    return 0


def cmd_rulepack_show(args):
    home = get_home()
    meta, data = rp.read_installed_manifest(home, args.id)
    sc = rp.installed_pack_scope(home, meta)
    if args.json:
        scoped_meta = {**meta, "scope": sc["scope"], "project": sc["project"], "scope_label": _scope_label(sc["scope"])}
        _emit_json({"meta": scoped_meta, "rulepack": data})
        return 0
    _out(f"{data.get('name')}（{meta['id']}@{meta['version']}）")
    if data.get("description"):
        _out(f"  {data['description']}")
    _out(f"  层级：{_scope_line(sc['scope'], sc['project'])}")
    _out(f"  目标类型：{', '.join(data.get('targets', []))}")
    _out(f"  验证状态：{'verified' if meta['verified'] else 'unverified — ' + str(meta.get('unverified_reason') or '')}")
    _out(f"  哈希：{meta['hash']}")
    _out("  规则：")
    for r in data.get("rules", []):
        check = r.get("check") or {}
        ctype = check.get("type", "command/script/llm" if r.get("kind") != "builtin" else "?")
        _out(f"    - [{r.get('severity')}/{r.get('kind')}] {r.get('id')} — {r.get('title') or ''}（{ctype}）")
        if r.get("fix"):
            _out(f"        修复：{r['fix']}")
    return 0


def cmd_rulepack_remove(args):
    removed = rp.remove_pack(get_home(), args.id)
    if args.json:
        _emit_json({"ok": True, **removed})
    else:
        _out(f"已删除规则包 {args.id}@{removed['pack'].get('version')}")
    return 0


# ---------------------------------------------------------------- parser


def build_parser():
    parser = argparse.ArgumentParser(
        prog="supervision",
        description="Project Supervision — 本地监理工程化平台（规则包 / 检查 / 报告 / 门禁）",
    )
    parser.add_argument("--version", action="version", version=f"supervision {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p_add = sub.add_parser("add", help="登记一个项目目录（幂等）")
    p_add.add_argument("path")
    p_add.add_argument("--id", help="项目 id（默认由目录名生成）")
    p_add.add_argument("--name", help="显示名称")
    p_add.add_argument("--rulepacks", help="要绑定的规则包 id，逗号分隔")
    p_add.add_argument("--json", action="store_true")
    p_add.set_defaults(func=cmd_add)

    p_remove = sub.add_parser("remove", help="删除项目登记（不修改项目文件）")
    p_remove.add_argument("project")
    p_remove.add_argument("--json", action="store_true")
    p_remove.set_defaults(func=cmd_remove)

    p_list = sub.add_parser("list", help="列出登记项目")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_init = sub.add_parser("init", help="在项目内生成 .supervision/project.json（--detect 自动探测 assets/docs/source/ignore）")
    p_init.add_argument("path", nargs="?", default=".")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在的 project.json")
    p_init.add_argument("--detect", action="store_true", help="自动探测已存在目录生成预填配置")
    p_init.set_defaults(func=cmd_init)

    p_start = sub.add_parser("start", help="一键启动：localhost 看板 + 内嵌 watch（SSE 实时）+ 自动打开浏览器")
    p_start.add_argument("--port", type=int, default=None, help="端口（默认 9211 或 config.toml [server].port）")
    p_start.add_argument("--interval", type=float, default=2.0)
    p_start.add_argument("--debounce", type=float, default=2.0)
    p_start.add_argument("--no-notify", action="store_true")
    p_start.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    p_start.add_argument("--demo", action="store_true", help="启动前先生成示例工作区（首次使用推荐）")
    p_start.add_argument("--no-auto-env", action="store_true", help="启动时缺运行环境也不自动安装（只提示安装命令）")
    p_start.set_defaults(func=cmd_start)

    p_demo = sub.add_parser("demo", help="一键生成示例工作区：2 个示例项目 + 示例规则包 + 策略 + 方法论模板 + 首次检查")
    p_demo.add_argument("--json", action="store_true")
    p_demo.set_defaults(func=cmd_demo)

    p_doc = sub.add_parser("doctor", help="环境/项目诊断：逐项 ✓/!/✗ 并给出修复命令")
    p_doc.add_argument("--project", help="只看某个项目（id 或路径）；缺省检查全部登记项目 + 全局")
    p_doc.add_argument("--json", action="store_true")
    p_doc.add_argument("--fix", action="store_true", help="缺少运行环境（node / ruby / python3 等）时自动安装：macOS 使用 Homebrew 安装，其它系统输出可复制的安装命令")
    p_doc.set_defaults(func=cmd_doctor)

    p_check = sub.add_parser("check", help="执行检查，产出 report.json/md")
    p_check.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_check.add_argument("--rulepacks", help="仅使用指定规则包（逗号分隔，覆盖 default 通道已绑定的规则包）")
    p_check.add_argument("--lane", help="只运行指定监理通道（default 或策略 id）")
    p_check.add_argument("--all", action="store_true", help="对所有已登记项目批量检查（多项目）")
    p_check.add_argument("--json", action="store_true", help="stdout 输出 report.json（多通道时为 {lanes: {lane: report}}）")
    p_check.add_argument("--no-snapshot", action="store_true", help="不更新 state.json / stamp.json")
    p_check.set_defaults(func=cmd_check)

    p_watch = sub.add_parser("watch", help="常驻监听：轮询快照 + 防抖 + 增量检查（≤5s 更新报告）")
    p_watch.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_watch.add_argument("--all", action="store_true", help="监听所有已登记项目")
    p_watch.add_argument("--interval", type=float, default=2.0, help="轮询间隔秒数（默认 2）")
    p_watch.add_argument("--debounce", type=float, default=2.0, help="防抖秒数（默认 2）")
    p_watch.add_argument("--no-notify", action="store_true", help="不发送桌面通知")
    p_watch.add_argument("--debug", action="store_true", help="调试日志（轮询与变更检测细节）")
    p_watch.set_defaults(func=cmd_watch)

    p_report = sub.add_parser("report", help="打印最近一次报告（report.md 摘要）")
    p_report.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_report.add_argument("--lane", help="查看指定监理通道的报告（default 或策略 id）")
    p_report.add_argument("--open", action="store_true", help="在浏览器打开 report.md 并打印内容")
    p_report.add_argument("--html", action="store_true", help="导出独立 HTML 评审卡（默认写到报告的 .html 旁路文件，或 --out）")
    p_report.add_argument("--out", help="配合 --html：输出路径")
    p_report.add_argument("--json", action="store_true", help="输出 report.json")
    p_report.set_defaults(func=cmd_report)

    p_ins = sub.add_parser("insights", help="跨项目治理洞察：状态趋势、高频规则、到期豁免/签核、LLM 用量")
    p_ins.add_argument("--json", action="store_true")
    p_ins.set_defaults(func=cmd_insights)

    p_strat = sub.add_parser("strategy", help="策略（多策略）：规则包组合 + 升降级覆盖 + 门禁要求，可复用到多个项目")
    st_sub = p_strat.add_subparsers(dest="strategy_command", metavar="<subcommand>")
    p_st_set = st_sub.add_parser("set", help="创建/更新策略（或从 JSON 文件导入）")
    p_st_set.add_argument("id", nargs="?", help="策略 id（与 --file 二选一）")
    p_st_set.add_argument("--file", help="从 strategy/v0 JSON 文件导入")
    p_st_set.add_argument("--name", help="显示名")
    p_st_set.add_argument("--description")
    p_st_set.add_argument("--rulepacks", help="规则包 id，逗号分隔")
    p_st_set.add_argument("--override", action="append", help="规则升级/降级，如 art.png.max_size=block（可重复）")
    p_st_set.add_argument("--require-review", help="gate 要求签核：all / none / 阶段列表如 release,export")
    p_st_set.add_argument("--json", action="store_true")
    p_st_set.set_defaults(func=cmd_strategy)
    p_st_list = st_sub.add_parser("list", help="列出策略")
    p_st_list.add_argument("--json", action="store_true")
    p_st_list.set_defaults(func=cmd_strategy)
    p_st_show = st_sub.add_parser("show", help="查看策略详情")
    p_st_show.add_argument("id")
    p_st_show.add_argument("--json", action="store_true")
    p_st_show.set_defaults(func=cmd_strategy)
    p_st_rm = st_sub.add_parser("remove", help="删除策略")
    p_st_rm.add_argument("id")
    p_st_rm.add_argument("--json", action="store_true")
    p_st_rm.set_defaults(func=cmd_strategy)

    p_use = sub.add_parser("use", help="把策略挂到项目（多监理通道）：每条策略独立报告/通过戳/历史")
    p_use.add_argument("strategies", nargs="+")
    p_use.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_use.add_argument("--json", action="store_true")
    p_use.set_defaults(func=cmd_use)
    p_unuse = sub.add_parser("unuse", help="从项目卸下策略通道")
    p_unuse.add_argument("strategies", nargs="+")
    p_unuse.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_unuse.add_argument("--json", action="store_true")
    p_unuse.set_defaults(func=cmd_use)

    p_hooks = sub.add_parser("hooks", help="在项目 .git/hooks 安装或删除 supervision gate 钩子")
    h_sub = p_hooks.add_subparsers(dest="hooks_command", metavar="<subcommand>")
    p_h_install = h_sub.add_parser("install", help="安装 pre-push 钩子：运行 gate --verify-only，不通过阻止推送")
    p_h_install.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_h_install.add_argument("--hook", choices=["pre-push", "pre-commit"], default="pre-push")
    p_h_install.add_argument("--stage", choices=["pack", "release", "export"], default="pack")
    p_h_install.add_argument("--json", action="store_true")
    p_h_install.set_defaults(func=cmd_hooks)
    p_h_uninstall = h_sub.add_parser("uninstall", help="删除 supervision 钩子块（保留其它钩子内容）")
    p_h_uninstall.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_h_uninstall.add_argument("--hook", choices=["pre-push", "pre-commit"], default="pre-push")
    p_h_uninstall.add_argument("--json", action="store_true")
    p_h_uninstall.set_defaults(func=cmd_hooks)

    p_ah = sub.add_parser("agent-hooks", help="自动监理钩子：让 AI 每写完一次文件自动被检查（Qoder CN / Claude Code / WorkBuddy·CodeBuddy / Trae / Codex）")
    ah_sub = p_ah.add_subparsers(dest="agent_hooks_command", metavar="<subcommand>")
    for ah_name, ah_help in (
        ("status", "查看哪些项目 / Agent 装了自动监理钩子"),
        ("install", "安装自动监理钩子：写文件后自动检查并回传拦截，拦截未修完不让结束"),
        ("uninstall", "删除自动监理钩子配置（保留其它设置）"),
    ):
        p_ahc = ah_sub.add_parser(ah_name, help=ah_help)
        p_ahc.add_argument("--project", help="项目 id 或路径（默认所有已登记项目；scope=global 时忽略）")
        p_ahc.add_argument(
            "--agent",
            default=None,
            metavar="qoder|claude|workbuddy|trae|codex|all",
            help="要装到的平台：默认 install 只装 qoder（Qoder CN），uninstall 为 all；all = 本机检测到的全部平台；可逗号分隔多个，如 qoder,trae",
        )
        p_ahc.add_argument("--scope", choices=["project", "global"], default="project", help="project=项目本地配置（默认）；global=用户级配置")
        p_ahc.add_argument("--json", action="store_true")
        p_ahc.set_defaults(func=cmd_agent_hooks)

    p_hook = sub.add_parser("hook", help="Agent 钩子运行时（由 Agent 调用；读 stdin JSON，自动检查，拦截时退出码 2）")
    p_hook.add_argument("event", choices=["post-edit", "stop", "session-start"])
    p_hook.add_argument("--project", help="项目 id（默认从 stdin 的 cwd / file_path 解析）")
    p_hook.add_argument("--home", help="平台数据目录（默认取环境变量 SUPERVISION_HOME 或 ~/.supervision；跨平台钩子命令显式传入）")
    p_hook.set_defaults(func=cmd_hook)

    p_ac = sub.add_parser("allow-command", help="允许项目运行某条白名单命令（command 规则 / 检查程序用）：bin + 参数前缀")
    p_ac.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_ac.add_argument("--bin", required=True, help="可执行文件名（如 python3 / pytest / npm / go）")
    p_ac.add_argument("--prefix", action="append", metavar="ARG", help="参数前缀里的一个参数，可重复（如 --prefix tools/check.py；以 - 开头的参数写成 --prefix=-q）；空 = 该 bin 任意参数都允许")
    p_ac.add_argument("--json", action="store_true")
    p_ac.set_defaults(func=cmd_allow_command)

    p_qs = sub.add_parser("quickstart", help="引导式接入：init → 导入示例 → 登记 → 首次检查 → 下一步")
    p_qs.add_argument("path", nargs="?", default=".")
    p_qs.add_argument("--rulepacks", help="要绑定的规则包 id（逗号分隔）")
    p_qs.add_argument("--examples", action="store_true", help="导入仓库自带示例规则包并绑定 art.pixel-basics,common.anti-patterns")
    p_qs.add_argument("--no-check", action="store_true", help="跳过首次检查")
    p_qs.add_argument("--no-hooks", action="store_true", help="不安装 Agent 自动监理钩子（默认安装：AI 写完自动检查）")
    p_qs.add_argument("--json", action="store_true")
    p_qs.set_defaults(func=cmd_quickstart)

    p_ci = sub.add_parser("ci-template", help="输出 GitHub Actions 工作流模板（pip install → rulepack import → check → gate）")
    p_ci.add_argument("--out", help="写入工作流文件（如 .github/workflows/supervision.yml）")
    p_ci.add_argument("--json", action="store_true")
    p_ci.set_defaults(func=cmd_ci_template)

    p_serve = sub.add_parser("serve", help="本地 HTTP 状态页 + 规则包编辑器 + 方法论页 + JSON API（默认 127.0.0.1:9211）")
    p_serve.add_argument("--host", default=None, help="仅允许回环地址（默认 127.0.0.1）")
    p_serve.add_argument("--port", type=int, default=None, help="端口（默认 9211，或 config.toml [server].port）")
    p_serve.add_argument("--open", action="store_true", help="启动后在浏览器打开状态页")
    p_serve.add_argument("--watch", action="store_true", help="内嵌 watch：常驻监听所有登记项目，并通过 SSE 实时推送给页面")
    p_serve.add_argument("--interval", type=float, default=2.0, help="内嵌 watch 轮询间隔秒数（默认 2）")
    p_serve.add_argument("--debounce", type=float, default=2.0, help="内嵌 watch 防抖秒数（默认 2）")
    p_serve.add_argument("--no-notify", action="store_true", help="内嵌 watch 不发送桌面通知")
    p_serve.set_defaults(func=cmd_serve)

    p_mc = sub.add_parser("mcp-config", help="输出可直接粘贴的 MCP 客户端配置（stdio：python -m supervision mcp）")
    p_mc.add_argument("--out", help="写入 JSON 文件而不是打印到 stdout")
    p_mc.add_argument("--client", choices=["generic", "vscode"], default="generic", help="generic=mcpServers（Claude/Cursor/Qoder）；vscode=servers+type:stdio")
    p_mc.set_defaults(func=cmd_mcp_config)

    p_daemon = sub.add_parser("daemon", help="把 serve --watch 装成用户服务（macOS launchd / Linux systemd --user）")
    d_sub = p_daemon.add_subparsers(dest="daemon_command", metavar="<subcommand>")
    p_d_install = d_sub.add_parser("install", help="生成并（默认）加载常驻服务：serve --watch + SSE")
    p_d_install.add_argument("--port", type=int, default=None, help="端口（默认 config.toml [server].port 或 9211）")
    p_d_install.add_argument("--print", action="store_true", help="只打印服务文件内容（不写入/不加载）")
    p_d_install.add_argument("--no-load", action="store_true", help="只写文件不加载（launchctl/systemctl）")
    p_d_install.add_argument("--file", help="写入指定路径（测试/自定义；指定时不执行加载）")
    p_d_install.add_argument("--json", action="store_true")
    p_d_install.set_defaults(func=cmd_daemon)
    p_d_uninstall = d_sub.add_parser("uninstall", help="停止并删除常驻服务")
    p_d_uninstall.add_argument("--no-unload", action="store_true")
    p_d_uninstall.add_argument("--file")
    p_d_uninstall.add_argument("--json", action="store_true")
    p_d_uninstall.set_defaults(func=cmd_daemon)
    p_d_status = d_sub.add_parser("status", help="服务安装与健康状态")
    p_d_status.add_argument("--port", type=int, default=None)
    p_d_status.add_argument("--json", action="store_true")
    p_d_status.set_defaults(func=cmd_daemon)

    p_mcp = sub.add_parser("mcp", help="MCP stdio 服务（tools: supervision_status/check/report/rulepack_list）")
    p_mcp.set_defaults(func=cmd_mcp)

    p_gate = sub.add_parser("gate", help="出口门禁：校验通过戳与最近报告")
    p_gate.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_gate.add_argument("--lane", help="只校验指定监理通道（default 或策略 id）；默认校验所有通道")
    p_gate.add_argument("--all", action="store_true", help="对所有已登记项目批量门禁校验")
    p_gate.add_argument("--stage", choices=["pack", "release", "export"], default="pack")
    p_gate.add_argument("--format", choices=["text", "json"], default="text")
    p_gate.add_argument("--verify-only", action="store_true", help="仅校验，不更新通过戳")
    p_gate.add_argument("--require-review", action="store_true", help="本次校验强制要求 review 项已签核（或由 config.toml [gate] require_review 配置）")
    p_gate.set_defaults(func=cmd_gate)

    p_waive = sub.add_parser("waive", help="登记一条豁免（rule + glob + reason；--expires 可选，不填 = 长期有效直到手动恢复）")
    p_waive.add_argument("rule")
    p_waive.add_argument("--glob", required=True)
    p_waive.add_argument("--reason", required=True)
    p_waive.add_argument("--expires", required=False, default="", help="YYYY-MM-DD；不填 = 长期有效（直到手动恢复）")
    p_waive.add_argument("--owner")
    p_waive.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_waive.add_argument("--json", action="store_true")
    p_waive.set_defaults(func=cmd_waive)

    p_bl = sub.add_parser("baseline", help="存量基线（只减不增）：基线内的旧问题不阻断，新增的照常拦截")
    bl_sub = p_bl.add_subparsers(dest="baseline_command")
    for _name, _h in (
        ("show", "查看存量基线"),
        ("update", "用最近一次检查结果更新基线（只允许收紧；扩大/新建需 --force）"),
        ("clear", "清空基线（所有问题恢复拦截）"),
    ):
        _p = bl_sub.add_parser(_name, help=_h)
        _p.add_argument("--project", help="项目 id 或路径（默认当前目录）")
        if _name == "update":
            _p.add_argument("--force", action="store_true", help="接受比现有基线更多/更大的问题（需向用户说明理由）")
        _p.add_argument("--json", action="store_true")
        _p.set_defaults(func=cmd_baseline)

    p_apr = sub.add_parser(
        "approvals",
        help="写操作审批队列：AI 通过 MCP 发起的写操作将挂起，需用户在看板或本命令中选择允许后执行",
    )
    apr_sub = p_apr.add_subparsers(dest="approvals_command", metavar="<subcommand>")
    p_ap_l = apr_sub.add_parser("list", help="列出待批准的写操作（默认）")
    p_ap_l.add_argument("--json", action="store_true")
    p_ap_l.set_defaults(func=cmd_approvals_list)
    p_ap_a = apr_sub.add_parser("allow", help="允许并立即执行某条写操作（平台按请求参数直接执行并记录结果）")
    p_ap_a.add_argument("id")
    p_ap_a.add_argument("--json", action="store_true")
    p_ap_a.set_defaults(func=cmd_approvals_decide)
    p_ap_d = apr_sub.add_parser("deny", help="拒绝某条写操作")
    p_ap_d.add_argument("id")
    p_ap_d.add_argument("--json", action="store_true")
    p_ap_d.set_defaults(func=cmd_approvals_decide)
    p_apr.set_defaults(func=cmd_approvals_list, approvals_command="list")

    p_guide = sub.add_parser("guide", help="指导型方法论：按主题搜（如 RPG）/ 按 id 取内容——「怎么做」的指南，不是检查")
    p_guide.add_argument("query", nargs="?", help="主题词（如 RPG、世界观、游戏设计）；留空 = 列出方法论目录")
    p_guide.add_argument("--id", help="方法论 id：取它的指导内容")
    p_guide.add_argument("--file", help="只看其中某一篇文档（相对路径）")
    p_guide.add_argument("--full", action="store_true", help="不截断（默认最多 6000 字）")
    p_guide.add_argument("--offset", type=int, default=0, help="从第几个字开始读（大文档翻页；见返回的 next_offset）")
    p_guide.add_argument("--max-chars", type=int, default=6000, help="本次最多返回多少字（默认 6000）")
    p_guide.add_argument("--json", action="store_true")
    p_guide.set_defaults(func=cmd_guide)

    p_brief = sub.add_parser("brief", help="输出单页监理简报（状态、检查内容、当前问题与修复建议、最近发布前验收）；按需调用，不自动注入 Agent 上下文")
    p_brief.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_brief.add_argument("--full", action="store_true", help="不截断问题列表")
    p_brief.add_argument("--json", action="store_true")
    p_brief.set_defaults(func=cmd_brief)

    p_rl = sub.add_parser("relocate", help="项目目录搬走后重新定位登记（只改登记路径，不动项目文件）")
    p_rl.add_argument("project", help="项目 id 或旧路径")
    p_rl.add_argument("path", help="新目录路径")
    p_rl.add_argument("--json", action="store_true")
    p_rl.set_defaults(func=cmd_relocate)

    p_waivers = sub.add_parser("waivers", help="豁免台账（含过期提醒）")
    p_waivers.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_waivers.add_argument("--expired", action="store_true", help="仅列出已过期项")
    p_waivers.add_argument("--json", action="store_true")
    p_waivers.set_defaults(func=cmd_waivers)

    p_signoff = sub.add_parser("signoff", help="人工签核 review 项（规则 + glob + 原因；可选到期日）")
    p_signoff.add_argument("rule")
    p_signoff.add_argument("--glob", default="**/*", help="匹配的文件 glob（默认 **/*）")
    p_signoff.add_argument("--reason", required=True)
    p_signoff.add_argument("--owner")
    p_signoff.add_argument("--expires", help="可选 YYYY-MM-DD；到期后签核失效")
    p_signoff.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_signoff.add_argument("--json", action="store_true")
    p_signoff.set_defaults(func=cmd_signoff)

    p_signoffs = sub.add_parser("signoffs", help="签核台账")
    p_signoffs.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_signoffs.add_argument("--expired", action="store_true", help="仅列出已过期项")
    p_signoffs.add_argument("--json", action="store_true")
    p_signoffs.set_defaults(func=cmd_signoffs)

    p_rp = sub.add_parser("rulepack", help="规则包管理")
    rp_sub = p_rp.add_subparsers(dest="rulepack_command", metavar="<subcommand>")

    p_rp_test = rp_sub.add_parser("test", help="校验并试跑 fixtures（不安装）")
    p_rp_test.add_argument("target")
    p_rp_test.add_argument("--json", action="store_true")
    p_rp_test.set_defaults(func=cmd_rulepack_test)

    p_rp_import = rp_sub.add_parser("import", help="校验 → 试跑 fixtures → 安装规则包（目录或 zip）")
    p_rp_import.add_argument("src")
    p_rp_import.add_argument("--trust-script", action="store_true", help="信任包内 script 规则")
    p_rp_import.add_argument("--scope", choices=("generic", "project"), help="层级：generic 通用级 / project 项目级（覆盖清单里的 scope）")
    p_rp_import.add_argument("--project", help="scope=project 时的归属项目 id（如 my-app）")
    p_rp_import.add_argument("--json", action="store_true")
    p_rp_import.set_defaults(func=cmd_rulepack_import)

    p_rp_export = rp_sub.add_parser("export", help="导出已安装规则包为 zip")
    p_rp_export.add_argument("id")
    p_rp_export.add_argument("-o", "--out", help="输出 zip 路径（默认 ./<id>-<version>.zip）")
    p_rp_export.add_argument("--json", action="store_true")
    p_rp_export.set_defaults(func=cmd_rulepack_export)

    p_rp_list = rp_sub.add_parser("list", help="列出已安装规则包")
    p_rp_list.add_argument("--json", action="store_true")
    p_rp_list.set_defaults(func=cmd_rulepack_list)

    p_rp_show = rp_sub.add_parser("show", help="查看规则包详情")
    p_rp_show.add_argument("id")
    p_rp_show.add_argument("--json", action="store_true")
    p_rp_show.set_defaults(func=cmd_rulepack_show)

    p_rp_remove = rp_sub.add_parser("remove", help="删除已安装的规则包")
    p_rp_remove.add_argument("id")
    p_rp_remove.add_argument("--json", action="store_true")
    p_rp_remove.set_defaults(func=cmd_rulepack_remove)

    p_rp_share = rp_sub.add_parser("share", help="把已安装规则包导出到分享目录（含完整性哈希；有签名密钥时自动签名）")
    p_rp_share.add_argument("id")
    p_rp_share.add_argument("--dir", help="分享目录（默认 ~/.supervision/shared）")
    p_rp_share.add_argument("--json", action="store_true")
    p_rp_share.set_defaults(func=cmd_rulepack_share)

    p_rp_browse = rp_sub.add_parser("browse", help="浏览分享目录中的规则包")
    p_rp_browse.add_argument("--dir", help="分享目录（默认 ~/.supervision/shared）")
    p_rp_browse.add_argument("--json", action="store_true")
    p_rp_browse.set_defaults(func=cmd_rulepack_browse)

    p_rp_pull = rp_sub.add_parser("pull", help="从分享目录拉取并导入（完整性 + 签名校验 → schema/fixtures/信任流程）")
    p_rp_pull.add_argument("id")
    p_rp_pull.add_argument("--dir", help="分享目录（默认 ~/.supervision/shared）")
    p_rp_pull.add_argument("--trust-script", action="store_true")
    p_rp_pull.add_argument("--json", action="store_true")
    p_rp_pull.set_defaults(func=cmd_rulepack_pull)

    p_keygen = sub.add_parser("keygen", help="生成本地规则包签名密钥（HMAC，~/.supervision/signing.key，0600）")
    p_keygen.add_argument("--force", action="store_true", help="覆盖已有密钥")
    p_keygen.add_argument("--json", action="store_true")
    p_keygen.set_defaults(func=cmd_keygen)

    p_cfg = sub.add_parser("config", help="查看全局配置 config.toml（路径 / 解析结果 / 示例）")
    p_cfg.add_argument("--json", action="store_true")
    p_cfg.set_defaults(func=cmd_config)

    p_scaffold = sub.add_parser("scaffold", help="生成脚手架（真值表等）")
    sc_sub = p_scaffold.add_subparsers(dest="scaffold_command", metavar="<subcommand>")
    p_sc_tt = sc_sub.add_parser(
        "truth-table", help="从 PRD 生成 docs/generated/TRUTH-TABLE.md 三态模板"
    )
    p_sc_tt.add_argument("prd", help="PRD 文件路径（如 docs/PRD.md）")
    p_sc_tt.add_argument("--out", help="输出路径（默认 <PRD 所在目录>/generated/TRUTH-TABLE.md）")
    p_sc_tt.add_argument("--json", action="store_true")
    p_sc_tt.set_defaults(func=cmd_scaffold_truth_table)

    p_meth = sub.add_parser(
        "methodology",
        help="导入方法论：将方法论文档转换为可运行的监理模板（解析门禁、红线与检查程序，生成规则包与审计清单）",
    )
    meth_sub = p_meth.add_subparsers(dest="methodology_command", metavar="<subcommand>")

    p_mi = meth_sub.add_parser(
        "import", help="导入方法论（目录 / methodology.json / SKILL.md / 单 Markdown / zip）"
    )
    p_mi.add_argument("src")
    p_mi.add_argument("--id", help="覆盖推导出的方法论 id")
    p_mi.add_argument("--version", help="覆盖版本（semver）")
    p_mi.add_argument("--with-llm-review", action="store_true", help="额外生成 LLM 审阅规则（advisory，默认关）")
    p_mi.add_argument("--extract-llm", action="store_true", help="用 LLM 从散文文档抽取门禁/红线草稿（需配置 [llm]；结果标注待人工确认）")
    p_mi.add_argument("--trust-script", action="store_true", help="信任自带规则包内 script 规则")
    p_mi.add_argument("--scope", choices=("generic", "project"), help="层级：generic 通用级 / project 项目级（覆盖方法论清单里的 scope）")
    p_mi.add_argument("--project", help="scope=project 时的归属项目 id（如 my-app）")
    p_mi.add_argument("--json", action="store_true")
    p_mi.set_defaults(func=cmd_methodology_import)

    p_ml = meth_sub.add_parser("list", help="列出已导入方法论")
    p_ml.add_argument("--json", action="store_true")
    p_ml.set_defaults(func=cmd_methodology_list)

    p_ms = meth_sub.add_parser("show", help="查看方法论详情（门禁/红线/程序/规则包）")
    p_ms.add_argument("id")
    p_ms.add_argument("--json", action="store_true")
    p_ms.set_defaults(func=cmd_methodology_show)

    p_mr = meth_sub.add_parser("remove", help="删除方法论（默认同时删除其生成的规则包）")
    p_mr.add_argument("id")
    p_mr.add_argument("--keep-rulepacks", action="store_true")
    p_mr.add_argument("--json", action="store_true")
    p_mr.set_defaults(func=cmd_methodology_remove)

    p_mu = meth_sub.add_parser("use", help="绑定方法论模板到项目（配置即加载：规则包自动成独立通道 + 程序白名单，多对多）")
    p_mu.add_argument("id", nargs="+")
    p_mu.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_mu.add_argument("--json", action="store_true")
    p_mu.set_defaults(func=cmd_methodology_bind)
    p_muu = meth_sub.add_parser("unuse", help="解绑方法论模板")
    p_muu.add_argument("id", nargs="+")
    p_muu.add_argument("--project", help="项目 id 或路径（默认当前目录）")
    p_muu.add_argument("--json", action="store_true")
    p_muu.set_defaults(func=cmd_methodology_bind)
    p_mm = meth_sub.add_parser("matrix", help="模板 ↔ 项目 多对多绑定矩阵")
    p_mm.add_argument("--json", action="store_true")
    p_mm.set_defaults(func=cmd_methodology_matrix)

    p_ma = meth_sub.add_parser(
        "apply", help="将方法论模板接入项目：写入缺失的自检脚本、绑定规则包、写入命令白名单与审计清单，不覆盖已有文件"
    )
    p_ma.add_argument("id")
    p_ma.add_argument("--project", required=True, help="项目 id 或目录路径")
    p_ma.add_argument("--json", action="store_true")
    p_ma.set_defaults(func=cmd_methodology_apply)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 2
    try:
        return func(args)
    except ConfigError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    except PackError as e:
        for err in e.errors:
            print(f"错误：{err}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
