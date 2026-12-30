import json
import os
import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervision.cli import main  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Isolated SUPERVISION_HOME per test."""
    h = tmp_path / "sup-home"
    monkeypatch.setenv("SUPERVISION_HOME", str(h))
    # 写操作审批默认开启；存量测试不逐个走面板确认（专测见 tests/test_approvals.py，会显式打开）
    monkeypatch.setenv("SUPERVISION_APPROVALS", "off")
    return h


@pytest.fixture
def run_cli(home, capsys):
    """Invoke the CLI in-process; returns (exit_code, stdout, stderr)."""

    def _run(*args):
        code = main([str(a) for a in args])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return _run


def make_png_bytes(width, height, rgb=(80, 140, 220)):
    def chunk(tag, data):
        body = struct.pack(">I", len(data)) + tag + data
        return body + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = (b"\x00" + bytes(rgb) * width) * height
    idat = zlib.compress(raw, 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture
def png_bytes():
    return make_png_bytes


@pytest.fixture
def write_files():
    def _write(base, files):
        base = Path(base)
        for rel, content in files.items():
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding="utf-8")
        return base

    return _write


@pytest.fixture
def write_pack(write_files):
    """Create a rulepack directory from a manifest dict + extra files."""

    def _make(base, manifest, files=None):
        base = Path(base)
        base.mkdir(parents=True, exist_ok=True)
        (base / "rulepack.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if files:
            write_files(base, files)
        return base

    return _make


@pytest.fixture
def examples_dir():
    return ROOT / "examples"


@pytest.fixture
def project_root(tmp_path):
    return tmp_path / "game"
