"""Write-operation approvals (panel confirmation) for MCP tools.

Flow (允许即执行):
  - MCP 写操作（登记或删除项目、绑定、导入或创建规则包与方法论、安装钩子、放行命令、豁免、签核、
    改基线、迁移、启停、demo、doctor fix、改全局配置）调用时若没带有效 approval_id：
      → 不执行；登记一条 pending 请求（按 tool + 参数指纹绑定，并暂存本次参数），
        返回 needs_approval + approval_id；
      → 用户在 localhost 看板首页点「允许 / 拒绝」（或 CLI `supervision approvals allow <id>`）。
  - 用户点「允许」后，平台按暂存参数**直接执行**并记录结果（caller 调 mcp_server.execute_approval）；
    请求一次性消费，参数随即清除；结果保留在审批记录里，AI 重试同一调用可读回记录的结果。
  - 拒绝 / 过期（默认 15 分钟）/ 参数不匹配 → 不执行。

存储：~/.supervision/approvals.json（待批请求暂存参数，处理后立即清除，仅保留指纹、摘要与结果）。
测试可用环境变量 SUPERVISION_APPROVALS=off 关闭（默认开启）。
"""

import contextlib
import datetime
import hashlib
import json
import os
import secrets
import time
from pathlib import Path

from .config import write_json_atomic
from .state import read_json_lenient

TTL_SECONDS = 15 * 60
MAX_KEEP = 100
_ACTIVE = ("pending", "approved")


def enabled():
    return str(os.environ.get("SUPERVISION_APPROVALS", "on")).strip().lower() not in (
        "off",
        "0",
        "false",
        "no",
    )


def approvals_file(home):
    return Path(home) / "approvals.json"


def _iso(ts):
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextlib.contextmanager
def _lock(home):
    path = Path(home) / ".approvals.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+")
    deadline = time.monotonic() + 10.0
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
                    raise RuntimeError("审批队列正忙（等待锁超时），请稍后重试")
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


def _load(home):
    data = read_json_lenient(approvals_file(home))
    if not isinstance(data, dict) or not isinstance(data.get("requests"), dict):
        return {"schema": "approvals/v0", "requests": {}}
    return data


def _save(home, store):
    try:
        path = approvals_file(home)
        write_json_atomic(path, store)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError:
        pass


