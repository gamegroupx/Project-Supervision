"""Local HTTP API + GUI pages for `supervision serve` (127.0.0.1 only).

Pages:
  GET  /                             状态页：项目登记 / 重新检查 / 报告 / 发布前验收 / 豁免台账
  GET  /rulepacks                    规则包编辑器 + fixtures 试跑 + zip 导入/导出
  GET  /methodologies                方法论导入 + apply 到项目

API (all JSON):
  GET  /api/v1/health
  GET  /api/v1/projects                      项目列表（状态/汇总/findings/waivers）
  POST /api/v1/projects                      {path, id?, name?, rulepacks?, detect?} 登记项目（detect=true 缺失时自动探测写入 project.json）
  POST /api/v1/demo                          一键生成示例工作区（示例项目/规则包/策略/方法论模板/首次检查）
  DELETE /api/v1/projects/<id>               删除项目登记（清理平台状态数据）
  GET  /api/v1/projects/<id>/report          report.json
  GET  /api/v1/projects/<id>/report.md       report.md（文本）
  POST /api/v1/projects/<id>/check           触发检查并返回报告
  GET  /api/v1/projects/<id>/gate?stage=     发布前验收（verify-only）
  POST /api/v1/projects/<id>/waivers         {rule, glob, reason, expires, owner?} 添加豁免
  GET  /api/v1/rulepacks                     已安装规则包
  POST /api/v1/rulepacks/draft               保存草稿 + 试跑 fixtures
  POST /api/v1/rulepacks/draft/install       安装草稿
  POST /api/v1/rulepacks/inspect             检查 zip/目录 声明清单与信任
  POST /api/v1/rulepacks/import              导入 zip / 目录 / 草稿
  GET  /api/v1/rulepacks/<id>/export         导出 zip
  GET  /api/v1/methodologies                 已导入方法论
  GET  /api/v1/methodologies/<id>            方法论详情（门禁/红线/程序/规则包）
  POST /api/v1/methodologies/import          {path?|zip_base64?, with_llm_review?, trust_script?, id?, version?}
  POST /api/v1/methodologies/apply           {id, project} 接入项目（写入缺失的自检脚本、绑定规则包、放行命令、审计清单）
  POST /api/v1/methodologies/remove          {id, keep_rulepacks?}
"""

import base64
import json
import queue
import re
import secrets
import shutil
import tempfile
import threading
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, insights as ins, jsonschema_mini, methodology as meth, rulepack as rp
from . import strategies as strat
from .config import (
    EXAMPLE_CONFIG_TOML,
    PROJECT_SCHEMA,
    ConfigError,
    config_path,
    default_project_json,
    find_project_entry,
    load_config_text,
    load_project_config,
    load_registry,
    parse_toml_text,
    project_config_path,
    project_state_dir,
    save_registry,
    validate_toml_text,
    write_json_atomic,
    write_text_atomic,
)
from .gate import deliverability, run_gate, run_gate_lanes
from .pages import (
    INDEX_HTML,
    INSIGHTS_HTML,
    LIBRARY_HTML,
    PROJECT_HTML,
    REGISTER_HTML,
    SETTINGS_HTML,
)
from .service import add_project, mounted_rulepack_ids, perform_check, perform_checks, remove_project
from .state import (
    remove_mute,
    pending_nudges,
    load_mutes,
    add_nudge,
    add_mute,
    add_signoff,
    add_waiver,
    checking_info,
    discover_lanes,
    journal_page,
    lane_dir,
    list_reports,
    load_state,
    merged_signoff_rows,
    merged_waiver_rows,
    now_iso,
    read_json_lenient,
    remove_waiver,
    signoff_status,
    stats_summary,
    waiver_status,
)
from .watcher import WatcherService

MAX_BODY_BYTES = 64 * 1024 * 1024  # 请求体上限（64 MB）：容纳网页上传的 zip base64 内容
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def latest_report(home, project_id, lane=None):
    """Return (report_dict, path) of the latest report for a project lane, or (None, None)."""
    state = load_state(home, project_id, lane=lane)
    if state and state.get("last_report"):
        p = lane_dir(home, project_id, lane) / state["last_report"]
        if p.exists():
            data = read_json_lenient(p)
            if data:
                return data, p
    reports = list_reports(home, project_id, lane=lane)
    if reports:
        data = read_json_lenient(reports[-1])
        if data:
            return data, reports[-1]
    return None, None


def lane_summaries(home, project_id):
    out = []
    for lane in discover_lanes(home, project_id):
        state = load_state(home, project_id, lane=lane)
        report, _p = latest_report(home, project_id, lane=lane)
        s = (report or {}).get("summary") or {}
        out.append(
            {
                "lane": lane,
                "status": (report or {}).get("status") or (state or {}).get("status") or "unknown",
                "summary": report.get("summary") if report else None,
                "generated_at": report.get("generated_at") if report else None,
                "block": s.get("block", 0),
            }
        )
    return out


def _primary_lane(home, project_id):
    lanes = lane_summaries(home, project_id)
    if not lanes:
        return None
    rank = {"unknown": 0, "green": 1, "yellow": 2, "red": 3}
    best = lanes[0]
    for ln in lanes[1:]:
        if rank.get(ln["status"], 0) > rank.get(best["status"], 0):
            best = ln
    return best["lane"]


def _lane_param_or_primary(home, pid, lane):
    if lane and lane != "default":
        return lane
    return _primary_lane(home, pid) or (lane or None)


def rulepack_usage(home):
    """{pack_id: [{project, via: direct|strategy|methodology, via_id?, via_name?}]} — 规则包的引用方。

    规则包的来源分三类：项目直接绑定（direct）、项目策略包含（strategy，配置即加载）、
    项目绑定的方法论生成的规则包（methodology）。列表页的绑定统计包含以上三类。
    """
    try:
        entries = load_registry(home).get("projects", [])
    except Exception:  # noqa: BLE001
        return {}
    meth_packs = {}
    try:
        for m in meth.list_methodologies(home):
            meth_packs[m.get("id")] = list(m.get("rulepacks") or [])
    except Exception:  # noqa: BLE001
        pass
    usage = {}

    def add(pack_id, item):
        lst = usage.setdefault(pack_id, [])
        if item not in lst:
            lst.append(item)

    for e in entries:
        pid = e.get("id")
        try:
            config = load_project_config(Path(e.get("path", "")))
        except Exception:  # noqa: BLE001
            config = None
        for rid in dict.fromkeys(list(e.get("rulepacks") or []) + list(getattr(config, "rulepacks", []) or [])):
            add(rid, {"project": pid, "via": "direct"})
        sids = list(dict.fromkeys(list(e.get("strategies") or []) + list(getattr(config, "strategies", []) or [])))
        for sid in sids:
            try:
                spec = strat.load_strategy(home, sid)
            except Exception:  # noqa: BLE001
                continue
            for rid in spec.get("rulepacks", []) or []:
                add(rid, {"project": pid, "via": "strategy", "via_id": sid, "via_name": spec.get("name") or sid})
        mids = list(dict.fromkeys(list(e.get("methodologies") or []) + list(getattr(config, "methodologies", []) or [])))
        for mid in mids:
            for rid in meth_packs.get(mid, []):
                add(rid, {"project": pid, "via": "methodology", "via_id": mid})
    return usage


def _daemon_payload(home):
    from . import daemon

    st = daemon.daemon_status(home)
    st["supported"] = "error" not in st
    st["autostart"] = bool(st.get("installed"))
    return st


def _hooks_row(per_project, global_on):
    """返回项目的 AI 自动检查钩子安装状态：任一 Agent 存在项目级或全局钩子即视为已安装。"""
    agents = [ag for ag, v in (per_project or {}).items() if isinstance(v, dict) and v.get("installed")]
    return {"installed": bool(global_on or agents), "global": bool(global_on), "agents": agents}


def _deliverable_row(home, entry):
    """计算交付结论（可交付 / 不可交付）：只读执行，不写入日志与计数。"""
    try:
        return deliverability(home, entry)
    except Exception as e:  # noqa: BLE001 — dashboard must never break
        return {"ok": False, "reasons": [{"code": "internal", "message": f"自动判定失败：{type(e).__name__}"}], "lanes": {}}


