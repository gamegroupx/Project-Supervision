"""设置页「后台常驻与开机自启」：状态 API、开启必须先获用户授权（consent）、关闭、UI 开关。"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from supervision import daemon
from supervision.pages import SETTINGS_HTML
from supervision.server import create_server


def _http(port, method, path, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def test_settings_has_daemon_toggle_tokens():
    for token in (
        'id="sec-daemon"',
        'id="daemon-line"',
        'id="daemon-toggle"',
        "后台常驻与开机自启",
        "开启开机自启（后台常驻）",
        "关闭开机自启 / 后台常驻",
        "授权并开启",
        "/api/v1/daemon",
        "登录这台电脑时自动在后台运行监理",
        "当前系统不支持",
        "开机自动启动 · 后台运行中",
    ):
        assert token in SETTINGS_HTML, token


def test_daemon_status_api_exposes_installed_supported_autostart(server, monkeypatch):
    monkeypatch.setattr(
        daemon,
        "daemon_status",
        lambda home, port=None: {
            "platform": "Darwin",
            "installed": True,
            "path": "/x/com.supervision.serve.plist",
            "port": 9211,
            "url": "http://127.0.0.1:9211/",
            "healthy": True,
            "health": {"ok": True},
        },
    )
    code, body = _http(server, "GET", "/api/v1/daemon")
    assert code == 200 and body["ok"] is True
    assert body["installed"] is True and body["supported"] is True and body["autostart"] is True
    assert body["healthy"] is True


def test_daemon_install_requires_user_consent_then_runs_install(server, monkeypatch):
    calls = []
    monkeypatch.setattr(
        daemon,
        "daemon_status",
        lambda home, port=None: {
            "platform": "Darwin",
            "installed": bool(calls),
            "path": "/x/plist",
            "port": 9211,
            "url": "http://127.0.0.1:9211/",
            "healthy": False,
        },
    )

    def fake_install(home, port=9211, load=True, file_path=None, system=None):
        calls.append((port, load))
        return {
            "kind": "launchd",
            "path": "/x/plist",
            "port": port,
            "loaded": True,
            "load_error": None,
            "home": str(home),
        }

    monkeypatch.setattr(daemon, "install_daemon", fake_install)

    # 没带 consent → 拒绝，且不调用安装
    code, body = _http(server, "POST", "/api/v1/daemon", {"action": "install"})
    assert code == 400 and body["ok"] is False and "授权" in body["error"]
    assert calls == []

    # 带 consent: true → 执行安装（launchd 开机自启 RunAtLoad + KeepAlive 由 daemon 生成的 plist 提供）
    code, body = _http(server, "POST", "/api/v1/daemon", {"action": "install", "consent": True})
    assert code == 200 and body["ok"] is True and body["loaded"] is True
    assert len(calls) == 1 and calls[0][1] is True
    code, body = _http(server, "GET", "/api/v1/daemon")
    assert body["installed"] is True and body["autostart"] is True


def test_daemon_uninstall_api(server, monkeypatch):
    called = []
    monkeypatch.setattr(
        daemon,
        "daemon_status",
        lambda home, port=None: {
            "platform": "Darwin",
            "installed": False,
            "path": "/x/plist",
            "port": 9211,
            "url": "http://127.0.0.1:9211/",
            "healthy": False,
        },
    )

    def fake_uninstall(home, unload=True, file_path=None, system=None):
        called.append(unload)
        return {"path": "/x/plist", "removed": True}

    monkeypatch.setattr(daemon, "uninstall_daemon", fake_uninstall)
    code, body = _http(server, "POST", "/api/v1/daemon", {"action": "uninstall"})
    assert code == 200 and body["ok"] is True and body["removed"] is True
    assert called == [True]

    code, body = _http(server, "POST", "/api/v1/daemon", {"action": "nope"})
    assert code == 400 and body["ok"] is False


def test_daemon_install_load_failure_reports_error(server, monkeypatch):
    monkeypatch.setattr(
        daemon,
        "daemon_status",
        lambda home, port=None: {
            "platform": "Darwin", "installed": True, "path": "/x/plist", "port": 9211,
            "url": "http://127.0.0.1:9211/", "healthy": False,
        },
    )
    monkeypatch.setattr(
        daemon,
        "install_daemon",
        lambda home, port=9211, load=True, file_path=None, system=None: {
            "kind": "launchd", "path": "/x/plist", "port": port, "loaded": False,
            "load_error": "bootstrap failed: 5", "home": str(home),
        },
    )
    code, body = _http(server, "POST", "/api/v1/daemon", {"action": "install", "consent": True})
    assert code == 500 and body["ok"] is False and "bootstrap failed" in body["error"]
