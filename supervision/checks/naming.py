"""naming: file basename must match a regex (full match)."""

from .base import Issue, RuleError, compile_rule_regex


def run(ctx, params, files):
    pattern = params.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise RuleError("check.pattern 必须是非空正则字符串")
    regex = compile_rule_regex(pattern)
    strip_ext = params.get("strip_ext", True)
    if not isinstance(strip_ext, bool):
        raise RuleError("check.strip_ext 必须是布尔值")

    issues = []
    for rel in files:
        base = rel.rsplit("/", 1)[-1]
        name = base.rsplit(".", 1)[0] if (strip_ext and "." in base) else base
        if not regex.fullmatch(name):
            issues.append(Issue(file=rel, detail=f"文件名 {name} 不匹配 {pattern}"))
    return issues
