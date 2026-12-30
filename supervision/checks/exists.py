"""exists: required paths (literal paths, directories or globs) must exist."""

from ..globs import glob_match
from ..snapshot import PathEscapeError, safe_join
from .base import Issue, RuleError


def run(ctx, params, files):
    paths = params.get("paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
        raise RuleError("check.paths 必须是非空 glob 列表")

    issues = []
    for pat in paths:
        if any(ch in pat for ch in "*?["):
            found = any(glob_match(f, pat) for f in files)
        else:
            try:
                target = safe_join(ctx.root, pat)
            except PathEscapeError as e:
                raise RuleError(str(e))
            found = target.exists()
        if not found:
            issues.append(Issue(file=pat, detail=f"缺少必需路径：{pat}"))
    return issues
