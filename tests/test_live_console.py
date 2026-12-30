"""监理控制台：统计漏斗（检查次数/发现问题/已解决/验收）、日志分页、/live 实时聚合、MCP 活动流水、检查中标记。"""

import json
import threading
import urllib.request
from pathlib import Path

from supervision import rulepack as rp
from supervision.mcp_server import handle_request, read_mcp_activity
from supervision.server import create_server, project_rows
from supervision.service import add_project, perform_checks
from supervision.state import (
    checking_info,
    clear_checking,
    journal_append,
    note_gate_run,
    set_checking,
    stats_summary,
)


def _http(port, method, path, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _todo_pack(base):
    pack = base / "t.todo"
    (pack / "fixtures" / "good" / "src").mkdir(parents=True)
    (pack / "fixtures" / "bad" / "src").mkdir(parents=True)
    (pack / "fixtures" / "good" / "src" / "ok.txt").write_text("fine\n", encoding="utf-8")
    (pack / "fixtures" / "bad" / "src" / "bad.txt").write_text("TODO x\n", encoding="utf-8")
    manifest = {
        "schema": "rulepack/v0",
        "id": "t.todo",
        "name": "不能有 TODO",
        "version": "0.1.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "t.todo.no_todo",
                "title": "不能有 TODO",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/*.txt"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "发现 TODO",
                "fix": "删掉 TODO",
            }
        ],
    }
    (pack / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return pack


def _todo_project(home, tmp_path):
    rp.import_rulepack(_todo_pack(tmp_path), home)
    root = tmp_path / "tiny"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("hello\n", encoding="utf-8")
    _created, entry = add_project(home, str(root), rulepacks=["t.todo"])
    return entry, root


def test_stats_funnel_checks_issues_resolved_and_gate(home, tmp_path):
    """检查次数 / 发现问题 / 已解决 / 验收次数（通过）随检查与验收正确变化。"""
    entry, root = _todo_project(home, tmp_path)
    pid = entry["id"]
    a = root / "src" / "a.txt"

    perform_checks(home, entry)  # 干净：检查 1 次，没问题
    st = stats_summary(home, pid)
    assert st["checks"] == 1 and st["issues_found"] == 0 and st["issues_resolved"] == 0
    assert st["gate_runs"] == 0 and st["gate_passed"] == 0

    a.write_text("TODO 还没修\n", encoding="utf-8")
    perform_checks(home, entry)  # 出现 1 个问题
    st = stats_summary(home, pid)
    assert st["checks"] == 2 and st["issues_found"] == 1 and st["issues_open"] == 1
    assert st["issues_resolved"] == 0

    a.write_text("修好了\n", encoding="utf-8")
    perform_checks(home, entry)  # 修好 → 已解决 1
    st = stats_summary(home, pid)
    assert st["checks"] == 3 and st["issues_found"] == 1 and st["issues_resolved"] == 1
    assert st["issues_open"] == 0
    lc = st["last_check"]
    assert lc["trigger"] == "manual" and isinstance(lc["duration_ms"], int)
    assert lc["lanes"] and lc["lanes"][0]["lane"] == "default" and lc["lanes"][0]["status"] == "green"

    # 发布前验收：一次通过 → 弄出问题后一次未通过
    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        code, g1 = _http(port, "GET", f"/api/v1/projects/{pid}/gate?stage=release")
        assert code == 200 and g1["ok"] is True  # 已修好且已检查 → 通过
        a.write_text("TODO again\n", encoding="utf-8")
        perform_checks(home, entry)
        code, g2 = _http(port, "GET", f"/api/v1/projects/{pid}/gate?stage=release")
        assert g2["ok"] is False
        st = stats_summary(home, pid)
        assert st["gate_runs"] == 2 and st["gate_passed"] == 1
        # 首页/项目列表的 stats 字段
        code, projs = _http(port, "GET", "/api/v1/projects")
        row = [p for p in projs["projects"] if p["id"] == pid][0]
        assert row["stats"]["checks"] == 4 and row["stats"]["issues_found"] == 1
        assert row["stats"]["gate_runs"] == 2 and row["checking"] is False
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def test_journal_pagination_api(home, tmp_path):
    entry, _root = _todo_project(home, tmp_path)
    pid = entry["id"]
    for i in range(6):
        journal_append(home, pid, "check", f"第 {i} 条测试日志")
    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        code, page1 = _http(port, "GET", f"/api/v1/projects/{pid}/journal?limit=3&offset=0")
        assert code == 200 and page1["total"] >= 7  # 6 + registered + check
        assert len(page1["entries"]) == 3
        code, page2 = _http(port, "GET", f"/api/v1/projects/{pid}/journal?limit=3&offset=3")
        assert len(page2["entries"]) == 3
        assert page1["entries"][0]["text"] != page2["entries"][0]["text"]
        # 新的在前
        assert page1["entries"][0]["text"] == "第 5 条测试日志"
        assert page2["entries"][0]["text"] == "第 2 条测试日志"
        # 超出范围 → 空页，不报错
        code, page9 = _http(port, "GET", f"/api/v1/projects/{pid}/journal?limit=3&offset=999")
        assert code == 200 and page9["entries"] == [] and page9["total"] >= 7
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def test_live_endpoint_checking_stats_activity_and_mcp_traffic(home, tmp_path):
    entry, _root = _todo_project(home, tmp_path)
    pid = entry["id"]
    perform_checks(home, entry)
    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        code, live = _http(port, "GET", f"/api/v1/projects/{pid}/live")
        assert code == 200 and live["ok"] is True
        assert live["checking"]["checking"] is False
        assert live["stats"]["checks"] == 1
        assert live["mcp"]["connected"] is False
        texts = " ".join(a["text"] for a in live["activity"])
        assert "检查" in texts and "登记项目" in texts

        # 检查中标记：置上后 /live 与 /projects 都显示 checking
        set_checking(home, pid, "manual")
        code, live2 = _http(port, "GET", f"/api/v1/projects/{pid}/live")
        assert live2["checking"]["checking"] is True and live2["checking"]["trigger"] == "manual"
        code, projs = _http(port, "GET", "/api/v1/projects")
        assert [p for p in projs["projects"] if p["id"] == pid][0]["checking"] is True
        clear_checking(home, pid)
        assert checking_info(home, pid)["checking"] is False

        # AI 助手经 MCP 调工具 → 实时动态里出现这条（来源 = AI 助手），并记为已连接
        handle_request(home, "tools/call", {"name": "supervision_status", "arguments": {"project": pid}})
        acts = read_mcp_activity(home, limit=5)
        assert acts and acts[0]["tool"] == "supervision_status" and acts[0]["ok"] is True
        code, live3 = _http(port, "GET", f"/api/v1/projects/{pid}/live")
        assert live3["mcp"]["connected"] is True
        mcp_items = [a for a in live3["activity"] if a["source"] == "AI 助手"]
        assert mcp_items and "supervision_status" in mcp_items[0]["text"]
        assert all(a["source"] != "AI 助手" or "supervision_status" in a["text"] for a in mcp_items)
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def test_checking_marker_stale_and_gate_notes(home, tmp_path):
    entry, _root = _todo_project(home, tmp_path)
    pid = entry["id"]
    set_checking(home, pid, "watch")
    assert checking_info(home, pid)["checking"] is True
    # 过期的标记（>180s 未清理）视为不在检查
    from supervision.state import checking_file

    f = checking_file(home, pid)
    data = json.loads(f.read_text(encoding="utf-8"))
    data["started_at"] = "2020-01-01T00:00:00Z"
    f.write_text(json.dumps(data), encoding="utf-8")
    assert checking_info(home, pid)["checking"] is False
    clear_checking(home, pid)

    note_gate_run(home, pid, True)
    note_gate_run(home, pid, False)
    st = stats_summary(home, pid)
    assert st["gate_runs"] == 2 and st["gate_passed"] == 1
    row = [r for r in project_rows(home) if r["id"] == pid][0]
    assert row["stats"]["gate_runs"] == 2 and row["stats"]["gate_passed"] == 1


def test_auto_check_journal_only_logs_change_or_anomaly(home, tmp_path):
    """自动检查（盯文件/钩子/状态补检/MCP）只在结果有变化或异常时记日志；手动「检查一下」每次都记。"""
    from supervision.state import journal_read
    from supervision.watcher import ProjectWatcher

    entry, root = _todo_project(home, tmp_path)
    pid = entry["id"]
    a = root / "src" / "a.txt"

    def checks():
        return [e for e in journal_read(home, pid, limit=200) if e.get("kind") == "check"]

    # 第一次自动检查（首查 = 从无到有）→ 记一条
    w = ProjectWatcher(home, entry, interval=1.0, debounce=1.0, notify_enabled=False, out=lambda s: None)
    w.run_check("初始检查")
    assert len(checks()) == 1 and checks()[0].get("status") == "green"

    # 同样的通过结果：盯文件 / 钩子 / 状态补检 / MCP 都不再新记
    w.run_check("改文件")
    perform_checks(home, entry, trigger="hook")
    perform_checks(home, entry, trigger="status")
    perform_checks(home, entry, trigger="mcp")
    assert len(checks()) == 1

    # 出现拦截（异常）→ 记一条
    a.write_text("TODO 坏东西\n", encoding="utf-8")
    perform_checks(home, entry, trigger="hook")
    cs = checks()
    assert len(cs) == 2 and cs[0].get("status") == "red" and "拦截" in cs[0]["text"]
    # 同样的拦截重复检查 → 不再刷屏
    w.run_check("改文件")
    perform_checks(home, entry, trigger="hook")
    assert len(checks()) == 2

    # 修好（红 → 绿，有变化）→ 记一条
    a.write_text("ok\n", encoding="utf-8")
    w.run_check("改文件")
    cs = checks()
    assert len(cs) == 3 and cs[0].get("status") == "green"

    # 手动「检查一下」：即使结果没变也照记
    perform_checks(home, entry)
    perform_checks(home, entry)
    assert len(checks()) == 5


def test_watcher_skips_missing_project_dir(home, tmp_path):
    """项目目录被删 / 移走后 watcher 跳过（不拿空目录当项目检查出假结果），并提示恢复方式。"""
    import shutil

    from supervision.watcher import ProjectWatcher

    entry, root = _todo_project(home, tmp_path)
    logs = []
    w = ProjectWatcher(home, entry, interval=1.0, debounce=1.0, notify_enabled=False, out=lambda s: logs.append(s))
    assert w.run_check("初始检查") is not None
    reports_before = list((home / "projects" / entry["id"]).glob("reports/*.json"))
    assert len(reports_before) == 1

    shutil.rmtree(root)
    logs.clear()
    assert w.run_check("改文件") is None
    assert any("项目目录不存在" in x and "重新 add" in x for x in logs)
    assert list((home / "projects" / entry["id"]).glob("reports/*.json")) == reports_before

    # 目录移回原位 → 恢复正常检查
    root.mkdir(); (root / "src").mkdir(); (root / "src" / "a.txt").write_text("hello\n", encoding="utf-8")
    assert w.run_check("改文件") is not None
