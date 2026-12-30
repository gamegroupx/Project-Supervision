"""json_schema: validate matched JSON files against a simplified JSON Schema."""

import json

from .. import jsonschema_mini
from ..snapshot import PathEscapeError, safe_join
from .base import Issue, RuleError

MAX_ISSUES_PER_FILE = 20


def _load_schema(ctx, params):
    has_inline = "schema" in params
    has_file = "schema_file" in params
    if has_inline and has_file:
        raise RuleError("check.schema 与 check.schema_file 只能二选一")
    if not has_inline and not has_file:
        raise RuleError("check 需要 schema 或 schema_file 之一")
    if has_file:
        rel = params.get("schema_file")
        if not isinstance(rel, str) or not rel:
            raise RuleError("check.schema_file 必须是相对项目根的路径")
        try:
            target = safe_join(ctx.root, rel)
        except PathEscapeError as e:
            raise RuleError(str(e))
        if not target.exists():
            raise RuleError(f"check.schema_file 不存在：{rel}")
        try:
            schema = json.loads(target.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            raise RuleError(f"check.schema_file 解析失败：{e}")
    else:
        schema = params.get("schema")
    if not isinstance(schema, dict):
        raise RuleError("schema 必须是 JSON 对象")
    return schema


def run(ctx, params, files):
    schema = _load_schema(ctx, params)

    issues = []
    for rel in files:
        text = ctx.read_text(rel)
        if text is None:
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            issues.append(Issue(file=rel, line=e.lineno, detail=f"JSON 解析失败：{e.msg}"))
            continue
        errors = jsonschema_mini.validate(data, schema)
        for err in errors[:MAX_ISSUES_PER_FILE]:
            issues.append(Issue(file=rel, detail=err))
        if len(errors) > MAX_ISSUES_PER_FILE:
            issues.append(
                Issue(file=rel, detail=f"共 {len(errors)} 处不符合 schema，其余已截断")
            )
    return issues
