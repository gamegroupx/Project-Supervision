"""Cross-project governance insights + standalone HTML report card (P4 batch 4)."""

import html as html_lib
from pathlib import Path

from . import llm as llm_mod
from .config import load_project_config, load_registry
from .state import (
    discover_lanes,
    list_reports,
    merged_signoff_rows,
    merged_waiver_rows,
    now_iso,
    read_json_lenient,
)

HISTORY_LIMIT = 60
EXPIRY_WINDOW_DAYS = 14


def _lane_history_and_rules(home, pid, lane):
    reports = list_reports(home, pid, lane=lane)[-HISTORY_LIMIT:]
    history = []
    rule_counts = {}
    for p in reports:
        data = read_json_lenient(p)
        if not data:
            continue
        s = data.get("summary") or {}
        history.append(
            {
                "name": p.stem,
                "generated_at": data.get("generated_at"),
                "status": data.get("status"),
                "block": s.get("block", 0),
                "warn": s.get("warn", 0),
                "review": s.get("review", 0),
                "waived": s.get("waived", 0),
                "error": s.get("error", 0),
            }
        )
        for f in data.get("findings", []):
            rid = f.get("rule_id")
            if rid:
                rule_counts[rid] = rule_counts.get(rid, 0) + 1
    return history, rule_counts


