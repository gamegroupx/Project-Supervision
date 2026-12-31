"""Agent lifecycle hooks: make the AI coding agent call supervision automatically.

Installs three hooks into settings files of every supported agent:

  PostToolUse  (Write/Edit/...)  -> `supervision hook post-edit`  : auto-check, blocking
                                    findings go back to the agent as feedback
  Stop                           -> `supervision hook stop`       : agent may not finish
                                    while unchecked changes or block findings remain
  SessionStart                   -> `supervision hook session-start`: tells the agent
                                    supervision is watching this project

The hook commands are plain argv `<python> _hook_launcher.py hook <event> --home <home>`
(works on POSIX sh and Windows cmd alike); they read the event JSON from stdin, resolve
the registered project from cwd/file_path, run an incremental check when files changed,
and never crash the agent. The same runtime serves all agents
(Claude Code style “exit 2 + stderr” blocking protocol):

  qoder     Qoder CN        ~/.qoder-cn/settings.json          <proj>/.qoder/settings.local.json
  claude    Claude Code     ~/.claude/settings.json            <proj>/.claude/settings.local.json
  workbuddy WorkBuddy       ~/.codebuddy/settings.json         <proj>/.codebuddy/settings.local.json
            (CodeBuddy Code CLI, WorkBuddy Code CLI — same .codebuddy layout)
  trae      Trae            ~/.trae-cn/hooks.json              <proj>/.trae/hooks.json
  codex     Codex CLI       ~/.codex/hooks.json                <proj>/.codex/hooks.json

`scope="project"` writes the project-local file; `scope="global"` writes the user-level
file (applies to every workspace). Note: WorkBuddy Code CLI and Codex require a one-time
approval of externally written hooks (`/hooks` panel / review prompt).
"""

import json
import os
import shlex
import sys
from pathlib import Path

from .config import find_project_entry, load_registry, write_json_atomic

AGENTS = {
    "qoder": {
        "label": "Qoder CN",
        "style": "claude",
        "global": ".qoder-cn/settings.json",
        "project": ".qoder/settings.local.json",
        "detect": (".qoder-cn",),
    },
    "claude": {
        "label": "Claude Code",
        "style": "claude",
        "global": ".claude/settings.json",
        "project": ".claude/settings.local.json",
        "detect": (".claude",),
    },
    "workbuddy": {
        "label": "WorkBuddy",
        "style": "claude",
        "global": ".codebuddy/settings.json",
        "project": ".codebuddy/settings.local.json",
        "detect": (".codebuddy", ".workbuddy"),
    },
    "trae": {
        "label": "Trae",
        "style": "trae",
        "global": ".trae-cn/hooks.json",
        "project": ".trae/hooks.json",
        "detect": (".trae-cn", ".trae"),
    },
    "codex": {
        "label": "Codex",
        "style": "codex",
        "global": ".codex/hooks.json",
        "project": ".codex/hooks.json",
        "detect": (".codex",),
    },
}
SUPPORTED = tuple(AGENTS)
MARKER = "supervision hook "  # legacy POSIX env-prefix form (still recognised & cleaned up)
LAUNCHER_MARK = "_hook_launcher.py"

CLAUDE_MATCHER = (
    "^(Write|Edit|MultiEdit|NotebookEdit|write_file|edit_file|create_file|apply_patch|StrReplace|replace_in_file)$"
)
TRAE_MATCHER = "^(Write|Edit)$"
CODEX_MATCHER = "^(apply_patch|Edit|Write|MultiEdit|NotebookEdit)$"

# (settings event, sub-event passed to `supervision hook`) — identical names across agents
_EVENT_SUBS = [
    ("PostToolUse", "post-edit"),
    ("Stop", "stop"),
    ("SessionStart", "session-start"),
]
_EVENT_BY_SUB = {sub: ev for ev, sub in _EVENT_SUBS}


