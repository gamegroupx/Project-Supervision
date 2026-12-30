import json

import pytest

from supervision.checks import (
    asset_refs,
    exists,
    file_size,
    forbidden_regex,
    json_schema,
    naming,
    png_size,
)
from supervision.checks.base import RuleError
from supervision.engine import make_dir_context, select_files


def _run(atom, root, params, files=None):
    ctx = make_dir_context(root)
    return atom.run(ctx, params, ctx.files if files is None else files)


# ---------------------------------------------------------------- naming


def test_naming_fullmatch_snake_case(project_root, write_files):
    write_files(
        project_root,
        {"assets/item_sword.png": b"x", "assets/BadName.png": b"x", "assets/sub/ok_name.png": b"x"},
    )
    issues = _run(naming, project_root, {"pattern": "^[a-z0-9_]+$"})
    assert [i.file for i in issues] == ["assets/BadName.png"]
    assert "BadName" in issues[0].detail


def test_naming_strip_ext_false_checks_extension(project_root, write_files):
    write_files(project_root, {"assets/item_sword.PNG": b"x"})
    assert _run(naming, project_root, {"pattern": "^[a-z0-9_]+$"}) == []
    issues = _run(naming, project_root, {"pattern": "^[a-z0-9_]+$", "strip_ext": False})
    assert len(issues) == 1


def test_naming_bad_params(project_root, write_files):
    write_files(project_root, {"a.png": b"x"})
    with pytest.raises(RuleError):
        _run(naming, project_root, {})
    with pytest.raises(RuleError):
        _run(naming, project_root, {"pattern": "["})


# ---------------------------------------------------------------- forbidden_regex


def test_forbidden_regex_line_numbers_and_snippet(project_root, write_files):
    write_files(
        project_root,
        {
            "src/a.ts": "line1\nconsole.log(1);\nline3\nconsole.log(2);\n",
        },
    )
    issues = _run(forbidden_regex, project_root, {"pattern": r"console\.log\("})
    assert [i.line for i in issues] == [2, 4]
    assert "console.log(1)" in issues[0].detail


def test_forbidden_regex_flags_and_max_lines(project_root, write_files):
    write_files(project_root, {"src/a.ts": "CONSOLE.LOG(1)\nconsole.log(2)\nconsole.log(3)\n"})
    assert len(_run(forbidden_regex, project_root, {"pattern": r"console\.log", "flags": "i"})) == 3
    issues = _run(forbidden_regex, project_root, {"pattern": r"console\.log", "flags": "i", "max_lines": 1})
    assert issues[0].line == 1
    assert any("已截断" in (i.detail or "") for i in issues)


def test_forbidden_regex_skips_binary_and_bad_params(project_root, write_files):
    write_files(project_root, {"bin.dat": b"\x00\x01console.log(\x00", "src/a.ts": "console.log(1)\n"})
    issues = _run(forbidden_regex, project_root, {"pattern": r"console\.log\("})
    assert [i.file for i in issues] == ["src/a.ts"]
    with pytest.raises(RuleError):
        _run(forbidden_regex, project_root, {"pattern": "("})
    with pytest.raises(RuleError):
        _run(forbidden_regex, project_root, {"pattern": "x", "flags": "z"})
    with pytest.raises(RuleError):
        _run(forbidden_regex, project_root, {"pattern": "x", "max_lines": 0})


# ---------------------------------------------------------------- exists


def test_exists_literal_dir_and_glob(project_root, write_files):
    write_files(project_root, {"docs/PRD.md": "# prd", "assets/a.png": b"x"})
    assert _run(exists, project_root, {"paths": ["docs/PRD.md", "assets", "**/*.png"]}) == []
    issues = _run(exists, project_root, {"paths": ["docs/MISSING.md", "**/*.jpg"]})
    assert [i.file for i in issues] == ["docs/MISSING.md", "**/*.jpg"]


