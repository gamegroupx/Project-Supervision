"""Run `supervision serve --watch` as a user service.

- macOS: launchd plist (~/Library/LaunchAgents/com.supervision.serve.plist)
- Linux: systemd --user unit (~/.config/systemd/user/supervision.service)

`daemon install --print` prints the unit without touching the system; `--file PATH`
writes to a custom path (tests / custom setups); `--no-load` skips launchctl/systemctl.
"""

import json
import os
import platform
import plistlib
import shlex
import subprocess
import sys
import urllib.request
from pathlib import Path

from .config import ConfigError, load_global_config, write_text_atomic

LABEL = "com.supervision.serve"
SYSTEMD_UNIT = "supervision.service"


def package_root():
    return Path(__file__).resolve().parent.parent


def program_args(port):
    return [sys.executable, "-m", "supervision", "serve", "--watch", "--port", str(int(port))]


def service_env(home):
    return {
        "PYTHONPATH": str(package_root()),
        "SUPERVISION_HOME": str(home),
        "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin"),
    }


def _logs_dir(home):
    d = Path(home) / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build_launchd_plist(home, port):
    logs = _logs_dir(home)
    payload = {
        "Label": LABEL,
        "ProgramArguments": program_args(port),
        "EnvironmentVariables": service_env(home),
        "WorkingDirectory": str(home),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs / "serve.log"),
        "StandardErrorPath": str(logs / "serve.err.log"),
    }
    return plistlib.dumps(payload).decode("utf-8")


def build_systemd_unit(home, port):
    logs = _logs_dir(home)
    exec_start = " ".join(shlex.quote(a) for a in program_args(port))
    env_lines = "\n".join(
        f"Environment={shlex.quote(k)}={shlex.quote(v)}" for k, v in service_env(home).items()
    )
    return (
        "[Unit]\n"
        "Description=Project Supervision serve --watch (local supervision platform)\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={home}\n"
        f"{env_lines}\n"
        f"ExecStart={exec_start}\n"
        "Restart=always\n"
        "RestartSec=3\n"
        f"StandardOutput=append:{logs / 'serve.log'}\n"
        f"StandardError=append:{logs / 'serve.err.log'}\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def default_service_path(system=None):
    system = system or platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    if system == "Linux":
        return Path.home() / ".config" / "systemd" / "user" / SYSTEMD_UNIT
    raise ConfigError(
        f"daemon 仅支持 macOS（launchd）与 Linux（systemd --user），当前平台：{system}"
    )


def render_service_text(home, port, system=None):
    system = system or platform.system()
    if system == "Darwin":
        return "launchd", build_launchd_plist(home, port)
    if system == "Linux":
        return "systemd", build_systemd_unit(home, port)
    raise ConfigError(
        f"daemon 仅支持 macOS（launchd）与 Linux（systemd --user），当前平台：{system}"
    )


def _launchctl_bootstrap(path):
    uid = os.getuid()
    subprocess.run(
        ["launchctl", "bootout", f"gui/{uid}/{LABEL}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
    )
    r = subprocess.run(
        ["launchctl", "bootstrap", f"gui/{uid}", str(path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:300]


def _launchctl_bootout():
    uid = os.getuid()
    subprocess.run(
        ["launchctl", "bootout", f"gui/{uid}/{LABEL}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
    )


def _systemctl_enable():
    subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, timeout=5)
    r = subprocess.run(
        ["systemctl", "--user", "enable", "--now", SYSTEMD_UNIT],
        capture_output=True,
        text=True,
        timeout=10,
    )
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:300]


def _systemctl_disable():
    subprocess.run(
        ["systemctl", "--user", "disable", "--now", SYSTEMD_UNIT],
        capture_output=True,
        timeout=10,
        check=False,
    )


def install_daemon(home, port=9211, load=True, file_path=None, system=None):
    system = system or platform.system()
    kind, text = render_service_text(home, port, system)
    path = Path(file_path).expanduser() if file_path else default_service_path(system)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, text)
    _logs_dir(home)
    loaded = False
    load_error = None
    if load and file_path is None:
        try:
            if kind == "launchd":
                loaded, load_error = _launchctl_bootstrap(path)
            else:
                loaded, load_error = _systemctl_enable()
        except (OSError, subprocess.SubprocessError) as e:
            load_error = str(e)
    return {
        "kind": kind,
        "path": str(path),
        "port": int(port),
        "loaded": loaded,
        "load_error": load_error,
        "home": str(home),
    }


def uninstall_daemon(home, unload=True, file_path=None, system=None):
    system = system or platform.system()
    try:
        path = Path(file_path).expanduser() if file_path else default_service_path(system)
    except ConfigError:
        if not file_path:
            raise
        path = Path(file_path).expanduser()
    removed = False
    if path.exists():
        if unload and file_path is None:
            try:
                if system == "Darwin":
                    _launchctl_bootout()
                elif system == "Linux":
                    _systemctl_disable()
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            path.unlink()
            removed = True
        except OSError:
            removed = False
    return {"path": str(path), "removed": removed}


def _default_port(home):
    section = load_global_config(home).get("server") or {}
    try:
        return int(section.get("port", 9211)) if isinstance(section, dict) else 9211
    except (TypeError, ValueError):
        return 9211


def daemon_status(home, port=None):
    system = platform.system()
    out = {"platform": system, "installed": False, "path": None}
    try:
        path = default_service_path(system)
        out["path"] = str(path)
        out["installed"] = path.exists()
    except ConfigError as e:
        out["error"] = str(e)
    target_port = int(port) if port else _default_port(home)
    out["port"] = target_port
    out["url"] = f"http://127.0.0.1:{target_port}/"
    out["healthy"] = False
    out["health"] = None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{target_port}/api/v1/health", timeout=1.0) as r:
            data = json.loads(r.read().decode("utf-8"))
            out["health"] = data
            out["healthy"] = bool(data.get("ok"))
    except Exception:  # noqa: BLE001 — service just may not be running
        pass
    return out