def project_rows(home):
    registry = load_registry(home)
    try:
        from . import agenthooks

        _hk = agenthooks.hooks_status(home)
    except Exception:  # noqa: BLE001 — hook status is advisory; the dashboard must still render
        _hk = {}
    _hk_global = _hk.get("global") or {}
    _hk_projects = _hk.get("projects") or {}
    _global_hooks_on = any(isinstance(v, dict) and v.get("installed") for v in _hk_global.values())
    rows = []
    for entry in registry.get("projects", []):
        pid = entry["id"]
        config = None
        try:
            config = load_project_config(Path(entry["path"]))
            mounts = mounted_rulepack_ids(entry, config)
        except Exception:  # noqa: BLE001 — broken project config shouldn't break the page
            mounts = list(entry.get("rulepacks", []))
        try:
            waivers = merged_waiver_rows(home, pid, config.waivers if config else None)
        except Exception:  # noqa: BLE001
            waivers = []
        try:
            signoffs = merged_signoff_rows(home, pid)
        except Exception:  # noqa: BLE001
            signoffs = []
        lanes = lane_summaries(home, pid)
        primary = None
        if lanes:
            rank = {"unknown": 0, "green": 1, "yellow": 2, "red": 3}
            primary = max(lanes, key=lambda ln: rank.get(ln["status"], 0))
        report = None
        generated_at = None
        if primary:
            report, _p = latest_report(home, pid, lane=primary["lane"] if primary["lane"] != "default" else None)
            generated_at = (report or {}).get("generated_at")
        state = load_state(home, pid) or load_state(home, pid, lane=None)
        findings = []
        if report:
            for f in report.get("findings", [])[:10]:
                item = {k: f.get(k) for k in ("rule_id", "severity", "status", "target", "file", "line", "message", "fix")}
                if f.get("advisory"):
                    item["advisory"] = True
                if f.get("signed"):
                    item["signed"] = True
                findings.append(item)
        strategies_merged = []
        for sid in list(entry.get("strategies") or []) + list(getattr(config, "strategies", []) or []):
            if sid not in strategies_merged:
                strategies_merged.append(sid)
        methodologies_merged = []
        for mid in list(entry.get("methodologies") or []) + list(getattr(config, "methodologies", []) or []):
            if mid not in methodologies_merged:
                methodologies_merged.append(mid)
        rows.append(
            {
                "id": pid,
                "name": entry.get("name", pid),
                "path": entry.get("path"),
                "paused": bool(entry.get("paused")),
                "rulepacks": mounts,
                "strategies": strategies_merged,
                "methodologies": methodologies_merged,
                "status": (report or {}).get("status") or "unknown",
                "summary": (report or {}).get("summary") if report else None,
                "generated_at": generated_at,
                "updated_at": state.get("updated_at") if state else None,
                "findings": findings,
                "skipped": report.get("skipped", []) if report else [],
                "waivers": waivers,
                "signoffs": signoffs,
                "lanes": lanes,
                "stats": stats_summary(home, pid),
                "deliverable": _deliverable_row(home, entry),
                "hooks": _hooks_row(_hk_projects.get(pid) or {}, _global_hooks_on),
                "mutes": load_mutes(home, pid),
                "pending_nudges": pending_nudges(home, pid),
                "checking": bool(checking_info(home, pid).get("checking")),
            }
        )
    return rows


# ---------------------------------------------------------------- server & handler


class SupervisionHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, home, watch=False, interval=2.0, debounce=2.0, notify_enabled=True):
        super().__init__(addr, Handler)
        self.home = Path(home)
        self._check_locks = {}
        self._locks_guard = threading.Lock()
        self._subs = []
        self._subs_lock = threading.Lock()
        self.watcher_service = None
        if watch:
            self.watcher_service = WatcherService(
                self.home,
                interval=interval,
                debounce=debounce,
                notify_enabled=notify_enabled,
                out=lambda s: print(s, flush=True),
                on_event=self.publish_event,
            )
            for entry in load_registry(self.home).get("projects", []):
                self.watcher_service.add_entry(entry)
            threading.Thread(
                target=self.watcher_service.run, daemon=True, name="supervision-watch"
            ).start()

    def publish_event(self, payload):
        with self._subs_lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def subscribe(self):
        q = queue.Queue(maxsize=200)
        with self._subs_lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self._subs_lock:
            if q in self._subs:
                self._subs.remove(q)

    def project_lock(self, project_id):
        with self._locks_guard:
            lock = self._check_locks.get(project_id)
            if lock is None:
                lock = threading.Lock()
                self._check_locks[project_id] = lock
            return lock


