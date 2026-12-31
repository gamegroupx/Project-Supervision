"""Per-project platform state: state.json, stamp.json, reports, waivers.

All state lives under ~/.supervision/projects/<id>/ (never inside the project
directory). Corrupted state files are backed up and rebuilt/degraded.
"""

import contextlib
import datetime
import json
import os
import secrets
import time
from pathlib import Path

from .config import ConfigError, project_state_dir, reports_dir, write_json_atomic


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_str():
    return datetime.date.today().isoformat()


def read_json_lenient(path):
    """Read JSON; on corruption rename to *.corrupt-<ts> and return None."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        backup = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
        try:
            path.replace(backup)
        except OSError:
            pass
        return None


# ---------------------------------------------------------------- cross-process project lock


@contextlib.contextmanager
def project_lock(home, project_id, timeout=30.0):
    """Exclusive cross-process lock per project (flock on POSIX, msvcrt on Windows).

    Serializes check / gate writers across CLI, watch and serve processes.
    """
    path = project_state_dir(home, project_id) / ".lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+")
    deadline = time.monotonic() + timeout
    locked = False
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise ConfigError(
                        f"项目 {project_id} 正在被另一个检查占用（等待锁超时 {timeout:g}s），请稍后重试"
                    )
                time.sleep(0.05)
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


# ---------------------------------------------------------------- persisted snapshot stat cache


def filecache_file(home, project_id):
    return project_state_dir(home, project_id) / "filecache.json"


def load_filecache(home, project_id):
    """Return {relpath: [size, mtime_ns, sha256]} or None."""
    data = read_json_lenient(filecache_file(home, project_id))
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return None
    out = {}
    for k, v in data["files"].items():
        if isinstance(v, list) and len(v) == 3:
            out[k] = v
    return out or None


def save_filecache(home, project_id, cache):
    write_json_atomic(
        filecache_file(home, project_id), {"schema": "filecache/v0", "files": cache}
    )


_RULE_STATUSES = ("pass", "fail", "error", "skipped")


def rulecache_file(home, project_id, lane=None):
    return lane_dir(home, project_id, lane) / "rulecache.json"


def load_rulecache(home, project_id, lane=None):
    """Per-rule result cache persisted across processes (unchanged rules are reused, not re-run)."""
    data = read_json_lenient(rulecache_file(home, project_id, lane))
    if not isinstance(data, dict) or not isinstance(data.get("rules"), dict):
        return None
    rules = {}
    for key, entry in data["rules"].items():
        if (
            isinstance(key, str)
            and isinstance(entry, dict)
            and isinstance(entry.get("sig"), str)
            and entry.get("status") in _RULE_STATUSES
            and isinstance(entry.get("findings"), list)
        ):
            rules[key] = entry
    return rules or None


def save_rulecache(home, project_id, lane, cache):
    try:
        write_json_atomic(
            rulecache_file(home, project_id, lane),
            {"schema": "rulecache/v0", "rules": cache or {}},
        )
    except OSError:
        pass


def archive_lane(home, project_id, lane):
    """把已解绑通道的状态/报告移到 lanes-archive/ —— 避免旧 findings 继续显示在页面上。"""
    import shutil

    base = project_state_dir(home, project_id)
    arch_root = base / "lanes-archive"
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
    if not lane or lane == "default":
        files = [base / n for n in ("state.json", "stamp.json", "rulecache.json", "checklog.json")]
        rep = base / "reports"
        if not any(p.exists() for p in files) and not (rep.is_dir() and any(rep.iterdir())):
            return False
        arch = arch_root / f"default-{ts}"
        n = 1
        while arch.exists():
            n += 1
            arch = arch_root / f"default-{ts}-{n}"
        arch.mkdir(parents=True, exist_ok=True)
        for p in files:
            if p.exists():
                shutil.move(str(p), str(arch / p.name))
        if rep.is_dir():
            shutil.move(str(rep), str(arch / "reports"))
        return True
    src = base / "lanes" / lane
    if not src.is_dir():
        return False
    arch_root.mkdir(parents=True, exist_ok=True)
    dst = arch_root / f"{lane}-{ts}"
    n = 1
    while dst.exists():
        n += 1
        dst = arch_root / f"{lane}-{ts}-{n}"
    shutil.move(str(src), str(dst))
    return True


def prune_reports(home, project_id, keep, lane=None):
    """Keep only the newest `keep` reports (json + md). Returns removed count."""
    if not keep or keep <= 0:
        return 0
    files = list_reports(home, project_id, lane=lane)
    if len(files) <= keep:
        return 0
    removed = 0
    for p in files[: len(files) - keep]:
        try:
            p.unlink()
            md = p.with_suffix(".md")
            if md.exists():
                md.unlink()
            removed += 1
        except OSError:
            pass
    return removed


# ---------------------------------------------------------------- lanes


def discover_lanes(home, project_id):
    """Lanes that have state or reports: default first, then strategy lanes sorted."""
    base = project_state_dir(home, project_id)
    ids = []
    if (base / "state.json").exists():
        ids.append("default")
    lanes_root = base / "lanes"
    if lanes_root.is_dir():
        for d in sorted(p for p in lanes_root.iterdir() if p.is_dir()):
            if (d / "state.json").exists() or (d / "reports").is_dir():
                ids.append(d.name)
    return ids


# ---------------------------------------------------------------- state.json


def lane_dir(home, project_id, lane=None):
    """Per-lane state directory: root for default lane, lanes/<lane>/ for strategies."""
    base = project_state_dir(home, project_id)
    if not lane or lane == "default":
        return base
    return base / "lanes" / lane


def state_file(home, project_id, lane=None):
    return lane_dir(home, project_id, lane) / "state.json"


def load_state(home, project_id, lane=None):
    data = read_json_lenient(state_file(home, project_id, lane))
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("snapshot", {}), dict):
        return None
    return data


def save_state(home, project_id, manifest_hash, snapshot, status, report_rel, lane=None):
    state = {
        "schema": "state/v0",
        "project": project_id,
        "manifest_hash": manifest_hash,
        "snapshot": snapshot,
        "updated_at": now_iso(),
        "status": status,
        "last_report": report_rel,
    }
    if lane and lane != "default":
        state["lane"] = lane
    write_json_atomic(state_file(home, project_id, lane), state)
    return state


def autocheck_file(home, project_id):
    return project_state_dir(home, project_id) / "autocheck.json"


def load_autocheck(home, project_id):
    data = read_json_lenient(autocheck_file(home, project_id))
    return data if isinstance(data, dict) else None


def save_autocheck(home, project_id, quick_sig, trigger="check"):
    """Remember the stat signature seen at check time, so 'changed since last check' is cheap."""
    data = {
        "schema": "autocheck/v0",
        "quick_sig": quick_sig,
        "checked_at": now_iso(),
        "trigger": trigger,
    }
    try:
        write_json_atomic(autocheck_file(home, project_id), data)
    except OSError:
        pass
    return data


# ---------------------------------------------------------------- stamp.json


def stamp_file(home, project_id, lane=None):
    return lane_dir(home, project_id, lane) / "stamp.json"


def load_stamp(home, project_id, lane=None):
    data = read_json_lenient(stamp_file(home, project_id, lane))
    if not isinstance(data, dict) or "manifest_hash" not in data:
        return None
    return data


def save_stamp(home, project_id, manifest_hash, rulepacks, status="green", snapshot=None, stage=None, lane=None):
    stamp = {
        "project": project_id,
        "manifest_hash": manifest_hash,
        "passed_at": now_iso(),
        "rulepacks": rulepacks,
        "status": status,
    }
    if snapshot is not None:
        stamp["snapshot"] = snapshot
    if stage is not None:
        stamp["stage"] = stage
    if lane and lane != "default":
        stamp["lane"] = lane
    write_json_atomic(stamp_file(home, project_id, lane), stamp)
    return stamp


def clear_stamp(home, project_id, lane=None):
    path = stamp_file(home, project_id, lane)
    if path.exists():
        path.unlink()
        return True
    return False


# ---------------------------------------------------------------- waivers


def load_waivers(home, project_id, project_waivers=None):
    """Merge waivers from project.json and ~/.supervision/projects/<id>/waivers.json."""
    merged = []
    for w in project_waivers or []:
        if isinstance(w, dict):
            merged.append((w, "project.json"))
    extra = read_json_lenient(project_state_dir(home, project_id) / "waivers.json")
    if isinstance(extra, dict):
        extra = extra.get("waivers", [])
    if isinstance(extra, list):
        for w in extra:
            if isinstance(w, dict):
                merged.append((w, "waivers.json"))
    return merged


def waiver_status(waiver, today=None):
    """Return (status, days): status in active/expired/invalid; days = remaining or overdue (None = 长期有效)."""
    today = today or datetime.date.today()
    rule = str(waiver.get("rule") or "").strip()
    glob = str(waiver.get("glob") or "").strip()
    reason = str(waiver.get("reason") or "").strip()
    expires = str(waiver.get("expires") or "").strip()
    if not rule or not glob or not reason:
        return "invalid", None
    if not expires:
        return "active", None  # 长期有效（直到手动恢复）
    try:
        exp = datetime.date.fromisoformat(expires)
    except ValueError:
        return "invalid", None
    delta = (exp - today).days
    if delta >= 0:
        return "active", delta
    return "expired", -delta


def waiver_is_active(waiver, today=None):
    """Active = has rule + glob + non-empty reason and not expired."""
    status, _days = waiver_status(waiver, today)
    return status == "active"


def save_project_waivers(home, project_id, waivers):
    path = project_state_dir(home, project_id) / "waivers.json"
    payload = {"schema": "waivers/v0", "waivers": list(waivers)}
    write_json_atomic(path, payload)
    return path


def load_project_waivers_file(home, project_id):
    """Return (waivers_list, existed) from ~/.supervision/projects/<id>/waivers.json."""
    path = project_state_dir(home, project_id) / "waivers.json"
    data = read_json_lenient(path)
    if isinstance(data, dict):
        data = data.get("waivers", [])
    if isinstance(data, list):
        return [w for w in data if isinstance(w, dict)], True
    return [], False


def add_waiver(home, project_id, rule, glob, reason, expires, owner=""):
    """Validate + persist a waiver into ~/.supervision/projects/<id>/waivers.json.

    Replaces an existing waiver with the same (rule, glob). `expires` optional ("" = 长期有效)；
    `reason` 留空时记为「手动忽略」。Raises ValueError on bad inputs/date.
    """
    import datetime

    rule = (rule or "").strip()
    glob = (glob or "").strip()
    reason = (reason or "").strip() or "手动忽略"
    expires = (expires or "").strip()
    if not rule or not glob:
        raise ValueError("rule / glob 不能为空")
    if expires:
        try:
            datetime.date.fromisoformat(expires)
        except ValueError:
            raise ValueError("expires 必须是 YYYY-MM-DD") from None
    waiver = {
        "rule": rule,
        "glob": glob,
        "reason": reason,
        "owner": (owner or "").strip(),
        "expires": expires,
    }
    waivers, _ = load_project_waivers_file(home, project_id)
    waivers = [w for w in waivers if not (w.get("rule") == rule and w.get("glob") == glob)]
    waivers.append(waiver)
    save_project_waivers(home, project_id, waivers)
    journal_append(
        home,
        project_id,
        "waive",
        f"豁免：{rule} @ {glob}（{'到期 ' + expires if expires else '长期有效'}）",
        owner=(owner or "").strip() or None,
        expires=expires or None,
    )
    return waiver


def remove_waiver(home, project_id, rule, glob):
    """Remove a waiver from waivers.json (same rule+glob); returns True if removed."""
    rule = (rule or "").strip()
    glob = (glob or "**/*").strip() or "**/*"
    waivers, _ = load_project_waivers_file(home, project_id)
    keep = [
        w for w in waivers
        if not ((str(w.get("rule") or "").strip() == rule) and ((str(w.get("glob") or "**/*").strip() or "**/*") == glob))
    ]
    if len(keep) == len(waivers):
        return False
    save_project_waivers(home, project_id, keep)
    journal_append(home, project_id, "waive", f"恢复检查（取消豁免）：{rule} @ {glob}")
    return True


def merged_waiver_rows(home, project_id, project_waivers=None):
    """Merged waiver ledger rows with computed status/days (for CLI, GUI, API)."""
    rows = []
    for w, src in load_waivers(home, project_id, project_waivers):
        status, days = waiver_status(w)
        rows.append(
            {
                "rule": w.get("rule"),
                "glob": w.get("glob"),
                "reason": w.get("reason"),
                "owner": w.get("owner"),
                "expires": w.get("expires"),
                "source": src,
                "status": status,
                "days": days,
            }
        )
    return rows


# ---------------------------------------------------------------- mutes（删除的检查项：不再显示）


def mutes_file(home, project_id):
    return project_state_dir(home, project_id) / "mutes.json"


def load_mutes(home, project_id):
    data = read_json_lenient(mutes_file(home, project_id))
    if isinstance(data, dict):
        data = data.get("mutes", [])
    if isinstance(data, list):
        return [m for m in data if isinstance(m, dict)]
    return []


def save_mutes(home, project_id, mutes):
    write_json_atomic(mutes_file(home, project_id), {"schema": "mutes/v0", "mutes": list(mutes)})


def add_mute(home, project_id, rule, glob="**/*"):
    """彻底隐藏这条检查项（不修代码、不改规则；可在记录里恢复）。"""
    rule = (rule or "").strip()
    glob = (glob or "**/*").strip() or "**/*"
    if not rule:
        raise ValueError("rule 不能为空")
    mutes = load_mutes(home, project_id)
    mutes = [m for m in mutes if not (str(m.get("rule") or "") == rule and (str(m.get("glob") or "**/*") or "**/*") == glob)]
    entry = {"rule": rule, "glob": glob, "created_at": now_iso()}
    mutes.append(entry)
    save_mutes(home, project_id, mutes)
    journal_append(home, project_id, "mute", f"删除检查项（不再显示）：{rule} @ {glob}")
    return entry


def remove_mute(home, project_id, rule, glob="**/*"):
    rule = (rule or "").strip()
    glob = (glob or "**/*").strip() or "**/*"
    mutes = load_mutes(home, project_id)
    keep = [m for m in mutes if not (str(m.get("rule") or "") == rule and (str(m.get("glob") or "**/*") or "**/*") == glob)]
    if len(keep) == len(mutes):
        return False
    save_mutes(home, project_id, keep)
    journal_append(home, project_id, "mute", f"恢复已删除的检查项：{rule} @ {glob}")
    return True


# ---------------------------------------------------------------- nudges（看板督促 AI 修复）


def nudges_file(home, project_id):
    return project_state_dir(home, project_id) / "nudges.json"


def load_nudges(home, project_id):
    data = read_json_lenient(nudges_file(home, project_id))
    if isinstance(data, dict):
        data = data.get("nudges", [])
    if isinstance(data, list):
        return [n for n in data if isinstance(n, dict)]
    return []


def save_nudges(home, project_id, nudges):
    write_json_atomic(nudges_file(home, project_id), {"schema": "nudges/v0", "nudges": list(nudges)})


def pending_nudges(home, project_id):
    return [n for n in load_nudges(home, project_id) if n.get("status") == "pending"]


def add_nudge(home, project_id, rule, file=None, glob=None, message="", fix=""):
    """用户在看板点「督促 AI 修复」：登记一条待办，AI 下次 status/check 或钩子触发时必须处理。"""
    rule = (rule or "").strip()
    if not rule:
        raise ValueError("rule 不能为空")
    file_v = (file or "").strip() or None
    glob_v = (glob or "").strip() or (file_v or "**/*")
    nudges = load_nudges(home, project_id)
    # 同一 (rule, file, glob) 已有待督促 → 复用并刷新（不重复堆叠）
    for n in nudges:
        if (
            n.get("status") == "pending"
            and n.get("rule") == rule
            and (n.get("file") or None) == file_v
            and (n.get("glob") or "**/*") == glob_v
        ):
            n["created_at"] = now_iso()
            n["message"] = str(message or n.get("message") or "")[:500]
            n["fix"] = str(fix or n.get("fix") or "")[:500]
            save_nudges(home, project_id, nudges)
            return n
    entry = {
        "id": "ndg_" + secrets.token_hex(6),
        "rule": rule,
        "file": file_v,
        "glob": glob_v,
        "message": str(message or "")[:500],
        "fix": str(fix or "")[:500],
        "status": "pending",
        "created_at": now_iso(),
    }
    nudges.append(entry)
    save_nudges(home, project_id, nudges)
    journal_append(home, project_id, "nudge", f"督促 AI 修复：{rule} @ {file_v or glob_v}")
    return entry


def reconcile_nudges(home, project_id, findings):
    """检查跑完后：对应 finding 已消失的 pending 督促项自动标记为已修复。"""
    all_n = load_nudges(home, project_id)
    active = [
        (str(f.get("rule_id") or ""), f.get("file"))
        for f in (findings or [])
        if f.get("status") == "fail" and not f.get("advisory")
    ]
    changed = False
    resolved = []
    for n in all_n:
        if n.get("status") != "pending":
            continue
        want_file = n.get("file")
        still = any(rid == n.get("rule") and (not want_file or want_file == fdir) for rid, fdir in active)
        if not still:
            n["status"] = "resolved"
            n["resolved_at"] = now_iso()
            resolved.append(n)
            changed = True
    if changed:
        save_nudges(home, project_id, all_n)
        for n in resolved:
            journal_append(home, project_id, "nudge", f"督促项已修复：{n.get('rule')} @ {n.get('file') or n.get('glob')}")
    return resolved


# ---------------------------------------------------------------- signoffs (review 签核)


def signoffs_file(home, project_id):
    return project_state_dir(home, project_id) / "signoffs.json"


def load_signoffs(home, project_id):
    data = read_json_lenient(signoffs_file(home, project_id))
    if isinstance(data, dict):
        data = data.get("signoffs", [])
    if isinstance(data, list):
        return [s for s in data if isinstance(s, dict)]
    return []


def save_signoffs(home, project_id, signoffs):
    payload = {"schema": "signoffs/v0", "signoffs": list(signoffs)}
    write_json_atomic(signoffs_file(home, project_id), payload)
    return signoffs_file(home, project_id)


def signoff_status(signoff, today=None):
    """Return (status, days): active/expired/invalid. `expires` is optional for sign-offs."""
    today = today or datetime.date.today()
    rule = str(signoff.get("rule") or "").strip()
    reason = str(signoff.get("reason") or "").strip()
    if not rule or not reason:
        return "invalid", None
    expires = signoff.get("expires")
    if expires in (None, ""):
        return "active", None
    try:
        exp = datetime.date.fromisoformat(str(expires))
    except ValueError:
        return "invalid", None
    delta = (exp - today).days
    return ("active", delta) if delta >= 0 else ("expired", -delta)


def add_signoff(home, project_id, rule, glob, reason, owner="", expires=None, manifest_hash=None):
    """Persist a review sign-off (replaces same rule+glob). Raises ValueError on bad input."""
    rule = (rule or "").strip()
    glob = (glob or "").strip() or "**/*"
    reason = (reason or "").strip()
    if not rule or not reason:
        raise ValueError("rule 与 reason 不能为空")
    expires_v = (expires or "").strip() or None
    if expires_v is not None:
        datetime.date.fromisoformat(expires_v)
    entry = {
        "rule": rule,
        "glob": glob,
        "reason": reason,
        "owner": (owner or "").strip(),
        "expires": expires_v,
        "signed_at": now_iso(),
        "manifest_hash": manifest_hash,
    }
    signoffs = load_signoffs(home, project_id)
    signoffs = [s for s in signoffs if not (s.get("rule") == rule and (s.get("glob") or "**/*") == glob)]
    signoffs.append(entry)
    save_signoffs(home, project_id, signoffs)
    journal_append(
        home,
        project_id,
        "signoff",
        f"签核：{rule} @ {glob}",
        owner=entry.get("owner") or None,
        expires=expires_v,
    )
    return entry


def merged_signoff_rows(home, project_id):
    rows = []
    for s in load_signoffs(home, project_id):
        status, days = signoff_status(s)
        rows.append({**s, "glob": s.get("glob") or "**/*", "status": status, "days": days})
    return rows


# ---------------------------------------------------------------- reports


def new_report_paths(home, project_id, lane=None):
    """Return (timestamp, json_path, md_path) with monotonic, collision-free naming.

    Microsecond precision keeps names strictly increasing even after old reports
    are pruned (a freed coarser name must never be reused, or ordering/pruning breaks).
    """
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    rdir = reports_dir(home, project_id, lane)
    rdir.mkdir(parents=True, exist_ok=True)
    candidate = ts
    n = 1
    while (rdir / f"{candidate}.json").exists():
        n += 1
        candidate = f"{ts}-{n}"
    return candidate, rdir / f"{candidate}.json", rdir / f"{candidate}.md"


def list_reports(home, project_id, lane=None):
    rdir = reports_dir(home, project_id, lane)
    if not rdir.exists():
        return []

    def _key(p):
        base, _, suffix = p.stem.partition("-")
        try:
            n = int(suffix) if suffix else 1
        except ValueError:
            n = 1
        return (base, n, p.name)

    files = [p for p in rdir.iterdir() if p.suffix == ".json"]
    return sorted(files, key=_key)


# ---------------------------------------------------------------- journal (监理日志)


def journal_file(home, project_id):
    return project_state_dir(home, project_id) / "journal.jsonl"


def journal_append(home, project_id, kind, text, **extra):
    """Append one supervision-journal event (JSON line; local only)."""
    path = journal_file(home, project_id)
    entry = {"ts": now_iso(), "kind": kind, "text": text}
    for k, v in extra.items():
        if v is not None:
            entry[k] = v
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return entry


def journal_read(home, project_id, limit=200, offset=0):
    """Newest-first journal entries (page: skip `offset` newest, take `limit`)."""
    entries, _total = journal_page(home, project_id, limit=limit, offset=offset)
    return entries


def journal_page(home, project_id, limit=20, offset=0):
    """Paged newest-first journal: returns (entries, total)."""
    path = journal_file(home, project_id)
    if not path.exists():
        return [], 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [], 0
    valid = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            valid.append(item)
    total = len(valid)
    end = max(0, total - max(0, int(offset)))
    start = max(0, end - max(1, int(limit)))
    page = valid[start:end]
    page.reverse()
    return page, total


# ---------------------------------------------------------------- check-log de-dupe (auto checks: only log 变化 / 异常)


def checklog_file(home, project_id):
    return project_state_dir(home, project_id) / "checklog.json"


def check_log_signature(report):
    """Compact signature of a check result (what counts as 'changed')."""
    s = report.get("summary") or {}
    fails = sorted(
        str(f.get("rule_id") or "")
        for f in (report.get("findings") or [])
        if f.get("status") == "fail" and not f.get("advisory")
    )
    return {
        "status": report.get("status"),
        "summary": {k: int(s.get(k) or 0) for k in ("block", "warn", "review", "pass", "waived", "error")},
        "fails": fails,
    }


def load_checklog(home, project_id):
    data = read_json_lenient(checklog_file(home, project_id))
    lanes = data.get("lanes") if isinstance(data, dict) else None
    return {"lanes": dict(lanes) if isinstance(lanes, dict) else {}}


def note_check_logged(home, project_id, lane, report):
    """Remember the last check result that made it into the journal (per lane)."""
    data = load_checklog(home, project_id)
    data["lanes"][str(lane or "default")] = check_log_signature(report)
    try:
        write_json_atomic(checklog_file(home, project_id), data)
    except OSError:
        pass
    return data


def check_log_changed(home, project_id, lane, report):
    """True when the result differs from the last logged one (or nothing logged yet)."""
    prev = load_checklog(home, project_id)["lanes"].get(str(lane or "default"))
    return prev != check_log_signature(report)


# ---------------------------------------------------------------- 存量基线（baseline：旧问题允许存在、只减不增）


def baseline_file(home, project_id):
    return project_state_dir(home, project_id) / "baseline.json"


def load_baseline(home, project_id):
    """[{rule_id, file, count}] —— 基线内允许存在的旧问题（按 规则 + 文件 计数）。"""
    data = read_json_lenient(baseline_file(home, project_id))
    raw = data.get("entries") if isinstance(data, dict) else None
    out = []
    for e in raw or []:
        if not isinstance(e, dict):
            continue
        try:
            n = int(e.get("count") or 0)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            out.append({"rule_id": str(e.get("rule_id") or ""), "file": e.get("file") or "", "count": n})
    return out


def save_baseline(home, project_id, entries):
    data = {"schema": "baseline/v0", "updated_at": now_iso(), "entries": entries}
    try:
        write_json_atomic(baseline_file(home, project_id), data)
    except OSError:
        pass
    return data


def baseline_from_findings(findings):
    """把失败 findings 聚合为基线条目 [{rule_id, file, count}]（排除 advisory）。"""
    counts = {}
    for f in findings or []:
        if not isinstance(f, dict) or f.get("status") != "fail" or f.get("advisory"):
            continue
        key = (str(f.get("rule_id") or ""), str(f.get("file") or ""))
        counts[key] = counts.get(key, 0) + 1
    return [{"rule_id": r, "file": fl, "count": n} for (r, fl), n in sorted(counts.items())]


# ---------------------------------------------------------------- per-project stats (checks / issues / gates)


def stats_file(home, project_id):
    return project_state_dir(home, project_id) / "stats.json"


def load_stats(home, project_id):
    """{checks, issues_found, issues_resolved, issues_open, issues_seen{}, gate_runs, gate_passed, last_check, last_gate}."""
    data = read_json_lenient(stats_file(home, project_id))
    return data if isinstance(data, dict) else {}


def _save_stats(home, project_id, data):
    try:
        stats_file(home, project_id).parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(stats_file(home, project_id), data)
    except OSError:
        pass


def issue_key(finding):
    """Stable identity of one problem across checks: rule + file/target."""
    rid = str(finding.get("rule_id") or "")
    where = finding.get("file") or finding.get("target") or ""
    return f"{rid}|{where}"


def note_check_run(home, project_id, trigger, duration_ms, issues, lanes=None):
    """Record one finished check run: counters + issue funnel (found → resolved)."""
    st = load_stats(home, project_id)
    seen = st.get("issues_seen") if isinstance(st.get("issues_seen"), dict) else {}
    ts = now_iso()
    current = {k for k in (issues or []) if isinstance(k, str) and k}
    for k in current:
        seen.setdefault(k, ts)
    st["issues_seen"] = seen
    st["issues_found"] = len(seen)
    st["issues_open"] = len(current)
    st["issues_resolved"] = max(0, len(seen) - len(current))
    st["checks"] = int(st.get("checks") or 0) + 1
    st["last_check"] = {
        "at": ts,
        "trigger": trigger or "manual",
        "duration_ms": int(duration_ms or 0),
        "lanes": lanes or [],
    }
    st["updated_at"] = ts
    _save_stats(home, project_id, st)
    return st


def note_gate_run(home, project_id, ok):
    """Record one gate (发布前验收) attempt + result."""
    st = load_stats(home, project_id)
    ts = now_iso()
    st["gate_runs"] = int(st.get("gate_runs") or 0) + 1
    if ok:
        st["gate_passed"] = int(st.get("gate_passed") or 0) + 1
    st["last_gate"] = {"at": ts, "ok": bool(ok)}
    st["updated_at"] = ts
    _save_stats(home, project_id, st)
    return st


def stats_summary(home, project_id):
    st = load_stats(home, project_id)
    return {
        "checks": int(st.get("checks") or 0),
        "issues_found": int(st.get("issues_found") or 0),
        "issues_resolved": int(st.get("issues_resolved") or 0),
        "issues_open": int(st.get("issues_open") or 0),
        "gate_runs": int(st.get("gate_runs") or 0),
        "gate_passed": int(st.get("gate_passed") or 0),
        "last_check": st.get("last_check"),
        "last_gate": st.get("last_gate"),
    }


# ---------------------------------------------------------------- "checking right now" marker


def checking_file(home, project_id):
    return project_state_dir(home, project_id) / "checking.json"


def set_checking(home, project_id, trigger=None):
    """Mark a check as running (read by the live console panel)."""
    try:
        checking_file(home, project_id).parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(
            checking_file(home, project_id), {"started_at": now_iso(), "trigger": trigger or "manual"}
        )
    except OSError:
        pass


def clear_checking(home, project_id):
    try:
        checking_file(home, project_id).unlink(missing_ok=True)
    except OSError:
        pass


def checking_info(home, project_id, stale_after=180.0):
    """{checking, since, trigger}: a leftover marker older than `stale_after` s is ignored."""
    marker = read_json_lenient(checking_file(home, project_id))
    if not isinstance(marker, dict):
        return {"checking": False, "since": None, "trigger": None}
    started = marker.get("started_at")
    age = None
    if isinstance(started, str):
        try:
            dt = datetime.datetime.strptime(started, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc
            )
            age = (datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds()
        except ValueError:
            age = None
    if age is None or age > stale_after or age < -5:
        return {"checking": False, "since": None, "trigger": None}
    return {"checking": True, "since": started, "trigger": marker.get("trigger")}
