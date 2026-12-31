"""Watch daemon: poll quick signatures, debounce, incremental checks, notify, events.

No git dependency. Uses `snapshot.quick_signature` (stat-based) for change
detection; full sha256 snapshots + incremental rule reuse happen inside
`engine.run_check(previous=..., stat_cache=...)`.

`WatcherService` is shared by the CLI (`supervision watch`) and the HTTP server
(`supervision serve --watch`, which forwards check events to SSE subscribers and
can register new projects at runtime).
"""

import json
import os
import platform
import subprocess
import threading
import time
from pathlib import Path

from . import rulepack as rp
from .config import load_project_config
from .engine import run_check
from .service import worst_status
from .snapshot import quick_signature
from .state import now_iso

PENDING_TICK = 0.1


def clock():
    return time.strftime("%H:%M:%S")


def watch_status_file(home):
    return Path(home) / "watch-status.json"


def write_watch_status(home, data):
    """Heartbeat file the web UI / health / MCP read to know the watcher is really running."""
    try:
        path = watch_status_file(home)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def watch_status(home, alive_window=15.0):
    """{alive, last_seen, interval, debounce, projects:{id:{last_check,status,pending,paused}}}."""
    import datetime as _dt

    data = {}
    try:
        p = watch_status_file(home)
        if p.exists():
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
    except (OSError, json.JSONDecodeError):
        data = {}
    alive = False
    seen = data.get("alive_at")
    if isinstance(seen, str):
        try:
            t = _dt.datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
            alive = (_dt.datetime.now(_dt.timezone.utc) - t).total_seconds() <= alive_window
        except ValueError:
            alive = False
    return {
        "alive": alive,
        "last_seen": seen if alive else None,
        "interval": data.get("interval"),
        "debounce": data.get("debounce"),
        "projects": data.get("projects") if isinstance(data.get("projects"), dict) else {},
    }


