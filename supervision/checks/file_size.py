"""file_size: single-file size budget (max_bytes or max_kb)."""

from .base import Issue, RuleError, require_number, require_pos_int


def _human(n):
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def run(ctx, params, files):
    if "max_bytes" in params:
        limit = require_pos_int(params, "max_bytes", required=True)
        limit_desc = _human(limit)
    elif "max_kb" in params:
        kb = require_number(params, "max_kb", required=True)
        limit = int(round(kb * 1024))
        limit_desc = _human(limit)
    else:
        raise RuleError("check 需要 max_bytes 或 max_kb 之一")

    issues = []
    for rel in files:
        size = ctx.sizes.get(rel)
        if size is None:
            continue
        if size > limit:
            issues.append(Issue(file=rel, detail=f"体积 {_human(size)} 超过上限 {limit_desc}"))
    return issues
