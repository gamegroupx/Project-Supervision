"""P1-6: png_palette / glob_count / manifest_refs / text_contains + PNG pixel decoder."""

import json
import struct
import zlib

import pytest

from supervision.checks import glob_count, manifest_refs, png_palette, text_contains
from supervision.checks.base import RuleError
from supervision.engine import make_dir_context
from supervision.png import decode_png_rgb, parse_hex, to_hex


def _chunk(tag, data):
    body = struct.pack(">I", len(data)) + tag + data
    return body + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def make_png_rows(rows, filter_type=0, raw_override=None):
    """Build an RGB 8-bit PNG from rows of (r,g,b) tuples."""
    height = len(rows)
    width = len(rows[0])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    if raw_override is not None:
        raw = raw_override
    else:
        raw = b""
        for row in rows:
            data = b"".join(bytes(px) for px in row)
            raw += bytes([filter_type]) + data
    idat = zlib.compress(raw, 9)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _run(atom, root, params, files=None):
    ctx = make_dir_context(root)
    return atom.run(ctx, params, ctx.files if files is None else files)


# ---------------------------------------------------------------- png decoder


def test_png_decode_rgb_colors_and_filters():
    rows = [[(255, 0, 0), (0, 255, 0)]]
    w, h, colors = decode_png_rgb(make_png_rows(rows))
    assert (w, h) == (2, 1)
    assert colors == [(255, 0, 0), (0, 255, 0)]

    # Sub filter: [255,0,0] + delta [0,0,0] → two red pixels
    raw_sub = b"\x01" + bytes([255, 0, 0, 0, 0, 0])
    _w, _h, colors = decode_png_rgb(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw_sub))
        + _chunk(b"IEND", b"")
    )
    assert colors == [(255, 0, 0), (255, 0, 0)]

    # Up filter: second row identical to first → green green
    raw_up = (
        b"\x00" + bytes([0, 255, 0])
        + b"\x02" + bytes([0, 0, 0])
    )
    _w, _h, colors = decode_png_rgb(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 2, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw_up))
        + _chunk(b"IEND", b"")
    )
    assert colors == [(0, 255, 0), (0, 255, 0)]

    # Paeth filter on an all-zero first row → black
    raw_paeth = b"\x04" + bytes([0, 0, 0])
    _w, _h, colors = decode_png_rgb(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw_paeth))
        + _chunk(b"IEND", b"")
    )
    assert colors == [(0, 0, 0)]


def test_png_decode_rejects_unsupported():
    with pytest.raises(ValueError):
        decode_png_rgb(b"not a png")
    # interlace = 1
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 1)
    bad = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IEND", b"")
    with pytest.raises(ValueError) as e:
        decode_png_rgb(bad)
    assert "隔行" in str(e.value)


def test_png_palette_violations(tmp_path, write_files):
    two_colors = make_png_rows([[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (255, 0, 0)]])
    write_files(
        tmp_path,
        {
            "assets/two_colors.png": two_colors,
            "assets/corrupt.png": b"junk",
            "export/palette.json": json.dumps(["#ff0000", "#00ff00"]),
            "export/palette.txt": "# palette\n#ff0000\n// comment\n#00ff00\n",
        },
    )
    issues = _run(
        png_palette, tmp_path,
        {"max_colors": 2, "allowed_colors": "export/palette.json"},
        files=["assets/two_colors.png"],
    )
    assert len(issues) == 1
    detail = issues[0].detail
    assert "3 种颜色 > 上限 2" in detail
    assert "#0000ff" in detail  # 色板外颜色

    # 纯色 + 文本色板通过
    write_files(tmp_path, {"assets/red.png": make_png_rows([[(255, 0, 0), (255, 0, 0)]])})
    assert _run(
        png_palette, tmp_path,
        {"allowed_colors": "export/palette.txt"},
        files=["assets/red.png"],
    ) == []

    # 损坏 PNG → fail issue
    issues = _run(png_palette, tmp_path, {"max_colors": 4}, files=["assets/corrupt.png"])
    assert issues and "PNG 解码失败" in issues[0].detail

    # 色板文件缺失 / 参数非法 → RuleError
    with pytest.raises(RuleError):
        _run(png_palette, tmp_path, {"allowed_colors": "export/missing.json"}, files=["assets/red.png"])
    with pytest.raises(RuleError):
        _run(png_palette, tmp_path, {"allowed_colors": "../outside.json"}, files=["assets/red.png"])
    with pytest.raises(RuleError):
        _run(png_palette, tmp_path, {}, files=["assets/red.png"])


# ---------------------------------------------------------------- glob_count