def os_notify(title, message, enabled=True):
    """Best-effort desktop notification (macOS osascript; silently skipped elsewhere)."""
    if not enabled or os.environ.get("SUPERVISION_NO_NOTIFY"):
        return False
    if platform.system() != "Darwin":
        return False
    script = f"display notification {json.dumps(message)} with title {json.dumps(title)}"
    try:
        subprocess.run(
            ["osascript", "-e", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


class ProjectWatcher:
    def __init__(self, home, entry, interval=2.0, debounce=2.0, notify_enabled=True, debug=False, out=None):
        self.home = home
        self.entry = dict(entry)
        self.id = entry["id"]
        self.root = Path(entry["path"])
        self.interval = float(interval)
        self.debounce = float(debounce)
        self.notify_enabled = notify_enabled
        self.debug = debug
        self.out = out or (lambda s: print(s, flush=True))
        self.caches = {}
        self.stat_cache = None
        self.quick_sig = None
        self.pending_sig = None
        self.pending_since = None
        self.last_status = None
        self.last_check_at = None
        self.initial_done = False

    def _log(self, text):
        self.out(f"[watch] {clock()} {self.id}: {text}")

    def run_check(self, reason, pre_sig=None):
        t0 = time.time()
        if not self.root.is_dir():
            # 项目目录已删除或已移动：不以空目录执行检查，避免得出误导性结果；记录跳过原因并提示恢复方式。
            self._log(
                f"{reason}跳过：项目目录不存在（{self.root}）。可恢复目录到原位置，或运行 supervision relocate {self.id} <新路径>，或 supervision remove {self.id} 后重新 add。"
            )
            return None
        from .state import clear_checking, set_checking

        set_checking(self.home, self.id, "watch")
        try:
            config = load_project_config(self.root)
            # Capture the stat signature BEFORE checking: edits that land while the
            # check is running must not be swallowed by this check's own snapshot.
            if pre_sig is None:
                pre_sig = quick_signature(self.root, config.effective_ignores)
            from . import strategies as strat
            from .config import find_project_entry, load_registry
            from .state import project_lock

            fresh = find_project_entry(load_registry(self.home), self.id)
            if fresh is not None:
                self.entry = dict(fresh)
            if self.entry.get("paused"):
                self._log(f"{reason}跳过：监理已暂停")
                clear_checking(self.home, self.id)
                return None
            lanes = strat.resolve_lanes(self.home, self.entry, config)
            outcomes = []
            with project_lock(self.home, self.id, timeout=5.0):
                for spec in lanes:
                    packs = rp.resolve_project_packs(spec.rulepacks, self.home, project_id=self.id)
                    oc = run_check(
                        self.home,
                        self.id,
                        self.root,
                        config,
                        packs,
                        previous=self.caches.get(spec.lane),
                        stat_cache=self.stat_cache,
                        lane=None if spec.lane == "default" else spec.lane,
                        severity_overrides=spec.severity_overrides,
                    )
                    self.stat_cache = oc.stat_cache
                    self.caches[spec.lane] = oc.cache
                    outcomes.append(oc)
        except Exception as e:  # noqa: BLE001 — keep the daemon alive on config errors
            self._log(f"{reason}失败：{e}")
            clear_checking(self.home, self.id)
            try:
                cfg = load_project_config(self.root)
                self.quick_sig = quick_signature(self.root, cfg.effective_ignores)
            except Exception:  # noqa: BLE001
                pass
            return None

        self.quick_sig = pre_sig
        from .state import (
            check_log_changed,
            issue_key,
            journal_append,
            note_check_logged,
            note_check_run,
            save_autocheck,
        )

        if pre_sig:
            save_autocheck(self.home, self.id, pre_sig, trigger="watch")
        self.last_check_at = now_iso()

        issues = set()
        lane_rows = []
        for o in outcomes:
            rep = o.report
            s = rep.get("summary") or {}
            lane_rows.append({"lane": o.lane, "status": rep.get("status"), "summary": s})
            st_cn = {"red": "有拦截", "yellow": "有提醒", "green": "通过"}.get(rep.get("status"), rep.get("status"))
            # 自动检查仅在结果发生变化或出现异常时写入日志，避免每次改动都新增一条「通过」记录。
            if check_log_changed(self.home, self.id, o.lane, rep):
                journal_append(
                    self.home,
                    self.id,
                    "check",
                    f"自动检查（{o.lane}）：{st_cn}，拦截 {s.get('block', 0)} 条，提醒 {s.get('warn', 0)} 条，通过 {s.get('pass', 0)} 条。",
                    lane=o.lane,
                    status=rep.get("status"),
                    summary=s,
                    auto=True,
                )
                note_check_logged(self.home, self.id, o.lane, rep)
            for f in (rep.get("findings") or []) + (rep.get("baselined") or []):
                if f.get("status") == "fail" and not f.get("advisory"):
                    issues.add(issue_key(f))
        clear_checking(self.home, self.id)
        dt = time.time() - t0
        try:
            note_check_run(
                self.home,
                self.id,
                trigger="watch",
                duration_ms=int(dt * 1000),
                issues=issues,
                lanes=lane_rows,
            )
        except Exception:  # noqa: BLE001 — stats are best-effort
            pass
        statuses = {o.lane: o.report["status"] for o in outcomes}
        overall = worst_status(list(statuses.values()))
        totals = {"rules_total": 0, "rules_executed": 0, "rules_reused": 0, "skipped": 0}
        for o in outcomes:
            st = o.stats or {}
            for k in totals:
                totals[k] += int(st.get(k, 0) or 0)
        lane_suffix = ""
        if len(statuses) > 1:
            lane_suffix = " · lanes: " + ", ".join(f"{k}={v}" for k, v in statuses.items())
        self._log(
            f"{reason}完成，status {overall}，执行 {totals['rules_executed']} 条规则，"
            f"复用 {totals['rules_reused']} 条，耗时 {dt:.2f} 秒。{lane_suffix}"
        )
        return {"status": overall, "stats": totals, "lanes": statuses, "outcomes": outcomes}

    def poll(self, now=None):
        now = time.monotonic() if now is None else now
        try:
            from .config import find_project_entry as _find_entry, load_registry as _load_registry

            _fresh = _find_entry(_load_registry(self.home), self.id)
            if _fresh is not None:
                self.entry = dict(_fresh)
        except Exception:  # noqa: BLE001
            pass
        if self.entry.get("paused"):
            self.pending_sig = None
            self.pending_since = None
            return None
        try:
            config = load_project_config(self.root)
            sig = quick_signature(self.root, config.effective_ignores)
        except Exception as e:  # noqa: BLE001
            if self.debug:
                self._log(f"轮询失败：{e}")
            return None

        if self.quick_sig is None:
            self.quick_sig = sig
            return None
        if sig == self.quick_sig:
            if self.pending_since is not None and self.debug:
                self._log("文件签名与上次检查一致，取消待执行的检查。")
            self.pending_sig = None
            self.pending_since = None
            return None
        if sig != self.pending_sig:
            self.pending_sig = sig
            self.pending_since = now
            if self.debug:
                self._log(f"检测到文件变更，等待防抖 {self.debounce:g} 秒。")
            return None
        if self.pending_since is not None and now - self.pending_since >= self.debounce:
            sig = self.pending_sig
            self.pending_sig = None
            self.pending_since = None
            old_status = self.last_status
            outcome = self.run_check("检测到变更，增量检查", pre_sig=sig)
            if outcome is None:
                return None
            new_status = outcome["status"]
            self.last_status = new_status
            if old_status is not None and new_status != old_status:
                self._log(f"状态变化：{old_status} 变为 {new_status}。")
                os_notify("Project Supervision", f"{self.id}: {old_status} 变为 {new_status}", self.notify_enabled)
            return outcome
        return None

    @property
    def is_pending(self):
        return self.pending_since is not None


class WatcherService:
    """Long-running watch loop over a dynamic set of registered projects."""

    def __init__(self, home, interval=2.0, debounce=2.0, notify_enabled=True, debug=False, out=None,
                 on_event=None, stop_event=None):
        self.home = home
        self.interval = float(interval)
        self.debounce = float(debounce)
        self.notify_enabled = notify_enabled
        self.debug = debug
        self.out = out or (lambda s: print(s, flush=True))
        self.on_event = on_event
        self.stop_event = stop_event or threading.Event()
        self.watchers = {}
        self._synced_ids = None  # 上次 registry 快照中的项目 id，仅据此删除已不存在的登记，不影响手动 add_entry

    def add_entry(self, entry):
        pid = entry["id"]
        if pid in self.watchers:
            self.watchers[pid].entry = dict(entry)
            return self.watchers[pid]
        w = ProjectWatcher(
            self.home, entry, self.interval, self.debounce, self.notify_enabled, self.debug, self.out
        )
        self.watchers[pid] = w
        return w

    def remove_entry(self, pid):
        self.watchers.pop(pid, None)

    def _emit(self, payload):
        if self.on_event is None:
            return
        try:
            self.on_event(payload)
        except Exception:  # noqa: BLE001 — event sinks must never break watching
            pass

    def _write_status(self):
        projects = {}
        for pid, w in self.watchers.items():
            projects[pid] = {
                "last_check": w.last_check_at,
                "status": w.last_status,
                "pending": w.is_pending,
                "paused": bool(w.entry.get("paused")),
            }
        write_watch_status(
            self.home,
            {
                "alive_at": now_iso(),
                "interval": self.interval,
                "debounce": self.debounce,
                "projects": projects,
            },
        )

    def _sync_projects(self):
        """Pick up projects registered out-of-band (MCP / CLI in another process) without restarting."""
        try:
            from .config import load_registry

            entries = load_registry(self.home).get("projects", [])
        except Exception:  # noqa: BLE001 — a broken registry must not stop watching
            return
        ids = set()
        for e in entries:
            pid = e.get("id")
            if not pid:
                continue
            ids.add(pid)
            w = self.watchers.get(pid)
            if w is None:
                self.add_entry(e)
            else:
                prev_path = w.entry.get("path")
                w.entry = dict(e)
                if e.get("path") and e.get("path") != prev_path:
                    # 项目 relocate 到新目录：更新 root，清空旧目录缓存并重新执行初始检查
                    w.root = Path(e["path"])
                    w.caches = {}
                    w.quick_sig = None
                    w.pending_sig = None
                    w.initial_done = False
        # 仅删除上次存在于 registry、本次已不存在的登记项目；手动 add_entry 的 watcher 不受影响
        if self._synced_ids is not None:
            for pid in list(self.watchers):
                if pid in self._synced_ids and pid not in ids:
                    self.watchers.pop(pid, None)
        self._synced_ids = ids

    def run(self, max_seconds=None):
        start = time.monotonic()
        while not self.stop_event.is_set():
            if max_seconds is not None and time.monotonic() - start > max_seconds:
                break
            self._sync_projects()
            any_pending = False
            for w in list(self.watchers.values()):
                if not w.initial_done:
                    outcome = w.run_check("初始检查")
                    w.initial_done = True
                    if outcome is not None:
                        w.last_status = outcome["status"]
                        self._emit(
                            {
                                "type": "check",
                                "project": w.id,
                                "reason": "initial",
                                "status": w.last_status,
                                "stats": outcome["stats"],
                                "lanes": outcome["lanes"],
                                "time": now_iso(),
                            }
                        )
                    continue
                now = time.monotonic()
                try:
                    outcome = w.poll(now)
                except Exception as e:  # noqa: BLE001
                    if self.debug:
                        self.out(f"[watch] {w.id}: 轮询异常：{e}")
                    outcome = None
                if outcome is not None:
                    self._emit(
                        {
                            "type": "check",
                            "project": w.id,
                            "reason": "change",
                            "status": outcome["status"],
                            "stats": outcome["stats"],
                            "lanes": outcome["lanes"],
                            "time": now_iso(),
                        }
                    )
                if w.is_pending:
                    any_pending = True
            self._write_status()
            sleep_for = min(PENDING_TICK, self.interval) if any_pending else self.interval
            self.stop_event.wait(sleep_for)


def watch_loop(home, entries, interval=2.0, debounce=2.0, notify_enabled=True, debug=False,
               out=None, stop_event=None, max_seconds=None, on_event=None):
    """Run initial checks then poll until stop_event / max_seconds / KeyboardInterrupt."""
    svc = WatcherService(
        home, interval, debounce, notify_enabled, debug, out, on_event=on_event, stop_event=stop_event
    )
    for e in entries:
        svc.add_entry(e)
    try:
        svc.run(max_seconds=max_seconds)
    except KeyboardInterrupt:
        pass
