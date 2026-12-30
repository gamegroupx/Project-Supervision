"""png_size: PNG dimension constraints via stdlib IHDR decode (no PIL)."""

from .base import Issue, RuleError, require_pos_int


def read_png_size(data):
    """Decode width/height from a PNG IHDR chunk. Raises ValueError if invalid."""
    if len(data) < 33:
        raise ValueError("文件过短，不是有效 PNG")
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG 签名不符（不是 PNG 文件）")
    length = int.from_bytes(data[8:12], "big")
    ctype = data[12:16]
    if ctype != b"IHDR" or length != 13:
        raise ValueError("首个块不是有效 IHDR")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if width == 0 or height == 0:
        raise ValueError("像素尺寸为 0")
    return width, height


def _is_pow2(n):
    return n > 0 and (n & (n - 1)) == 0


def run(ctx, params, files):
    max_w = require_pos_int(params, "max_width")
    max_h = require_pos_int(params, "max_height")
    min_w = require_pos_int(params, "min_width")
    min_h = require_pos_int(params, "min_height")
    pow2 = params.get("must_be_power_of_two", False)
    if not isinstance(pow2, bool):
        raise RuleError("check.must_be_power_of_two 必须是布尔值")
    if max_w is None and max_h is None and min_w is None and min_h is None and not pow2:
        raise RuleError("check 至少需要一个尺寸约束（max_width/max_height/min_*/must_be_power_of_two）")

    issues = []
    for rel in files:
        data = ctx.read_bytes(rel)
        try:
            width, height = read_png_size(data)
        except ValueError as e:
            issues.append(Issue(file=rel, detail=f"PNG 解码失败：{e}"))
            continue
        problems = []
        if max_w is not None and width > max_w:
            problems.append(f"宽 {width} > 上限 {max_w}")
        if max_h is not None and height > max_h:
            problems.append(f"高 {height} > 上限 {max_h}")
        if min_w is not None and width < min_w:
            problems.append(f"宽 {width} < 下限 {min_w}")
        if min_h is not None and height < min_h:
            problems.append(f"高 {height} < 下限 {min_h}")
        if pow2 and not (_is_pow2(width) and _is_pow2(height)):
            problems.append(f"{width}×{height} 不是 2 的幂")
        if problems:
            issues.append(Issue(file=rel, detail=f"{width}×{height}：" + "，".join(problems)))
    return issues
