"""Zero-dependency JSON Schema subset validator.

Shared by rulepack schema validation and the `json_schema` builtin atom.
Supported keywords: type, const, enum, required, properties,
additionalProperties (bool), items, minItems, maxItems, uniqueItems,
minLength, maxLength, pattern, minimum, maximum, $ref (local #/...).
"""

import re

_TYPE_CHECKS = {
    "null": lambda v: v is None,
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "string": lambda v: isinstance(v, str),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def _type_name(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _resolve_ref(ref, root):
    if not ref.startswith("#"):
        raise ValueError(f"unsupported $ref: {ref}")
    node = root
    for part in ref[2:].split("/"):
        if part == "":
            continue
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[part]
    return node


def _join(path, key):
    return f"{path}.{key}" if path else key


def validate(instance, schema, root=None, path=""):
    """Return a list of error strings, each prefixed with its field path."""
    if root is None:
        root = schema
    if not isinstance(schema, dict):
        return []
    errors = []

    if "$ref" in schema:
        target = _resolve_ref(schema["$ref"], root)
        return validate(instance, target, root, path)

    where = path or "$"

    if "type" in schema:
        expected = schema["type"]
        types = expected if isinstance(expected, list) else [expected]
        if not any(_TYPE_CHECKS.get(t, lambda v: True)(instance) for t in types):
            errors.append(
                f"{where}: 类型应为 {' | '.join(types)}，实际为 {_type_name(instance)}"
            )
            return errors

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{where}: 必须等于 {schema['const']!r}，实际为 {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(
            f"{where}: 取值必须是 {schema['enum']} 之一，实际为 {instance!r}"
        )

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{where}: 长度不能小于 {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{where}: 长度不能大于 {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(
                f"{where}: {instance!r} 不匹配模式 {schema['pattern']}"
            )

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{where}: 不能小于 {schema['minimum']}（实际 {instance}）")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{where}: 不能大于 {schema['maximum']}（实际 {instance}）")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(
                f"{where}: 至少需要 {schema['minItems']} 项（实际 {len(instance)}）"
            )
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(
                f"{where}: 最多允许 {schema['maxItems']} 项（实际 {len(instance)}）"
            )
        if schema.get("uniqueItems"):
            seen = []
            for item in instance:
                if item in seen:
                    errors.append(f"{where}: 存在重复项 {item!r}")
                    break
                seen.append(item)
        if "items" in schema:
            for i, item in enumerate(instance):
                errors.extend(validate(item, schema["items"], root, f"{path}[{i}]"))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{_join(path, key)}: 缺少必需字段")
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:
                errors.extend(validate(value, props[key], root, _join(path, key)))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{_join(path, key)}: 不允许的字段")

    return errors


def validate_or_errors(instance, schema):
    """Convenience: return (ok, errors)."""
    errors = validate(instance, schema)
    return (not errors), errors