def _clean_args(args):
    """JSON-normalized copy of request args without approval_id (they may pass through json)."""
    clean = {k: v for k, v in (args or {}).items() if k != "approval_id"}
    try:
        return json.loads(json.dumps(clean, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return {k: str(v) for k, v in clean.items()}


def _prune(requests, now):
    """Mark expired pending requests and drop old resolved ones."""
    for key, req in list(requests.items()):
        if not isinstance(req, dict):
            requests.pop(key, None)
            continue
        status = req.get("status")
        expires = float(req.get("expires_epoch") or 0)
        if status in _ACTIVE and expires < now:
            req["status"] = "expired"
        if status not in _ACTIVE:
            req.pop("args", None)
        if status not in _ACTIVE and now - expires > TTL_SECONDS:
            requests.pop(req.get("id"), None)
    if len(requests) > MAX_KEEP:
        ordered = sorted(requests.values(), key=lambda r: float(r.get("created_epoch") or 0))
        for req in ordered[: len(ordered) - MAX_KEEP]:
            requests.pop(req.get("id"), None)


def fingerprint(tool, args):
    clean = {k: v for k, v in (args or {}).items() if k != "approval_id"}
    raw = json.dumps({"tool": tool, "args": clean}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def public_request(req):
    if not isinstance(req, dict):
        return None
    now = time.time()
    expires = float(req.get("expires_epoch") or 0)
    out = {
        "id": req.get("id"),
        "tool": req.get("tool"),
        "summary": req.get("summary"),
        "status": req.get("status"),
        "created_at": req.get("created_at"),
        "expires_at": req.get("expires_at"),
        "seconds_left": int(max(0, expires - now)),
    }
    if req.get("decided_at"):
        out["decided_at"] = req["decided_at"]
    if req.get("used_at"):
        out["used_at"] = req["used_at"]
    if req.get("status") == "pending" and not isinstance(req.get("args"), dict):
        # 旧版本 MCP 连接创建的请求：平台没有暂存参数，允许后无法代为执行
        out["legacy"] = True
    result = req.get("result")
    if isinstance(result, dict):
        out["result"] = {"ok": bool(result.get("ok")), "summary": result.get("summary") or "", "at": result.get("at")}
    return out


def check_or_request(home, tool, args, summary):
    """Handle the approval gate for one MCP write call.

    Returns {"state": "ok"|"pending"|"approved"|"denied"|"mismatch"|"executed"|"consumed"|"expired"|"unknown", "request": req|None}.
    `ok` means: approved + args match + not expired → consumed now (one-time), caller should execute.
    `executed` means: this approval was already executed by the platform when the user clicked allow;
    the recorded result is on `request` (result / result_payload) and must not be executed again.
    """
    args = args if isinstance(args, dict) else {}
    aid = args.get("approval_id")
    aid = aid.strip() if isinstance(aid, str) else ""
    fp = fingerprint(tool, args)
    now = time.time()
    with _lock(home):
        store = _load(home)
        requests = store["requests"]
        _prune(requests, now)
        req = requests.get(aid) if aid else None
        if aid:
            if req is None:
                state = "unknown"
            elif req.get("tool") != tool or req.get("args_hash") != fp:
                state = "mismatch"
            else:
                status = req.get("status")
                if status == "approved":
                    req["status"] = "consumed"
                    req["used_at"] = _iso(now)
                    state = "ok"
                elif status == "pending":
                    state = "pending"
                elif status == "consumed":
                    state = "executed" if isinstance(req.get("result"), dict) else "consumed"
                elif status in ("denied", "expired"):
                    state = status
                else:
                    state = "unknown"
            _save(home, store)
            return {"state": state, "request": req}
        # no approval_id: reuse an existing pending request for the exact same call, else create one
        for existing in requests.values():
            if (
                existing.get("status") == "pending"
                and existing.get("tool") == tool
                and existing.get("args_hash") == fp
                and float(existing.get("expires_epoch") or 0) > now
            ):
                return {"state": "pending", "request": existing}
        req_id = "apr_" + secrets.token_hex(8)
        req = {
            "id": req_id,
            "tool": tool,
            "args_hash": fp,
            "args": _clean_args(args),
            "summary": str(summary or tool)[:400],
            "status": "pending",
            "created_at": _iso(now),
            "created_epoch": now,
            "expires_at": _iso(now + TTL_SECONDS),
            "expires_epoch": now + TTL_SECONDS,
        }
        requests[req_id] = req
        _save(home, store)
        return {"state": "pending", "request": req}


def list_pending(home):
    with _lock(home):
        store = _load(home)
        _prune(store["requests"], time.time())
        _save(home, store)
        rows = [r for r in store["requests"].values() if r.get("status") == "pending"]
        rows.sort(key=lambda r: float(r.get("created_epoch") or 0))
        return [public_request(r) for r in rows]


def recent(home, limit=20):
    with _lock(home):
        store = _load(home)
        _prune(store["requests"], time.time())
        _save(home, store)
        rows = sorted(store["requests"].values(), key=lambda r: float(r.get("created_epoch") or 0), reverse=True)
        return [public_request(r) for r in rows[:limit]]


def decide(home, approval_id, action):
    """User decision from the panel / CLI: action = allow | deny. Returns (ok, payload)."""
    if action not in ("allow", "deny"):
        return False, {"error": "action 只能是 allow 或 deny"}
    now = time.time()
    with _lock(home):
        store = _load(home)
        requests = store["requests"]
        _prune(requests, now)
        req = requests.get(str(approval_id or "").strip())
        if not isinstance(req, dict):
            _save(home, store)
            return False, {"error": "审批请求不存在或已过期"}
        if req.get("status") != "pending":
            _save(home, store)
            return False, {"error": f"该请求已处理过（状态：{req.get('status')}）", "request": public_request(req)}
        req["status"] = "approved" if action == "allow" else "denied"
        req["decided_at"] = _iso(now)
        if action != "allow":
            req.pop("args", None)
        _save(home, store)
        return True, {"request": public_request(req)}


def get_request(home, approval_id):
    """Raw approval record (including stored args / result) or None."""
    with _lock(home):
        store = _load(home)
        req = store["requests"].get(str(approval_id or "").strip())
        return dict(req) if isinstance(req, dict) else None


def mark_executed(home, approval_id, ok, summary="", result_payload=None):
    """Record the outcome of a platform-side execution and scrub the stored args."""
    now = time.time()
    with _lock(home):
        store = _load(home)
        req = store["requests"].get(str(approval_id or "").strip())
        if not isinstance(req, dict):
            return
        req["used_at"] = req.get("used_at") or _iso(now)
        req["result"] = {"ok": bool(ok), "summary": str(summary or "")[:300], "at": _iso(now)}
        if isinstance(result_payload, dict):
            req["result_payload"] = result_payload
        req.pop("args", None)
        _save(home, store)
