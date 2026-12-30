"""Shared types and helpers for builtin atoms."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..snapshot import PathEscapeError, safe_join


class RuleError(Exception):
    """Rule-level failure (bad params, unreadable file, path escape).

    Reported as an `error`-status finding; the rule does not pass but the
    rest of the check continues.
    """


@dataclass
class Issue:
    file: str = None
    line: int = None
    detail: str = None
    fix: str = None


@dataclass
class CheckContext:
    root: Path
    files: list
    sizes: dict
    config: object
    _bytes_cache: dict = field(default_factory=dict, repr=False)
    _trusted: set = field(default_factory=set, repr=False)

    def __post_init__(self):
        # Snapshot files were verified symlink-free & normalized during the walk.
        self._trusted = set(self.files)

    def read_bytes(self, rel):
        cached = self._bytes_cache.get(rel)
        if cached is not None:
            return cached
        if rel in self._trusted:
            target = self.root / rel
        else:
            try:
                target = safe_join(self.root, rel)
            except PathEscapeError as e:
                raise RuleError(str(e))
        try:
            data = target.read_bytes()
        except OSError as e:
            raise RuleError(f"读取文件失败：{rel}（{e.strerror or e}）")
        if len(data) <= 1024 * 1024:
            self._bytes_cache[rel] = data
        return data

    def read_text(self, rel):
        data = self.read_bytes(rel)
        if b"\0" in data[:8192]:
            return None
        return data.decode("utf-8", errors="replace")


_FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL, "x": re.VERBOSE}


def compile_rule_regex(pattern, flags=""):
    if not isinstance(pattern, str) or not pattern:
        raise RuleError("check.pattern 必须是非空正则字符串")
    if not isinstance(flags, str):
        raise RuleError("check.flags 必须是字符串（如 \"i\"、\"im\"）")
    bits = 0
    for ch in flags:
        if ch not in _FLAGS:
            raise RuleError(f"check.flags 含不支持的标志：{ch!r}（支持 i/m/s/x）")
        bits |= _FLAGS[ch]
    try:
        return re.compile(pattern, bits)
    except re.error as e:
        raise RuleError(f"check.pattern 正则无效（{pattern}）：{e}")


def require_pos_int(params, key, required=False, default=None):
    if key not in params:
        if required:
            raise RuleError(f"check.{key} 必须为正整数（缺失）")
        return default
    value = params[key]
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise RuleError(f"check.{key} 必须为正整数，实际为 {value!r}")
    return value


def require_number(params, key, required=False, default=None):
    if key not in params:
        if required:
            raise RuleError(f"check.{key} 必须为数字（缺失）")
        return default
    value = params[key]
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        raise RuleError(f"check.{key} 必须为正数，实际为 {value!r}")
    return value
