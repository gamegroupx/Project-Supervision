"""Runtime environment check: which tools do the installed checkers need, and one-click install.

Builtin rules (naming / file_size / forbidden_regex / ...) need nothing. Only executable
checkers do: rulepack `command` rules, rulepack `script` entries, and methodology programs.
`env_report()` lists what is needed and what is missing; `install_missing()` runs the
platform package manager (brew on macOS — headless; other managers give a copyable command).
"""

import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import methodology as meth
from . import rulepack as rp
from .state import now_iso

SCRIPT_TOOLS = {
    ".js": "node",
    ".mjs": "node",
    ".cjs": "node",
    ".sh": "sh",
    ".rb": "ruby",
    ".pl": "perl",
    ".php": "php",
    ".lua": "lua",
}
BREW_FORMULA = {
    "node": "node",
    "python3": "python",
    "python": "python",
    "ruby": "ruby",
    "perl": "perl",
    "php": "php",
    "lua": "lua",
    "go": "go",
    "deno": "deno",
    "bun": "bun",
    "java": "openjdk",
    "dotnet": "dotnet",
}
APT_PACKAGE = {
    "node": "nodejs",
    "python3": "python3",
    "python": "python3",
    "ruby": "ruby",
    "perl": "perl",
    "php": "php",
    "lua": "lua5.4",
    "go": "golang-go",
    "deno": "deno",
    "bun": "bun",
    "java": "default-jre",
    "dotnet": "dotnet-sdk-8.0",
}


def which(name):
    """Indirection so tests can monkeypatch discovery."""
    return shutil.which(name)


