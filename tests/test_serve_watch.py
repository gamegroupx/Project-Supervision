"""Batch 2 (P4): serve --watch embedded watcher + SSE real-time events."""

import http.client
import json
import threading

from supervision.server import create_server


def _http(port, method, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = None
    headers = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        return resp.status, json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return resp.status, raw.decode("utf-8", errors="replace")


def _wait_event(resp, predicate, timeout=8.0):
    """Read SSE lines until an `event: update` data payload satisfies predicate."""
    while True:
        line = resp.fp.readline()
        if not line:
            return None
        text = line.decode("utf-8", errors="replace").strip()
        if text.startswith("data:"):
            try:
                payload = json.loads(text[5:].strip())
            except json.JSONDecodeError:
                continue
            if predicate(payload):
                return payload


def test_serve_watch_pushes_sse_events(home, tmp_path, examples_dir, run_cli):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0

    server = create_server(home, host="127.0.0.1", port=0, watch=True, interval=0.1, debounce=0.15, notify_enabled=False)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        code, health = _http(port, "GET", "/api/v1/health")
        assert code == 200 and health["watch"] is True

        # 打开 SSE 流（在登记项目之前）；先设好读超时（响应会转移 socket 到 resp.fp）
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.connect()
        conn.sock.settimeout(8.0)
        conn.request("GET", "/api/v1/events")
        resp = conn.getresponse()
        assert resp.status == 200
        assert resp.getheader("Content-Type").startswith("text/event-stream")

        game = tmp_path / "live-game"
        (game / "src").mkdir(parents=True)
        (game / "docs").mkdir()
        (game / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
        (game / "src" / "app.ts").write_text("export const ok = 1;\n", encoding="utf-8")

        # 通过 API 动态登记 → watcher 自动纳入 → 初始检查事件
        code, added = _http(port, "POST", "/api/v1/projects", {"path": str(game), "id": "live-game", "rulepacks": ["common.anti-patterns"]})
        assert code == 200 and added["ok"] is True
        ev = _wait_event(resp, lambda p: p.get("project") == "live-game" and p.get("reason") == "initial")
        assert ev is not None, "未收到初始检查 SSE 事件"
        assert ev["type"] == "check" and ev["status"] == "green"
        assert ev["stats"]["rules_executed"] >= 1

        # 改文件引入违规 → 增量检查事件（red）
        (game / "src" / "app.ts").write_text("console.log('bad');\n", encoding="utf-8")
        ev2 = _wait_event(resp, lambda p: p.get("project") == "live-game" and p.get("reason") == "change")
        assert ev2 is not None, "未收到变更检查 SSE 事件"
        assert ev2["status"] == "red"
        assert ev2["stats"]["rules_reused"] >= 1

        # 报告已落盘且项目列表反映 red
        code, rows = _http(port, "GET", "/api/v1/projects")
        row = [p for p in rows["projects"] if p["id"] == "live-game"][0]
        assert row["status"] == "red"
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_health_watch_flag_off_by_default(home):
    server = create_server(home, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        code, health = _http(port, "GET", "/api/v1/health")
        assert code == 200 and health["watch"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_watch_service_dynamic_add_and_remove(home, tmp_path, examples_dir, run_cli):
    """WatcherService.add_entry starts watching a project registered after start; remove stops it."""
    import time

    from supervision.watcher import WatcherService

    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    events = []
    svc = WatcherService(home, interval=0.1, debounce=0.1, notify_enabled=False, out=lambda s: None, on_event=events.append)
    t = threading.Thread(target=svc.run, daemon=True)
    t.start()
    try:
        game = tmp_path / "dyn"
        (game / "src").mkdir(parents=True)
        (game / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
        svc.add_entry({"id": "dyn", "path": str(game), "rulepacks": ["common.anti-patterns"], "name": "dyn"})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not events:
            time.sleep(0.05)
        assert events and events[0]["project"] == "dyn" and events[0]["status"] == "red"

        svc.remove_entry("dyn")
        count = len(events)
        (game / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
        time.sleep(0.5)
        assert len(events) == count  # 移除后不再监听
    finally:
        svc.stop_event.set()
        t.join(timeout=3)