def test_glob_count_min_max(tmp_path, write_files):
    write_files(
        tmp_path,
        {"export/a.png": b"1", "export/b.png": b"2", "export/c.png": b"3", "export/readme.txt": "x"},
    )
    assert _run(glob_count, tmp_path, {"include": ["export/*.png"], "min": 3, "max": 3}) == []
    issues = _run(glob_count, tmp_path, {"include": ["export/*.png"], "max": 2})
    assert len(issues) == 1 and "超过上限 2" in issues[0].detail and issues[0].file is None
    issues = _run(glob_count, tmp_path, {"include": "export/*.png", "min": 4})
    assert len(issues) == 1 and "少于下限 4" in issues[0].detail
    with pytest.raises(RuleError):
        _run(glob_count, tmp_path, {"include": ["export/*.png"]})
    with pytest.raises(RuleError):
        _run(glob_count, tmp_path, {"include": [], "min": 1})
    with pytest.raises(RuleError):
        _run(glob_count, tmp_path, {"include": ["x"], "min": 5, "max": 2})
    with pytest.raises(RuleError):
        _run(glob_count, tmp_path, {"include": ["x"], "min": -1})


# ---------------------------------------------------------------- manifest_refs


def test_manifest_refs_existing_and_missing(tmp_path, write_files):
    manifest = {
        "sprites": ["sprites/hero.png", "sprites/missing.png"],
        "atlas": "atlas.json",
        "nested": {"icon": "sprites/hero.png"},
    }
    write_files(
        tmp_path,
        {
            "export/manifest.json": json.dumps(manifest),
            "export/sprites/hero.png": b"p",
            "export/atlas.json": "{}",
        },
    )
    issues = _run(
        manifest_refs, tmp_path,
        {"manifest": "export/manifest.json", "fields": ["sprites", "atlas", "nested.icon"], "base_dir": "export"},
    )
    assert len(issues) == 1
    assert issues[0].file == "export/manifest.json"
    assert "sprites/missing.png" in issues[0].detail

    # 全部存在 → 无 issue；支持 list 下标字段路径
    write_files(tmp_path, {"export/manifest2.json": json.dumps({"items": [{"p": "sprites/hero.png"}]})})
    assert _run(
        manifest_refs, tmp_path,
        {"manifest": "export/manifest2.json", "fields": ["items.0.p"], "base_dir": "export"},
    ) == []


def test_manifest_refs_bad_params_and_escape(tmp_path, write_files):
    write_files(
        tmp_path,
        {
            "export/manifest.json": json.dumps({"evil": "../../outside.txt", "num": 5}),
            "outside.txt": "x",
        },
    )
    issues = _run(
        manifest_refs, tmp_path,
        {"manifest": "export/manifest.json", "fields": ["evil"], "base_dir": "export"},
    )
    assert len(issues) == 1
    assert "逃逸" in issues[0].detail or "不存在" in issues[0].detail

    with pytest.raises(RuleError):
        _run(manifest_refs, tmp_path, {"manifest": "missing.json", "fields": ["a"]})
    with pytest.raises(RuleError):
        _run(manifest_refs, tmp_path, {"manifest": "export/manifest.json", "fields": ["nope"]})
    with pytest.raises(RuleError):
        _run(manifest_refs, tmp_path, {"manifest": "export/manifest.json", "fields": ["num"]})
    with pytest.raises(RuleError):
        _run(manifest_refs, tmp_path, {"manifest": "../escape.json", "fields": ["a"]})
    with pytest.raises(RuleError):
        _run(manifest_refs, tmp_path, {"manifest": "export/manifest.json", "fields": []})


# ---------------------------------------------------------------- text_contains


def test_text_contains_matches_and_min_count(tmp_path, write_files):
    write_files(
        tmp_path,
        {
            "docs/PRD.md": "# Game\n## 验收清单\n- [x] one\n## 验收清单 附录\n",
            "docs/OTHER.md": "# 无清单\n",
            "docs/missing_none.md": "nothing",
        },
    )
    issues = _run(text_contains, tmp_path, {"pattern": "## 验收清单"}, files=["docs/PRD.md"])
    assert issues == []
    issues = _run(text_contains, tmp_path, {"pattern": "## 验收清单"}, files=["docs/OTHER.md"])
    assert len(issues) == 1 and issues[0].file == "docs/OTHER.md"
    assert "命中 0 次" in issues[0].detail
    issues = _run(
        text_contains, tmp_path, {"pattern": "## 验收清单", "min_count": 3}, files=["docs/PRD.md"]
    )
    assert len(issues) == 1 and "至少需要 3 次" in issues[0].detail
    assert _run(
        text_contains, tmp_path, {"pattern": "验收清单", "min_count": 2, "flags": ""}, files=["docs/PRD.md"]
    ) == []
    assert _run(text_contains, tmp_path, {"pattern": "GAME", "flags": "i"}, files=["docs/PRD.md"]) == []
    with pytest.raises(RuleError):
        _run(text_contains, tmp_path, {"pattern": "["}, files=["docs/PRD.md"])
    with pytest.raises(RuleError):
        _run(text_contains, tmp_path, {"pattern": "x", "min_count": 0}, files=["docs/PRD.md"])
