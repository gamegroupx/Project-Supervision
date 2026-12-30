from supervision import jsonschema_mini
from supervision.globs import glob_match, is_ignored, match_any
from supervision.snapshot import effective_ignores, safe_join, PathEscapeError
import pytest


# ---------------------------------------------------------------- globs


def test_glob_doublestar_matches_root_and_nested():
    assert glob_match("a.png", "**/*.png")
    assert glob_match("assets/a.png", "**/*.png")
    assert glob_match("assets/sub/a.png", "**/*.png")


def test_glob_single_star_does_not_cross_slash():
    assert glob_match("a.png", "*.png")
    assert not glob_match("assets/a.png", "*.png")


def test_glob_dir_scoped():
    assert glob_match("legacy/a.png", "legacy/*.png")
    assert not glob_match("legacy/sub/a.png", "legacy/*.png")


def test_glob_exclude_ui_icon_pattern():
    assert glob_match("assets/ui_icon_home.png", "**/ui_icon_*.png")
    assert glob_match("ui_icon_home.png", "**/ui_icon_*.png")
    assert not glob_match("assets/item_sword.png", "**/ui_icon_*.png")


def test_glob_question_and_charclass():
    assert glob_match("a1.png", "a?.png")
    assert not glob_match("a12.png", "a?.png")
    assert glob_match("b.png", "[ab].png")
    assert match_any("x/y.ts", ["**/*.js", "**/*.ts"])


def test_ignore_segment_patterns():
    patterns = [".git", "node_modules", "*.lock", ".env*"]
    assert is_ignored("node_modules/pkg/a.js", patterns)
    assert is_ignored("web/node_modules/pkg/a.js", patterns)
    assert is_ignored("package-lock.lock", patterns)
    assert is_ignored(".env", patterns)
    assert is_ignored(".env.local", patterns)
    assert is_ignored("sub/.env.production", patterns)
    assert not is_ignored("src/env.ts", patterns)


def test_ignore_dir_pruning_and_escapes():
    patterns = ["legacy/*"]
    assert is_ignored("legacy/a.png", patterns)
    assert is_ignored("legacy", patterns, is_dir=True)
    assert not is_ignored("legacy", patterns, is_dir=False)
    assert not is_ignored("src/legacy.ts", patterns)


def test_effective_ignores_always_include_sensitive():
    eff = effective_ignores(["dist"])
    assert "dist" in eff
    for pat in (".env*", "*.pem", "*.key", ".git", "node_modules"):
        assert pat in eff


def test_safe_join_rejects_traversal(tmp_path):
    (tmp_path / "inside.txt").write_text("ok")
    assert safe_join(tmp_path, "inside.txt").exists()
    with pytest.raises(PathEscapeError):
        safe_join(tmp_path, "../outside.txt")
    with pytest.raises(PathEscapeError):
        safe_join(tmp_path, "/etc/passwd")


def test_safe_join_rejects_symlink_escape(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    root = tmp_path / "root"
    root.mkdir()
    (root / "link.txt").symlink_to(outside)
    with pytest.raises(PathEscapeError):
        safe_join(root, "link.txt")


# ---------------------------------------------------------------- jsonschema_mini


def test_jsonschema_types_and_paths():
    schema = {
        "type": "object",
        "required": ["name", "rules"],
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "rules": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["id", "severity"],
                    "properties": {
                        "id": {"type": "string", "pattern": "^[a-z0-9_.]+$"},
                        "severity": {"enum": ["block", "warn", "review"]},
                    },
                },
            },
        },
    }
    ok = {"name": "x", "rules": [{"id": "a.b", "severity": "block"}]}
    assert jsonschema_mini.validate(ok, schema) == []

    bad = {"name": "", "rules": [{"id": "BAD", "severity": "fatal"}]}
    errors = jsonschema_mini.validate(bad, schema)
    assert any(e.startswith("name:") for e in errors)
    assert any(e.startswith("rules[0].id:") for e in errors)
    assert any(e.startswith("rules[0].severity:") for e in errors)


def test_jsonschema_bool_is_not_integer():
    schema = {"type": "object", "properties": {"n": {"type": "integer", "minimum": 1}}}
    assert jsonschema_mini.validate({"n": True}, schema)
    assert jsonschema_mini.validate({"n": 0}, schema)
    assert jsonschema_mini.validate({"n": 5}, schema) == []


def test_jsonschema_missing_required_and_additional():
    schema = {
        "type": "object",
        "required": ["a"],
        "properties": {"a": {"type": "string"}},
        "additionalProperties": False,
    }
    assert jsonschema_mini.validate({}, schema) == ["a: 缺少必需字段"]
    assert jsonschema_mini.validate({"a": "x", "b": 1}, schema) == ["b: 不允许的字段"]


def test_jsonschema_maximum_items_unique_and_ref():
    schema = {
        "$defs": {"item": {"type": "integer", "maximum": 3}},
        "type": "array",
        "maxItems": 2,
        "uniqueItems": True,
        "items": {"$ref": "#/$defs/item"},
    }
    assert jsonschema_mini.validate([1, 3], schema) == []
    errors = jsonschema_mini.validate([4, 4, 1], schema)
    assert any("不能大于 3" in e for e in errors)
    assert any("最多允许 2 项" in e for e in errors)
    assert any("重复项" in e for e in errors)


def test_global_config_toml_subset(tmp_path, monkeypatch):
    from supervision.config import load_global_config

    (tmp_path / "config.toml").write_text(
        '# global\n[llm]\nprotocol = "openai"\nbase_url = "http://127.0.0.1:9/v1"\nenabled = false\n'
        "[server]\nport = 9211\nhosts = [\"127.0.0.1\"]\n",
        encoding="utf-8",
    )
    cfg = load_global_config(tmp_path)
    assert cfg["llm"]["protocol"] == "openai"
    assert cfg["llm"]["enabled"] is False
    assert cfg["server"]["port"] == 9211
    assert cfg["server"]["hosts"] == ["127.0.0.1"]
    assert load_global_config(tmp_path / "missing") == {}
