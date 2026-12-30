"""glob_count: file-count budget over include globs (P1-6)."""

from ..globs import match_any
from .base import Issue, RuleError


def _non_neg_int(params, key, required=False):
    if key not in params:
        if required:
            raise RuleError(f"check.{key} 必须是非负整数（缺失）")
        return None
    value = params[key]
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise RuleError(f"check.{key} 必须是非负整数，实际为 {value!r}")
    return value


def run(ctx, params, files):
    include = params.get("include")
    if isinstance(include, str):
        include = [include]
    if not isinstance(include, list) or not include or not all(isinstance(g, str) and g for g in include):
        raise RuleError("check.include 必须是非空 glob 列表（或单个 glob 字符串）")
    min_n = _non_neg_int(params, "min")
    max_n = _non_neg_int(params, "max")
    if min_n is None and max_n is None:
        raise RuleError("check 需要 min 或 max 之一")
    if min_n is not None and max_n is not None and min_n > max_n:
        raise RuleError("check.min 不能大于 check.max")

    matched = [rel for rel in ctx.files if match_any(rel, include)]
    count = len(matched)
    issues = []
    if min_n is not None and count < min_n:
        issues.append(
            Issue(
                file=None,
                detail=f"命中 {count} 个文件，少于下限 {min_n}（include={include}）",
            )
        )
    if max_n is not None and count > max_n:
        issues.append(
            Issue(
                file=None,
                detail=f"命中 {count} 个文件，超过上限 {max_n}（include={include}）",
            )
        )
    return issues