def test_exists_rejects_path_escape(project_root, write_files):
    write_files(project_root, {"docs/PRD.md": "x"})
    with pytest.raises(RuleError):
        _run(exists, project_root, {"paths": ["../outside.md"]})
    with pytest.raises(RuleError):
        _run(exists, project_root, {"paths": []})


# ---------------------------------------------------------------- file_size


def test_file_size_bytes_and_kb(project_root, write_files):
    write_files(project_root, {"a.bin": b"x" * 100, "b.bin": b"x" * 101})
    assert [i.file for i in _run(file_size, project_root, {"max_bytes": 100})] == ["b.bin"]
    write_files(project_root, {"c.bin": b"x" * 2048})
    issues = _run(file_size, project_root, {"max_kb": 1})
    assert [i.file for i in issues] == ["c.bin"]
    assert "2.0 KB" in issues[0].detail


def test_file_size_bad_params(project_root, write_files):
    write_files(project_root, {"a.bin": b"x"})
    with pytest.raises(RuleError):
        _run(file_size, project_root, {})
    with pytest.raises(RuleError):
        _run(file_size, project_root, {"max_kb": 0})
    with pytest.raises(RuleError):
        _run(file_size, project_root, {"max_bytes": True})


# ---------------------------------------------------------------- png_size


def test_png_size_decodes_ihdr(project_root, write_files, png_bytes):
    write_files(
        project_root,
        {
            "ok.png": png_bytes(64, 32),
            "big.png": png_bytes(1024, 1024),
            "small.png": png_bytes(8, 8),
            "odd.png": png_bytes(100, 64),
        },
    )
    issues = _run(png_size, project_root, {"max_width": 512, "max_height": 512})
    assert [i.file for i in issues] == ["big.png"]
    assert "1024×1024" in issues[0].detail

    issues = _run(png_size, project_root, {"min_width": 16, "min_height": 16})
    assert [i.file for i in issues] == ["small.png"]

    issues = _run(png_size, project_root, {"must_be_power_of_two": True})
    assert sorted(i.file for i in issues) == ["odd.png"]


