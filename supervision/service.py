"""Shared project operations used by CLI, HTTP server and watcher.

Multi-lane model (多监理): a project's `default` lane (classic rulepack mounts)
plus one lane per attached strategy, each with independent state/stamp/reports.
"""

import json
import shutil
import time
from pathlib import Path

from . import rulepack as rp
from . import strategies as strat
from .config import (
    ConfigError,
    find_project_entry,
    load_project_config,
    load_registry,
    project_config_path,
    project_state_dir,
    save_registry,
    slugify_id,
    write_json_atomic,
)
from .engine import run_check
from .state import check_log_changed, journal_append, load_baseline, note_check_logged

STATUS_RANK = {"unknown": 0, "green": 1, "yellow": 2, "red": 3}


def worst_status(statuses):
    statuses = [s for s in statuses if s]
    if not statuses:
        return "unknown"
    return max(statuses, key=lambda s: STATUS_RANK.get(s, 0))


def aggregate_exit(outcomes):
    codes = [getattr(o, "exit_code", 0) for o in outcomes]
    if 3 in codes:
        return 3
    if 1 in codes:
        return 1
    return 0


def mounted_rulepack_ids(entry, config, override=None):
    if override is not None:
        return list(override)
    ids = []
    for pid in list(entry.get("rulepacks", [])) + list(config.rulepacks):
        if pid not in ids:
            ids.append(pid)
    return ids


def _assert_packs_usable(home, project_id, pack_ids):
    """Project-level rulepacks may only be bound to their own project."""
    installed = {p.get("id"): p for p in rp.list_installed(home)}
    for pid in pack_ids or []:
        meta = installed.get(pid)
        if meta is None:
            continue  # 未安装的规则包由后续检查 / 报错处理
        sc = rp.installed_pack_scope(home, meta)
        if sc["scope"] == "project" and sc["project"] != project_id:
            raise ConfigError(
                f"规则包《{meta.get('name') or pid}》为项目级，仅属于项目 {sc['project'] or '未指定'}，"
                f"项目 {project_id} 无法绑定或引用该规则包"
            )


def add_project(home, path_str, project_id=None, name=None, rulepacks=None):
    """Register a project directory (idempotent by resolved path). Returns (created, entry)."""
    path = Path(path_str).expanduser()
    if not path.exists():
        raise ConfigError(f"路径不存在：{path}")
    if not path.is_dir():
        raise ConfigError(f"路径不是目录：{path}")
    resolved = str(path.resolve())
    registry = load_registry(home)
    projects = registry["projects"]
    existing = next((e for e in projects if e.get("path") == resolved), None)
    if existing is not None:
        created = False
        if project_id and project_id != existing["id"]:
            raise ConfigError(
                f"该目录已登记为 id={existing['id']}，重复登记不改变现有配置。如需更换 id，请先删除该登记再重新登记。"
            )
        if name:
            existing["name"] = name
        if rulepacks is not None:
            existing["rulepacks"] = list(rulepacks)
        entry = existing
    else:
        created = True
        pid = project_id or slugify_id(path.name)
        if not (
            pid
            and pid[0].isalnum()
            and all(c.isalnum() or c in "._-" for c in pid.lower())
            and pid == pid.lower()
        ):
            raise ConfigError(f"项目 id 不符合规则：{pid!r}。id 由小写字母、数字、._- 组成，且以字母或数字开头。")
        if any(e.get("id") == pid for e in projects):
            raise ConfigError(f"项目 id 已存在：{pid}。请使用其它 id。")
        entry = {
            "id": pid,
            "name": name or path.name,
            "path": resolved,
            "rulepacks": list(rulepacks or []),
        }
        projects.append(entry)
    if rulepacks:
        _assert_packs_usable(home, entry["id"], rulepacks)
    save_registry(registry, home)
    project_state_dir(home, entry["id"]).mkdir(parents=True, exist_ok=True)
    if created:
        journal_append(home, entry["id"], "registered", f"登记项目：{resolved}")
    return created, entry


