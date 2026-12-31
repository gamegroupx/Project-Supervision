"""P2-3: PRD truth-table scaffold (docs/generated/TRUTH-TABLE.md).

Every entry has exactly one of three states:
  ✅ 已实现（测试名 / 文件） | ⏳ 未实现（计划批次 Px） | ❌ 已废弃（原因）
"""

import re
from pathlib import Path

TASK_RE = re.compile(r"^\s*[-*]\s+\[( |x|X)\]\s+(.*\S)\s*$")
REQ_ROW_RE = re.compile(r"^\s*\|\s*([A-Za-z]+\d*-\d+)\s*\|\s*([^|]*)\|")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")

LEGEND = """## 状态定义（三态）

| 状态 | 写法 | 审计核查方式 |
| --- | --- | --- |
| 已实现 | ✅ 已实现（测试名 / 文件） | 核对代码入口与对应测试；缺失即判定为偏差 |
| 未实现（计划） | ⏳ 未实现（计划批次 Px） | 核对计划台账，不核查代码 |
| 废弃 | ❌ 已废弃（原因） | 不核查 |
"""


def parse_prd_items(text):
    """Extract checklist items (`- [ ]`) and requirement-id table rows (`| P0-1 | ... |`)."""
    items = []
    section = ""
    seen_req = set()
    for line in text.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            section = heading.group(2).strip()
            continue
        task = TASK_RE.match(line)
        if task:
            text_v = task.group(2).strip()
            if section:
                text_v = f"[{section}] {text_v}"
            items.append({"kind": "task", "text": text_v, "checked": task.group(1).lower() == "x"})
            continue
        row = REQ_ROW_RE.match(line)
        if row:
            rid = row.group(1).strip()
            if rid in seen_req:
                continue
            seen_req.add(rid)
            desc = row.group(2).strip()
            items.append({"kind": "req", "id": rid, "text": f"{rid} {desc}".strip(), "checked": False})
    return items


def render_truth_table(prd_path, items=None):
    prd_path = Path(prd_path)
    if items is None:
        items = parse_prd_items(prd_path.read_text(encoding="utf-8"))
    lines = [
        f"# 需求真值表 — {prd_path.stem}",
        "",
        f"来源：`{prd_path.as_posix()}`，由 `supervision scaffold truth-table` 生成。请逐条将「状态」修改为三种取值之一。",
        "",
        LEGEND.rstrip(),
        "",
        "## 条目",
        "",
        "| # | 条目 | 状态 | 证据 / 测试 / 计划批次 |",
        "| --- | --- | --- | --- |",
    ]
    if not items:
        lines.append(
            "| 1 | （未在 PRD 中识别到 `- [ ]` 任务行或 `| P0-1 | … |` 需求行，请手工补充条目） | ⏳ 未实现（计划批次 待定） | — |"
        )
    for i, item in enumerate(items, 1):
        text_cell = item["text"].replace("|", "\\|")
        if item["kind"] == "task" and item["checked"]:
            status = "✅ 已实现（测试待补充）"
        else:
            status = "⏳ 未实现（计划批次 待定）"
        lines.append(f"| {i} | {text_cell} | {status} | — |")
    return "\n".join(lines) + "\n"


def scaffold_truth_table(prd_path, out_path=None):
    """Generate the truth table file; returns (out_path, item_count)."""
    prd_path = Path(prd_path)
    if not prd_path.is_file():
        raise FileNotFoundError(f"PRD 文件不存在：{prd_path}")
    items = parse_prd_items(prd_path.read_text(encoding="utf-8"))
    out = Path(out_path) if out_path else prd_path.parent / "generated" / "TRUTH-TABLE.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_truth_table(prd_path, items), encoding="utf-8")
    return out, len(items)
