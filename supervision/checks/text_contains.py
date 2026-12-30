"""text_contains: matched documents must contain a pattern (P1-6)."""

from .base import Issue, RuleError, compile_rule_regex, require_pos_int


def run(ctx, params, files):
    pattern = params.get("pattern")
    regex = compile_rule_regex(pattern, params.get("flags") or "")
    min_count = require_pos_int(params, "min_count", default=1)

    issues = []
    for rel in files:
        text = ctx.read_text(rel)
        if text is None:
            continue
        count = sum(1 for _ in regex.finditer(text))
        if count < min_count:
            issues.append(
                Issue(
                    file=rel,
                    detail=f"缺少必需内容 /{pattern}/（命中 {count} 次，至少需要 {min_count} 次）",
                )
            )
    return issues