def remove_project(home, key):
    """Unregister a project by id or path; removes its platform state dir. Returns (entry, removed_state)."""
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    registry["projects"] = [e for e in registry["projects"] if e.get("id") != entry["id"]]
    save_registry(registry, home)
    state_dir = project_state_dir(home, entry["id"])
    removed_state = False
    if state_dir.exists():
        shutil.rmtree(state_dir)
        removed_state = True
    return entry, removed_state


def attach_strategy(home, key, strategy_id):
    """Attach a strategy lane to a project (registry entry `strategies`)."""
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    strat.load_strategy(home, strategy_id)  # validates existence
    ids = list(entry.get("strategies") or [])
    if strategy_id not in ids:
        ids.append(strategy_id)
    entry["strategies"] = ids
    save_registry(registry, home)
    journal_append(home, entry["id"], "attach", f"绑定策略：{strategy_id}")
    return entry


def detach_strategy(home, key, strategy_id):
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    ids = [s for s in (entry.get("strategies") or []) if s != strategy_id]
    entry["strategies"] = ids
    save_registry(registry, home)
    journal_append(home, entry["id"], "detach", f"解绑策略：{strategy_id}")
    try:
        from .state import archive_lane

        archive_lane(home, entry["id"], strategy_id)
    except OSError:
        pass
    return entry


def attach_methodology(home, key, methodology_id):
    """Bind a methodology template to a project (config-as-loading: rules load as a lane)."""
    from . import methodology as meth

    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    meth.template_binding(home, methodology_id)  # validates template exists & store readable
    msc = meth.methodology_scope(home, methodology_id)
    if msc["scope"] == "project" and msc["project"] != entry["id"]:
        raise ConfigError(
            f"方法论《{methodology_id}》为项目级，仅属于项目 {msc['project'] or '未指定'}，无法绑定到其它项目"
        )
    ids = list(entry.get("methodologies") or [])
    if methodology_id not in ids:
        ids.append(methodology_id)
    entry["methodologies"] = ids
    save_registry(registry, home)
    journal_append(home, entry["id"], "attach", f"绑定方法论：{methodology_id}")
    return entry


def detach_methodology(home, key, methodology_id):
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    entry["methodologies"] = [m for m in (entry.get("methodologies") or []) if m != methodology_id]
    save_registry(registry, home)
    try:
        cfg_path = project_config_path(Path(entry["path"]))
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("methodologies"), list) and methodology_id in data["methodologies"]:
                data["methodologies"] = [m for m in data["methodologies"] if m != methodology_id]
                write_json_atomic(cfg_path, data)
    except (OSError, json.JSONDecodeError, ConfigError):
        pass
    journal_append(home, entry["id"], "detach", f"解绑方法论：{methodology_id}")
    try:
        from .state import archive_lane

        archive_lane(home, entry["id"], methodology_id)
    except OSError:
        pass
    return entry


def attach_rulepack(home, key, pack_id):
    """Mount a rulepack on the project's default lane (registry entry `rulepacks`)."""
    meta = next((p for p in rp.list_installed(home) if p.get("id") == pack_id), None)
    if meta is None:
        raise ConfigError(f"规则包未安装：{pack_id}。需先导入该规则包。")
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    _assert_packs_usable(home, entry["id"], [pack_id])
    ids = list(entry.get("rulepacks") or [])
    if pack_id not in ids:
        ids.append(pack_id)
    entry["rulepacks"] = ids
    save_registry(registry, home)
    journal_append(home, entry["id"], "attach", f"绑定规则包：{pack_id}")
    return entry