def event_specs(agent):
    """[(event, matcher or None, timeout, sub, group_extra)] for one agent's hook format."""
    style = AGENTS[agent]["style"]
    if style == "trae":
        return [
            ("PostToolUse", TRAE_MATCHER, 30, "post-edit", {}),
            ("Stop", None, 60, "stop", {"loop_limit": 8}),
            ("SessionStart", None, 20, "session-start", {}),
        ]
    if style == "codex":
        return [
            ("PostToolUse", CODEX_MATCHER, 30, "post-edit", {}),
            ("Stop", None, 60, "stop", {}),
            # Codex SessionStart matcher matches the source (startup / resume).
            ("SessionStart", "startup|resume", 20, "session-start", {}),
        ]
    return [
        ("PostToolUse", CLAUDE_MATCHER, 30, "post-edit", {}),
        ("Stop", None, 60, "stop", {}),
        ("SessionStart", None, 20, "session-start", {}),
    ]


def _q(s):
    """Quote one argument for both POSIX sh and Windows cmd (double quotes work in both)."""
    s = str(s)
    if s and not any(c in s for c in " \t\"'&|<>^()%!$`"):
        return s
    return '"' + s.replace('"', '\\"') + '"'


def hook_command(home, sub):
    """Cross-platform hook command installed into agent settings.

    Plain argv (no ``VAR=value cmd`` env prefix — Windows cmd cannot parse that):
    ``<python> <pkg>/_hook_launcher.py hook <sub> --home <home>``.  The launcher puts the
    package root on sys.path, so it works from a checkout without pip install / PATH setup.
    """
    parts = [
        _q(sys.executable),
        _q(Path(__file__).resolve().parent / LAUNCHER_MARK),
        "hook",
        sub,
        "--home",
        _q(str(home)),
    ]
    return " ".join(parts)


def _user_home(user_home=None):
    if user_home:
        return Path(user_home).expanduser().resolve()
    env_home = os.environ.get("SUPERVISION_USER_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    return Path.home()


def _one_time_notes(agents):
    """Per-agent one-time confirmations the user still has to do after install."""
    out = []
    if "workbuddy" in agents:
        out.append("WorkBuddy：打开 /hooks 面板审核并信任 supervision 钩子一次，外部写入的 hooks 需确认后才生效。")
    if "codex" in agents:
        out.append("Codex：在 Codex CLI 中运行 /hooks 并信任 supervision 钩子一次，之后新开的会话生效。")
    if "trae" in agents:
        out.append("Trae：设置 → Hooks 中将运行方式设为「本地自动运行」，沙箱模式可能无法读取 ~/.supervision。")
    if "qoder" in agents or "claude" in agents:
        out.append("Qoder CN / Claude Code：无需额外操作，新开会话即生效。")
    return out


def _normalize_agents(agents):
    if not agents or agents == "all":
        return None  # caller decides (detect / default)
    if isinstance(agents, str):
        return [a for a in agents.split(",") if a in AGENTS] or None
    return [a for a in agents if a in AGENTS] or None


def _global_path(agent, uh):
    spec = AGENTS[agent]
    if agent == "trae":
        # Trae CN uses ~/.trae-cn; the international build uses ~/.trae.
        if not (uh / ".trae-cn").exists() and (uh / ".trae").exists():
            return uh / ".trae/hooks.json"
        return uh / spec["global"]
    if agent == "codex":
        env_home = os.environ.get("CODEX_HOME")
        if env_home:
            return Path(env_home).expanduser() / "hooks.json"
        return uh / spec["global"]
    return uh / spec["global"]


def detect_agents(home, user_home=None, projects=None):
    """Which agents are present on this machine (config dir exists globally or in a project)."""
    uh = _user_home(user_home)
    found = []
    entries = projects if projects is not None else load_registry(home).get("projects", [])
    for name, spec in AGENTS.items():
        if any((uh / d).is_dir() for d in spec["detect"]):
            found.append(name)
            continue
        for e in entries:
            if any((Path(e["path"]) / d).is_dir() for d in spec["detect"]):
                found.append(name)
                break
    return found


def _load_settings(path):
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _is_ours(entry):
    cmd = str(entry.get("command", "")) if isinstance(entry, dict) else ""
    if not cmd:
        return False
    return MARKER in cmd or (LAUNCHER_MARK in cmd and " hook " in cmd)


def _cmd_sub(cmd):
    """Hook sub-command (`post-edit` / `stop` / `session-start`) an installed command runs."""
    for _event, sub in _EVENT_SUBS:
        if (" hook " + sub + " ") in (cmd.rstrip() + " "):
            return sub
    return None


def _cmd_targets_home(cmd, home):
    h = str(home)
    if f"SUPERVISION_HOME={shlex.quote(h)}" in cmd or f"SUPERVISION_HOME={h}" in cmd:
        return True
    return any(s in cmd for s in (f"--home {_q(h)}", f"--home {h}", f'--home "{h}"'))


def _apply(settings, home, install, agent):
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    for event, matcher, timeout, sub, extra in event_specs(agent):
        groups = hooks.get(event) if isinstance(hooks.get(event), list) else []
        kept = []
        for g in groups:
            if not isinstance(g, dict):
                continue
            inner = [h for h in (g.get("hooks") or []) if isinstance(h, dict) and not _is_ours(h)]
            if not inner:
                continue
            if len(inner) != len(g.get("hooks") or []):
                g = {**g, "hooks": inner}
            kept.append(g)
        if install:
            entry = {"type": "command", "command": hook_command(home, sub), "timeout": timeout}
            grp = {"hooks": [entry]}
            if matcher:
                grp = {"matcher": matcher, "hooks": [entry]}
            grp.update(extra or {})
            kept.append(grp)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)
    if AGENTS[agent]["style"] == "trae":
        # Trae hooks.json schema version (only `1` is supported; defaults to 1 when omitted).
        settings.setdefault("version", 1)
    return settings


