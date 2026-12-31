"""Gate protocol: verify the pass stamp against the current workspace snapshot.

A stamp is issued by a passing `check` (zero unwaived block findings) or by a
passing `gate`. `gate` fails when:
  1. the current manifest hash differs from the stamp (workspace changed), or
  2. the latest report does not cover the current workspace, or
  3. the latest report still has unwaived block findings.

P2 adds: when LLM review is enabled and the stage requires it, unsigned
`review` findings also fail the gate.
"""

from dataclasses import dataclass

from .config import load_global_config, project_state_dir
from .snapshot import build_snapshot, build_snapshot_with_cache, diff_snapshots, entries_to_hashes
from .state import (
    lane_dir,
    list_reports,
    load_filecache,
    load_stamp,
    load_state,
    read_json_lenient,
    save_stamp,
)


@dataclass
class GateResult:
    ok: bool
    payload: dict


def _block_summary(f):
    return {
        "rule_id": f.get("rule_id"),
        "file": f.get("file"),
        "line": f.get("line"),
        "message": f.get("message"),
        "fix": f.get("fix"),
    }


def _review_flag(value):
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in ("true", "all", "1", "yes")
    return False


def review_required_for_stage(home, stage, strategy=None):
    """Config [gate] require_review (bool=list all / list=stages), then strategy gate policy."""
    section = load_global_config(home).get("gate") or {}
    value = section.get("require_review", False) if isinstance(section, dict) else False
    if _review_flag(value):
        return True
    if isinstance(value, list):
        if stage in [str(x) for x in value]:
            return True
    if isinstance(strategy, dict):
        sv = (strategy.get("gate") or {}).get("require_review", False)
        if _review_flag(sv):
            return True
        if isinstance(sv, list) and stage in [str(x) for x in sv]:
            return True
    return False


def run_gate(home, project_id, project_root, config, stage="pack", verify_only=False, require_review=None,
             lane=None, strategy=None):
    entries, manifest, _new_cache = build_snapshot_with_cache(
        project_root, config.effective_ignores, load_filecache(home, project_id)
    )
    current_hashes = entries_to_hashes(entries)

    stamp = load_stamp(home, project_id, lane=lane)
    state = load_state(home, project_id, lane=lane)

    reasons = []
    changed = {"count": 0, "added": [], "changed": [], "removed": []}
    blocks = []
    unsigned_reviews = []
    if require_review is None:
        require_review = review_required_for_stage(home, stage, strategy=strategy)

    stamp_hash = stamp.get("manifest_hash") if stamp else None

    if stamp_hash is not None and stamp_hash != manifest:
        stamp_snap = stamp.get("snapshot")
        if isinstance(stamp_snap, dict):
            diff = diff_snapshots(stamp_snap, current_hashes)
            changed = {
                "count": len(diff["added"]) + len(diff["changed"]) + len(diff["removed"]),
                **diff,
            }
        else:
            changed = {"count": None, "added": [], "changed": [], "removed": []}
        reasons.append(
            {
                "code": "stale_stamp",
                "message": "上次通过后文件有变更，正在自动重新检查。",
            }
        )

    report = None
    report_path = None
    if state and state.get("last_report"):
        rp = lane_dir(home, project_id, lane) / state["last_report"]
        if rp.exists():
            report = read_json_lenient(rp)
            if report:
                report_path = rp
    if report is None:
        reports = list_reports(home, project_id, lane=lane)
        if reports:
            report = read_json_lenient(reports[-1])
            if report:
                report_path = reports[-1]

    if report is None:
        reasons.append(
            {"code": "no_report", "message": "尚未执行检查，需运行 supervision check 生成报告。"}
        )
    else:
        if report.get("manifest_hash") != manifest:
            reasons.append(
                {
                    "code": "report_stale",
                    "message": "文件已变更，正在自动重新检查，需重新运行 supervision check。",
                }
            )
        blocks = [
            _block_summary(f)
            for f in report.get("findings", [])
            if f.get("status") == "fail" and f.get("severity") == "block"
        ]
        if blocks:
            reasons.append(
                {
                    "code": "block_findings",
                    "message": f"存在未修复的拦截项，共 {len(blocks)} 条，需修复后重新检查。",
                }
            )
        if require_review:
            unsigned_reviews = [
                _block_summary(f)
                for f in report.get("findings", [])
                if f.get("status") == "fail" and f.get("severity") == "review" and not f.get("signed")
            ]
            if unsigned_reviews:
                reasons.append(
                    {
                        "code": "unsigned_review",
                        "message": (
                            f"存在未确认的人工确认项，共 {len(unsigned_reviews)} 条；"
                            f"stage={stage} 要求人工签核，可调用 supervision signoff 完成签核后重新运行 check。"
                        ),
                    }
                )

    ok = not reasons
    if ok and not verify_only:
        save_stamp(
            home,
            project_id,
            manifest,
            report.get("rulepacks", []),
            status=report.get("status", "green"),
            snapshot=current_hashes,
            stage=stage,
            lane=lane,
        )
        stamp_hash = manifest

    payload = {
        "ok": ok,
        "project": project_id,
        "lane": lane or "default",
        "stage": stage,
        "manifest_hash": manifest,
        "stamp_hash": stamp_hash,
        "verify_only": verify_only,
        "review_required": bool(require_review),
        "reasons": reasons,
        "changed_since_stamp": changed,
        "blocks": blocks,
        "unsigned_reviews": unsigned_reviews,
        "report_status": report.get("status") if report else None,
        "report": str(report_path) if report_path else None,
    }
    return GateResult(ok=ok, payload=payload)


