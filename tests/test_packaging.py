"""Item 3 (P3): packaging invariants — bundled schema, entry point, installable layout."""

import json
from pathlib import Path

from supervision import rulepack as rp

ROOT = Path(__file__).resolve().parent.parent


def test_root_and_bundled_schema_identical():
    root_schema = ROOT / "schemas" / "rulepack.schema.json"
    bundled = ROOT / "supervision" / "schemas" / "rulepack.schema.json"
    assert root_schema.is_file() and bundled.is_file()
    assert json.loads(root_schema.read_text(encoding="utf-8")) == json.loads(bundled.read_text(encoding="utf-8"))
    assert root_schema.read_text(encoding="utf-8") == bundled.read_text(encoding="utf-8")


def test_load_schema_falls_back_to_bundled_when_root_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "SCHEMA_PATH", tmp_path / "missing" / "rulepack.schema.json")
    schema = rp.load_schema()
    assert schema["title"] == "Rulepack v0"
    assert "rules" in schema["properties"]


def test_pyproject_declares_entry_point_and_package_data():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'supervision = "supervision.cli:main"' in text
    assert 'include = ["supervision*"]' in text
    assert 'supervision = ["schemas/*.json"]' in text


def test_all_subpackages_present_for_packaging():
    # 打包用 find 指令覆盖 supervision*；确保所有子包都有 __init__.py
    for rel in ("supervision/checks/__init__.py",):
        assert (ROOT / rel).is_file(), rel