def installed_events(path, home=None):
    """Event names whose supervision hook entry is present in a settings file."""
    settings = _load_settings(Path(path))
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    out = []
    for event, sub in _EVENT_SUBS:
        hit = False
        for g in hooks.get(event) or []:
            if not isinstance(g, dict):
                continue
            for h in g.get("hooks") or []:
                if not _is_ours(h):
                    continue
                cmd = str(h.get("command", ""))
                if _cmd_sub(cmd) != sub:
                    continue
                if home is not None and not _cmd_targets_home(cmd, home):
                    continue
                hit = True
                break
            if hit:
                break
        if hit:
            out.append(event)
    return out


def _targets(home, projects, agents, scope, user_home):
    out = []
    uh = _user_home(user_home)
    if scope == "global":
        for a in agents:
            out.append({"agent": a, "scope": "global", "project": None, "path": _global_path(a, uh)})
    else:
        for entry in projects:
            root = Path(entry["path"])
            for a in agents:
                out.append(
                    {
                        "agent": a,
                        "scope": "project",
                        "project": entry["id"],
                        "path": root / AGENTS[a]["project"],
                    }
                )
    return out


def _select_projects(home, project_key=None):
    entries = load_registry(home).get("projects", [])
    if not project_key or project_key == "all":
        return entries
    entry = find_project_entry({"projects": entries}, project_key)
    return [entry] if entry else []


def _run(home, projects, agents, scope, user_home, install):
    users = _user_home(user_home)
    detected = detect_agents(home, user_home, projects)
    picked = _normalize_agents(agents) or detected or ["qoder"]
    targets = _targets(home, projects, picked, scope, users)
    results = []
    for t in targets:
        path = Path(t["path"])
        item = {**t, "path": str(path), "ok": True, "events": []}
        if not install and not path.exists():
            item["installed"] = False
            results.append(item)
            continue
        try:
            settings = _load_settings(path)
            _apply(settings, home, install, t["agent"])
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(path, settings)
            item["events"] = installed_events(path, home)
            item["installed"] = bool(item["events"])
        except OSError as e:
            item["ok"] = False
            item["error"] = str(e)
        results.append(item)
    installed_agents = []
    for r in results:
        if r.get("ok") and r.get("installed") and r["agent"] not in installed_agents:
            installed_agents.append(r["agent"])
    payload = {
        "ok": all(r["ok"] for r in results) if results else False,
        "action": "install" if install else "uninstall",
        "scope": scope,
        "agents": picked,
        "detected": detected,
        "targets": results,
        "next": _one_time_notes(installed_agents) if install else [],
    }
    return payload