def detach_rulepack(home, key, pack_id):
    """Unmount a rulepack from the default lane (registry + project.json rulepacks)."""
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    entry["rulepacks"] = [p for p in (entry.get("rulepacks") or []) if p != pack_id]
    save_registry(registry, home)
    try:
        cfg_path = project_config_path(Path(entry["path"]))
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("rulepacks"), list) and pack_id in data["rulepacks"]:
                data["rulepacks"] = [p for p in data["rulepacks"] if p != pack_id]
                write_json_atomic(cfg_path, data)
    except (OSError, json.JSONDecodeError, ConfigError):
        pass
    journal_append(home, entry["id"], "detach", f"解绑规则包：{pack_id}")
    # 最后一个直绑规则包解绑后 default 通道已不存在：把旧通道的 state/报告归档，避免旧 findings 继续显示
    try:
        remaining = list(entry.get("rulepacks") or [])
        try:
            cfg = load_project_config(Path(entry["path"]))
            remaining += list(getattr(cfg, "rulepacks", []) or [])
        except Exception:  # noqa: BLE001
            pass
        if not remaining:
            from .state import archive_lane

            archive_lane(home, entry["id"], "default")
    except OSError:
        pass
    return entry


def set_paused(home, key, paused):
    """Start / pause supervision for a project (paused => watcher skips auto checks)."""
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    was = bool(entry.get("paused"))
    entry["paused"] = bool(paused)
    save_registry(registry, home)
    if bool(paused) != was:
        journal_append(home, entry["id"], "paused" if paused else "resumed", "暂停监理" if paused else "启动监理")
    return entry


def _effective_config(config, spec):
    extra = getattr(spec, "extra_commands_allow", None) or []
    if not extra:
        return config
    import dataclasses

    allow = list(config.commands_allow)
    for a in extra:
        exists = any(
            isinstance(x, dict)
            and x.get("bin") == a.get("bin")
            and list(x.get("args_prefix", [])) == list(a.get("args_prefix", []))
            for x in allow
        )
        if not exists:
            allow.append(a)
    return dataclasses.replace(config, commands_allow=allow)


def _resolve_single_check(home, entry, spec, write_snapshot=True, previous=None, stat_cache=None):
    from .state import load_rulecache, save_rulecache

    root = Path(entry["path"])
    config = _effective_config(load_project_config(root), spec)
    packs = rp.resolve_project_packs(spec.rulepacks, home, project_id=entry["id"])
    lane = None if spec.lane == "default" else spec.lane
    prev = previous
    if prev is None and write_snapshot:
        # 跨进程规则缓存：CLI / 钩子 / MCP 各自的检查也能复用签名没变的规则结果
        prev = load_rulecache(home, entry["id"], lane)
    outcome = run_check(
        home,
        entry["id"],
        root,
        config,
        packs,
        write_snapshot=write_snapshot,
        previous=prev,
        stat_cache=stat_cache,
        lane=lane,
        severity_overrides=spec.severity_overrides,
    )
    if write_snapshot and outcome.cache is not None:
        save_rulecache(home, entry["id"], lane, outcome.cache)
    return outcome


