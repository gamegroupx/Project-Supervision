"""Project file snapshot: path -> sha256 manifest (no git dependency).

Snapshot is the single source of truth for incremental checks and the
pack/release gate stamp. Sensitive files are never read, never hashed,
never reported.
"""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from .globs import Ignorer, is_ignored

# Always ignored, in addition to project.json `ignore`.
DEFAULT_IGNORES = [
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    "__pycache__",
    ".supervision",
    ".DS_Store",
    ".env*",
    "*.pem",
    "*.key",
]

# Never read into snapshot / report / LLM input (PRD §5.2, 红线 R6).
SENSITIVE_PATTERNS = [
    ".env*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials.json",
    "secrets.json",
    "secrets.*",
]


class PathEscapeError(Exception):
    pass


def effective_ignores(project_ignore):
    ordered = []
    for p in list(DEFAULT_IGNORES) + list(SENSITIVE_PATTERNS) + list(project_ignore or []):
        if p and p not in ordered:
            ordered.append(p)
    return ordered


def is_sensitive(relpath):
    return is_ignored(relpath.strip("/"), SENSITIVE_PATTERNS)


def safe_join(root, relpath):
    """Resolve relpath under root; reject traversal and symlink escapes."""
    rel = str(relpath).replace("\\", "/")
    if rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise PathEscapeError(f"路径必须是项目内相对路径：{relpath}")
    root_resolved = Path(root).resolve()
    target = (root_resolved / rel).resolve()
    try:
        target.relative_to(root_resolved)
    except ValueError:
        raise PathEscapeError(f"路径逃逸出项目根：{relpath}") from None
    return target


@dataclass
class FileEntry:
    sha256: str
    size: int


def _ignorer(ignore_patterns):
    return ignore_patterns if isinstance(ignore_patterns, Ignorer) else Ignorer(ignore_patterns)


def _iter_entries(root, ignore_patterns):
    """Single scandir pass: yields (relpath, DirEntry) for non-symlink managed files.

    Ignored directories are pruned; DirEntry.stat() results are cached by the OS
    entry object so callers can read size/mtime without extra syscalls.
    """
    root = Path(root)
    ign = _ignorer(ignore_patterns)
    stack = [(str(root), "")]
    while stack:
        dirpath, prefix = stack.pop()
        try:
            with os.scandir(dirpath) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            rel = f"{prefix}/{e.name}" if prefix else e.name
            try:
                if e.is_symlink():
                    continue
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if ign.ignored(rel, e.name, is_dir):
                continue
            if is_dir:
                stack.append((e.path, rel))
            else:
                yield rel, e


def walk_project(root, ignore_patterns):
    """Return sorted relative paths ('/'-separated) of managed files."""
    return sorted(rel for rel, _e in _iter_entries(root, ignore_patterns))


def _sha256_file(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def build_snapshot(root, ignore_patterns):
    """Walk + hash. Returns {relpath: FileEntry} and the manifest hash."""
    entries, manifest, _cache = build_snapshot_with_cache(root, ignore_patterns, None)
    return entries, manifest


def build_snapshot_with_cache(root, ignore_patterns, stat_cache=None):
    """Like build_snapshot but reuses sha256 for files whose (size, mtime_ns) are unchanged.

    Returns (entries, manifest_hash, new_stat_cache) where new_stat_cache maps
    relpath -> [size, mtime_ns, sha256] (used by watch for sub-500ms increments).
    """
    entries = {}
    new_cache = {}
    old = stat_cache or {}
    for rel, e in _iter_entries(root, ignore_patterns):
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        size, mtime = st.st_size, st.st_mtime_ns
        prev = old.get(rel)
        if prev and prev[0] == size and prev[1] == mtime:
            digest = prev[2]
        else:
            try:
                digest, size = _sha256_file(e.path)
            except OSError:
                continue
        entries[rel] = FileEntry(sha256=digest, size=size)
        new_cache[rel] = [size, mtime, digest]
    return entries, manifest_hash_of(entries), new_cache


def manifest_hash_of(entries):
    """Deterministic hash over the path -> sha256 manifest."""
    h = hashlib.sha256()
    for path in sorted(entries):
        entry = entries[path]
        digest = entry.sha256 if isinstance(entry, FileEntry) else entry
        h.update(path.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return "sha256:" + h.hexdigest()


def diff_snapshots(old, new):
    """Compare two {path: sha256} maps -> {'added': [...], 'removed': [...], 'changed': [...]}."""
    old = old or {}
    new = new or {}
    added = sorted(p for p in new if p not in old)
    removed = sorted(p for p in old if p not in new)
    changed = sorted(p for p in new if p in old and old[p] != new[p])
    return {"added": added, "removed": removed, "changed": changed}


def entries_to_hashes(entries):
    return {
        path: (e.sha256 if isinstance(e, FileEntry) else e)
        for path, e in entries.items()
    }


def quick_signature(root, ignore_patterns):
    """Cheap change-detection signature (stat only, no content hashing) for watch polling."""
    h = hashlib.sha256()
    for rel, e in _iter_entries(root, ignore_patterns):
        try:
            st = e.stat(follow_symlinks=False)
            h.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
        except OSError:
            h.update(f"{rel}\0missing\n".encode("utf-8"))
    return h.hexdigest()