def _registry_entry(home, project_id):
    for entry in load_registry(home).get("projects", []):
        if entry.get("id") == project_id:
            return entry
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = f"Supervision/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet by default
        pass

    # -- plumbing ---------------------------------------------------------

    def _send_bytes(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, obj):
        self._send_bytes(
            status,
            json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _html(self, status, text):
        self._send_bytes(status, text.encode("utf-8"), "text/html; charset=utf-8")

    def _host_ok(self):
        host = self.headers.get("Host") or ""
        name = host.split(":")[0].strip("[]").lower()
        return name in LOOPBACK_HOSTS

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        port = self.server.server_port
        allowed = {
            f"http://{host}",
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
        }
        return origin in allowed

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            raise ConfigError("请求体过大")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ConfigError("请求体不是合法 JSON")
        if not isinstance(data, dict):
            raise ConfigError("请求体需为 JSON 对象")
        return data

    def _guard(self):
        if not self._host_ok():
            self._json(403, {"ok": False, "error": "forbidden host（仅允许 127.0.0.1/localhost）"})
            return False
        return True

    # -- GET --------------------------------------------------------------

    def do_GET(self):
        if not self._guard():
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
        home = self.server.home

        if path == "/":
            return self._html(200, INDEX_HTML)
        if path == "/favicon.ico":
            return self._send_bytes(204, b"", "image/x-icon")
        if path == "/register":
            return self._html(200, REGISTER_HTML)
        if path == "/settings":
            return self._html(200, SETTINGS_HTML)
        if path in ("/rulepacks", "/methodologies", "/strategies"):
            return self._html(200, LIBRARY_HTML)
        if len(parts) == 2 and parts[0] == "project":
            return self._html(200, PROJECT_HTML)
        if path == "/insights":
            return self._html(200, INSIGHTS_HTML)
        if path == "/api/v1/insights":
            return self._json(200, ins.build_insights(home))
        if path == "/api/v1/health":
            from .mcp_server import mcp_status
            from .watcher import watch_status

            return self._json(
                200,
                {
                    "ok": True,
                    "name": "supervision",
                    "version": __version__,
                    "time": now_iso(),
                    "watch": self.server.watcher_service is not None,
                    "watch_alive": watch_status(home)["alive"],
                    "mcp": mcp_status(home),
                },
            )
        if path == "/api/v1/settings":
            return self._handle_settings_get()
        if path == "/api/v1/auto":
            return self._handle_auto()
        if path == "/api/v1/env":
            from . import envcheck

            rep = envcheck.env_report(home)
            return self._json(
                200,
                {
                    "ok": True,
                    "env_ok": rep["ok"],
                    "missing": rep["missing"],
                    "requirements": rep["requirements"],
                    "generated_at": rep["generated_at"],
                },
            )
        if path == "/api/v1/events":
            return self._handle_events()
        if path == "/api/v1/config":
            text, existed = load_config_text(home)
            parsed, errors = parse_toml_text(text) if existed else ({}, [])
            return self._json(
                200,
                {
                    "ok": True,
                    "path": str(config_path(home)),
                    "exists": existed,
                    "text": text,
                    "parsed": parsed,
                    "errors": errors,
                    "example": EXAMPLE_CONFIG_TOML,
                },
            )
        if path == "/api/v1/projects":
            return self._json(200, {"projects": project_rows(home)})
        if path == "/api/v1/approvals":
            from . import approvals

            return self._json(200, {"ok": True, "approvals": approvals.list_pending(home)})
        if path == "/api/v1/daemon":
            return self._json(200, {"ok": True, **_daemon_payload(home)})
        if path == "/api/v1/fs":
            return self._handle_fs(query)
        if path == "/api/v1/mcp-config":
            from .mcp_server import client_config

            client = (query.get("client") or ["generic"])[0]
            cfg = client_config(home, "vscode" if client == "vscode" else "generic")
            return self._json(
                200,
                {"ok": True, "client": client, "config": cfg, "text": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"},
            )
        if path == "/api/v1/rulepacks/export-all":
            return self._handle_rulepacks_export_all()
        if len(parts) == 5 and parts[:3] == ["api", "v1", "projects"]:
            pid, action = parts[3], parts[4]
            lane = (query.get("lane") or [None])[0]
            if action == "report":
                return self._handle_report(pid, lane)
            if action == "report.md":
                ts = (query.get("ts") or [None])[0]
                return self._handle_report_md(pid, ts, lane)
            if action == "report.html":
                ts = (query.get("ts") or [None])[0]
                return self._handle_report_html(pid, ts, lane)
            if action == "reports":
                return self._handle_reports_list(pid, lane)
            if action == "config":
                return self._handle_config_get(pid)
            if action == "gate":
                stage = (query.get("stage") or ["pack"])[0]
                req = (query.get("require_review") or [""])[0].lower() in ("1", "true", "yes", "on")
                return self._handle_gate(pid, stage, require_review=True if req else None, lane=lane)
            if action == "journal":
                return self._handle_journal(pid, query)
            if action == "live":
                return self._handle_live(pid)
        if path == "/api/v1/rulepacks":
            usage = rulepack_usage(home)
            reg_names = {e.get("id"): (e.get("name") or e.get("id")) for e in load_registry(home).get("projects", [])}
            packs = []
            for meta in rp.list_installed(home):
                item = dict(meta)
                try:
                    manifest = json.loads(
                        (rp.packs_dir(home) / meta["dir"] / "rulepack.json").read_text(encoding="utf-8")
                    )
                    item["description"] = manifest.get("description") or ""
                    item["name"] = manifest.get("name") or item.get("name")
                    item["targets"] = manifest.get("targets") or []
                    item["author"] = manifest.get("author") or ""
                    item["command_count"] = sum(
                        1 for r in (manifest.get("rules") or []) if isinstance(r, dict) and r.get("kind") == "command"
                    )
                except (OSError, json.JSONDecodeError, KeyError):
                    item["description"] = ""
                try:
                    sc = rp.installed_pack_scope(home, meta)
                except Exception:  # noqa: BLE001 — broken manifest → treat as generic
                    sc = {"scope": "generic", "project": None}
                item["scope"] = sc["scope"]
                item["project"] = sc["project"]
                item["project_name"] = reg_names.get(sc["project"]) if sc["project"] else None
                item["install_path"] = str(rp.packs_dir(home) / meta.get("dir", ""))
                item["used_by"] = usage.get(meta["id"], [])
                packs.append(item)
            return self._json(200, {"packs": packs})
        if len(parts) == 4 and parts[:3] == ["api", "v1", "rulepacks"]:
            return self._handle_rulepack_show(parts[3])
        if len(parts) == 5 and parts[:3] == ["api", "v1", "rulepacks"] and parts[4] == "export":
            return self._handle_rulepack_export(parts[3])
        if path == "/api/v1/strategies":
            return self._json(200, {"strategies": [strat.strategy_summary(x) for x in strat.list_strategies(home)]})
        if path == "/api/v1/methodologies":
            rows = meth.list_methodologies(home)
            bound = meth.template_projects(home)["templates"]
            usage = rulepack_usage(home)
            for m in rows:
                m["projects"] = bound.get(m["id"], [])
                via = []
                for rid in m.get("rulepacks") or []:
                    for u in usage.get(rid, []):
                        if u not in via:
                            via.append(u)
                m["rulepack_used_by"] = via
            return self._json(200, {"methodologies": rows})
        if len(parts) == 4 and parts[:3] == ["api", "v1", "methodologies"]:
            return self._handle_methodology_show(parts[3])
        return self._json(404, {"ok": False, "error": f"未知路由：{path}"})

    # -- POST / DELETE ----------------------------------------------------

    def do_POST(self):
        if not self._guard():
            return
        if not self._origin_ok():
            return self._json(403, {"ok": False, "error": "拒绝跨域写操作（Origin 不匹配）"})
        path = urllib.parse.urlsplit(self.path).path
        parts = [urllib.parse.unquote(p) for p in path.split("/") if p]

        try:
            body = self._read_body()
        except ConfigError as e:
            return self._json(400, {"ok": False, "error": str(e)})

        try:
            if path == "/api/v1/projects":
                return self._handle_add_project(body)
            if len(parts) == 4 and parts[:3] == ["api", "v1", "approvals"]:
                from . import approvals

                action = str(body.get("action") or "")
                ok, payload = approvals.decide(self.server.home, parts[3], action)
                if not ok:
                    return self._json(400 if "不存在" in str(payload.get("error")) else 409, {"ok": False, **payload})
                resp = {"ok": True, **payload}
                if action == "allow":
                    # 允许即执行：由平台按请求时的参数直接执行，AI 无需再带 approval_id 重试
                    from .mcp_server import execute_approval

                    exec_ok, result = execute_approval(self.server.home, parts[3])
                    resp["executed"] = True
                    resp["result_ok"] = bool(exec_ok)
                    resp["result"] = result
                    fresh = approvals.get_request(self.server.home, parts[3])
                    if isinstance(fresh, dict):
                        resp["request"] = approvals.public_request(fresh)
                return self._json(200, resp)
            if path == "/api/v1/demo":
                return self._handle_demo()
            if path == "/api/v1/config":
                return self._handle_config_global_put(body)
            if path == "/api/v1/settings":
                return self._handle_settings_post(body)
            if path == "/api/v1/agent-hooks":
                return self._handle_agent_hooks(body)
            if path == "/api/v1/env/install":
                from . import envcheck

                raw_tool = body.get("tool") if isinstance(body.get("tool"), str) and body.get("tool").strip() else None
                res = envcheck.install_missing(self.server.home, tools=[raw_tool] if raw_tool else None)
                return self._json(200, {"ok": True, "results": res["results"], "env": res["env"]})
            if path == "/api/v1/daemon":
                return self._handle_daemon_post(body)
            if path == "/api/v1/strategies":
                return self._handle_strategy_put(body)
            if len(parts) == 5 and parts[:3] == ["api", "v1", "projects"]:
                pid, action = parts[3], parts[4]
                if action == "check":
                    return self._handle_check(pid, body)
                if action == "commands":
                    return self._handle_allow_command(pid, body)
                if action == "waivers":
                    return self._handle_waiver_add(pid, body)
                if action == "waiver_remove":
                    return self._handle_waiver_remove(pid, body)
                if action == "nudge":
                    return self._handle_nudge_add(pid, body)
                if action == "mute":
                    return self._handle_mute_add(pid, body)
                if action == "mute_remove":
                    return self._handle_mute_remove(pid, body)
                if action == "config":
                    return self._handle_config_put(pid, body)
                if action == "strategies":
                    return self._handle_project_strategies(pid, body)
                if action == "signoffs":
                    return self._handle_signoff_add(pid, body)
                if action == "methodologies":
                    return self._handle_project_methodologies(pid, body)
                if action == "pause":
                    return self._handle_pause(pid, True)
                if action == "resume":
                    return self._handle_pause(pid, False)
                if action == "rulepacks":
                    return self._handle_project_rulepacks(pid, body)
            if path == "/api/v1/rulepacks/draft":
                return self._handle_draft(body)
            if path == "/api/v1/rulepacks/draft/install":
                return self._handle_draft_install(body)
            if path == "/api/v1/rulepacks/inspect":
                return self._handle_inspect(body)
            if path == "/api/v1/rulepacks/compose":
                return self._handle_rulepack_compose(body)
            if path == "/api/v1/rulepacks/import":
                return self._handle_rulepack_import(body)
            if path == "/api/v1/methodologies/import":
                return self._handle_methodology_import(body)
            if path == "/api/v1/methodologies/apply":
                return self._handle_methodology_apply(body)
            if path == "/api/v1/methodologies/remove":
                return self._handle_methodology_remove(body)
        except (ConfigError, rp.PackError) as e:
            errors = getattr(e, "errors", None) or [str(e)]
            return self._json(400, {"ok": False, "error": errors[0] if len(errors) == 1 else errors, "errors": errors})
        except Exception as e:  # noqa: BLE001 — never leak a stack to HTTP clients
            return self._json(500, {"ok": False, "error": f"server error: {type(e).__name__}"})
        return self._json(404, {"ok": False, "error": f"未知路由：{path}"})

    def do_DELETE(self):
        if not self._guard():
            return
        if not self._origin_ok():
            return self._json(403, {"ok": False, "error": "拒绝跨域写操作（Origin 不匹配）"})
        path = urllib.parse.urlsplit(self.path).path
        parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
        try:
            if len(parts) == 4 and parts[:3] == ["api", "v1", "projects"]:
                entry, removed_state = remove_project(self.server.home, parts[3])
                if self.server.watcher_service is not None:
                    self.server.watcher_service.remove_entry(entry["id"])
                return self._json(200, {"ok": True, "removed": entry, "removed_state": removed_state})
            if len(parts) == 4 and parts[:3] == ["api", "v1", "strategies"]:
                removed = strat.delete_strategy(self.server.home, parts[3])
                if not removed:
                    return self._json(404, {"ok": False, "error": f"策略不存在：{parts[3]}"})
                unbound = self._unbind_from_projects("strategies", parts[3])
                return self._json(200, {"ok": True, "id": parts[3], "unbound_from": unbound})
            if len(parts) == 4 and parts[:3] == ["api", "v1", "rulepacks"]:
                return self._handle_rulepack_delete(parts[3])
        except ConfigError as e:
            return self._json(404, {"ok": False, "error": str(e)})
        return self._json(404, {"ok": False, "error": f"未知路由：{path}"})

    # -- project handlers -------------------------------------------------

    def _handle_report(self, pid, lane=None):
        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        report, _p = latest_report(home, pid, lane=_lane_param_or_primary(home, pid, lane))
        if report is None:
            return self._json(404, {"ok": False, "error": f"项目 {pid} 尚无检查报告，请执行检查（supervision check）"})
        return self._json(200, report)

    def _handle_report_md(self, pid, ts=None, lane=None):
        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        lane_sel = _lane_param_or_primary(home, pid, lane)
        if ts:
            names = {p.stem: p for p in list_reports(home, pid, lane=lane_sel)}
            if ts not in names:
                return self._json(404, {"ok": False, "error": f"报告不存在：{ts}"})
            path = names[ts]
            report = read_json_lenient(path)
            if not report:
                return self._json(404, {"ok": False, "error": f"报告损坏：{ts}"})
        else:
            report, path = latest_report(home, pid, lane=lane_sel)
            if report is None:
                return self._json(404, {"ok": False, "error": f"项目 {pid} 尚无检查报告，请执行检查（supervision check）"})
        md_path = path.with_suffix(".md")
        if md_path.exists():
            text = md_path.read_text(encoding="utf-8")
        else:
            from .reports import render_markdown

            text = render_markdown(report)
        return self._send_bytes(200, text.encode("utf-8"), "text/markdown; charset=utf-8")

    def _load_report_for_ts(self, pid, ts, lane=None):
        """Return (report, path, error_response) for latest or a specific report name."""
        home = self.server.home
        if _registry_entry(home, pid) is None:
            return None, None, self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        lane_sel = _lane_param_or_primary(home, pid, lane)
        if ts:
            names = {p.stem: p for p in list_reports(home, pid, lane=lane_sel)}
            if ts not in names:
                return None, None, self._json(404, {"ok": False, "error": f"报告不存在：{ts}"})
            report = read_json_lenient(names[ts])
            if not report:
                return None, None, self._json(404, {"ok": False, "error": f"报告损坏：{ts}"})
            return report, names[ts], None
        report, path = latest_report(home, pid, lane=lane_sel)
        if report is None:
            return None, None, self._json(404, {"ok": False, "error": f"项目 {pid} 尚无检查报告，请执行检查（supervision check）"})
        return report, path, None

    def _handle_report_html(self, pid, ts=None, lane=None):
        report, _path, err = self._load_report_for_ts(pid, ts, lane)
        if err is not None:
            return err
        html = ins.render_report_html(report)
        return self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _handle_reports_list(self, pid, lane=None):
        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        lane_sel = _lane_param_or_primary(home, pid, lane)
        items = []
        for p in reversed(list_reports(home, pid, lane=lane_sel)[-50:]):
            data = read_json_lenient(p)
            if not data:
                continue
            items.append(
                {
                    "name": p.stem,
                    "generated_at": data.get("generated_at"),
                    "status": data.get("status"),
                    "summary": data.get("summary"),
                }
            )
        return self._json(200, {"ok": True, "reports": items})

    def _handle_config_get(self, pid):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        cfg_path = project_config_path(entry["path"])
        if not cfg_path.exists():
            return self._json(
                200,
                {"ok": True, "exists": False, "path": str(cfg_path), "config": default_project_json(), "errors": [], "raw": None},
            )
        raw_text = cfg_path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as e:
            return self._json(
                200,
                {"ok": True, "exists": True, "path": str(cfg_path), "config": None, "errors": [f"JSON 解析失败：{e}"], "raw": raw_text},
            )
        errors = jsonschema_mini.validate(data, PROJECT_SCHEMA)
        return self._json(
            200,
            {"ok": True, "exists": True, "path": str(cfg_path), "config": data if not errors else data, "errors": errors, "raw": raw_text},
        )

    def _handle_config_global_put(self, body):
        text = body.get("text")
        if not isinstance(text, str):
            return self._json(400, {"ok": False, "error": "text 需为字符串"})
        errors = validate_toml_text(text)
        if errors:
            return self._json(400, {"ok": False, "error": errors[0], "errors": errors})
        path = config_path(self.server.home)
        write_text_atomic(path, text)
        parsed, _ = parse_toml_text(text)
        return self._json(200, {"ok": True, "path": str(path), "parsed": parsed})

    def _handle_config_put(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        config = body.get("config")
        if not isinstance(config, dict):
            return self._json(400, {"ok": False, "error": "config 需为 JSON 对象"})
        errors = jsonschema_mini.validate(config, PROJECT_SCHEMA)
        if errors:
            return self._json(400, {"ok": False, "error": errors[0], "errors": errors})
        cfg_path = project_config_path(entry["path"])
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(cfg_path, config)
        return self._json(200, {"ok": True, "path": str(cfg_path), "config": config})

    def _handle_gate(self, pid, stage, require_review=None, lane=None):
        home = self.server.home
        if stage not in ("pack", "release", "export"):
            return self._json(400, {"ok": False, "error": f"stage 非法：{stage}"})
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            root = Path(entry["path"])
            config = load_project_config(root)
            lanes = strat.resolve_lanes(home, entry, config, lane_filter=lane)
            result = run_gate_lanes(
                home,
                entry,
                root,
                config,
                lanes,
                stage=stage,
                verify_only=True,
                require_review=require_review,
                lane_filter=lane,
            )
        except ConfigError as e:
            return self._json(400, {"ok": False, "error": str(e)})
        return self._json(200, result.payload)

    def _handle_events(self):
        """Server-Sent Events stream: emits {"type":"check","project":..,"status":..}."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        q = self.server.subscribe()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    event = q.get(timeout=15)
                    data = json.dumps(event, ensure_ascii=False)
                    self.wfile.write(f"event: update\ndata: {data}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.server.unsubscribe(q)

    def _generate_strategy_id(self, name):
        base = re.sub(r"[^a-z0-9._-]+", "-", str(name or "").strip().lower()).strip("-._")
        if not base or not base[0].isalnum():
            base = "st-" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(6))
        existing = {s.get("id") for s in strat.list_strategies(self.server.home)}
        cand = base[:40]
        n = 1
        while cand in existing:
            n += 1
            cand = f"{base[:36]}-{n}"
        return cand

    def _handle_strategy_put(self, body):
        spec = body.get("strategy") if isinstance(body.get("strategy"), dict) else body
        if not isinstance(spec, dict):
            raise ConfigError("请求体需包含 strategy 对象")
        spec = dict(spec)
        spec.setdefault("schema", "strategy/v0")
        if not spec.get("name") or not str(spec.get("name")).strip():
            raise ConfigError("缺少策略名称")
        spec["name"] = str(spec["name"]).strip()
        if not spec.get("id"):
            spec["id"] = self._generate_strategy_id(spec["name"])
        path = strat.save_strategy(self.server.home, spec)
        return self._json(200, {"ok": True, "path": str(path), "strategy": spec})

    def _unbind_from_projects(self, kind, item_id, also_project_json=True):
        """Remove `item_id` from every project's registry list + project.json list for kind."""
        home = self.server.home
        registry = load_registry(home)
        unbound = []
        changed = False
        for entry in registry.get("projects", []):
            ids = list(entry.get(kind) or [])
            if item_id in ids:
                entry[kind] = [x for x in ids if x != item_id]
                unbound.append(entry["id"])
                changed = True
            if also_project_json:
                try:
                    cfg_path = project_config_path(Path(entry["path"]))
                    if cfg_path.exists():
                        data = json.loads(cfg_path.read_text(encoding="utf-8"))
                        if isinstance(data, dict) and isinstance(data.get(kind), list) and item_id in data[kind]:
                            data[kind] = [x for x in data[kind] if x != item_id]
                            write_json_atomic(cfg_path, data)
                            if entry["id"] not in unbound:
                                unbound.append(entry["id"])
                except (OSError, json.JSONDecodeError, ConfigError):
                    pass
        if changed:
            save_registry(registry, home)
        return unbound

    def _strip_project_json(self, entry, key, item):
        try:
            cfg_path = project_config_path(Path(entry["path"]))
            if cfg_path.exists():
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get(key), list) and item in data[key]:
                    data[key] = [x for x in data[key] if x != item]
                    write_json_atomic(cfg_path, data)
        except (OSError, json.JSONDecodeError, ConfigError):
            pass

    def _strip_commands_allow(self, entry, allows):
        try:
            cfg_path = project_config_path(Path(entry["path"]))
            if not cfg_path.exists():
                return
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            allow = ((data.get("commands") or {}).get("allow")) if isinstance(data, dict) else None
            if not isinstance(allow, list):
                return
            def _keep(a):
                if not isinstance(a, dict):
                    return True
                for rm in allows:
                    if a.get("bin") == rm.get("bin") and list(a.get("args_prefix") or []) == list(rm.get("args_prefix") or []):
                        return False
                return True
            kept = [a for a in allow if _keep(a)]
            if len(kept) != len(allow):
                data.setdefault("commands", {})["allow"] = kept
                write_json_atomic(cfg_path, data)
        except (OSError, json.JSONDecodeError, ConfigError):
            pass

    def _handle_project_methodologies(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        from .service import attach_methodology, detach_methodology

        for mid in body.get("add") or []:
            if isinstance(mid, str) and mid:
                entry = attach_methodology(home, entry["id"], mid)
        for mid in body.get("remove") or []:
            if isinstance(mid, str) and mid:
                try:
                    allows = meth.template_binding(home, mid)["commands_allow"]
                except ConfigError:
                    allows = []
                entry = detach_methodology(home, entry["id"], mid)
                self._strip_project_json(entry, "methodologies", mid)
                if allows:
                    self._strip_commands_allow(entry, allows)
        return self._json(200, {"ok": True, "project": entry["id"], "methodologies": list(entry.get("methodologies") or [])})

    def _handle_project_strategies(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        from .service import attach_strategy, detach_strategy

        for sid in body.get("add") or []:
            if isinstance(sid, str) and sid:
                entry = attach_strategy(home, entry["id"], sid)
        for sid in body.get("remove") or []:
            if isinstance(sid, str) and sid:
                entry = detach_strategy(home, entry["id"], sid)
                self._strip_project_json(entry, "strategies", sid)
        return self._json(200, {"ok": True, "project": entry["id"], "strategies": list(entry.get("strategies") or [])})

    def _handle_journal(self, pid, query):
        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            limit = max(1, min(200, int((query.get("limit") or ["20"])[0])))
        except ValueError:
            limit = 20
        try:
            offset = max(0, int((query.get("offset") or ["0"])[0]))
        except ValueError:
            offset = 0
        entries, total = journal_page(home, pid, limit=limit, offset=offset)
        return self._json(
            200,
            {"ok": True, "project": pid, "entries": entries, "total": total, "limit": limit, "offset": offset},
        )

    def _handle_live(self, pid):
        """Live console data for one project: checking now? stats, lanes, MCP heartbeat, recent activity."""
        from . import agenthooks
        from .mcp_server import mcp_status, read_mcp_activity
        from .watcher import watch_status

        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        entries, _total = journal_page(home, pid, limit=15, offset=0)
        activity = []
        for e in entries:
            activity.append(
                {"ts": e.get("ts"), "source": "平台", "kind": e.get("kind") or "", "text": e.get("text") or ""}
            )
        for a in read_mcp_activity(home, limit=25):
            proj = a.get("project")
            if proj and proj != pid:
                continue
            tool = a.get("tool") or "initialize"
            ok_txt = "" if a.get("ok") is None else (" · 成功" if a.get("ok") else " · 失败")
            activity.append(
                {
                    "ts": a.get("ts"),
                    "source": "AI 助手",
                    "kind": "mcp",
                    "text": f"AI 助手通过 MCP 调用 {tool}{ok_txt}",
                }
            )
        activity.sort(key=lambda x: str(x.get("ts") or ""), reverse=True)
        st = agenthooks.hooks_status(home)
        per = (st.get("projects") or {}).get(pid) or {}
        return self._json(
            200,
            {
                "ok": True,
                "project": pid,
                "checking": checking_info(home, pid),
                "stats": stats_summary(home, pid),
                "lanes": lane_summaries(home, pid),
                "watch": watch_status(home),
                "hooks": {
                    "project": per,
                    "global": st.get("global") or {},
                    "labels": st.get("labels") or {},
                    "detected": st.get("detected") or [],
                },
                "mcp": mcp_status(home),
                "activity": activity[:20],
                "now": now_iso(),
            },
        )

    def _handle_pause(self, pid, paused):
        from .service import set_paused

        home = self.server.home
        if _registry_entry(home, pid) is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        entry = set_paused(home, pid, paused)
        if self.server.watcher_service is not None:
            self.server.watcher_service.add_entry(entry)
        return self._json(200, {"ok": True, "project": entry["id"], "paused": bool(entry.get("paused"))})

    def _handle_project_rulepacks(self, pid, body):
        from .service import attach_rulepack, detach_rulepack

        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        for rpid in body.get("remove") or []:
            if isinstance(rpid, str) and rpid:
                entry = detach_rulepack(home, entry["id"], rpid)
        for rpid in body.get("add") or []:
            if isinstance(rpid, str) and rpid:
                entry = attach_rulepack(home, entry["id"], rpid)
        config = load_project_config(Path(entry["path"]))
        mounts = mounted_rulepack_ids(entry, config)
        if self.server.watcher_service is not None:
            self.server.watcher_service.add_entry(entry)
        return self._json(200, {"ok": True, "project": entry["id"], "rulepacks": mounts})

    def _handle_rulepack_show(self, pack_id):
        home = self.server.home
        meta = next((p for p in rp.list_installed(home) if p["id"] == pack_id), None)
        if meta is None:
            return self._json(404, {"ok": False, "error": f"规则包未安装：{pack_id}"})
        manifest = {}
        try:
            manifest = json.loads(
                (rp.packs_dir(home) / meta["dir"] / "rulepack.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError, KeyError):
            manifest = {}
        raw_rules = manifest.get("rules") if isinstance(manifest, dict) else None
        if isinstance(raw_rules, list) and any(isinstance(r, dict) and "ref" in r for r in raw_rules):
            rules, missing = rp.expand_manifest_rules(home, manifest)
            for r in rules:
                src = r.get("_src") if isinstance(r, dict) else None
                if isinstance(src, dict):
                    r["_src"] = {"pack": src.get("pack"), "verified": bool(src.get("verified"))}
            manifest = dict(manifest)
            manifest["rules"] = rules
            if missing:
                manifest["missing_refs"] = missing
        sc = rp.installed_pack_scope(home, meta)
        pack_out = {
            **meta,
            "install_path": str(rp.packs_dir(home) / meta.get("dir", "")),
            "scope": sc["scope"],
            "project": sc["project"],
        }
        return self._json(200, {"ok": True, "pack": pack_out, "manifest": manifest})

    def _handle_rulepack_compose(self, body):
        name = body.get("name") if isinstance(body.get("name"), str) else ""
        description = body.get("description") if isinstance(body.get("description"), str) else ""
        rules = body.get("rules") if isinstance(body.get("rules"), list) else []
        require_review = body.get("require_review")
        res = rp.compose_rulepack(
            self.server.home, name=name, description=description, rules=rules, require_review=require_review
        )
        return self._json(200, {"ok": True, "pack": res["pack"], "manifest": res["manifest"]})

    def _handle_settings_get(self):
        from .config import load_global_config
        from .llm import get_llm_config
        from .mcp_server import mcp_status

        home = self.server.home
        cfg = load_global_config(home)
        gate = cfg.get("gate") if isinstance(cfg.get("gate"), dict) else {}
        return self._json(
            200,
            {
                "ok": True,
                "llm": get_llm_config(home),
                "gate": {"require_review": gate.get("require_review", False)},
                "mcp": mcp_status(home),
                "home": str(home),
                "config_path": str(config_path(home)),
            },
        )

    def _handle_settings_post(self, body):
        from .config import update_global_config

        home = self.server.home
        updates = {}
        llm = body.get("llm")
        if isinstance(llm, dict):
            cur = {}
            if "enabled" in llm:
                cur["enabled"] = bool(llm["enabled"])
            for k in ("protocol", "base_url", "api_key", "model"):
                if k in llm:
                    if not isinstance(llm[k], str):
                        raise ConfigError(f"llm.{k} 需为字符串")
                    cur[k] = llm[k] if k == "api_key" else llm[k].strip()
            if "protocol" in cur and cur["protocol"] not in ("openai", "anthropic"):
                raise ConfigError("llm.protocol 仅支持 openai 或 anthropic")
            for k, lo, hi in (
                ("timeout_sec", 5, 600),
                ("max_input_chars", 1000, 200000),
                ("max_calls", 1, 100),
            ):
                if k in llm:
                    try:
                        v = int(llm[k])
                    except (TypeError, ValueError):
                        raise ConfigError(f"llm.{k} 需为整数")
                    cur[k] = max(lo, min(hi, v))
            updates["llm"] = cur
        gate = body.get("gate")
        if isinstance(gate, dict) and "require_review" in gate:
            rr = gate["require_review"]
            if rr in ("", False, None, "none", "false", "off", "no"):
                val = False
            elif rr in (True, "all", "true", "on", "yes"):
                val = True
            elif isinstance(rr, list):
                val = [str(x).strip() for x in rr if str(x).strip()]
            elif isinstance(rr, str):
                val = [x.strip() for x in rr.split(",") if x.strip()]
            else:
                raise ConfigError("gate.require_review 需为 true、false 或阶段列表")
            updates["gate"] = {"require_review": val}
        if not updates:
            raise ConfigError("无可保存的设置项（llm / gate）")
        data = update_global_config(home, updates)
        return self._json(200, {"ok": True, "saved": list(updates), "config": data})

    def _handle_rulepack_delete(self, pack_id):
        home = self.server.home
        users = rp.referencing_packs(home, pack_id)
        if users:
            return self._json(
                409,
                {
                    "ok": False,
                    "error": f"组合规则包 {'、'.join(users)} 正在复用该规则包的规则。请先删除或修改相关组合规则包。",
                },
            )
        for spec in strat.list_strategies(home):  # 旧版遗留策略（已不推荐新建）
            if pack_id in (spec.get("rulepacks") or []):
                return self._json(
                    409,
                    {"ok": False, "error": f"以下策略正在引用该规则包：《{spec.get('name') or spec.get('id')}》。请先在对应策略中取消引用。"},
                )
        try:
            removed = rp.remove_pack(home, pack_id)
        except rp.PackError as e:
            return self._json(404, {"ok": False, "error": str(e)})
        unbound = self._unbind_from_projects("rulepacks", pack_id)
        return self._json(200, {"ok": True, **removed, "unbound_from": unbound})

    def _handle_fs(self, query):
        base = Path.home().resolve()
        raw = (query.get("path") or [""])[0]
        target = Path(raw).expanduser() if raw else base
        try:
            target = target.resolve()
        except OSError:
            return self._json(400, {"ok": False, "error": "路径不可用"})
        if target != base and base not in target.parents:
            return self._json(403, {"ok": False, "error": "仅可浏览用户主目录内的文件夹"})
        if not target.is_dir():
            return self._json(400, {"ok": False, "error": f"路径不是目录：{target}"})
        dirs = []
        try:
            for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
                    continue
                is_project = any(
                    (entry / marker).exists()
                    for marker in ("package.json", "pyproject.toml", ".git", ".supervision", "README.md")
                )
                dirs.append({"name": entry.name, "path": str(entry), "is_project": is_project})
        except OSError as e:
            return self._json(400, {"ok": False, "error": f"读取失败：{e}"})
        parent = str(target.parent) if target != base else None
        return self._json(200, {"ok": True, "path": str(target), "parent": parent, "dirs": dirs})

    def _handle_rulepacks_export_all(self):
        home = self.server.home
        packs = [p for p in rp.list_installed(home) if p.get("installed")]
        tmp = Path(tempfile.mkdtemp(prefix="supervision-exportall-"))
        try:
            bundle = tmp / "supervision-rulepacks.zip"
            with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
                for meta in packs:
                    inner = tmp / f"{meta['id']}-{meta['version']}.zip"
                    rp.export_rulepack(meta["id"], home, out=inner)
                    info = zipfile.ZipInfo(
                        f"{meta['id']}-{meta['version']}.zip", date_time=(1980, 1, 1, 0, 0, 0)
                    )
                    info.compress_type = zipfile.ZIP_STORED
                    info.external_attr = 0o644 << 16
                    info.create_system = 3
                    zf.writestr(info, inner.read_bytes())
            data = bundle.read_bytes()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return self._send_bytes(200, data, "application/zip")

    def _handle_demo(self):
        from .demo import run_demo
        home = self.server.home
        res = run_demo(home)
        if self.server.watcher_service is not None:
            demo_root = Path(res["demo_root"])
            for e in load_registry(home).get("projects", []):
                try:
                    p = Path(e.get("path", "")).resolve()
                except OSError:
                    continue
                if p == demo_root or demo_root in p.parents:
                    self.server.watcher_service.add_entry(e)
        return self._json(200, res)

    def _handle_add_project(self, body):
        path = body.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ConfigError("缺少 path（项目目录绝对路径）")
        rulepacks = body.get("rulepacks")
        if rulepacks is not None and (
            not isinstance(rulepacks, list) or not all(isinstance(x, str) for x in rulepacks)
        ):
            raise ConfigError("rulepacks 需为字符串数组")
        created, entry = add_project(
            self.server.home,
            path.strip(),
            project_id=body.get("id") if isinstance(body.get("id"), str) else None,
            name=body.get("name") if isinstance(body.get("name"), str) and body.get("name").strip() else None,
            rulepacks=rulepacks,
        )
        detect = body.get("detect")
        detect = bool(detect) if isinstance(detect, bool) else str(detect or "").lower() in ("1", "true", "yes", "on")
        detected = None
        config_written = None
        if detect:
            from .workflow import detect_project_config

            root = Path(entry["path"])
            cfg_path = project_config_path(root)
            if not cfg_path.exists():
                cfg = detect_project_config(root)
                cfg_path.parent.mkdir(parents=True, exist_ok=True)
                write_json_atomic(cfg_path, cfg)
                detected = {k: cfg[k] for k in ("assets", "docs", "source", "ignore")}
                config_written = str(cfg_path)
        if self.server.watcher_service is not None:
            self.server.watcher_service.add_entry(entry)
        return self._json(
            200,
            {
                "ok": True,
                "created": created,
                "project": entry,
                "detected": detected,
                "config_written": config_written,
            },
        )

    def _handle_auto(self):
        """Everything about automatic checking: watcher heartbeat, agent hooks, per-project staleness."""
        from . import agenthooks
        from .autocheck import project_auto_info
        from .watcher import watch_status

        home = self.server.home
        entries = load_registry(home).get("projects", [])
        projects = {}
        for e in entries:
            info = project_auto_info(home, e)
            info["paused"] = bool(e.get("paused"))
            projects[e["id"]] = info
        return self._json(
            200,
            {
                "ok": True,
                "watch": watch_status(home),
                "hooks": agenthooks.hooks_status(home),
                "projects": projects,
            },
        )

    def _handle_daemon_post(self, body):
        """后台常驻与开机自启开关：开启操作需用户提供明确授权（consent: true）。"""
        from . import daemon

        home = self.server.home
        action = str(body.get("action") or "").strip()
        if action == "uninstall":
            try:
                res = daemon.uninstall_daemon(home, unload=True)
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"ok": False, "error": f"关闭失败：{type(e).__name__}: {e}"})
            return self._json(200, {"ok": True, **res, "status": _daemon_payload(home)})
        if action != "install":
            return self._json(400, {"ok": False, "error": "action 需为 install 或 uninstall"})
        if body.get("consent") is not True:
            return self._json(
                400,
                {
                    "ok": False,
                    "error": "缺少用户授权。请在看板「设置」页面确认开启，或运行 supervision daemon install（该接口需传 consent: true）。",
                },
            )
        try:
            res = daemon.install_daemon(home, port=daemon._default_port(home), load=True)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"ok": False, "error": f"开启失败：{type(e).__name__}: {e}"})
        ok = bool(res.get("loaded"))
        payload = {"ok": ok, **res, "status": _daemon_payload(home)}
        if not ok:
            payload["error"] = res.get("load_error") or "服务文件已写入，但服务加载失败。可重试，或运行 supervision daemon install。"
        return self._json(200 if ok else 500, payload)

    def _handle_agent_hooks(self, body):
        from . import agenthooks

        action = str(body.get("action") or "").strip()
        scope = "global" if body.get("scope") == "global" else "project"
        # agents 列表（看板弹框勾选）；兼容旧的单个 agent 参数（缺省 all = 本机检测到的全部平台）
        raw_agents = body.get("agents")
        if isinstance(raw_agents, list):
            agents = [str(a) for a in raw_agents if isinstance(a, str) and a.strip()] or "all"
        else:
            agents = body.get("agent") or "all"
        project = body.get("project") if isinstance(body.get("project"), str) and body.get("project") else None
        home = self.server.home
        if action not in ("install", "uninstall"):
            return self._json(400, {"ok": False, "error": "action 需为 install 或 uninstall"})
        fn = agenthooks.install_hooks if action == "install" else agenthooks.uninstall_hooks
        res = fn(
            home,
            project_key=project if scope == "project" else None,
            agents=agents,
            scope=scope,
        )
        if not res.get("targets"):
            return self._json(400, {"ok": False, "error": "无可操作项目，需先登记项目", **res})
        res["status"] = agenthooks.hooks_status(home)
        return self._json(200 if res.get("ok") else 500, res)

    def _handle_allow_command(self, pid, body):
        from .service import allow_project_command

        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            res = allow_project_command(
                home,
                entry,
                body.get("bin"),
                body.get("args_prefix") if isinstance(body.get("args_prefix"), list) else [],
            )
        except ConfigError as e:
            return self._json(400, {"ok": False, "error": str(e)})
        return self._json(200, {"ok": True, **res})

    def _handle_check(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        override = body.get("rulepacks") if isinstance(body.get("rulepacks"), list) else None
        lane = body.get("lane") if isinstance(body.get("lane"), str) and body.get("lane") else None
        try:
            with self.server.project_lock(entry["id"]):
                _lanes, outcomes = perform_checks(
                    home, entry, rulepacks_override=override, lane_filter=lane, trigger="manual"
                )
        except ConfigError as e:
            # 已解绑最后一个规则包或方法论：无可执行通道不属于错误，返回空结果供页面刷新
            if "未绑定任何规则包" in str(e) and override is None and lane is None:
                return self._json(
                    200,
                    {
                        "ok": True,
                        "project": entry["id"],
                        "multi_lane": True,
                        "lanes": {},
                        "pending_nudges": pending_nudges(home, entry["id"]),
                        "note": "未绑定任何检查内容",
                    },
                )
            raise
        nudges = pending_nudges(home, entry["id"])
        if len(outcomes) == 1:
            return self._json(200, {**outcomes[0].report, "pending_nudges": nudges})
        return self._json(
            200,
            {
                "ok": True,
                "project": entry["id"],
                "multi_lane": True,
                "lanes": {o.lane: o.report for o in outcomes},
                "pending_nudges": nudges,
            },
        )

    def _handle_signoff_add(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        state = load_state(home, pid)
        try:
            signoff = add_signoff(
                home,
                entry["id"],
                body.get("rule", ""),
                body.get("glob", "") or "**/*",
                body.get("reason", ""),
                owner=body.get("owner", "") or "",
                expires=(body.get("expires") or "").strip() or None,
                manifest_hash=state.get("manifest_hash") if state else None,
            )
        except ValueError as e:
            return self._json(400, {"ok": False, "error": f"签核参数非法：{e}"})
        status, days = signoff_status(signoff)
        return self._json(200, {"ok": True, "signoff": signoff, "status": status, "days": days})

    def _handle_waiver_add(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            waiver = add_waiver(
                home,
                entry["id"],
                body.get("rule", ""),
                body.get("glob", ""),
                body.get("reason", ""),
                body.get("expires", ""),
                owner=body.get("owner", "") or "",
            )
        except ValueError as e:
            return self._json(400, {"ok": False, "error": f"豁免参数非法：{e}"})
        status, days = waiver_status(waiver)
        return self._json(200, {"ok": True, "waiver": waiver, "status": status, "days": days})

    def _handle_nudge_add(self, pid, body):
        """登记督促项（对应看板「督促 AI 修复」）：AI 在后续 status/check 调用或钩子触发时必须处理。"""
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            nudge = add_nudge(
                home,
                entry["id"],
                str(body.get("rule") or ""),
                file=body.get("file") if isinstance(body.get("file"), str) else None,
                glob=body.get("glob") if isinstance(body.get("glob"), str) else None,
                message=str(body.get("message") or ""),
                fix=str(body.get("fix") or ""),
            )
        except ValueError as e:
            return self._json(400, {"ok": False, "error": str(e)})
        return self._json(200, {"ok": True, "nudge": nudge, "pending": pending_nudges(home, entry["id"])})

    def _handle_mute_add(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        try:
            mute = add_mute(home, entry["id"], str(body.get("rule") or ""), str(body.get("glob") or "**/*"))
        except ValueError as e:
            return self._json(400, {"ok": False, "error": str(e)})
        return self._json(200, {"ok": True, "mute": mute, "mutes": load_mutes(home, entry["id"])})

    def _handle_mute_remove(self, pid, body):
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        removed = remove_mute(home, entry["id"], str(body.get("rule") or ""), str(body.get("glob") or "**/*"))
        return self._json(200, {"ok": True, "removed": removed, "mutes": load_mutes(home, entry["id"])})

    def _handle_waiver_remove(self, pid, body):
        """取消一条豁免记录并恢复检查：同时清理 waivers.json 与 project.json。"""
        home = self.server.home
        entry = _registry_entry(home, pid)
        if entry is None:
            return self._json(404, {"ok": False, "error": f"未找到项目：{pid}"})
        rule = str(body.get("rule") or "").strip()
        glob = str(body.get("glob") or "**/*").strip() or "**/*"
        if not rule:
            return self._json(400, {"ok": False, "error": "缺少参数 rule"})
        removed = remove_waiver(home, entry["id"], rule, glob)
        try:
            cfg_path = project_config_path(Path(entry["path"]))
            if cfg_path.exists():
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("waivers"), list):
                    keep = [
                        w for w in raw["waivers"]
                        if not (
                            isinstance(w, dict)
                            and str(w.get("rule") or "").strip() == rule
                            and ((str(w.get("glob") or "**/*").strip() or "**/*") == glob)
                        )
                    ]
                    if len(keep) != len(raw["waivers"]):
                        raw["waivers"] = keep
                        write_json_atomic(cfg_path, raw)
                        removed = True
        except (OSError, json.JSONDecodeError, ConfigError):
            pass
        return self._json(200, {"ok": True, "removed": removed, "rule": rule, "glob": glob})

    # -- rulepack handlers (P2-2) ----------------------------------------

    def _handle_rulepack_export(self, pack_id):
        home = self.server.home
        try:
            with tempfile.TemporaryDirectory(prefix="supervision-export-") as td:
                out = rp.export_rulepack(pack_id, home, out=Path(td) / f"{pack_id}.zip")
                data = out.read_bytes()
        except rp.PackError as e:
            return self._json(404, {"ok": False, "error": str(e)})
        return self._send_bytes(200, data, "application/zip")

    def _draft_root(self, pack_id):
        home = self.server.home
        if not isinstance(pack_id, str) or not rp.PACK_ID_RE.match(pack_id):
            raise ConfigError(f"规则包 id 不符合规则：{pack_id!r}。id 使用小写字母与点分格式，例如 demo.pack。")
        return home / "rulepacks-drafts" / pack_id

    def _write_draft(self, body):
        manifest = body.get("manifest")
        if not isinstance(manifest, dict):
            raise ConfigError("缺少 manifest 对象")
        draft_dir = self._draft_root(manifest.get("id"))
        if draft_dir.exists():
            shutil.rmtree(draft_dir)
        draft_dir.mkdir(parents=True)
        (draft_dir / "rulepack.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        fixtures = body.get("fixtures") or {}
        for bucket in ("good", "bad"):
            files = fixtures.get(bucket) or {}
            if not isinstance(files, dict):
                raise ConfigError(f"fixtures.{bucket} 需为 {{路径: 内容}} 对象")
            for rel, content in files.items():
                rel_s = str(rel).replace("\\", "/").lstrip("/")
                segs = [p for p in rel_s.split("/") if p and p != "."]
                if not segs or ".." in segs:
                    raise ConfigError(f"fixtures.{bucket} 路径非法：{rel}")
                target = draft_dir / "fixtures" / bucket / "/".join(segs)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(content), encoding="utf-8")
        return draft_dir, manifest

    def _handle_draft(self, body):
        draft_dir, _manifest = self._write_draft(body)
        data, fixtures, errors = rp.validate_rulepack(draft_dir)
        if errors:
            return self._json(200, {"ok": False, "stage": "schema", "errors": errors, "draft": True})
        if fixtures is None:
            return self._json(
                200,
                {
                    "ok": True,
                    "stage": "saved",
                    "draft": True,
                    "unverified": True,
                    "errors": [],
                    "warnings": ["未提供 fixtures/good 与 fixtures/bad。安装后状态为未验证，block 规则降级为 warn。"],
                },
            )
        report = rp.run_fixtures(data, fixtures)
        return self._json(
            200,
            {
                "ok": report["ok"],
                "stage": "fixtures",
                "draft": True,
                "errors": report["problems"],
                "fixtures": rp.fixture_summary(report),
            },
        )

    def _handle_draft_install(self, body):
        draft_dir = self._draft_root(body.get("id"))
        if not (draft_dir / "rulepack.json").is_file():
            raise ConfigError(f"草稿不存在：{body.get('id')}。请先保存草稿。")
        result = rp.import_rulepack(draft_dir, self.server.home, trust_script=bool(body.get("trust_script")))
        return self._json(200, {"ok": True, **result})

    def _resolve_source(self, body):
        """Resolve {zip_base64?} or {path?} into (path, tmp_dir_to_cleanup_or_None)."""
        if body.get("zip_base64"):
            try:
                raw = base64.b64decode(body["zip_base64"])
            except Exception:  # noqa: BLE001
                raise ConfigError("zip_base64 解码失败")
            tmp = Path(tempfile.mkdtemp(prefix="supervision-upload-"))
            zpath = tmp / "upload.zip"
            zpath.write_bytes(raw)
            return zpath, tmp
        path = body.get("path")
        if isinstance(path, str) and path.strip():
            return Path(path).expanduser(), None
        raise ConfigError("需选择 zip 文件，或提供文件／目录路径")

    def _inspect_zip(self, src_path):
        with rp._PreparedSource(src_path) as pack_dir:
            data, fixtures, errors = rp.validate_rulepack(pack_dir)
            info = {
                "ok": not errors,
                "schema_errors": errors,
                "id": None,
                "name": None,
                "version": None,
                "rules": [],
                "declarations": [],
                "scripts": [],
                "fixtures": None,
                "verified": None,
                "needs_trust": False,
            }
            if errors:
                return info
            info.update(
                {
                    "id": data["id"],
                    "name": data.get("name"),
                    "version": data["version"],
                    "targets": data.get("targets"),
                }
            )
            for r in data.get("rules", []):
                entry = {
                    "id": r.get("id"),
                    "title": r.get("title"),
                    "severity": r.get("severity"),
                    "kind": r.get("kind"),
                    "check_type": (r.get("check") or {}).get("type") if r.get("kind") == "builtin" else None,
                }
                info["rules"].append(entry)
                if r.get("kind") in ("command", "script", "llm"):
                    decl = {"id": r.get("id"), "kind": r.get("kind")}
                    if r.get("kind") == "command":
                        decl["cmd"] = (r.get("check") or {}).get("cmd")
                    if r.get("kind") == "script":
                        entry_rel = (r.get("check") or {}).get("entry")
                        decl["entry"] = entry_rel
                        try:
                            sp = rp.safe_join(pack_dir, entry_rel) if isinstance(entry_rel, str) else None
                        except Exception:  # noqa: BLE001
                            sp = None
                        if sp is not None and sp.is_file():
                            decl["sha256"] = rp.sha256_file(sp)
                            info["scripts"].append({"entry": entry_rel, "sha256": decl["sha256"]})
                    info["declarations"].append(decl)
                    if r.get("kind") == "script":
                        info["needs_trust"] = True
            if fixtures is None:
                info["verified"] = False
                info["fixtures"] = {"ok": False, "problems": ["未提供 fixtures/good 与 fixtures/bad"]}
            else:
                fr = rp.run_fixtures(data, fixtures)
                info["verified"] = bool(fr["ok"])
                info["fixtures"] = rp.fixture_summary(fr)
            return info

    def _handle_inspect(self, body):
        src, tmp = self._resolve_source(body)
        try:
            if not src.exists():
                raise ConfigError(f"路径不存在：{src}")
            info = self._inspect_zip(src)
            return self._json(200, info)
        finally:
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)

    def _handle_rulepack_import(self, body):
        home = self.server.home
        if body.get("draft_id"):
            draft_dir = self._draft_root(body["draft_id"])
            if not (draft_dir / "rulepack.json").is_file():
                raise ConfigError(f"草稿不存在：{body['draft_id']}")
            result = rp.import_rulepack(draft_dir, home, trust_script=bool(body.get("trust_script")))
            return self._json(200, {"ok": True, **result})
        src, tmp = self._resolve_source(body)
        try:
            result = rp.import_rulepack(src, home, trust_script=bool(body.get("trust_script")))
        finally:
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)
        return self._json(200, {"ok": True, **result})

    # -- methodology handlers (P3) ---------------------------------------

    def _handle_methodology_show(self, mid):
        try:
            meta, data, store = meth.read_methodology_store(self.server.home, mid)
        except ConfigError as e:
            return self._json(404, {"ok": False, "error": str(e)})
        sc = rp.manifest_scope(data)
        meta_out = {**meta, "scope": sc["scope"], "project": sc["project"]}
        data_out = {**data, "scope": sc["scope"], "project": sc["project"]} if isinstance(data, dict) else data
        return self._json(
            200,
            {"ok": True, "meta": meta_out, "methodology": data_out, "checklist": str(store / "CHECKLIST.md")},
        )

    def _handle_methodology_import(self, body):
        home = self.server.home
        src, tmp = self._resolve_source(body)
        try:
            result = meth.import_methodology(
                src,
                home,
                id_override=body.get("id") if isinstance(body.get("id"), str) else None,
                version_override=body.get("version") if isinstance(body.get("version"), str) else None,
                with_llm_review=bool(body.get("with_llm_review")),
                trust_script=bool(body.get("trust_script")),
                extract_llm=bool(body.get("extract_llm")),
            )
        finally:
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)
        return self._json(200, {"ok": True, **result})

    def _handle_methodology_apply(self, body):
        home = self.server.home
        mid = body.get("id")
        project = body.get("project")
        if not isinstance(mid, str) or not mid:
            raise ConfigError("缺少方法论 id")
        if not isinstance(project, str) or not project:
            raise ConfigError("缺少 project（项目 id 或目录路径）")
        raw = Path(project).expanduser()
        if raw.is_dir():
            root = raw.resolve()
        else:
            entry = find_project_entry(load_registry(home), project)
            if entry is None:
                raise ConfigError(f"project 既不是有效目录，也不是已登记项目：{project}")
            root = Path(entry["path"]).resolve()
        actions = meth.apply_methodology(home, mid, root)
        return self._json(200, {"ok": True, **actions})

    def _handle_methodology_remove(self, body):
        mid = body.get("id")
        if not isinstance(mid, str) or not mid:
            raise ConfigError("缺少方法论 id")
        try:
            removed = meth.remove_methodology(self.server.home, mid, keep_rulepacks=bool(body.get("keep_rulepacks")))
        except ConfigError as e:
            return self._json(404, {"ok": False, "error": str(e)})
        return self._json(200, {"ok": True, **removed})


def create_server(home, host="127.0.0.1", port=9211, watch=False, interval=2.0, debounce=2.0, notify_enabled=True):
    return SupervisionHTTPServer(
        (host, port), home, watch=watch, interval=interval, debounce=debounce, notify_enabled=notify_enabled
    )
