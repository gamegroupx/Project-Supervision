"""Report rendering: report.md (human) and CLI summary text."""

STATUS_LABEL = {
    "red": "red（存在未豁免 block 项，必须修复）",
    "yellow": "yellow（通过 block 门禁，但仍有 warn/review/error 待处理）",
    "green": "green（全部通过）",
}

SEVERITY_SECTIONS = [
    ("block", "Block（阻断，必须修复）"),
    ("warn", "Warn（警告，建议处理）"),
    ("review", "Review（需人工签核）"),
]


def _finding_lines(f, indent=""):
    loc = f.get("file") or "（规则级）"
    if f.get("line"):
        loc = f"{loc}:{f['line']}"
    suffix = ""
    if f.get("advisory"):
        suffix += "（advisory）"
    if f.get("signed"):
        so = f.get("signoff") or {}
        suffix += f"（已签核 · {so.get('owner') or '未填'} · {so.get('reason') or ''}）"
    lines = [
        f"{indent}- **[{f['rule_id']}]** `{loc}`" + suffix,
        f"{indent}  - 问题：{f.get('message') or ''}",
    ]
    if f.get("fix"):
        lines.append(f"{indent}  - 修复：{f['fix']}")
    return lines


def render_markdown(report):
    s = report["summary"]
    lines = [
        f"# 评审卡 — {report['project']}",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 状态 | {STATUS_LABEL.get(report['status'], report['status'])} |",
        f"| 监理通道 | {report.get('lane') or 'default'} |",
        f"| 生成时间 | {report['generated_at']} |",
        f"| 快照 | `{report['manifest_hash']}` |",
        f"| 规则包 | {', '.join(p['id'] + '@' + p['version'] for p in report.get('rulepacks', [])) or '（无）'} |",
        f"| 汇总 | block {s['block']} · warn {s['warn']} · review {s['review']} · pass {s['pass']} · waived {s['waived']} · 基线内 {s.get('baselined', 0)} · error {s['error']} |",
        "",
    ]

    for sev, title in SEVERITY_SECTIONS:
        items = [f for f in report["findings"] if f["status"] == "fail" and f["severity"] == sev]
        if not items:
            continue
        lines.append(f"## {title}（{len(items)}）")
        lines.append("")
        for f in items:
            lines.extend(_finding_lines(f))
        lines.append("")

    errors = [f for f in report["findings"] if f["status"] == "error"]
    if errors:
        lines.append(f"## Error（规则未能执行）（{len(errors)}）")
        lines.append("")
        for f in errors:
            lines.extend(_finding_lines(f))
        lines.append("")

    if report.get("waived"):
        lines.append(f"## 已豁免（waived）（{len(report['waived'])}）")
        lines.append("")
        for f in report["waived"]:
            w = f.get("waiver", {})
            loc = f.get("file") or "（规则级）"
            lines.append(
                f"- **[{f['rule_id']}]** `{loc}` — 豁免原因：{w.get('reason')}（负责人：{w.get('owner') or '未填'}，到期：{w.get('expires')}，来源：{w.get('source')}）"
            )
        lines.append("")

    if report.get("skipped"):
        lines.append(f"## 跳过（skipped）（{len(report['skipped'])}）")
        lines.append("")
        for s in report["skipped"]:
            lines.append(f"- [{s.get('rule_id')}]（{s.get('rulepack')}）：{s.get('reason')}")
        lines.append("")

    if report["status"] == "green":
        lines.append("全部规则通过，无待处理发现项。")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_summary_text(report, report_json_path=None, report_md_path=None):
    s = report["summary"]
    lines = [
        f"项目 {report['project']} · 状态 {report['status']} · 快照 {report['manifest_hash']}",
        f"汇总：block {s['block']} · warn {s['warn']} · review {s['review']} · pass {s['pass']} · waived {s['waived']} · error {s['error']}",
    ]
    for f in report["findings"]:
        loc = f.get("file") or "（规则级）"
        if f.get("line"):
            loc = f"{loc}:{f['line']}"
        if f["status"] == "fail":
            sev = f["severity"].upper()
            if f.get("advisory"):
                sev += "/ADVISORY"
            if f.get("signed"):
                sev += "/SIGNED"
        else:
            sev = "ERROR"
        lines.append(f"  [{sev}] {f['rule_id']} {loc}")
        lines.append(f"        {f.get('message') or ''}")
        if f.get("fix"):
            lines.append(f"        修复：{f['fix']}")
    if report.get("waived"):
        lines.append(f"已豁免 {len(report['waived'])} 条：")
        for f in report["waived"]:
            w = f.get("waiver", {})
            lines.append(f"  [WAIVED] {f['rule_id']} {f.get('file') or ''}（{w.get('reason')}，到期 {w.get('expires')}）")
    if report.get("skipped"):
        lines.append(f"已跳过 {len(report['skipped'])} 条规则：")
        for s in report["skipped"]:
            lines.append(f"  [SKIPPED] {s.get('rule_id')}（{s.get('rulepack')}）：{s.get('reason')}")
    if report_json_path:
        lines.append(f"报告：{report_json_path}")
    if report_md_path:
        lines.append(f"      {report_md_path}")
    return "\n".join(lines)
