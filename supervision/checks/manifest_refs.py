"""manifest_refs: files registered in a JSON manifest must exist (P1-6)."""

import json

from ..snapshot import PathEscapeError, safe_join
from .base import Issue, RuleError


def _resolve_field(data, field):
    node = data
    for seg in field.split("."):
        if isinstance(node, dict):
            if seg not in node:
                raise RuleError(f"清单字段不存在：{field}（缺少 {seg}）")
            node = node[seg]
        elif isinstance(node, list):
            if not seg.isdigit() or int(seg) >= len(node):
                raise RuleError(f"清单字段不存在：{field}（索引 {seg} 越界）")
            node = node[int(seg)]
        else:
            raise RuleError(f"清单字段无法解析：{field}")
    if isinstance(node, str):
        return [node]
    if isinstance(node, list):
        if not all(isinstance(x, str) for x in node):
            raise RuleError(f"清单字段 {field} 必须是字符串或字符串数组")
        return list(node)
    raise RuleError(f"清单字段 {field} 必须是字符串或字符串数组")


def run(ctx, params, files):
    manifest_rel = params.get("manifest")
    if not isinstance(manifest_rel, str) or not manifest_rel:
        raise RuleError("check.manifest 必须是相对项目根的 JSON 路径")
    fields = params.get("fields")
    if not isinstance(fields, list) or not fields or not all(isinstance(f, str) and f for f in fields):
        raise RuleError("check.fields 必须是非空字段路径列表")
    base_dir = params.get("base_dir", ".")
    if not isinstance(base_dir, str):
        raise RuleError("check.base_dir 必须是字符串")

    try:
        manifest_path = safe_join(ctx.root, manifest_rel)
    except PathEscapeError as e:
        raise RuleError(str(e))
    if not manifest_path.is_file():
        raise RuleError(f"清单文件不存在：{manifest_rel}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise RuleError(f"清单 JSON 解析失败（{manifest_rel}）：{e}")
    if not isinstance(data, (dict, list)):
        raise RuleError("清单 JSON 必须是对象或数组")

    issues = []
    seen = set()
    for field in fields:
        refs = _resolve_field(data, field)
        for ref in refs:
            if (field, ref) in seen:
                continue
            seen.add((field, ref))
            rel = f"{base_dir.rstrip('/')}/{ref}" if base_dir not in ("", ".") else ref
            try:
                target = safe_join(ctx.root, rel)
            except PathEscapeError:
                issues.append(
                    Issue(file=manifest_rel, detail=f"字段 {field} 引用的路径非法（逃逸出项目根）：{ref}")
                )
                continue
            if not target.exists():
                issues.append(
                    Issue(file=manifest_rel, detail=f"字段 {field} 引用的文件不存在：{ref}（解析为 {rel}）")
                )
    return issues