def _journal_gate(home, project_id, payload):
    from .state import journal_append, note_gate_run

    ok = bool(payload.get("ok"))
    codes = []
    for r in payload.get("reasons") or []:
        code = r.get("code")
        if code and code not in codes:
            codes.append(code)
    text = "发布前验收：通过，项目可交付" if ok else "发布前验收：未通过，原因：" + "；".join(codes)
    journal_append(
        home,
        project_id,
        "gate",
        text,
        stage=payload.get("stage"),
        ok=ok,
        reasons=codes,
    )
    try:
        note_gate_run(home, project_id, ok)
    except Exception:  # noqa: BLE001 — stats are best-effort
        pass


def run_gate_lanes(home, entry, project_root, config, lanes, stage="pack", verify_only=False,
                   require_review=None, lane_filter=None):
    """Gate across lanes: single lane → plain payload; multiple lanes → aggregated payload."""
    specs = lanes
    if lane_filter:
        specs = [s for s in lanes if s.lane == lane_filter]
        if not specs:
            from .config import ConfigError

            raise ConfigError(
                f"项目 {entry['id']} 不存在监理通道 {lane_filter!r}，现有通道：{', '.join(s.lane for s in lanes)}。"
            )
    results = []
    for spec in specs:
        res = run_gate(
            home,
            entry["id"],
            project_root,
            config,
            stage=stage,
            verify_only=verify_only,
            require_review=require_review,
            lane=None if spec.lane == "default" else spec.lane,
            strategy=spec.strategy,
        )
        results.append((spec, res))
    if len(results) == 1:
        _journal_gate(home, entry["id"], results[0][1].payload)
        return results[0][1]
    lanes_out = {}
    reasons = []
    ok_all = True
    for spec, res in results:
        lanes_out[spec.lane] = res.payload
        if not res.ok:
            ok_all = False
            for r in res.payload.get("reasons", []):
                reasons.append({"lane": spec.lane, **r})
    payload = {
        "ok": ok_all,
        "project": entry["id"],
        "stage": stage,
        "verify_only": verify_only,
        "multi_lane": True,
        "lanes": lanes_out,
        "reasons": reasons,
    }
    _journal_gate(home, entry["id"], payload)
    return GateResult(ok=ok_all, payload=payload)


