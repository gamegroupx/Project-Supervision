#!/usr/bin/env python3
"""仓库卫生门禁：禁止把本机绝对路径 / 密钥材料 / 临时目录路径写进仓库。

用法：python scripts/check_repo_hygiene.py   （退出码 0 干净 / 1 有违规；CI 每次 PR 都会跑）
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", "build", "dist", ".ruff_cache", ".mypy_cache"}
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".gz", ".pyc", ".woff", ".woff2", ".pdf", ".mp3", ".wav"}

PATTERNS = [
    ("本机绝对路径（macOS / Linux 用户目录）", re.compile(r"/Users/[A-Za-z0-9_.-]+/")),
    ("本机绝对路径（Windows 用户目录）", re.compile(r"[A-Za-z]:\\+Users\\+", re.IGNORECASE)),
    ("系统临时目录路径（macOS temp）", re.compile("/private/var/" + "folders/")),
    ("私钥材料", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]{0,60}[A-Za-z0-9+/=]{16,}")),
    ("AWS 访问密钥", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]


def scan_text(rel, text):
    """Return human-readable hits for one file's text."""
    hits = []
    for label, rx in PATTERNS:
        m = rx.search(text)
        if m:
            line = text.count("\n", 0, m.start()) + 1
            hits.append(f"{rel}:{line}: {label}")
    return hits


def iter_files(root=ROOT):
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.suffix.lower() in BINARY_SUFFIXES:
            continue
        yield rel.as_posix(), p


def main(root=ROOT):
    hits = []
    for rel, p in iter_files(root):
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        hits.extend(scan_text(rel, text))
    if hits:
        print("仓库卫生检查未通过（请删除或脱敏后再提交）：")
        for h in hits:
            print("  -", h)
        return 1
    print("仓库卫生检查通过（未发现本机路径 / 私钥 / 云密钥）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
