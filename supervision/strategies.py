"""Strategies (多策略) and supervision lanes (多监理).

A Strategy is a reusable supervision policy:

    {
      "schema": "strategy/v0",
      "id": "art-strict",
      "name": "美术严格监理",
      "description": "...",
      "rulepacks": ["art.pixel-basics", "art.export-budget"],
      "severity_overrides": {"art.png.max_size": "block"},
      "gate": {"require_review": false}        # bool | ["release","export"]
    }

Attaching a strategy to a project creates a **lane**: an independent supervision
stream with its own state.json / stamp.json / reports/ under
`~/.supervision/projects/<id>/lanes/<strategy-id>/` (the classic project mount is
the `default` lane at the project root). One project may run several lanes at
once; each lane inherits the project config, waivers and signoffs, but has its
own rulepack set, severity overrides, report history and pass stamp.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import jsonschema_mini, rulepack as rp
from .config import (
    ConfigError,
    get_home,
    load_registry,
    project_config_path,
    project_state_dir,
    save_registry,
    write_json_atomic,
)
from .state import read_json_lenient

SEVERITIES = ("block", "warn", "review")

STRATEGY_SCHEMA = {
    "type": "object",
    "required": ["schema", "id", "name", "rulepacks"],
    "properties": {
        "schema": {"const": "strategy/v0"},
        "id": {"type": "string", "pattern": rp.PACK_ID_RE.pattern},
        "name": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "rulepacks": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
        "severity_overrides": {"type": "object"},
        "gate": {"type": "object"},
    },
    "additionalProperties": True,
}


def strategies_dir(home=None):
    return (home or get_home()) / "strategies"


def strategy_file(home, strategy_id):
    return strategies_dir(home) / f"{strategy_id}.json"


def validate_strategy(spec):
    """Return list of field-path errors (empty when valid)."""
    errors = jsonschema_mini.validate(spec, STRATEGY_SCHEMA)
    if errors:
        return errors
    overrides = spec.get("severity_overrides")
    if overrides is not None:
        if not isinstance(overrides, dict):
            errors.append("severity_overrides: 需为 {rule_id: block|warn|review} 对象")
        else:
            for rid, sev in overrides.items():
                if sev not in SEVERITIES:
                    errors.append(f"severity_overrides.{rid}: 需为 block、warn 或 review，当前为 {sev!r}")
    gate = spec.get("gate")
    if gate is not None:
        if not isinstance(gate, dict):
            errors.append("gate: 需为对象")
        else:
            rr = gate.get("require_review")
            if rr is not None and not isinstance(rr, (bool, list)):
                errors.append("gate.require_review: 需为布尔值或阶段列表（例如 [\"release\",\"export\"]）")
    return errors


def load_strategy(home, strategy_id):
    path = strategy_file(home, strategy_id)
    data = read_json_lenient(path)
    if not isinstance(data, dict):
        raise ConfigError(
            f"策略不存在或配置损坏：{strategy_id}。可通过 supervision strategy set {strategy_id} 创建。"
        )
    data.setdefault("schema", "strategy/v0")
    data.setdefault("id", strategy_id)
    return data


def strategy_signature(spec):
    """Substance of a strategy: rulepack set + severity overrides + require_review (name/description ignored)."""
    packs = tuple(sorted(set(spec.get("rulepacks") or [])))
    ov = spec.get("severity_overrides") or {}
    ovk = tuple(sorted((str(k), str(v)) for k, v in ov.items() if isinstance(v, str) and v))
    gate = spec.get("gate") if isinstance(spec.get("gate"), dict) else {}
    rr = gate.get("require_review", spec.get("require_review", False))
    rr_norm = tuple(rr) if isinstance(rr, list) else bool(rr)
    return packs, ovk, rr_norm


def save_strategy(home, spec):
    errors = validate_strategy(spec)
    if errors:
        raise ConfigError("策略校验失败：" + "；".join(errors))
    path = strategy_file(home, spec["id"])
    is_new = not path.exists()
    sig = strategy_signature(spec)
    packs, ovk, rr = sig
    for other in list_strategies(home):
        if other.get("id") == spec["id"]:
            continue
        if strategy_signature(other) == sig:
            raise ConfigError(
                f"已存在配置相同的策略《{other.get('name') or other.get('id')}》（{other.get('id')}）："
                "规则包、级别调整与签核要求均一致，无需重复创建。可复用该策略，或调整配置后保存。"
            )
    if is_new and len(packs) == 1 and not ovk and not rr:
        raise ConfigError(
            f"该策略仅包含 1 个规则包《{packs[0]}》且未调整任何级别，与直接绑定规则包等价，无需创建策略。"
            "检查该项目可直接绑定规则包；如需创建策略，至少完成一项调整："
            "将提醒升级为拦截、要求人工确认项由本人签核，或合并第二个规则包。"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, spec)
    return path


def list_strategies(home):
    d = strategies_dir(home)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.json")):
        data = read_json_lenient(p)
        if isinstance(data, dict):
            out.append(data)
    return out


def delete_strategy(home, strategy_id):
    path = strategy_file(home, strategy_id)
    if not path.exists():
        return False
    path.unlink()
    return True


@dataclass
class LaneSpec:
    lane: str
    rulepacks: list
    severity_overrides: dict = field(default_factory=dict)
    strategy: dict = None
    kind: str = "strategy"  # default | strategy | methodology
    extra_commands_allow: list = field(default_factory=list)
    name: str = None


def lane_state_subdir(lane):
    return None if (not lane or lane == "default") else f"lanes/{lane}"


def resolve_lanes(home, entry, config, rulepacks_override=None, lane_filter=None):
    """Resolve the project's supervision lanes.

    配置即加载 (configuration-as-loading): declaring a strategy or a methodology
    template on the project (registry entry or project.json) makes its rulepacks
    load automatically as an independent lane — no manual rulepack copying.
      - default     : project-mounted rulepacks
      - <strategy>  : strategy/v0 store entry (rulepacks + overrides + gate policy)
      - <template>  : imported methodology template (all of its installed rulepacks,
                      plus its programs' commands.allow entries auto-whitelisted)
    """
    default_packs = []
    if rulepacks_override is not None:
        default_packs = list(rulepacks_override)
    else:
        for pid in list(entry.get("rulepacks", [])) + list(getattr(config, "rulepacks", [])):
            if pid not in default_packs:
                default_packs.append(pid)
    strategy_ids = []
    for sid in list(entry.get("strategies", [])) + list(getattr(config, "strategies", [])):
        if sid not in strategy_ids:
            strategy_ids.append(sid)
    methodology_ids = []
    for mid in list(entry.get("methodologies", [])) + list(getattr(config, "methodologies", [])):
        if mid not in methodology_ids:
            methodology_ids.append(mid)

    lanes = []
    if default_packs:
        gate_review = _rulepack_gate_review(home, default_packs)
        default_spec = {"lane": "default", "rulepacks": default_packs, "kind": "default"}
        if gate_review:
            # 规则包内置「发布前验收需本人签核」开关（原策略 gate 配置已并入规则包）
            default_spec["strategy"] = {"gate": {"require_review": gate_review}}
        lanes.append(LaneSpec(**default_spec))
    for sid in strategy_ids:
        spec = load_strategy(home, sid)
        lanes.append(
            LaneSpec(
                lane=sid,
                rulepacks=list(spec.get("rulepacks", [])),
                severity_overrides=dict(spec.get("severity_overrides") or {}),
                strategy=spec,
                kind="strategy",
                name=spec.get("name"),
            )
        )
    if methodology_ids:
        from . import methodology as meth

        for mid in methodology_ids:
            tb = meth.template_binding(home, mid)
            msc = meth.methodology_scope(home, mid)
            if msc["scope"] == "project" and msc["project"] != entry["id"]:
                raise ConfigError(
                    f"方法论《{tb.get('name') or mid}》为项目级，仅属于项目 {msc['project'] or '未指定'}，"
                    f"无法用于项目 {entry['id']}"
                )
            if any(ln.lane == mid for ln in lanes):
                raise ConfigError(
                    f"通道 id 冲突：{mid} 同时作为策略与方法论模板绑定到项目 {entry['id']}。请修改其中一个的 id。"
                )
            if not tb["rulepacks"]:
                raise ConfigError(
                    f"方法论模板 {mid} 未生成可执行规则包（仅含审计清单）。"
                    "导入时可传 --with-llm-review，或附带规则文件"
                    "（rules/*.json / rulepack.json / *.rulepack.json）"
                )
            lanes.append(
                LaneSpec(
                    lane=mid,
                    rulepacks=list(tb["rulepacks"]),
                    severity_overrides={},
                    strategy=tb.get("strategy"),
                    kind="methodology",
                    extra_commands_allow=list(tb.get("commands_allow") or []),
                    name=tb.get("name"),
                )
            )
    if lane_filter:
        lanes = [ln for ln in lanes if ln.lane == lane_filter]
        if not lanes:
            known = [ln.lane for ln in resolve_lanes(home, entry, config, rulepacks_override)]
            raise ConfigError(
                f"项目 {entry['id']} 不存在通道 {lane_filter!r}。现有通道：{', '.join(known) or '无'}"
            )
    if not lanes:
        raise ConfigError(
            "项目未绑定任何规则包或方法论模板。可通过 supervision add --rulepacks 或 project.json 的 "
            "rulepacks 字段绑定规则包，或使用 supervision methodology use <模板 id> --project P "
            "接入方法论（配置即加载）"
        )
    return lanes


def strategy_summary(spec):
    gate = spec.get("gate") or {}
    return {
        "id": spec.get("id"),
        "name": spec.get("name"),
        "description": spec.get("description", ""),
        "rulepacks": spec.get("rulepacks", []),
        "severity_overrides": spec.get("severity_overrides") or {},
        "require_review": gate.get("require_review", False),
    }


def _rulepack_gate_review(home, pack_ids):
    """Mounted rulepacks may carry `gate.require_review` (bool | [stages]) — merge them."""
    from . import rulepack as rp

    index = rp.load_index(home)
    any_true = False
    stages = []
    for pid in pack_ids:
        meta = index["packs"].get(pid)
        if not meta:
            continue
        _d, data = rp._read_pack_manifest(home, meta)
        if not isinstance(data, dict):
            continue
        gate = data.get("gate") if isinstance(data.get("gate"), dict) else {}
        rv = gate.get("require_review")
        if rv is True:
            any_true = True
        elif isinstance(rv, list) and rv:
            stages.extend(str(x) for x in rv)
    if any_true:
        return True
    return stages or None


def migrate_strategies_to_rulepacks(home):
    """把旧「策略」一次性并入「规则包」模型（幂等，可重复执行）。

    每条策略 → 一个组合规则包（引用原规则包里的规则，保留原来升级过的级别与「本人确认」要求）；
    项目原来绑的策略 → 改为直接绑对应的组合规则包（旧策略 lane 的状态/报告归档到 lanes-archive/）；
    策略文件移到 strategies-migrated/ 备份，之后不再列出。
    """
    import shutil as _shutil

    from . import rulepack as rp

    strats = list_strategies(home)
    if not strats:
        return {"migrated": [], "projects": [], "migrated_any": False}
    index = rp.load_index(home)
    rule_idx = rp.rule_index(home, index)
    mapping = {}
    migrated = []
    for spec in strats:
        sid = str(spec.get("id") or "").strip()
        if not sid:
            continue
        target = sid
        if target in index["packs"]:
            target = f"{sid}-combo"
            n = 1
            while target in index["packs"]:
                n += 1
                target = f"{sid}-combo-{n}"
        ov = spec.get("severity_overrides") if isinstance(spec.get("severity_overrides"), dict) else {}
        items = []
        seen = set()
        for pid in spec.get("rulepacks") or []:
            meta = index["packs"].get(pid)
            if not meta:
                continue
            _d, data = rp._read_pack_manifest(home, meta)
            if not isinstance(data, dict):
                continue
            for r in data.get("rules") or []:
                if not isinstance(r, dict) or "ref" in r or not r.get("id"):
                    continue
                rid = r["id"]
                if rid in seen:
                    continue
                seen.add(rid)
                item = {"ref": rid}
                if ov.get(rid) in ("block", "warn", "review"):
                    item["severity"] = ov[rid]
                items.append(item)
        gate = spec.get("gate") if isinstance(spec.get("gate"), dict) else {}
        gate_rv = gate.get("require_review")
        has_tweak = bool(ov) or bool(gate_rv)
        if not items or not all(it["ref"] in rule_idx for it in items):
            migrated.append({"id": sid, "ok": False, "error": "未找到原规则包中的规则，已跳过"})
            continue
        if not has_tweak:
            # 没有调严、也没要求本人确认：原策略 = 它引用的规则包本身——直接绑原规则包，不再包一层组合包
            mapping[sid] = list(spec.get("rulepacks") or [])
            migrated.append({"id": sid, "targets": mapping[sid], "rules": len(items), "direct": True})
            continue
        rp.compose_rulepack(
            home,
            name=spec.get("name") or sid,
            description=spec.get("description") or "",
            rules=items,
            require_review=gate_rv,
            pack_id=target,
        )
        mapping[sid] = [target]
        index = rp.load_index(home)
        migrated.append({"id": sid, "pack": target, "rules": len(items)})

    registry = load_registry(home)
    changed_projects = []
    for entry in registry.get("projects", []):
        olds = list(entry.get("strategies") or [])
        if not olds:
            continue
        packs = list(entry.get("rulepacks") or [])
        for sid in olds:
            for t in mapping.get(sid) or []:
                if t and t not in packs:
                    packs.append(t)
        entry["rulepacks"] = packs
        entry["strategies"] = []
        changed_projects.append(entry["id"])
        try:
            cfg_path = project_config_path(Path(entry["path"]))
            if cfg_path.exists():
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    rpacks = list(raw.get("rulepacks") or [])
                    for sid in olds:
                        for t in mapping.get(sid) or []:
                            if t and t not in rpacks:
                                rpacks.append(t)
                    raw["rulepacks"] = rpacks
                    if isinstance(raw.get("strategies"), list):
                        raw["strategies"] = []
                    cfg_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            pass
        try:
            lan = project_state_dir(home, entry["id"]) / "lanes"
            arch = project_state_dir(home, entry["id"]) / "lanes-archive"
            for sid in olds:
                src = lan / sid
                if src.is_dir():
                    arch.mkdir(parents=True, exist_ok=True)
                    dst = arch / sid
                    if dst.exists():
                        _shutil.rmtree(dst, ignore_errors=True)
                    _shutil.move(str(src), str(dst))
        except OSError:
            pass
    save_registry(registry, home)

    bdir = home / "strategies-migrated"
    bdir.mkdir(parents=True, exist_ok=True)
    for spec in strats:
        p = strategy_file(home, str(spec.get("id") or ""))
        if p.exists():
            try:
                _shutil.move(str(p), str(bdir / p.name))
            except OSError:
                pass
    return {"migrated": migrated, "projects": changed_projects, "migrated_any": True}