def render_gate_text(payload):
    lines = []
    if payload.get("multi_lane"):
        lines.append(
            f"gate[{payload['stage']}] {payload['project']}，多监理通道 {len(payload.get('lanes', {}))} 条："
            + ("通过" if payload["ok"] else "未通过，项目不可交付")
        )
        for lane_name, sub in (payload.get("lanes") or {}).items():
            lines.append(f"── lane {lane_name} ──")
            lines.extend("  " + ln for ln in render_gate_text(sub).splitlines())
        return "\n".join(lines)
    if payload["ok"]:
        verb = "校验通过，verify-only 模式未更新通过戳" if payload["verify_only"] else "通过，已更新通过戳"
        lines.append(
            f"gate[{payload['stage']}] {payload['project']}：{verb}"
        )
        lines.append(f"  快照：{payload['manifest_hash']}")
        return "\n".join(lines)
    lines.append(f"gate[{payload['stage']}] {payload['project']}：未通过，项目不可交付")
    for r in payload["reasons"]:
        lines.append(f"  ✗ {r['message']}")
    changed = payload["changed_since_stamp"]
    if changed.get("added") or changed.get("changed") or changed.get("removed"):
        for label, key in (("新增", "added"), ("修改", "changed"), ("删除", "removed")):
            for p in changed.get(key, [])[:20]:
                lines.append(f"      {label}：{p}")
            if len(changed.get(key, [])) > 20:
                lines.append(f"      {label}：共 {len(changed[key])} 项，以上仅列出前 20 项。")
    if payload["blocks"]:
        lines.append("  未修复的拦截项清单：")
        for b in payload["blocks"]:
            loc = b.get("file") or "规则级"
            if b.get("line"):
                loc = f"{loc}:{b['line']}"
            lines.append(f"    - [{b['rule_id']}] {loc}：{b.get('message')}")
            if b.get("fix"):
                lines.append(f"      修复：{b['fix']}")
    if payload.get("unsigned_reviews"):
        lines.append("  以下人工确认项未签核，该阶段要求人工签核：")
        for b in payload["unsigned_reviews"]:
            loc = b.get("file") or "规则级"
            if b.get("line"):
                loc = f"{loc}:{b['line']}"
            lines.append(f"    - [{b['rule_id']}] {loc}：{b.get('message')}")
    lines.append("  处理：修复后重新运行 supervision check，再执行 gate 复验。")
    return "\n".join(lines)

def deliverability(home, entry, config=None):
    """Read-only automatic "can deliver now?" verdict (stage=release) across lanes.

    No journal / stats writes and no manual action — the dashboard shows 可交付 / 不可交付
    from the latest check, freshness and review signoff requirements.
    """
    from pathlib import Path

    from . import strategies as strat
    from .config import load_project_config

    root = Path(entry["path"])
    if not root.is_dir():
        return {"ok": False, "reasons": [{"code": "missing_dir", "message": "项目目录不存在"}], "lanes": {}}
    try:
        cfg = config if config is not None else load_project_config(root)
        lanes = strat.resolve_lanes(home, entry, cfg)
    except Exception as e:  # noqa: BLE001 — a broken project config shouldn't break the dashboard
        if "未绑定任何规则包" in str(e):
            return {"ok": False, "reasons": [{"code": "no_rules", "message": "未绑定检查内容"}], "lanes": {}}
        return {
            "ok": False,
            "reasons": [{"code": "config_error", "message": f"项目配置读取失败：{e}"}],
            "lanes": {},
        }
    specs = [s for s in (lanes or []) if s.rulepacks]
    if not specs:
        return {"ok": False, "reasons": [{"code": "no_rules", "message": "未绑定检查内容"}], "lanes": {}}
    ok_all = True
    reasons = []
    lane_out = {}
    for spec in specs:
        res = run_gate(
            home,
            entry["id"],
            root,
            cfg,
            stage="release",
            verify_only=True,
            lane=None if spec.lane == "default" else spec.lane,
            strategy=spec.strategy,
        )
        payload = res.payload or {}
        lane_out[spec.lane] = {"ok": bool(res.ok), "reasons": payload.get("reasons") or []}
        if not res.ok:
            ok_all = False
            for r in payload.get("reasons") or []:
                reasons.append({"lane": spec.lane, "code": r.get("code"), "message": r.get("message")})
    return {"ok": ok_all, "reasons": reasons, "lanes": lane_out}