def run_install_command(cmd, timeout=900):
    """Run one install command; never raises. Tests monkeypatch this."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        out = (p.stdout or b"") + (b"\n" + p.stderr if p.stderr else b"")
        tail = out.decode("utf-8", errors="replace").strip()
        return {"exit_code": p.returncode, "output": ("…" + tail[-1200:]) if len(tail) > 1200 else tail}
    except FileNotFoundError:
        return {"exit_code": 127, "output": f"命令不存在：{cmd[0]}"}
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "output": f"安装超时（{timeout}s）被终止"}
    except OSError as e:
        return {"exit_code": 1, "output": str(e)}


def _manager():
    system = platform.system()
    if system == "Darwin":
        return "brew" if which("brew") else None
    if system == "Linux":
        for m in ("apt-get", "dnf", "yum", "pacman", "zypper"):
            if which(m):
                return m
        return None
    if system == "Windows" and which("winget"):
        return "winget"
    return None


def install_spec(tool):
    """How to install a missing tool on this machine → {manager, cmd, command, can_auto, hint}."""
    name = tool
    mgr = _manager()
    if mgr == "brew":
        formula = BREW_FORMULA.get(name, name)
        cmd = ["brew", "install", formula]
        return {"manager": "brew", "cmd": cmd, "command": shlex.join(cmd), "can_auto": True, "hint": "用 Homebrew 安装"}
    if platform.system() == "Darwin":
        formula = BREW_FORMULA.get(name, name)
        cmd = ["brew", "install", formula]
        return {
            "manager": None,
            "cmd": cmd,
            "command": shlex.join(cmd),
            "can_auto": False,
            "hint": "这台 Mac 还没有 Homebrew：先装 https://brew.sh，或手动安装该工具；装好后点「重新检查」",
        }
    if mgr in ("apt-get", "dnf", "yum", "zypper"):
        pkg = APT_PACKAGE.get(name, name)
        cmd = ["sudo", mgr, "install", "-y", pkg]
        return {"manager": mgr, "cmd": cmd, "command": shlex.join(cmd), "can_auto": False, "hint": "需要 sudo 密码：复制命令到终端执行，装好后点「重新检查」"}
    if mgr == "pacman":
        pkg = APT_PACKAGE.get(name, name)
        cmd = ["sudo", "pacman", "-S", "--noconfirm", pkg]
        return {"manager": "pacman", "cmd": cmd, "command": shlex.join(cmd), "can_auto": False, "hint": "需要 sudo 密码：复制命令到终端执行，装好后点「重新检查」"}
    if mgr == "winget":
        cmd = ["winget", "install", name]
        return {"manager": "winget", "cmd": cmd, "command": shlex.join(cmd), "can_auto": False, "hint": "复制命令到终端执行（或手动安装），装好后点「重新检查」"}
    cmd = ["brew", "install", BREW_FORMULA.get(name, name)]
    return {"manager": None, "cmd": cmd, "command": shlex.join(cmd), "can_auto": False, "hint": "没有可用的包管理器：请手动安装该工具后点「重新检查」"}


def _found(exe):
    """(found, path) for a command name or absolute path."""
    if os.sep in exe or (len(exe) > 1 and exe[1] == ":"):
        p = Path(exe)
        ok = p.is_file() and os.access(str(p), os.X_OK)
        return ok, (str(p) if ok else None)
    found = which(exe)
    return bool(found), found


def _pack_manifest(pack_dir):
    try:
        data = json.loads((Path(pack_dir) / "rulepack.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def collect_requirements(home):
    """{exe: {'tool': exe, 'needed_by': [{kind, id, detail}]}} derived from installed packs + methodologies."""
    reqs = {}

    def add(exe, kind, item_id, detail):
        exe = str(exe or "").strip()
        if not exe:
            return
        ent = reqs.setdefault(exe, {"tool": exe, "needed_by": []})
        item = {"kind": kind, "id": item_id, "detail": detail}
        if item not in ent["needed_by"]:
            ent["needed_by"].append(item)

    for meta in rp.list_installed(home):
        pid = meta.get("id")
        pack_dir = rp.packs_dir(home) / str(meta.get("dir", ""))
        manifest = _pack_manifest(pack_dir)
        if not manifest:
            continue
        for rule in manifest.get("rules", []) or []:
            kind = rule.get("kind") or "builtin"
            check = rule.get("check") or {}
            if kind == "command":
                cmd = check.get("cmd")
                if isinstance(cmd, list) and cmd and isinstance(cmd[0], str):
                    add(cmd[0], "规则包", pid, f"命令检查：{' '.join(str(c) for c in cmd[:2])}")
            elif kind == "script":
                entry = check.get("entry")
                if not isinstance(entry, str) or not entry:
                    continue
                suffix = Path(entry).suffix.lower()
                if suffix == ".py":
                    continue  # 规则包 .py 脚本用平台自带 python，总是可用
                tool = SCRIPT_TOOLS.get(suffix)
                if tool is None:
                    try:
                        from .exec_rules import shebang_interpreter

                        sb = shebang_interpreter(pack_dir / entry)
                    except Exception:  # noqa: BLE001
                        sb = None
                    tool = os.path.basename(sb) if sb else None
                if tool:
                    add(tool, "规则包", pid, f"脚本检查：{entry}")
    for m in meth.list_methodologies(home):
        mid = m.get("id")
        store = meth.methodologies_dir(home) / str(m.get("dir", ""))
        try:
            data = json.loads((store / "methodology.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for prog in (data.get("programs") or []) if isinstance(data, dict) else []:
            run = prog.get("run") if isinstance(prog, dict) else None
            if isinstance(run, list) and run and isinstance(run[0], str):
                add(run[0], "方法论", mid, f"检查程序 {prog.get('name', '')}：{' '.join(str(x) for x in run[:2])}")
    return reqs


def env_report(home):
    """{ok, missing: [...], requirements: [...], generated_at}. Never raises."""
    out = {"ok": True, "missing": [], "requirements": [], "generated_at": now_iso()}
    try:
        reqs = collect_requirements(home)
    except Exception:  # noqa: BLE001 — env check must never break startup/dashboard
        reqs = {}
    for exe in sorted(reqs):
        found, path = _found(exe)
        item = {"tool": exe, "found": found, "path": path, "needed_by": reqs[exe]["needed_by"]}
        if not found:
            item["install"] = install_spec(exe)
            out["missing"].append(item)
        out["requirements"].append(item)
    out["ok"] = not out["missing"]
    return out


def auto_install_for_start(home):
    """启动时用：缺的运行环境里，本机能无密码自动装的（Homebrew）直接装上。

    Returns {"auto": [tools...], "results": [...], "manual": [missing items not auto-installable]}.
    """
    rep = env_report(home)
    auto = [m["tool"] for m in rep["missing"] if (m.get("install") or {}).get("can_auto")]
    manual = [m for m in rep["missing"] if not (m.get("install") or {}).get("can_auto")]
    results = install_missing(home, tools=auto)["results"] if auto else []
    return {"auto": auto, "results": results, "manual": manual}


def install_missing(home, tools=None):
    """Run install commands for missing tools (or the explicitly requested ones)."""
    rep = env_report(home)
    if tools:
        by_tool = {r["tool"]: r for r in rep["requirements"]}
        targets = []
        for t in tools:
            r = by_tool.get(t)
            targets.append({"tool": t, "install": (r or {}).get("install") or install_spec(t)})
    else:
        targets = [{"tool": m["tool"], "install": m["install"]} for m in rep["missing"]]
    results = []
    for t in targets:
        spec = t["install"]
        item = {"tool": t["tool"], "command": spec.get("command", ""), "can_auto": bool(spec.get("can_auto")), "ok": False}
        if not item["can_auto"]:
            item["error"] = spec.get("hint") or "需要手动安装"
        else:
            r = run_install_command(spec.get("cmd") or [])
            item["exit_code"] = r["exit_code"]
            item["output"] = r["output"]
            item["ok"] = r["exit_code"] == 0
            if not item["ok"]:
                item["error"] = "安装命令没有成功（看 output）"
            else:
                found, path = _found(t["tool"])
                item["now_found"] = found
        results.append(item)
    after = env_report(home)
    return {"ok": all(r["ok"] for r in results) if results else True, "results": results, "env": after}