def install_hooks(home, project_key=None, agents=None, scope="project", user_home=None):
    return _run(home, _select_projects(home, project_key), agents, scope, user_home, True)


def uninstall_hooks(home, project_key=None, agents=None, scope="project", user_home=None):
    return _run(home, _select_projects(home, project_key), agents, scope, user_home, False)


def hooks_status(home, user_home=None):
    """Where hooks are installed: global per agent + per registered project."""
    uh = _user_home(user_home)
    entries = load_registry(home).get("projects", [])
    global_state = {}
    for a in SUPPORTED:
        p = _global_path(a, uh)
        evs = installed_events(p, home)
        global_state[a] = {"installed": bool(evs), "path": str(p), "events": evs}
    projects_state = {}
    targets = []
    for e in entries:
        per = {}
        for a, spec in AGENTS.items():
            p = Path(e["path"]) / spec["project"]
            evs = installed_events(p, home)
            per[a] = {"installed": bool(evs), "path": str(p), "events": evs}
            targets.append(
                {
                    "agent": a,
                    "scope": "project",
                    "project": e["id"],
                    "path": str(p),
                    "installed": bool(evs),
                    "events": evs,
                }
            )
        projects_state[e["id"]] = per
    for a in SUPPORTED:
        p = _global_path(a, uh)
        targets.append(
            {
                "agent": a,
                "scope": "global",
                "project": None,
                "path": str(p),
                "installed": global_state[a]["installed"],
                "events": global_state[a]["events"],
            }
        )
    reminders = []
    installed_any = [a for a in SUPPORTED if global_state[a]["installed"] or any(
        (projects_state.get(pid) or {}).get(a, {}).get("installed") for pid in projects_state
    )]
    if installed_any:
        reminders = _one_time_notes(installed_any)
        reminders = [r for r in reminders if not r.startswith("Qoder CN / Claude Code")]
    return {
        "ok": True,
        "supported": list(SUPPORTED),
        "labels": {a: s["label"] for a, s in AGENTS.items()},
        "detected": detect_agents(home, user_home, entries),
        "global": global_state,
        "projects": projects_state,
        "targets": targets,
        "reminders": reminders,
        "path_hints": {a: {"global": str(_global_path(a, uh)), "project": s["project"]} for a, s in AGENTS.items()},
    }


# ---------------------------------------------------------------- hook runtime


def _resolve_entry(home, payload, cwd=None, project_key=None):
    entries = load_registry(home).get("projects", [])
    if project_key:
        return find_project_entry({"projects": entries}, project_key)
    candidates = []
    # Claude/Qoder/WorkBuddy: workspace_dirs + tool_input.file_path; Trae: workspace_roots + cwd.
    for raw in [
        payload.get("cwd"),
        cwd,
        *(payload.get("workspace_dirs") or []),
        *(payload.get("workspace_roots") or []),
    ]:
        if isinstance(raw, str) and raw:
            candidates.append(raw)
    ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    for k in ("file_path", "filePath", "notebook_path", "path"):
        v = ti.get(k)
        if isinstance(v, str) and v:
            candidates.append(v)
    best = None
    best_len = -1
    for raw in candidates:
        try:
            t = Path(raw).expanduser().resolve()
        except OSError:
            continue
        for e in entries:
            try:
                root = Path(e["path"]).resolve()
            except OSError:
                continue
            if t == root or root in t.parents:
                if len(str(root)) > best_len:
                    best, best_len = e, len(str(root))
    return best