def perform_checks(home, entry, rulepacks_override=None, lane_filter=None, write_snapshot=True, previous=None, trigger="manual"):
    """Run all lanes (default + strategy lanes) for a registry entry.

    Returns (lanes: [LaneSpec], outcomes: [CheckOutcome]). Serialized by project_lock;
    all lanes share one snapshot stat cache (persisted to filecache.json).
    `trigger` records where the check came from (manual / hook / status / mcp).
    """
    from .state import (
        clear_checking,
        issue_key,
        load_filecache,
        note_check_run,
        project_lock,
        save_autocheck,
        save_filecache,
        set_checking,
    )

    root = Path(entry["path"])
    if not root.is_dir():
        raise ConfigError(f"项目目录不存在：{root}（supervision remove {entry['id']} 后重新 add）")
    config = load_project_config(root)
    lanes = strat.resolve_lanes(
        home, entry, config, rulepacks_override=rulepacks_override, lane_filter=lane_filter
    )
    pre_sig = None
    if lane_filter is None and rulepacks_override is None:
        try:
            from .snapshot import quick_signature

            # Capture BEFORE checking: edits that land during the check stay "stale".
            pre_sig = quick_signature(root, config.effective_ignores)
        except Exception:  # noqa: BLE001 — staleness tracking is best-effort
            pre_sig = None
    prev_map = previous or {}
    tracked = bool(write_snapshot and lane_filter is None and rulepacks_override is None)
    t0 = time.monotonic()
    if tracked:
        set_checking(home, entry["id"], trigger)
    try:
        with project_lock(home, entry["id"]):
            shared_cache = load_filecache(home, entry["id"])
            outcomes = []
            for spec in lanes:
                outcome = _resolve_single_check(
                    home,
                    entry,
                    spec,
                    write_snapshot=write_snapshot,
                    previous=prev_map.get(spec.lane) if previous is not None else None,
                    stat_cache=shared_cache,
                )
                shared_cache = outcome.stat_cache
                outcomes.append(outcome)
            if write_snapshot and shared_cache is not None:
                try:
                    save_filecache(home, entry["id"], shared_cache)
                except OSError:
                    pass
    finally:
        if tracked:
            clear_checking(home, entry["id"])
    if tracked:
        try:
            from .state import reconcile_nudges

            all_findings = [f for o in outcomes for f in (o.report.get("findings") or [])]
            reconcile_nudges(home, entry["id"], all_findings)
        except Exception:  # noqa: BLE001 — nudge bookkeeping is best-effort
            pass
    if write_snapshot and pre_sig:
        save_autocheck(home, entry["id"], pre_sig, trigger=trigger)
    for o in outcomes:
        _rep = o.report
        _s = _rep.get("summary") or {}
        _st_cn = {"red": "有拦截", "yellow": "有提醒", "green": "通过"}.get(_rep.get("status"), _rep.get("status"))
        _verb = "自动检查" if trigger in ("hook", "status") else "检查"
        # 自动检查（钩子 / 状态补检 / AI 调用）仅在结果变化或异常时记录日志；手动检查每次记录
        if trigger != "manual" and not check_log_changed(home, entry["id"], o.lane, _rep):
            continue
        journal_append(
            home,
            entry["id"],
            "check",
            f"{_verb}（{o.lane}）：{_st_cn}（拦截 {_s.get('block', 0)} · 提醒 {_s.get('warn', 0)} · 通过 {_s.get('pass', 0)}）",
            lane=o.lane,
            status=_rep.get("status"),
            summary=_s,
            trigger=trigger,
        )
        note_check_logged(home, entry["id"], o.lane, _rep)
    if tracked:
        issues = set()
        lane_rows = []
        for o in outcomes:
            rep = o.report
            lane_rows.append(
                {"lane": o.lane, "status": rep.get("status"), "summary": rep.get("summary") or {}}
            )
            for f in (rep.get("findings") or []) + (rep.get("baselined") or []):
                if f.get("status") == "fail" and not f.get("advisory"):
                    issues.add(issue_key(f))
        try:
            note_check_run(
                home,
                entry["id"],
                trigger=trigger,
                duration_ms=int((time.monotonic() - t0) * 1000),
                issues=issues,
                lanes=lane_rows,
            )
        except Exception:  # noqa: BLE001 — stats are best-effort
            pass
    return lanes, outcomes