def project_insights(home, entry):
    pid = entry["id"]
    lane_names = discover_lanes(home, pid)
    lanes_info = []
    histories = {}
    combined_rules = {}
    for lane_name in lane_names:
        lane_arg = None if lane_name == "default" else lane_name
        hist, rules = _lane_history_and_rules(home, pid, lane_arg)
        histories[lane_name] = hist
        for rid, count in rules.items():
            combined_rules[rid] = combined_rules.get(rid, 0) + count
        lanes_info.append(
            {
                "lane": lane_name,
                "status": hist[-1]["status"] if hist else "unknown",
                "latest": hist[-1] if hist else None,
                "history_len": len(hist),
            }
        )
    rank = {"unknown": 0, "green": 1, "yellow": 2, "red": 3}
    primary = None
    if lanes_info:
        primary = lanes_info[0]
        for ln in lanes_info[1:]:
            if rank.get(ln["status"], 0) > rank.get(primary["status"], 0):
                primary = ln
    history = histories.get(primary["lane"], []) if primary else []
    top = sorted(combined_rules.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    try:
        config = load_project_config(Path(entry["path"]))
        waivers = merged_waiver_rows(home, pid, config.waivers)
    except Exception:  # noqa: BLE001 — broken project config shouldn't break insights
        waivers = []
    signoffs = merged_signoff_rows(home, pid)
    usage = llm_mod.load_usage(home, pid)
    return {
        "id": pid,
        "name": entry.get("name", pid),
        "path": entry.get("path"),
        "status": primary["status"] if primary else "unknown",
        "latest": history[-1] if history else None,
        "history": history,
        "top_rules": [{"rule_id": r, "count": c} for r, c in top],
        "waivers": waivers,
        "signoffs": signoffs,
        "llm_usage": {
            "calls": usage.get("calls", 0),
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "by_model": usage.get("by_model", {}),
        },
        "lanes": lanes_info,
    }


def _is_expiring(row):
    if row.get("status") == "expired":
        return True
    days = row.get("days")
    return days is not None and days <= EXPIRY_WINDOW_DAYS


def build_insights(home):
    projects = []
    global_rules = {}
    expiring_waivers = []
    expiring_signoffs = []
    total_llm = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    for entry in load_registry(home).get("projects", []):
        p = project_insights(home, entry)
        projects.append(p)
        for r in p["top_rules"]:
            global_rules[r["rule_id"]] = global_rules.get(r["rule_id"], 0) + r["count"]
        for w in p["waivers"]:
            if _is_expiring(w):
                expiring_waivers.append({"project": p["id"], **w})
        for s in p["signoffs"]:
            if _is_expiring(s):
                expiring_signoffs.append({"project": p["id"], **s})
        for k in total_llm:
            total_llm[k] += p["llm_usage"][k]
    return {
        "schema": "insights/v0",
        "generated_at": now_iso(),
        "projects": projects,
        "top_rules": [
            {"rule_id": r, "count": c}
            for r, c in sorted(global_rules.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ],
        "expiring_waivers": sorted(expiring_waivers, key=lambda w: str(w.get("expires") or "")),
        "expiring_signoffs": sorted(expiring_signoffs, key=lambda s: str(s.get("expires") or "")),
        "llm_usage": total_llm,
    }


# ---------------------------------------------------------------- standalone HTML report card


def _e(value):
    return html_lib.escape(str("" if value is None else value))


_STATUS_HEX = {"red": "#d64545", "yellow": "#d99a1e", "green": "#2f9e5f", "unknown": "#8a94a6"}
_STATUS_TEXT = {
    "red": "存在未修复的拦截项，必须修复",
    "yellow": "拦截项已通过，仍有提醒、人工确认或检查出错项待处理",
    "green": "全部检查通过",
}


def _finding_card(f, sev):
    loc = _e(f.get("file") or "规则级")
    if f.get("line"):
        loc += f":{f['line']}"
    badges = []
    if f.get("advisory"):
        badges.append("advisory")
    if f.get("signed"):
        so = f.get("signoff") or {}
        badges.append("已签核" + (f" · {so.get('owner')}" if so.get("owner") else ""))
    badge_html = f' · <span class="badge">{_e(" · ".join(badges))}</span>' if badges else ""
    fix_html = f'<div class="fix">修复：{_e(f.get("fix"))}</div>' if f.get("fix") else ""
    return (
        f'<div class="finding {sev}"><div class="fline"><b>[{_e(f.get("rule_id"))}]</b> '
        f"<code>{loc}</code>{badge_html}</div>"
        f'<div>{_e(f.get("message"))}</div>{fix_html}</div>'
    )


def render_report_html(report):
    """Self-contained printable HTML report card (inline CSS, all text escaped)."""
    s = report.get("summary") or {}
    status = report.get("status", "unknown")
    color = _STATUS_HEX.get(status, "#8a94a6")
    parts = []
    for sev, label in (
        ("block", "Block（拦截，必须修复）"),
        ("warn", "Warn（提醒，建议处理）"),
        ("review", "Review（人工确认，需人工签核）"),
    ):
        items = [f for f in report.get("findings", []) if f.get("status") == "fail" and f.get("severity") == sev]
        if not items:
            continue
        parts.append(f"<h2>{label}，共 {len(items)} 条</h2>")
        parts.extend(_finding_card(f, sev) for f in items)
    errors = [f for f in report.get("findings", []) if f.get("status") == "error"]
    if errors:
        parts.append(f"<h2>Error（检查出错，规则未能执行），共 {len(errors)} 条</h2>")
        parts.extend(_finding_card(f, "error") for f in errors)
    if report.get("waived"):
        parts.append(f"<h2>已豁免（waived），共 {len(report['waived'])} 条</h2>")
        for f in report["waived"]:
            w = f.get("waiver") or {}
            loc = _e(f.get("file") or "规则级")
            parts.append(
                f'<div class="finding waived"><div class="fline"><b>[{_e(f.get("rule_id"))}]</b> '
                f"<code>{loc}</code></div><div>豁免原因：{_e(w.get('reason'))}；负责人：{_e(w.get('owner') or '未填')}；"
                f"到期：{_e(w.get('expires'))}</div></div>"
            )
    if report.get("skipped"):
        parts.append(f"<h2>跳过（skipped），共 {len(report['skipped'])} 条</h2><ul>")
        for sk in report["skipped"]:
            parts.append(f"<li>[{_e(sk.get('rule_id'))}] 规则包 {_e(sk.get('rulepack'))}：{_e(sk.get('reason'))}</li>")
        parts.append("</ul>")
    if status == "green" and not parts:
        parts.append("<p>全部规则通过，无待处理问题。</p>")
    rulepacks = ", ".join(f"{p.get('id')}@{p.get('version')}" for p in report.get("rulepacks", [])) or "无"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>评审卡 — {_e(report.get("project"))}</title>
<style>
 body {{ font-family: -apple-system, "PingFang SC", "Segoe UI", sans-serif; margin: 0; background: #f5f6f8; color: #1c2127; }}
 main {{ max-width: 900px; margin: 24px auto; padding: 0 16px; }}
 .head {{ background: #fff; border: 1px solid #e2e5e9; border-radius: 8px; padding: 16px 20px; }}
 .status {{ display: inline-block; padding: 3px 12px; border-radius: 12px; color: #fff; font-weight: 600; background: {color}; }}
 h1 {{ font-size: 18px; margin: 0 0 8px; }}
 h2 {{ font-size: 14px; margin: 20px 0 8px; }}
 table {{ border-collapse: collapse; margin: 10px 0; font-size: 13px; }}
 td, th {{ border: 1px solid #e2e5e9; padding: 5px 10px; text-align: left; }}
 .finding {{ background: #fff; border: 1px solid #e2e5e9; border-left: 4px solid #d64545; border-radius: 0 6px 6px 0; padding: 8px 12px; margin: 6px 0; font-size: 13px; }}
 .finding.warn {{ border-left-color: #d99a1e; }}
 .finding.review {{ border-left-color: #5b6b8c; }}
 .finding.error {{ border-left-color: #6b7280; }}
 .finding.waived {{ border-left-color: #2f9e5f; }}
 .fix {{ color: #2f6f4f; margin-top: 3px; }}
 code {{ background: #eef1f5; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
 .meta {{ color: #6b7280; font-size: 12.5px; }}
 .badge {{ font-size: 11px; color: #5b6b8c; }}
 @media print {{ body {{ background: #fff; }} }}
</style>
</head>
<body>
<main>
<div class="head">
  <h1>评审卡 — {_e(report.get("project"))} <span class="status">{_e(status)}</span></h1>
  <div class="meta">{_e(_STATUS_TEXT.get(status, ""))}</div>
  <table>
    <tr><th>生成时间</th><td>{_e(report.get("generated_at"))}</td></tr>
    <tr><th>快照</th><td><code>{_e(report.get("manifest_hash"))}</code></td></tr>
    <tr><th>规则包</th><td>{_e(rulepacks)}</td></tr>
    <tr><th>汇总</th><td>block {s.get("block", 0)} · warn {s.get("warn", 0)} · review {s.get("review", 0)} · pass {s.get("pass", 0)} · waived {s.get("waived", 0)} · error {s.get("error", 0)}</td></tr>
  </table>
</div>
{"".join(parts)}
</main>
</body>
</html>
"""