def _format_block_message(entry, blocks, summary, nudges=None):
    pid = entry["id"]
    n = max(int(summary.get("block", 0) or 0), len(blocks))
    lines = []
    if n:
        lines.append(f"【Project Supervision 自动监理】项目 {pid}：自动检查发现 {n} 条拦截项，修复完成后方可继续或结束。")
        shown = blocks[:8]
        for f in shown:
            file = f.get("file") or f.get("target") or "项目"
            loc = str(file) + (f":{f['line']}" if f.get("line") else "")
            line = f"- [{f.get('rule_id')}] {loc}：{f.get('message') or ''}"
            if f.get("fix"):
                line += f"；修复方式：{f['fix']}"
            lines.append(line)
        if n > len(shown):
            lines.append(f"- 其余 {n - len(shown)} 条未列出，运行 supervision check --project {pid} 查看全部。")
        extra = []
        if summary.get("warn"):
            extra.append(f"提醒 {summary['warn']} 条")
        if summary.get("review"):
            extra.append(f"人工确认 {summary['review']} 条")
        if extra:
            lines.append("另有" + "、".join(extra) + "，不构成拦截，可通过 supervision_check 查看。")
    if nudges:
        lines.append(f"【看板督促 AI 修复】共 {len(nudges)} 条，必须优先处理，处理完成后方可结束。")
        for nd in nudges[:8]:
            loc = nd.get("file") or nd.get("glob") or "整个项目"
            line = f"- [{nd.get('rule')}] {loc}：{nd.get('message') or ''}"
            if nd.get("fix"):
                line += f"；修复方式：{nd['fix']}"
            lines.append(line)
        lines.append("对应问题修复后督促项自动消除，用户督促不得忽略。")
    lines.append(
        "请按「修复方式」逐条修改项目文件，修改完成后平台自动重新检查。"
        "存在未修复的拦截项时不得声称已通过或可交付，也不得使用豁免掩盖拦截项。"
    )
    return "\n".join(lines)


def run_hook_event(home, event, payload=None, cwd=None, project_key=None):
    """Execute one hook event. Returns (exit_code, stdout_text, stderr_text). Never raises."""
    try:
        payload = payload if isinstance(payload, dict) else {}
        sub = {
            "PostToolUse": "post-edit",
            "Stop": "stop",
            "SessionStart": "session-start",
        }.get(event, event)
        if sub not in _EVENT_BY_SUB:
            return 0, "", ""
        if sub == "stop" and payload.get("stop_hook_active"):
            return 0, "", ""
        entry = _resolve_entry(home, payload, cwd=cwd, project_key=project_key)
        if entry is None or entry.get("paused"):
            return 0, "", ""
        if sub == "session-start":
            text = (
                f"【Project Supervision 自动监理】项目「{entry.get('name', entry['id'])}」（{entry['id']}）已纳入监理。"
                "文件写入或修改后平台自动检查，拦截项将回传给 AI。"
                "AI 必须按每条的「修复方式」处理，拦截项清零后再结束回复，无需等待用户手动触发检查。"
                "需要明细可调用 MCP supervision_check / supervision_status，"
                f"或运行 `supervision check --project {entry['id']}`；交付与发布前调用 supervision_gate 执行发布前验收。"
            )
            return 0, text, ""
        from . import autocheck

        res = autocheck.ensure_fresh(home, entry, trigger="hook")
        if res.get("outcomes"):
            summary = autocheck.summarize(res["outcomes"])
            blocks = autocheck.block_findings(res["outcomes"])
        elif sub == "stop":
            summary, blocks = autocheck.last_state(home, entry)
        else:
            return 0, "", ""
        from .state import pending_nudges

        nudges = pending_nudges(home, entry["id"])
        if int(summary.get("block", 0) or 0) > 0 or blocks or nudges:
            return 2, "", _format_block_message(entry, blocks, summary, nudges=nudges)
        return 0, "", ""
    except Exception:  # noqa: BLE001 — a broken hook must never break the agent
        return 0, "", ""
