"""asset_refs: asset keys referenced in code must exist under asset_dir."""

from ..globs import glob_match
from .base import Issue, RuleError, compile_rule_regex

# Default: quoted lowercase keys that look like asset keys (contain `_` or `/`).
# Providing an explicit ref_regex with one capture group is recommended.
DEFAULT_REF_REGEX = r"""['"]([a-z0-9_./]*[_/][a-z0-9_./]*)['"]"""


def _keys_of(rel):
    keys = {rel}
    if "." in rel.rsplit("/", 1)[-1]:
        keys.add(rel.rsplit(".", 1)[0])
    base = rel.rsplit("/", 1)[-1]
    if "." in base:
        keys.add(base.rsplit(".", 1)[0])
    keys.add(base)
    return keys


def run(ctx, params, files):
    code_globs = params.get("code_globs")
    if not isinstance(code_globs, list) or not code_globs or not all(isinstance(g, str) and g for g in code_globs):
        raise RuleError("check.code_globs 必须是非空 glob 列表")
    asset_dir = params.get("asset_dir")
    if not isinstance(asset_dir, str) or not asset_dir.strip("/"):
        raise RuleError("check.asset_dir 必须是非空相对目录")
    asset_dir = asset_dir.strip("/")
    ref_regex = params.get("ref_regex", DEFAULT_REF_REGEX)
    regex = compile_rule_regex(ref_regex)
    if regex.groups == 0:
        raise RuleError("check.ref_regex 必须包含一个捕获组（素材 key）")

    asset_prefix = asset_dir + "/"
    asset_keys = set()
    for rel in ctx.files:
        if rel.startswith(asset_prefix):
            sub = rel[len(asset_prefix):]
            asset_keys.update(_keys_of(sub))
            asset_keys.update(_keys_of(rel))

    code_files = [f for f in ctx.files if any(glob_match(f, g) for g in code_globs)]

    issues = []
    for rel in code_files:
        text = ctx.read_text(rel)
        if text is None:
            continue
        seen = set()
        for idx, line in enumerate(text.splitlines(), start=1):
            for m in regex.finditer(line):
                key = m.group(1)
                if not key or key in seen:
                    continue
                seen.add(key)
                key_norm = key.lstrip("./") if key.startswith("./") else key.lstrip("/")
                if key_norm not in asset_keys and key not in asset_keys:
                    issues.append(
                        Issue(
                            file=rel,
                            line=idx,
                            detail=f"第 {idx} 行引用的 `{key}` 不存在",
                        )
                    )
    return issues
