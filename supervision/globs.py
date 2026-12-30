"""Glob / ignore matching shared by snapshot walking, rule `when` filters and `exists`.

Semantics (documented in docs/rulepack-spec.md):
- `**/` matches zero or more directories; `**` anywhere else matches anything.
- `*` and `?` never cross `/`.
- Patterns without `/` used as *ignore* entries match any path segment
  (gitignore style: `node_modules`, `*.lock`, `.env*`).
- Rule `when.include/exclude` patterns follow plain glob semantics
  (`**/*.png` matches root-level `a.png` as well).
"""

import fnmatch
import re
from functools import lru_cache


@lru_cache(maxsize=1024)
def compile_glob(pattern):
    """Translate a glob pattern into an anchored regex string."""
    i, n = 0, len(pattern)
    out = []
    while i < n:
        c = pattern[i]
        if c == "*":
            if pattern.startswith("**/", i):
                out.append("(?:.*/)?")
                i += 3
                continue
            if pattern.startswith("**", i):
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append(r"\[")
                i += 1
            else:
                body = pattern[i + 1 : j]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("[" + body.replace("\\", "\\\\") + "]")
                i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    return "^" + "".join(out) + "$"


def glob_match(path, pattern):
    """Full-path glob match (`/` is the only separator; paths are normalized)."""
    return re.match(compile_glob(pattern), path) is not None


def match_any(path, patterns):
    return any(glob_match(path, p) for p in patterns)


def is_ignored(relpath, patterns, is_dir=False):
    """Check whether relpath is ignored by any pattern in `patterns`."""
    return Ignorer(patterns).ignored(relpath.strip("/"), None, is_dir=is_dir)


class Ignorer:
    """Compiled ignore matcher (built once, reused across a whole walk).

    Semantics identical to `is_ignored`: patterns without `/` match any path
    segment (literal segments via set lookup; wildcards via fnmatch regex);
    patterns with `/` are full-path globs. When walking top-down, checking the
    entry name is sufficient because matching ancestor dirs are pruned first.
    """

    def __init__(self, patterns):
        self.literal = set()
        self.seg_res = []
        self.path_res = []
        for raw in patterns or []:
            p = str(raw).strip()
            if not p:
                continue
            p = p.rstrip("/")
            if "/" not in p:
                if any(ch in p for ch in "*?["):
                    self.seg_res.append(re.compile(fnmatch.translate(p)))
                else:
                    self.literal.add(p)
            else:
                self.path_res.append(re.compile(compile_glob(p)))

    def ignored(self, relpath, name=None, is_dir=False):
        relpath = relpath.strip("/")
        if name is None:
            candidates = relpath.split("/")
        else:
            # walk 自顶向下、祖先命中即剪枝：只需检查当前段
            candidates = (name,)
        if self.literal and any(p in self.literal for p in candidates):
            return True
        if self.seg_res:
            for p in candidates:
                for r in self.seg_res:
                    if r.match(p):
                        return True
        for r in self.path_res:
            if r.match(relpath):
                return True
            if is_dir and r.match(relpath + "/_"):
                return True
        return False