def allow_project_command(home, entry, bin_name, args_prefix=None):
    """Append one {bin, args_prefix} entry to the project's commands.allow whitelist (idempotent).

    command-kind rules and methodology programs are only executed when their bin + args prefix
    matches this whitelist. Returns {"project", "added", "allow", "path"}.
    """
    from . import jsonschema_mini
    from .config import PROJECT_SCHEMA, default_project_json

    if not isinstance(bin_name, str) or not bin_name.strip():
        raise ConfigError("bin 必须是非空字符串（如 python3 / pytest / npm / go）")
    prefix = [str(x) for x in (args_prefix or [])]
    root = Path(entry["path"])
    cfg_path = project_config_path(root)
    raw = default_project_json()
    if cfg_path.exists():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ConfigError(f"{cfg_path.name} 解析失败：{e}") from None
        if not isinstance(raw, dict):
            raise ConfigError("project.json 必须是 JSON 对象")
    commands = raw.get("commands")
    if not isinstance(commands, dict):
        commands = raw["commands"] = {}
    allow = commands.get("allow")
    if not isinstance(allow, list):
        allow = commands["allow"] = []
    entry_obj = {"bin": bin_name.strip(), "args_prefix": prefix}
    added = entry_obj not in allow
    if added:
        allow.append(entry_obj)
    errors = jsonschema_mini.validate(raw, PROJECT_SCHEMA)
    if errors:
        raise ConfigError("project.json 校验失败：" + "；".join(errors))
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(cfg_path, raw)
    if added:
        journal_append(
            home, entry["id"], "allow_command", f"允许运行命令：{entry_obj['bin']} {' '.join(prefix)}".rstrip()
        )
    return {"project": entry["id"], "added": added, "allow": allow, "path": str(cfg_path)}


def perform_check(home, entry, rulepacks_override=None, write_snapshot=True, previous=None, stat_cache=None):
    """Single-lane legacy entry: runs the project's `default` lane only.

    Callers that need all lanes (CLI/server/MCP) use `perform_checks`.
    """
    from .state import load_filecache, project_lock, save_filecache

    root = Path(entry["path"])
    if not root.is_dir():
        raise ConfigError(f"项目目录不存在：{root}（supervision remove {entry['id']} 后重新 add）")
    config = load_project_config(root)
    lanes = strat.resolve_lanes(
        home, entry, config, rulepacks_override=rulepacks_override, lane_filter="default"
    )
    spec = lanes[0]
    if not spec.rulepacks:
        raise ConfigError("项目未绑定任何规则包")
    with project_lock(home, entry["id"]):
        if stat_cache is None:
            stat_cache = load_filecache(home, entry["id"])
        outcome = _resolve_single_check(
            home, entry, spec, write_snapshot=write_snapshot, previous=previous, stat_cache=stat_cache
        )
        if write_snapshot and outcome.stat_cache is not None:
            try:
                save_filecache(home, entry["id"], outcome.stat_cache)
            except OSError:
                pass
    return outcome


# ---------------------------------------------------------------- 存量基线（只减不增）


