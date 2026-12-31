"""Rulepack sharing directory + provenance (integrity hash + optional HMAC signature).

A share dir (default ~/.supervision/shared, or --dir <path>) holds:
  index.json            {schema: share-index/v0, packs: [{id, version, name, description,
                         file, hash, pack_hash, verified, rule_count, shared_at, signature?, key_id?, sig_alg?}]}
  <id>-<version>.zip    deterministic export of the installed pack

`pull` verifies the zip sha256 against the index (tamper/corruption detection) and, when
the entry is signed and a signing key is available (env SUPERVISION_SIGNING_KEY or
~/.supervision/signing.key), verifies the HMAC-SHA256 signature (provenance check).
Import still runs schema validation + fixtures + script-trust confirmation.
"""

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from . import rulepack as rp
from .config import ConfigError, get_home, write_json_atomic
from .state import now_iso, read_json_lenient

SIG_ALG = "hmac-sha256"


def shared_dir(home=None, override=None):
    if override:
        return Path(override).expanduser().resolve()
    return (home or get_home()) / "shared"


def signing_key_file(home=None):
    return (home or get_home()) / "signing.key"


def load_signing_key(home=None):
    env = os.environ.get("SUPERVISION_SIGNING_KEY")
    if env and env.strip():
        return env.strip()
    p = signing_key_file(home)
    if p.is_file():
        try:
            key = p.read_text(encoding="utf-8").strip()
            return key or None
        except OSError:
            return None
    return None


def key_id(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def generate_signing_key(home=None, force=False):
    p = signing_key_file(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and not force:
        raise ConfigError(f"签名密钥已存在：{p}（--force 覆盖）")
    key = secrets.token_hex(32)
    p.write_text(key + "\n", encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p, key_id(key)


def _sig_payload(entry):
    return json.dumps(
        {"id": entry["id"], "version": entry["version"], "hash": entry["hash"]},
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")


def _sign(key, entry):
    return hmac.new(key.encode("utf-8"), _sig_payload(entry), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- share dir index


def load_share_index(directory):
    data = read_json_lenient(Path(directory) / "index.json")
    if not isinstance(data, dict) or not isinstance(data.get("packs"), list):
        return {"schema": "share-index/v0", "packs": []}
    return data


def save_share_index(directory, index):
    write_json_atomic(Path(directory) / "index.json", index)


def _zip_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def share_rulepack(pack_id, home, to_dir=None, signing_key=None):
    """Export an installed pack into the share dir and register it in index.json."""
    meta = rp.get_installed(home, pack_id)
    directory = shared_dir(home, to_dir)
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{pack_id}-{meta.get('version')}.zip"
    dest = directory / filename
    rp.export_rulepack(pack_id, home, out=dest)
    entry = {
        "id": pack_id,
        "version": meta.get("version"),
        "name": meta.get("name", pack_id),
        "description": meta.get("description", ""),
        "file": filename,
        "hash": _zip_sha256(dest),
        "pack_hash": meta.get("hash"),
        "verified": bool(meta.get("verified", False)),
        "rule_count": meta.get("rule_count", 0),
        "trusted_scripts": bool(meta.get("trusted_scripts", False)),
        "shared_at": now_iso(),
    }
    key = signing_key if signing_key is not None else load_signing_key(home)
    if key:
        entry["signature"] = _sign(key, entry)
        entry["key_id"] = key_id(key)
        entry["sig_alg"] = SIG_ALG
    index = load_share_index(directory)
    index["packs"] = [
        p
        for p in index["packs"]
        if not (isinstance(p, dict) and p.get("id") == pack_id and p.get("version") == entry["version"])
    ]
    index["packs"].append(entry)
    save_share_index(directory, index)
    return {"entry": entry, "path": str(dest), "dir": str(directory), "signed": bool(key)}


def browse_shared(home, from_dir=None):
    directory = shared_dir(home, from_dir)
    index = load_share_index(directory)
    packs = sorted(
        (p for p in index["packs"] if isinstance(p, dict)),
        key=lambda p: (str(p.get("id")), str(p.get("version"))),
    )
    return {"dir": str(directory), "packs": packs}


def _valid_entry_file(directory, filename):
    if not isinstance(filename, str) or not filename:
        return None
    rel = filename.replace("\\", "/")
    if rel.startswith("/") or ".." in rel.split("/"):
        return None
    return Path(directory) / rel


def pull_rulepack(pack_id, home, from_dir=None, trust_script=False):
    """Verify integrity (+signature when available) and import a pack from a share dir."""
    directory = shared_dir(home, from_dir)
    index = load_share_index(directory)
    matches = [p for p in index["packs"] if isinstance(p, dict) and p.get("id") == pack_id]
    if not matches:
        raise rp.PackError([f"分享目录中没有该规则包：{pack_id}（supervision rulepack browse --dir {directory}）"])
    matches.sort(key=lambda p: str(p.get("version") or ""))
    entry = matches[-1]

    zip_path = _valid_entry_file(directory, entry.get("file"))
    if zip_path is None:
        raise rp.PackError([f"分享索引中的文件路径非法：{entry.get('file')!r}"])
    if not zip_path.is_file():
        raise rp.PackError([f"分享包文件缺失：{zip_path}"])
    actual_hash = _zip_sha256(zip_path)
    if entry.get("hash") and actual_hash != entry["hash"]:
        raise rp.PackError(
            [
                f"分享包完整性校验失败（哈希不一致）：{entry.get('file')} 可能被篡改或已损坏"
                f"（索引 {entry['hash'][:12]}… ≠ 实际 {actual_hash[:12]}…）"
            ]
        )

    warnings = []
    signature_state = "unsigned"
    if entry.get("signature"):
        key = load_signing_key(home)
        if key:
            expected = _sign(key, entry)
            if not hmac.compare_digest(expected, str(entry["signature"])):
                raise rp.PackError(
                    [
                        "签名校验失败：分享条目与签名不符（来源不可信，或签名密钥 key_id 不一致："
                        f"索引 key_id={entry.get('key_id')}，本地 key_id={key_id(key)}）"
                    ]
                )
            if entry.get("key_id") and entry["key_id"] != key_id(key):
                raise rp.PackError(["签名校验失败：key_id 不一致"])
            signature_state = "verified"
        else:
            signature_state = "skipped_no_key"
            warnings.append("分享条目带签名，但本地未配置签名密钥，已跳过签名校验（supervision keygen 生成或设置 SUPERVISION_SIGNING_KEY）")
    else:
        warnings.append("分享条目未签名，仅执行完整性哈希校验")

    result = rp.import_rulepack(zip_path, home, trust_script=trust_script)
    warnings.extend(result.get("warnings", []))
    return {
        "integrity": "ok",
        "signature": signature_state,
        "entry": entry,
        "zip": str(zip_path),
        "imported": result,
        "warnings": warnings,
    }
