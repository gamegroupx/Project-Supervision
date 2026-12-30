"""png_palette: distinct color count / allowed palette convergence check (P1-6)."""

import json

from ..png import decode_png_rgb, parse_hex, to_hex
from ..snapshot import PathEscapeError, safe_join
from .base import Issue, RuleError, require_pos_int

MAX_REPORTED_EXTRA = 5


def _load_allowed(ctx, rel):
    try:
        target = safe_join(ctx.root, rel)
    except PathEscapeError as e:
        raise RuleError(str(e))
    if not target.is_file():
        raise RuleError(f"check.allowed_colors 色板文件不存在：{rel}")
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as e:
        raise RuleError(f"check.allowed_colors 读取失败：{e}")
    stripped = text.strip()
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as e:
            raise RuleError(f"色板文件 JSON 解析失败：{e}")
        if isinstance(data, dict):
            data = data.get("colors")
        if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
            raise RuleError("色板文件 JSON 必须是颜色字符串数组或 {\"colors\": [...]}")
        values = data
    else:
        values = []
        for raw_line in stripped.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("//"):
                continue
            token = line.split()[0].split(",")[0].strip()
            if token.startswith("#") and len(token) in (4, 7):
                values.append(token)
    try:
        return {parse_hex(v) for v in values}
    except ValueError as e:
        raise RuleError(f"色板文件内容非法：{e}")


def run(ctx, params, files):
    max_colors = require_pos_int(params, "max_colors")
    allowed_rel = params.get("allowed_colors")
    if allowed_rel is not None and (not isinstance(allowed_rel, str) or not allowed_rel):
        raise RuleError("check.allowed_colors 必须是非空相对路径")
    if max_colors is None and allowed_rel is None:
        raise RuleError("check 需要 max_colors 或 allowed_colors 之一")
    allowed = _load_allowed(ctx, allowed_rel) if allowed_rel else None

    issues = []
    for rel in files:
        data = ctx.read_bytes(rel)
        try:
            _w, _h, colors = decode_png_rgb(data)
        except ValueError as e:
            issues.append(Issue(file=rel, detail=f"PNG 解码失败：{e}"))
            continue
        unique = set(colors)
        problems = []
        if max_colors is not None and len(unique) > max_colors:
            problems.append(f"使用 {len(unique)} 种颜色 > 上限 {max_colors}")
        if allowed is not None:
            extra = sorted(unique - allowed)
            if extra:
                sample = "、".join(to_hex(c) for c in extra[:MAX_REPORTED_EXTRA])
                more = "…" if len(extra) > MAX_REPORTED_EXTRA else ""
                problems.append(f"存在 {len(extra)} 种色板外颜色：{sample}{more}")
        if problems:
            issues.append(Issue(file=rel, detail="；".join(problems)))
    return issues