def test_png_size_corrupt_file_and_seen_as_issue(project_root, write_files):
    write_files(project_root, {"notpng.png": b"hello world", "trunc.png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 10})
    issues = _run(png_size, project_root, {"max_width": 512})
    assert sorted(i.file for i in issues) == ["notpng.png", "trunc.png"]
    assert all("PNG 解码失败" in i.detail for i in issues)


def test_png_size_needs_a_constraint(project_root, write_files, png_bytes):
    write_files(project_root, {"a.png": png_bytes(8, 8)})
    with pytest.raises(RuleError):
        _run(png_size, project_root, {})
    with pytest.raises(RuleError):
        _run(png_size, project_root, {"max_width": -1})


# ---------------------------------------------------------------- asset_refs


def test_asset_refs_finds_missing_keys_with_lines(project_root, write_files, png_bytes):
    write_files(
        project_root,
        {
            "assets/item_sword.png": png_bytes(8, 8),
            "assets/ui/icon_coin.png": png_bytes(8, 8),
            "src/main.ts": "load('item_sword')\nload('icon_coin')\nload('ui/icon_coin')\nload('ghost')\nload('ghost')\n",
        },
    )
    params = {
        "code_globs": ["src/**/*.ts"],
        "asset_dir": "assets",
        "ref_regex": r"load\('([a-z_/-]+)'\)",
    }
    issues = _run(asset_refs, project_root, params)
    assert [(i.file, i.line) for i in issues] == [("src/main.ts", 4)]
    assert "ghost" in issues[0].detail


def test_asset_refs_default_regex_and_empty_asset_dir(project_root, write_files):
    write_files(project_root, {"src/a.ts": 'const k = "item_sword"; const plain = "hello";\n'})
    params = {"code_globs": ["src/**/*.ts"], "asset_dir": "assets"}
    issues = _run(asset_refs, project_root, params)
    assert len(issues) == 1
    assert "item_sword" in issues[0].detail
    assert "hello" not in issues[0].detail


def test_asset_refs_bad_params(project_root, write_files):
    write_files(project_root, {"src/a.ts": "x"})
    with pytest.raises(RuleError):
        _run(asset_refs, project_root, {"code_globs": [], "asset_dir": "assets"})
    with pytest.raises(RuleError):
        _run(asset_refs, project_root, {"code_globs": ["**/*.ts"], "asset_dir": ""})
    with pytest.raises(RuleError):
        _run(asset_refs, project_root, {"code_globs": ["**/*.ts"], "asset_dir": "assets", "ref_regex": "no-group"})


# ---------------------------------------------------------------- json_schema


SCHEMA = {
    "type": "object",
    "required": ["id", "level"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "level": {"type": "integer", "minimum": 1, "maximum": 100},
        "kind": {"enum": ["weapon", "armor"]},
    },
}


def test_json_schema_validates_fields(project_root, write_files):
    write_files(
        project_root,
        {
            "data/ok.json": json.dumps({"id": "sword", "level": 5, "kind": "weapon"}),
            "data/bad.json": json.dumps({"id": "", "level": 999, "kind": "food"}),
            "data/broken.json": "{not json",
        },
    )
    ctx = make_dir_context(project_root)
    files = ["data/ok.json", "data/bad.json", "data/broken.json"]
    issues = json_schema.run(ctx, {"schema": SCHEMA}, files)
    bad = [i for i in issues if i.file == "data/bad.json"]
    assert len(bad) == 3
    assert any("id" in i.detail for i in bad)
    assert any("level" in i.detail for i in bad)
    assert any("kind" in i.detail for i in bad)
    broken = [i for i in issues if i.file == "data/broken.json"]
    assert len(broken) == 1 and broken[0].line == 1
    assert not [i for i in issues if i.file == "data/ok.json"]


def test_json_schema_file_param(project_root, write_files):
    write_files(
        project_root,
        {"schema.json": json.dumps(SCHEMA), "data/ok.json": json.dumps({"id": "a", "level": 1})},
    )
    ctx = make_dir_context(project_root)
    assert json_schema.run(ctx, {"schema_file": "schema.json"}, ["data/ok.json"]) == []


def test_json_schema_bad_params(project_root, write_files):
    write_files(project_root, {"data/a.json": "{}", "schema.json": json.dumps(SCHEMA)})
    ctx = make_dir_context(project_root)
    with pytest.raises(RuleError):
        json_schema.run(ctx, {}, ["data/a.json"])
    with pytest.raises(RuleError):
        json_schema.run(ctx, {"schema": SCHEMA, "schema_file": "schema.json"}, ["data/a.json"])
    with pytest.raises(RuleError):
        json_schema.run(ctx, {"schema_file": "missing.json"}, ["data/a.json"])
    with pytest.raises(RuleError):
        json_schema.run(ctx, {"schema_file": "../escape.json"}, ["data/a.json"])


# ---------------------------------------------------------------- when / select_files


def test_select_files_respects_include_exclude_targets(project_root, write_files, png_bytes):
    write_files(
        project_root,
        {
            "assets/a.png": png_bytes(8, 8),
            "assets/ui_icon_x.png": png_bytes(8, 8),
            "docs/PRD.md": "# prd",
            "src/a.ts": "x",
        },
    )
    ctx = make_dir_context(project_root)
    rule = {"when": {"include": ["**/*.png"], "exclude": ["**/ui_icon_*.png"]}}
    assert select_files(ctx, rule) == ["assets/a.png"]

    rule = {"when": {"targets": ["prd"]}}
    assert select_files(ctx, rule) == ["docs/PRD.md"]

    rule = {"when": {"include": ["**/*"], "targets": ["code"]}}
    assert select_files(ctx, rule) == ["src/a.ts"]

    rule = {}
    assert select_files(ctx, rule) == sorted(ctx.files)
