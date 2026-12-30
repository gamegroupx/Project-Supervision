"""forbidden_regex: forbidden pattern scan, returning file:line."""

from .base import Issue, RuleError, compile_rule_regex, require_pos_int

MAX_DETAIL_LINE = 100


def run(ctx, params, files):
    pattern = params.get("pattern")
    regex = compile_rule_regex(pattern, params.get("flags") or "")
    max_lines = require_pos_int(params, "max_lines")

    issues = []
    for rel in files:
        text = ctx.read_text(rel)
        if text is None:
            continue
        hits = 0
        for idx, line in enumerate(text.splitlines(), start=1):
            if not regex.search(line):
                continue
            hits += 1
            if max_lines is not None and hits > max_lines:
                break
            snippet = line.strip()
            if len(snippet) > MAX_DETAIL_LINE:
                snippet = snippet[:MAX_DETAIL_LINE] + "…"
            issues.append(Issue(file=rel, line=idx, detail=f"第 {idx} 行命中 /{pattern}/：{snippet}"))
        if max_lines is not None and hits > max_lines:
            issues.append(Issue(file=rel, detail=f"命中行数超过上限 {max_lines}，其余已截断"))
    return issues