def baseline_info(home, key):
    entry = find_project_entry(load_registry(home), key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    entries = load_baseline(home, entry["id"])
    return {"project": entry["id"], "entries": entries, "count": sum(e["count"] for e in entries)}


def _latest_lane_findings(home, entry):
    """各通道最近一份报告里的失败 findings（含已在基线内的）。"""
    from .state import discover_lanes, list_reports, read_json_lenient

    pid = entry["id"]
    out = []
    for lane in discover_lanes(home, pid):
        lane_arg = None if lane == "default" else lane
        reports = list_reports(home, pid, lane=lane_arg)
        if not reports:
            continue
        data = read_json_lenient(reports[-1])
        if not isinstance(data, dict):
            continue
        out.extend(data.get("findings") or [])
        out.extend(data.get("baselined") or [])
    return out


def update_baseline(home, key, force=False):
    """用最近一次检查的结果重设基线。只减不增：已有基线时只允许收紧（缩小/去掉已修的）；扩大需 force。"""
    from .state import baseline_from_findings, journal_append, load_baseline, save_baseline

    entry = find_project_entry(load_registry(home), key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    pid = entry["id"]
    old = load_baseline(home, pid)
    findings = _latest_lane_findings(home, entry)
    if not findings and not old:
        raise ConfigError("无检查结果，无法更新基线。请先执行一次检查（supervision check，或等待自动检查完成）。")
    proposed = baseline_from_findings(findings)
    old_map = {(e["rule_id"], e["file"]): e["count"] for e in old}
    growth = []
    for e in proposed:
        k = (e["rule_id"], e["file"])
        if e["count"] > old_map.get(k, 0):
            growth.append(f"{e['rule_id']} @ {e['file'] or '(项目级)'}：{old_map.get(k, 0)} → {e['count']}")
    if old and growth and not force:
        raise ConfigError(
            f"基线只减不增：新基线新增或扩大了 {len(growth)} 项（{'；'.join(growth[:5])}）。"
            "应先修复上述新增问题；如确认接受这些新增项，需传入 force（CLI：--force）并写明理由。"
        )
    save_baseline(home, pid, proposed)
    new_count = sum(e["count"] for e in proposed)
    old_count = sum(e["count"] for e in old)
    journal_append(
        home, pid, "baseline",
        f"更新存量基线：{new_count} 条（原 {old_count} 条）" + (f"，接受了 {len(growth)} 项新增" if growth and force else ""),
    )
    return {
        "project": pid,
        "entries": proposed,
        "count": new_count,
        "previous_count": old_count,
        "forced": bool(force and growth),
    }


def clear_baseline(home, key):
    from .state import journal_append, load_baseline, save_baseline

    entry = find_project_entry(load_registry(home), key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    old = load_baseline(home, entry["id"])
    save_baseline(home, entry["id"], [])
    journal_append(home, entry["id"], "baseline", f"清空存量基线（原 {sum(e['count'] for e in old)} 条）")
    return {"project": entry["id"], "count": 0, "previous_count": sum(e["count"] for e in old)}


# ---------------------------------------------------------------- 目录重新定位


def relocate_project(home, key, new_path):
    """重新定位项目登记路径：仅修改登记项的 path，不写入项目文件。返回 (entry, changed)。"""
    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    p = Path(new_path).expanduser()
    if not p.is_dir():
        raise ConfigError(f"新路径不存在或不是目录：{p}")
    resolved = str(p.resolve())
    if resolved == entry.get("path"):
        return entry, False
    for e in registry["projects"]:
        if e.get("id") != entry["id"] and e.get("path") == resolved:
            raise ConfigError(f"该目录已登记为其它项目：{e['id']}。请先删除该登记，或选择其它目录。")
    old = entry.get("path")
    entry["path"] = resolved
    save_registry(registry, home)
    journal_append(home, entry["id"], "relocated", f"项目目录重新定位：{old} → {resolved}")
    return entry, True


# ---------------------------------------------------------------- 监理简报（按需生成，不自动注入 Agent 上下文）


def build_brief(home, key, full=False):
    """生成单页监理简报：状态、检查内容、当前问题与修复建议、最近发布前验收。

    该简报仅在显式调用时生成（CLI `brief`、MCP `supervision_brief`、MCP resource），
    不会自动注入 Agent 上下文；默认列出 12 条问题，full=True 时列出全部。
    """
    from .state import discover_lanes, list_reports, load_stats, read_json_lenient

    registry = load_registry(home)
    entry = find_project_entry(registry, key)
    if entry is None:
        raise ConfigError(f"未找到项目：{key}")
    pid = entry["id"]
    lines = [f"# 项目监理简报 — {entry.get('name') or pid}（{pid}）", f"- 路径：{entry.get('path')}"]

    lanes = discover_lanes(home, pid) or ["default"]
    lane_parts = []
    findings_all = []
    for lane in lanes:
        lane_arg = None if lane == "default" else lane
        reports = list_reports(home, pid, lane=lane_arg)
        if not reports:
            continue
        data = read_json_lenient(reports[-1])
        if not isinstance(data, dict):
            continue
        sm = data.get("summary") or {}
        extra = f" · 基线内 {sm.get('baselined', 0)}" if sm.get("baselined") else ""
        lane_parts.append(
            f"{lane}：{data.get('status')}（拦截 {sm.get('block', 0)} · 提醒 {sm.get('warn', 0)}"
            f" · 待人工确认 {sm.get('review', 0)} · 通过 {sm.get('pass', 0)} · 已豁免 {sm.get('waived', 0)}{extra}）"
        )
        findings_all.extend(data.get("findings") or [])

    state_txt = "已暂停监理" if entry.get("paused") else "监理中"
    lines.append(f"- 状态：{state_txt}" + (f"；{'；'.join(lane_parts)}" if lane_parts else "；尚未执行检查"))

    bound_packs = list(entry.get("rulepacks") or [])
    bound_meths = list(entry.get("methodologies") or [])
    try:
        cfg = load_project_config(Path(entry.get("path", "")))
        for x in cfg.rulepacks:
            if x not in bound_packs:
                bound_packs.append(x)
        for x in cfg.methodologies:
            if x not in bound_meths:
                bound_meths.append(x)
    except Exception:  # noqa: BLE001 — 简报不因配置损坏而失败
        pass
    probe = []
    if bound_packs:
        probe.append("规则包 " + "、".join(bound_packs))
    if bound_meths:
        probe.append("方法论 " + "、".join(bound_meths))
    lines.append("- 检查内容：" + ("；".join(probe) if probe else "（未绑定规则包或方法论）"))

    st = load_stats(home, pid)
    lg = st.get("last_gate") if isinstance(st.get("last_gate"), dict) else None
    if lg:
        lines.append(f"- 最近发布前验收：{'通过' if lg.get('ok') else '未通过'}（{lg.get('at')}）")

    prompts = []
    try:
        from . import methodology as _meth
        from . import rulepack as _rp

        pack_ids = list(bound_packs)
        for mid in bound_meths:
            try:
                for x in _meth.template_binding(home, mid)["rulepacks"]:
                    if x not in pack_ids:
                        pack_ids.append(x)
            except Exception:  # noqa: BLE001
                pass
        for pk in _rp.resolve_project_packs(pack_ids, home, project_id=pid):
            for rule in pk.data.get("rules") or []:
                if isinstance(rule, dict) and rule.get("kind") == "prompt":
                    text_p = str((rule.get("check") or {}).get("prompt") or rule.get("message") or "").strip()
                    if text_p:
                        prompts.append(
                            {"rule_id": rule.get("id"), "rulepack": pk.id, "title": rule.get("title") or "", "prompt": text_p}
                        )
    except Exception:  # noqa: BLE001 — 提示词缺了不影响简报
        pass
    if prompts:
        lines.append(f"- 提示词与指引（来自规则包，共 {len(prompts)} 条）：")
        for item in prompts[: (len(prompts) if full else 6)]:
            head = f"  - [{item['rule_id']}]" + (f" {item['title']}" if item["title"] else "")
            lines.append(head)
            lines.append("    " + item["prompt"].replace("\n", "\n    "))
        if len(prompts) > 6 and not full:
            lines.append(f"  - 另有 {len(prompts) - 6} 条，可使用 full 参数（CLI：--full）查看全部")

    if findings_all:
        limit = len(findings_all) if full else 12
        lines.append(f"- 当前问题（{len(findings_all)} 条，优先处理拦截项）：")
        for f in findings_all[:limit]:
            loc = ""
            if f.get("file"):
                loc = f" @{f['file']}" + (f":{f['line']}" if f.get("line") else "")
            fix = f" → {f.get('fix')}" if f.get("fix") else ""
            lines.append(f"  - [{f.get('severity')}] {f.get('rule_id')}{loc}：{f.get('message') or ''}{fix}")
        if len(findings_all) > limit:
            lines.append(f"  - 另有 {len(findings_all) - limit} 条，可使用 full 参数（CLI：--full）查看全部")
    else:
        lines.append("- 当前问题：无" + ("" if lane_parts else "（尚未执行检查）"))

    lines.append("- 约束：文件修改后自动检查；未豁免的拦截项清零前不得声明可交付；发布前执行 supervision gate 验收，人工确认项须本人签核。")
    text = "\n".join(lines)
    return {"project": pid, "name": entry.get("name") or pid, "paused": bool(entry.get("paused")), "text": text}
