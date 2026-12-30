"""Auto-check: 'files changed since the last check?' + run an incremental check on demand.

Shared by the Agent hooks (post-edit / stop), MCP status auto-refresh and the GUI
auto status line, so checking never depends on a human clicking a button.
"""

import json
from pathlib import Path

from .config import load_project_config
from .snapshot import quick_signature
from .state import load_autocheck

STATUS_RANK = {"unknown": 0, "green": 1, "yellow": 2, "red": 3}


def current_signature(entry):
    root = Path(entry["path"])
    config = load_project_config(root)
    return quick_signature(root, config.effective_ignores)


def project_auto_info(home, entry):
    """{stale, last_check, trigger} — is the latest check older than the files? Never raises."""
    info = {"stale": False, "last_check": None, "trigger": None}
    auto = load_autocheck(home, entry["id"])
    if auto:
        info["last_check"] = auto.get("checked_at")
        info["trigger"] = auto.get("trigger")
    if entry.get("paused"):
        return info
    try:
        root = Path(entry["path"])
        if not root.is_dir():
            return info
        config = load_project_config(root)
        # 未绑定任何检查内容的项目没有"过期"一说：不自动空跑
        if not any(
            entry.get(k) or getattr(config, k, None)
            for k in ("rulepacks", "strategies", "methodologies")
        ):
            return info
        sig = quick_signature(root, config.effective_ignores)
    except Exception:  # noqa: BLE001 — status display must not break on a broken project
        return info
    info["stale"] = (not auto) or auto.get("quick_sig") != sig
    return info


def ensure_fresh(home, entry, trigger="auto"):
    """Run a check iff files changed since the last check.

    Returns {"checked", "stale_before", "paused", "error", "outcomes"}.
    """
    info = project_auto_info(home, entry)
    result = {
        "checked": False,
        "stale_before": bool(info["stale"]),
        "paused": bool(entry.get("paused")),
        "error": None,
        "outcomes": [],
    }
    if result["paused"] or not info["stale"]:
        return result
    try:
        from .service import perform_checks

        _lanes, outcomes = perform_checks(home, entry, trigger=trigger)
        result["checked"] = True
        result["outcomes"] = outcomes
    except Exception as e:  # noqa: BLE001 — hooks/status must degrade quietly
        result["error"] = str(e)
    return result


def summarize(outcomes):
    """Combine lane reports into {status, block, warn, review, pass, waived, error, lanes}."""
    out = {
        "status": "unknown",
        "block": 0,
        "warn": 0,
        "review": 0,
        "pass": 0,
        "waived": 0,
        "error": 0,
        "lanes": {},
    }
    for o in outcomes or []:
        rep = getattr(o, "report", None) or {}
        s = rep.get("summary") or {}
        for k in ("block", "warn", "review", "pass", "waived", "error"):
            out[k] += int(s.get(k, 0) or 0)
        st = rep.get("status") or "unknown"
        out["lanes"][getattr(o, "lane", "default")] = {"status": st, "summary": s}
        if STATUS_RANK.get(st, 0) > STATUS_RANK.get(out["status"], 0):
            out["status"] = st
    return out


def block_findings(outcomes):
    """All unwaived block findings across lanes."""
    blocks = []
    for o in outcomes or []:
        rep = getattr(o, "report", None) or {}
        for f in rep.get("findings", []) or []:
            if f.get("severity") == "block" and f.get("status") != "pass" and not f.get("waived"):
                item = dict(f)
                item.setdefault("lane", getattr(o, "lane", "default"))
                blocks.append(item)
    return blocks


def last_state(home, entry):
    """(summary, block findings) from the latest reports across lanes, without running a check."""
    from .state import list_reports, project_state_dir

    pid = entry["id"]
    lanes = [None]
    lanes_root = project_state_dir(home, pid) / "lanes"
    if lanes_root.is_dir():
        lanes += sorted(p.name for p in lanes_root.iterdir() if p.is_dir())
    out = {
        "status": "unknown",
        "block": 0,
        "warn": 0,
        "review": 0,
        "pass": 0,
        "waived": 0,
        "error": 0,
        "lanes": {},
    }
    blocks = []
    for lane in lanes:
        reps = list_reports(home, pid, lane=lane)
        if not reps:
            continue
        try:
            rep = json.loads(reps[-1].read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        s = rep.get("summary") or {}
        for k in ("block", "warn", "review", "pass", "waived", "error"):
            out[k] += int(s.get(k, 0) or 0)
        st = rep.get("status") or "unknown"
        out["lanes"][lane or "default"] = {"status": st, "summary": s}
        if STATUS_RANK.get(st, 0) > STATUS_RANK.get(out["status"], 0):
            out["status"] = st
        for f in rep.get("findings", []) or []:
            if f.get("severity") == "block" and f.get("status") != "pass" and not f.get("waived"):
                item = dict(f)
                item.setdefault("lane", lane or "default")
                blocks.append(item)
    return out, blocks
