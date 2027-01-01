"""自动监理闭环：Agent 钩子（写后自动查 / 结束前拦截 / 会话提示）、watcher 心跳、MCP 状态自动补检。"""

import json
import shutil
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from supervision import agenthooks, autocheck, rulepack as rp
from supervision.mcp_server import call_tool
from supervision.server import create_server
from supervision.service import add_project, perform_checks


def _demo_red_project(home, examples_dir, tmp_path):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        rp.import_rulepack(examples_dir / "rulepacks" / name, home)
    game = tmp_path / "pixel-quest"
    shutil.copytree(examples_dir / "games" / "pixel-quest", game)
    _created, entry = add_project(
        home, str(game), rulepacks=["art.pixel-basics", "common.anti-patterns"]
    )
    _lanes, outcomes = perform_checks(home, entry)
    assert any(o.report["summary"]["block"] > 0 for o in outcomes)
    return entry, game


def _tiny_pack(base, rulepack_id="t.no_todo", title="不能有 TODO"):
    pack = base / rulepack_id
    (pack / "fixtures" / "good" / "src").mkdir(parents=True)
    (pack / "fixtures" / "bad" / "src").mkdir(parents=True)
    (pack / "fixtures" / "good" / "src" / "ok.txt").write_text("fine\n", encoding="utf-8")
    (pack / "fixtures" / "bad" / "src" / "bad.txt").write_text("TODO x\n", encoding="utf-8")
    manifest = {
        "schema": "rulepack/v0",
        "id": rulepack_id,
        "name": title,
        "version": "0.1.0",
        "targets": ["any"],
        "rules": [
            {
                "id": f"{rulepack_id}.no_todo",
                "title": title,
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/*.txt"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "发现 TODO",
                "fix": "删掉 TODO 再检查",
            }
        ],
    }
    (pack / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return pack


def _tiny_project(home, tmp_path):
    """A project whose only block rule is 'no TODO in src/*.txt'."""
    pack = _tiny_pack(tmp_path)
    rp.import_rulepack(pack, home)
    root = tmp_path / "tiny"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("hello\n", encoding="utf-8")
    _created, entry = add_project(home, str(root), rulepacks=["t.no_todo"])
    _lanes, outcomes = perform_checks(home, entry)
    assert outcomes[0].report["status"] == "green"
    return entry, root


# ---------------------------------------------------------------- hook runtime


def test_post_edit_hook_auto_checks_and_blocks(home, examples_dir, tmp_path, run_cli):
    entry, game = _demo_red_project(home, examples_dir, tmp_path)
    # 刚检查完：不算 stale
    assert autocheck.project_auto_info(home, entry)["stale"] is False

    main = game / "src" / "main.ts"
    main.write_text(main.read_text(encoding="utf-8") + "\nconsole.log('hook debug');\n", encoding="utf-8")
    assert autocheck.project_auto_info(home, entry)["stale"] is True

    code, out, err = agenthooks.run_hook_event(
        home, "post-edit", {"cwd": str(game), "tool_name": "Edit", "tool_input": {"file_path": str(main)}}
    )
    assert code == 2 and out == ""
    assert "common.no_debug_leftover" in err and "修复方式" in err
    assert "拦截" in err and entry["id"] in err
    # 钩子已自动补检，项目不再 stale，报告里能看到新问题
    info = autocheck.project_auto_info(home, entry)
    assert info["stale"] is False and info["trigger"] == "hook"
    status, _, _ = agenthooks.run_hook_event(home, "post-edit", {"cwd": str(game)})
    assert status == 0  # 没有新改动 → 不重复检查也不打扰

    # 通过 CLI 入口（--project 指定，不依赖 stdin）
    main.write_text(main.read_text(encoding="utf-8") + "\nconsole.log('again');\n", encoding="utf-8")
    code, out, err = run_cli("hook", "post-edit", "--project", entry["id"])
    assert code == 2 and "common.no_debug_leftover" in err


def test_stop_hook_blocks_until_blocks_are_fixed(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    a = root / "src" / "a.txt"

    # 无改动且通过 → 允许停
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root)})[0] == 0
    # 弄出拦截：stop 必须打回
    a.write_text("TODO 还没修\n", encoding="utf-8")
    code, out, err = agenthooks.run_hook_event(home, "stop", {"cwd": str(root), "stop_hook_active": False})
    assert code == 2 and "t.no_todo.no_todo" in err and "删掉 TODO 再检查" in err
    # 已经因 stop hook 续过一轮 → 不再拦（防死循环）
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root), "stop_hook_active": True})[0] == 0
    # 修好 → post-edit 自动检查通过，stop 放行
    a.write_text("hello again\n", encoding="utf-8")
    code, out, err = agenthooks.run_hook_event(home, "post-edit", {"cwd": str(root), "tool_input": {"file_path": str(a)}})
    assert code == 0 and out == "" and err == ""
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root)})[0] == 0

    # 未改动但上次报告是红的 → stop 仍要打回（不依赖重新检查）
    a.write_text("TODO again\n", encoding="utf-8")
    assert agenthooks.run_hook_event(home, "post-edit", {"cwd": str(root)})[0] == 2
    # 此刻改了文件但没有触发 post-edit（如直接 Stop）→ stale → 自动补检后打回
    a.write_text("TODO third\n", encoding="utf-8")
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root)})[0] == 2

    # cwd 不在任何登记项目里 → 静默放行
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(elsewhere)}) == (0, "", "")

    # 暂停后不再拦
    from supervision.service import set_paused

    set_paused(home, entry["id"], True)
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root)}) == (0, "", "")
    set_paused(home, entry["id"], False)
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root)})[0] == 2


def test_session_start_tells_the_agent_it_is_supervised(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    code, out, err = agenthooks.run_hook_event(home, "session-start", {"cwd": str(root)})
    assert code == 0 and err == ""
    assert entry["id"] in out and "自动监理" in out and "supervision_check" in out
    assert agenthooks.run_hook_event(home, "session-start", {"cwd": str(tmp_path)}) == (0, "", "")


# ---------------------------------------------------------------- install / status / uninstall


def test_install_merges_with_existing_settings_and_is_idempotent(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    uh = tmp_path / "userhome"
    (uh / ".qoder-cn").mkdir(parents=True)

    # 用户已有自己的 hooks 与其它设置：必须保留
    settings_path = root / ".qoder" / "settings.local.json"
    settings_path.parent.mkdir(parents=True)
    existing = {
        "theme": "dark",
        "hooks": {
            "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo my-own-hook"}]}],
            "PreToolUse": [{"matcher": "^Bash$", "hooks": [{"type": "command", "command": "echo guard"}]}],
        },
    }
    settings_path.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")

    res = agenthooks.install_hooks(home, user_home=uh)
    assert res["ok"] is True
    assert res["agents"] == ["qoder"]  # 检测到 ~/.qoder-cn
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    assert data["theme"] == "dark"
    assert data["hooks"]["PreToolUse"] == existing["hooks"]["PreToolUse"]  # 别人的事件不动
    post = data["hooks"]["PostToolUse"]
    assert len(post) == 2
    assert post[0]["hooks"][0]["command"] == "echo my-own-hook"  # 原有条目保留
    ours = post[1]
    assert "Write" in ours["matcher"] and "Edit" in ours["matcher"] and "MultiEdit" in ours["matcher"]
    cmd = ours["hooks"][0]["command"]
    # 跨平台 argv 形式：python _hook_launcher.py hook post-edit --home <home>（不用 POSIX 环境变量前缀）
    assert "_hook_launcher.py" in cmd and " hook post-edit --home " in cmd
    assert "PYTHONPATH=" not in cmd and "SUPERVISION_HOME=" not in cmd
    assert str(home) in cmd
    assert ours["hooks"][0]["timeout"] == 30
    assert " hook stop " in data["hooks"]["Stop"][-1]["hooks"][0]["command"]
    assert " hook session-start " in data["hooks"]["SessionStart"][-1]["hooks"][0]["command"]

    # 幂等：再装一次不重复
    agenthooks.install_hooks(home, user_home=uh)
    data2 = json.loads(settings_path.read_text(encoding="utf-8"))
    assert len(data2["hooks"]["PostToolUse"]) == 2
    assert sum(1 for g in data2["hooks"]["Stop"] for h in g["hooks"] if agenthooks._is_ours(h)) == 1

    # 状态
    st = agenthooks.hooks_status(home, user_home=uh)
    assert st["detected"] == ["qoder"]
    assert st["projects"][entry["id"]]["qoder"]["installed"] is True
    assert st["projects"][entry["id"]]["qoder"]["events"] == ["PostToolUse", "Stop", "SessionStart"]
    assert st["projects"][entry["id"]]["claude"]["installed"] is False
    assert st["global"]["qoder"]["installed"] is False

    # 全局安装（用户级）
    g = agenthooks.install_hooks(home, scope="global", user_home=uh)
    assert g["ok"] is True
    gpath = uh / ".qoder-cn" / "settings.json"
    assert gpath.is_file()
    st2 = agenthooks.hooks_status(home, user_home=uh)
    assert st2["global"]["qoder"]["installed"] is True

    # 撤掉项目级：我们的条目没了，其它设置原样保留
    un = agenthooks.uninstall_hooks(home, user_home=uh)
    assert un["ok"] is True
    data3 = json.loads(settings_path.read_text(encoding="utf-8"))
    assert data3["theme"] == "dark"
    assert data3["hooks"]["PreToolUse"] == existing["hooks"]["PreToolUse"]
    assert data3["hooks"]["PostToolUse"] == existing["hooks"]["PostToolUse"]
    assert "Stop" not in data3["hooks"] and "SessionStart" not in data3["hooks"]
    st3 = agenthooks.hooks_status(home, user_home=uh)
    assert st3["projects"][entry["id"]]["qoder"]["installed"] is False
    assert st3["global"]["qoder"]["installed"] is True  # 全局装的不受影响


def test_quickstart_installs_hooks_by_default(home, tmp_path, run_cli):
    root = tmp_path / "qs-hooks"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("ok\n", encoding="utf-8")
    code, out, _ = run_cli("quickstart", str(root), "--json")
    assert code == 0
    data = json.loads(out)
    hooks_step = [s for s in data["steps"] if s["step"] == "hooks"][0]
    assert hooks_step["status"] == "installed"
    settings_path = root / ".qoder" / "settings.local.json"
    assert settings_path.is_file()
    cfg = json.loads(settings_path.read_text(encoding="utf-8"))
    assert "Stop" in cfg["hooks"] and "PostToolUse" in cfg["hooks"]

    # --no-hooks 跳过
    root2 = tmp_path / "qs-nohooks"
    (root2 / "src").mkdir(parents=True)
    code, out, _ = run_cli("quickstart", str(root2), "--json", "--no-hooks")
    assert code == 0
    d2 = json.loads(out)
    hs = [s for s in d2["steps"] if s["step"] == "hooks"][0]
    assert hs["status"] == "skipped" and not (root2 / ".qoder").exists()

    code, out, _ = run_cli("agent-hooks", "status", "--json")
    st = json.loads(out)
    assert st["projects"] and any(v["qoder"]["installed"] for v in st["projects"].values())


# ---------------------------------------------------------------- MCP auto refresh + tool

def test_mcp_status_auto_checks_changed_projects(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    a = root / "src" / "a.txt"

    r = call_tool(home, "supervision_status", {})
    assert r["ok"] is True and r["auto_checked"] == []  # 无改动 → 不重复检查

    a.write_text("TODO 新加的问题\n", encoding="utf-8")
    r = call_tool(home, "supervision_status", {"project": entry["id"]})
    assert r["ok"] is True and r["auto_checked"] == [entry["id"]]
    assert r["project"]["status"] == "red" and r["project"]["summary"]["block"] >= 1
    assert any(f["rule_id"] == "t.no_todo.no_todo" for f in r["project"]["findings"])
    # 已补检 → 再查不重复跑
    r2 = call_tool(home, "supervision_status", {})
    assert r2["auto_checked"] == []
    # 自动补检也写进监理日志
    entries = call_tool(home, "supervision_journal", {"project": entry["id"], "limit": 10})["entries"]
    assert any("自动检查" in e["text"] for e in entries)

    # MCP 里也能看/装/撤 Agent 钩子；未指定 agent 时只装调用方 Agent 自己所在平台（由 initialize 的 clientInfo 识别）
    from supervision import mcp_server as mcp_mod
    from supervision.mcp_server import handle_request

    st = call_tool(home, "supervision_agent_hooks", {"action": "status"})
    assert st["ok"] is True and "qoder" in st["projects"][entry["id"]]
    try:
        handle_request(home, "initialize", {"clientInfo": {"name": "qoder-cn", "version": "1.0"}})
        inst = call_tool(home, "supervision_agent_hooks", {"action": "install", "project": entry["id"]})
        assert inst["ok"] is True and inst["agents"] == ["qoder"]
        assert any(t["installed"] for t in inst["targets"])
        assert (root / ".qoder" / "settings.local.json").is_file()
        st2 = call_tool(home, "supervision_agent_hooks", {"action": "status"})
        assert st2["projects"][entry["id"]]["qoder"]["installed"] is True
        un = call_tool(home, "supervision_agent_hooks", {"action": "uninstall", "project": entry["id"]})
        assert un["ok"] is True
        st3 = call_tool(home, "supervision_agent_hooks", {"action": "status"})
        assert st3["projects"][entry["id"]]["qoder"]["installed"] is False
    finally:
        mcp_mod._CLIENT_INFO.update({"name": "", "title": "", "agent": ""})


def test_mcp_agent_hooks_install_defaults_to_caller_platform(home, tmp_path):
    """通过 Agent（MCP）装钩子：未指定 agent 时只装调用方自己所在平台；显式指定优先。"""
    from supervision import mcp_server as mcp_mod
    from supervision import service
    from supervision.mcp_server import call_tool, handle_request

    root = tmp_path / "caller-proj"
    root.mkdir()
    (root / "README.md").write_text("# hi\n", encoding="utf-8")
    _created, entry = service.add_project(home, str(root))
    try:
        # 调用方是 Claude Code → 只装 .claude 钩子，不碰 .qoder
        handle_request(home, "initialize", {"clientInfo": {"name": "claude-code", "version": "1.0"}})
        r = call_tool(home, "supervision_agent_hooks", {"action": "install", "project": entry["id"]})
        assert r["ok"] is True and r["agents"] == ["claude"]
        assert (root / ".claude" / "settings.local.json").is_file()
        assert not (root / ".qoder" / "settings.local.json").is_file()

        # 显式指定平台优先于调用方身份
        r2 = call_tool(
            home, "supervision_agent_hooks", {"action": "install", "project": entry["id"], "agent": "trae"}
        )
        assert r2["ok"] is True and r2["agents"] == ["trae"]
        assert (root / ".trae" / "hooks.json").is_file()

        # 审批摘要里的默认值也取调用方平台
        from supervision.mcp_server import approval_summary

        assert "agent=claude" in approval_summary("supervision_agent_hooks", {"action": "install"})
        assert "安装自动检查钩子（claude）" in approval_summary("supervision_add_project", {"path": "/x/y"})

        # 通过 MCP 登记项目：默认一并安装调用方自己所在平台的钩子（hooks:false 可关闭）
        proj2 = tmp_path / "caller-proj2"
        proj2.mkdir()
        (proj2 / "README.md").write_text("# hi\n", encoding="utf-8")
        created = call_tool(home, "supervision_add_project", {"path": str(proj2)})
        assert created["ok"] is True and created["hooks"]["agent"] == "claude"
        assert (proj2 / ".claude" / "settings.local.json").is_file()
        assert not (proj2 / ".qoder").exists()

        proj3 = tmp_path / "caller-proj3"
        proj3.mkdir()
        (proj3 / "README.md").write_text("# hi\n", encoding="utf-8")
        r3 = call_tool(home, "supervision_add_project", {"path": str(proj3), "hooks": False})
        assert r3["ok"] is True and "hooks" not in r3
        assert not (proj3 / ".claude").exists() and not (proj3 / ".qoder").exists()
    finally:
        mcp_mod._CLIENT_INFO.update({"name": "", "title": "", "agent": ""})


# ---------------------------------------------------------------- watcher heartbeat + HTTP

def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post(port, path, payload):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait(fn, timeout=6.0, step=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            v = fn()
            if v:
                return v
        except Exception:  # noqa: BLE001
            pass
        time.sleep(step)
    return None


def test_watcher_heartbeat_auto_endpoint_and_change_check(home, monkeypatch, tmp_path):
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    entry, root = _tiny_project(home, tmp_path)
    srv = create_server(home, host="127.0.0.1", port=0, watch=True, interval=0.05, debounce=0.05, notify_enabled=False)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 看板/守护进程心跳：alive + 每个项目最近自动检查
        ok = _wait(lambda: _get(port, "/api/v1/health").get("watch_alive") is True)
        assert ok, "watch 心跳没有写入"
        auto = _wait(lambda: _auto_ready(port, entry["id"]))
        assert auto and auto["watch"]["alive"] is True
        pj = auto["projects"][entry["id"]]
        assert pj["stale"] is False and pj["trigger"] == "watch" and pj["last_check"]
        assert auto["hooks"]["projects"][entry["id"]]["qoder"]["installed"] is False

        # 改文件 → watcher 自动检查（不需要任何人点按钮）
        (root / "src" / "a.txt").write_text("TODO 自动抓到\n", encoding="utf-8")
        got = _wait(lambda: _get(port, "/api/v1/projects").get("projects") and [p for p in _get(port, "/api/v1/projects")["projects"] if p["id"] == entry["id"] and p["status"] == "red"])
        assert got, "watcher 没有在改文件后自动检查出拦截"
        auto2 = _auto_ready(port, entry["id"])
        assert auto2["projects"][entry["id"]]["stale"] is False
        assert auto2["projects"][entry["id"]]["trigger"] == "watch"

        # 页面接口装/撤钩子（设置页、项目详情页、登记页的按钮都走它）
        r = _post(port, "/api/v1/agent-hooks", {"action": "install", "project": entry["id"], "scope": "project"})
        assert r["ok"] is True and any(t["installed"] for t in r["targets"])
        assert (root / ".qoder" / "settings.local.json").is_file()
        assert r["status"]["projects"][entry["id"]]["qoder"]["installed"] is True
        auto3 = _get(port, "/api/v1/auto")
        assert auto3["hooks"]["projects"][entry["id"]]["qoder"]["installed"] is True
        r2 = _post(port, "/api/v1/agent-hooks", {"action": "uninstall", "project": entry["id"], "scope": "project"})
        assert r2["ok"] is True and r2["status"]["projects"][entry["id"]]["qoder"]["installed"] is False
    finally:
        if srv.watcher_service is not None:
            srv.watcher_service.stop_event.set()
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def _auto_ready(port, pid):
    a = _get(port, "/api/v1/auto")
    pj = (a.get("projects") or {}).get(pid) or {}
    return a if pj.get("last_check") else None


def test_auto_endpoint_without_watcher_reports_not_running(home, tmp_path):
    entry, _root = _tiny_project(home, tmp_path)
    srv = create_server(home, host="127.0.0.1", port=0)  # watch=False
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        a = _get(port, "/api/v1/auto")
        assert a["ok"] is True and a["watch"]["alive"] is False
        assert a["projects"][entry["id"]]["stale"] is False
        assert "targets" in a["hooks"] and "global" in a["hooks"]
        h = _get(port, "/api/v1/health")
        assert h["watch"] is False and h["watch_alive"] is False
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def test_watcher_picks_up_project_registered_out_of_band(home, monkeypatch, tmp_path):
    """MCP / CLI 在另一个进程里登记的新项目，运行中的看板 watcher 自动接上并首次检查（不用重启看板）。"""
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    _e1, root1 = _tiny_project(home, tmp_path)  # 已有项目：tiny（顺带装好规则包 t.no_todo）
    srv = create_server(home, host="127.0.0.1", port=0, watch=True, interval=0.05, debounce=0.05, notify_enabled=False)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        assert _wait(lambda: _get(port, "/api/v1/health").get("watch_alive") is True)
        # 另一个进程（这里等价于 MCP supervision_add_project / CLI add）登记新项目：改 registry 文件，不经过看板 HTTP
        root2 = tmp_path / "tiny2"
        (root2 / "src").mkdir(parents=True)
        (root2 / "src" / "a.txt").write_text("TODO out-of-band\n", encoding="utf-8")
        _c, entry2 = add_project(home, str(root2), rulepacks=["t.no_todo"])
        # watcher 自动发现新项目并做初始检查 → 出现 red 状态（不需要重启看板）
        got = _wait(
            lambda: any(
                p["id"] == entry2["id"] and p["status"] == "red"
                for p in _get(port, "/api/v1/projects")["projects"]
            ),
            timeout=8.0,
        )
        assert got, "运行中的 watcher 没有接上 MCP/CLI 新登记的项目"
        entries = call_tool(home, "supervision_journal", {"project": entry2["id"], "limit": 10})["entries"]
        assert any("自动检查" in e["text"] or "初始检查" in e["text"] for e in entries) or any(
            "检查" in e["text"] for e in entries
        )
    finally:
        if srv.watcher_service is not None:
            srv.watcher_service.stop_event.set()
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


# ---------------------------------------------------------------- more agents: WorkBuddy / Trae / Codex

def test_multi_agent_formats_workbuddy_trae_codex(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    uh = tmp_path / "uh-multi"
    for d in (".trae-cn", ".codex", ".codebuddy"):
        (uh / d).mkdir(parents=True)

    st0 = agenthooks.hooks_status(home, user_home=uh)
    assert st0["detected"] == ["workbuddy", "trae", "codex"]  # 本机装了的；qoder / claude 不检测到

    # Trae 项目里已有用户自己的 hooks：必须保留
    trae_path = root / ".trae" / "hooks.json"
    trae_path.parent.mkdir(parents=True)
    own_trae = {
        "version": 1,
        "hooks": {"Notification": [{"matcher": "idle_prompt", "hooks": [{"type": "command", "command": "echo notify"}]}]},
    }
    trae_path.write_text(json.dumps(own_trae, ensure_ascii=False), encoding="utf-8")

    # 默认 all = 按检测到的 3 个装；没装的 qoder / claude 不写
    res = agenthooks.install_hooks(home, user_home=uh)
    assert res["ok"] is True and set(res["agents"]) == {"workbuddy", "trae", "codex"}
    assert not (root / ".qoder").exists() and not (root / ".claude").exists()

    # WorkBuddy（WorkBuddy Code CLI / CodeBuddy）= .codebuddy 布局，Claude 风格 hooks
    wb = json.loads((root / ".codebuddy" / "settings.local.json").read_text(encoding="utf-8"))
    assert set(wb["hooks"]) == {"PostToolUse", "Stop", "SessionStart"}
    assert "Write" in wb["hooks"]["PostToolUse"][0]["matcher"]
    assert " hook stop " in wb["hooks"]["Stop"][0]["hooks"][0]["command"]

    # Trae：.trae/hooks.json + version 1 + Stop loop_limit + Trae 工具名 matcher；用户 Notification 保留
    tr = json.loads(trae_path.read_text(encoding="utf-8"))
    assert tr["version"] == 1
    assert tr["hooks"]["PostToolUse"][0]["matcher"] == "^(Write|Edit)$"
    assert tr["hooks"]["Stop"][0]["loop_limit"] == 8
    assert " hook session-start " in tr["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert tr["hooks"]["Notification"] == own_trae["hooks"]["Notification"]

    # Codex：.codex/hooks.json + apply_patch matcher + SessionStart matcher（startup|resume）
    cx = json.loads((root / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    assert set(cx["hooks"]) == {"PostToolUse", "Stop", "SessionStart"}
    assert "apply_patch" in cx["hooks"]["PostToolUse"][0]["matcher"]
    assert cx["hooks"]["SessionStart"][0]["matcher"] == "startup|resume"
    assert cx["hooks"]["PostToolUse"][0]["hooks"][0]["timeout"] == 30

    # 状态
    st = agenthooks.hooks_status(home, user_home=uh)
    for a in ("workbuddy", "trae", "codex"):
        assert st["projects"][entry["id"]][a]["installed"] is True
        assert st["projects"][entry["id"]][a]["events"] == ["PostToolUse", "Stop", "SessionStart"]
    for a in ("qoder", "claude"):
        assert st["projects"][entry["id"]][a]["installed"] is False

    # 幂等
    agenthooks.install_hooks(home, user_home=uh)
    tr2 = json.loads(trae_path.read_text(encoding="utf-8"))
    assert len(tr2["hooks"]["PostToolUse"]) == 1 and len(tr2["hooks"]["Stop"]) == 1
    assert len(tr2["hooks"]["Notification"]) == 1

    # 全局安装 → 各自用户级路径
    g = agenthooks.install_hooks(home, scope="global", user_home=uh)
    assert g["ok"] is True
    assert (uh / ".trae-cn" / "hooks.json").is_file()
    assert (uh / ".codex" / "hooks.json").is_file()
    assert (uh / ".codebuddy" / "settings.json").is_file()
    st2 = agenthooks.hooks_status(home, user_home=uh)
    assert all(st2["global"][a]["installed"] for a in ("workbuddy", "trae", "codex"))

    # Trae 国际版：有 ~/.trae 且没有 ~/.trae-cn → 写 ~/.trae/hooks.json
    uh_intl = tmp_path / "uh-intl"
    (uh_intl / ".trae").mkdir(parents=True)
    agenthooks.install_hooks(home, scope="global", agents="trae", user_home=uh_intl)
    assert (uh_intl / ".trae" / "hooks.json").is_file()

    # 卸载：只删自己的条目；Trae 用户 Notification 与 version 保留；Codex 文件清空 hooks
    un = agenthooks.uninstall_hooks(home, user_home=uh)
    assert un["ok"] is True
    tr3 = json.loads(trae_path.read_text(encoding="utf-8"))
    assert tr3["version"] == 1
    assert set(tr3["hooks"]) == {"Notification"} and tr3["hooks"]["Notification"] == own_trae["hooks"]["Notification"]
    assert "hooks" not in json.loads((root / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    assert "hooks" not in json.loads((root / ".codebuddy" / "settings.local.json").read_text(encoding="utf-8"))
    st3 = agenthooks.hooks_status(home, user_home=uh)
    for a in ("workbuddy", "trae", "codex"):
        assert st3["projects"][entry["id"]][a]["installed"] is False
    assert st3["global"]["trae"]["installed"] is True  # 全局装的不受影响


def test_trae_and_codex_hook_payloads(home, tmp_path):
    entry, root = _tiny_project(home, tmp_path)
    a = root / "src" / "a.txt"

    # Trae 风格 payload：workspace_roots + tool_name=Edit + tool_input.file_path → 拦截退出 2
    a.write_text("TODO trae\n", encoding="utf-8")
    code, out, err = agenthooks.run_hook_event(
        home,
        "post-edit",
        {"hook_event_name": "PostToolUse", "tool_name": "Edit", "workspace_roots": [str(root)], "tool_input": {"file_path": str(a)}},
    )
    assert code == 2 and "t.no_todo.no_todo" in err and "删掉 TODO 再检查" in err
    # 没有任何路径信息的 Stop → 定位不到项目 → 静默放行，不崩溃
    assert agenthooks.run_hook_event(home, "stop", {"hook_event_name": "Stop", "stop_hook_active": False, "loop_count": 0}) == (0, "", "")
    # Trae Stop payload（带 loop_count / stop_hook_active）→ 仍拦截
    code, out, err = agenthooks.run_hook_event(
        home, "stop", {"hook_event_name": "Stop", "stop_hook_active": False, "loop_count": 1, "cwd": str(root)}
    )
    assert code == 2 and "t.no_todo.no_todo" in err
    # 修好 → Codex apply_patch payload（tool_input 只有 patch 文本，靠 cwd 定位）放行
    a.write_text("ok now\n", encoding="utf-8")
    code, out, err = agenthooks.run_hook_event(
        home,
        "post-edit",
        {"hook_event_name": "PostToolUse", "tool_name": "apply_patch", "cwd": str(root), "tool_input": {"input": "*** Begin Patch ..."}},
    )
    assert (code, out, err) == (0, "", "")
    assert agenthooks.run_hook_event(home, "stop", {"cwd": str(root), "stop_hook_active": False})[0] == 0
    # Codex SessionStart（matcher startup|resume 对应的来源）注入受监理说明
    code, out, _ = agenthooks.run_hook_event(home, "session-start", {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(root)})
    assert code == 0 and entry["id"] in out


def test_agent_self_installs_hooks_via_mcp_and_cli(home, tmp_path, monkeypatch, run_cli):
    """无脑复制一条提示词给 AI → Agent 自己把本机所有 Agent 的钩子装齐（人不用点任何按钮）。"""
    entry, root = _tiny_project(home, tmp_path)
    uh = tmp_path / "uh-agent"
    for d in (".qoder-cn", ".codebuddy", ".trae-cn", ".codex"):
        (uh / d).mkdir(parents=True)
    monkeypatch.setenv("SUPERVISION_USER_HOME", str(uh))

    # MCP：Agent 自己调一次 supervision_agent_hooks 就把 4 家全局钩子装齐
    r = call_tool(home, "supervision_agent_hooks", {"action": "install", "scope": "global", "agent": "all"})
    assert r["ok"] is True and r["scope"] == "global"
    assert set(r["agents"]) == {"qoder", "workbuddy", "trae", "codex"}
    for rel in (".qoder-cn/settings.json", ".codebuddy/settings.json", ".trae-cn/hooks.json", ".codex/hooks.json"):
        assert (uh / rel).is_file(), rel
    # 返回 next：把还需要用户点一次确认的 Agent 直接交给 Agent 转告
    text = "\n".join(r["next"])
    assert "WorkBuddy" in text and "Codex" in text and "Trae" in text
    st = call_tool(home, "supervision_agent_hooks", {"action": "status"})
    assert all(st["global"][a]["installed"] for a in ("qoder", "workbuddy", "trae", "codex"))
    assert st["global"]["claude"]["installed"] is False
    assert any("Codex" in x for x in st["reminders"])

    # 没配 MCP 的 Agent 用一条 CLI 也能装（Skill / 提示词里的兜底）
    uh2 = tmp_path / "uh-cli"
    for d in (".qoder-cn", ".trae-cn"):
        (uh2 / d).mkdir(parents=True)
    monkeypatch.setenv("SUPERVISION_USER_HOME", str(uh2))
    code, out, _ = run_cli("agent-hooks", "install", "--scope", "global")
    assert code == 0
    # 手动 CLI：默认 all（本机检测到的全部平台）；--agent 可指定单个或逗号列表
    assert (uh2 / ".qoder-cn" / "settings.json").is_file() and (uh2 / ".trae-cn" / "hooks.json").is_file()
    assert "Trae：设置 → Hooks" in out  # next 提示打印给用户看
    code, out, _ = run_cli("agent-hooks", "status", "--json")
    st2 = json.loads(out)
    assert st2["global"]["trae"]["installed"] is True and st2["global"]["codex"]["installed"] is False


def test_settings_has_copy_paste_install_prompt():
    from supervision.pages import SETTINGS_HTML

    assert 'id="auto-prompt"' in SETTINGS_HTML and 'id="auto-copy"' in SETTINGS_HTML
    ta = SETTINGS_HTML.split('id="auto-prompt"', 1)[1].split("</textarea>", 1)[0]
    assert "supervision_agent_hooks" in ta and '"scope": "global"' in ta and "agent-hooks install --scope global" in ta
    assert "supervision_agent_hooks" in SETTINGS_HTML.split('id="ai-prompt"', 1)[1].split("</textarea>", 1)[0]


# ---------------------------------------------------------------- cross-platform hook command (Windows hardening)


def test_hook_command_runs_as_plain_argv(home, tmp_path):
    """安装进 Agent 配置的命令串本身可直接执行：纯 argv、无 POSIX 环境变量前缀、不依赖 PYTHONPATH/SUPERVISION_HOME。"""
    import os
    import subprocess

    entry, root = _tiny_project(home, tmp_path)
    a = root / "src" / "a.txt"
    a.write_text("TODO launcher\n", encoding="utf-8")
    cmd = agenthooks.hook_command(home, "post-edit")
    assert "_hook_launcher.py" in cmd and " hook post-edit --home " in cmd
    assert "PYTHONPATH=" not in cmd and "SUPERVISION_HOME=" not in cmd
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SUPERVISION_HOME")}
    r = subprocess.run(
        cmd, shell=True, cwd=str(root), capture_output=True, text=True, env=env, timeout=60,
        input=json.dumps({"cwd": str(root), "tool_name": "Edit", "tool_input": {"file_path": str(a)}}),
    )
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "t.no_todo.no_todo" in r.stderr and "删掉 TODO 再检查" in r.stderr
    r2 = subprocess.run(
        agenthooks.hook_command(home, "stop"), shell=True, cwd=str(root), capture_output=True, text=True, env=env, timeout=60,
        input=json.dumps({"cwd": str(root), "stop_hook_active": False}),
    )
    assert r2.returncode == 2 and "t.no_todo.no_todo" in r2.stderr
    a.write_text("ok now\n", encoding="utf-8")
    r3 = subprocess.run(
        agenthooks.hook_command(home, "post-edit"), shell=True, cwd=str(root), capture_output=True, text=True, env=env, timeout=60,
        input=json.dumps({"cwd": str(root)}),
    )
    assert r3.returncode == 0, (r3.stdout, r3.stderr)


def test_legacy_posix_hook_entries_recognised_replaced_removed(home, tmp_path):
    """旧版（<= v1.0.0）POSIX 环境变量前缀钩子：仍识别为「我们的」→ 重装时被替换 → 卸载能清掉。"""
    entry, root = _tiny_project(home, tmp_path)
    uh = tmp_path / "uh-legacy"
    (uh / ".qoder-cn").mkdir(parents=True)
    path = root / ".qoder" / "settings.local.json"
    path.parent.mkdir(parents=True)
    legacy_post = f"PYTHONPATH=/old/repo SUPERVISION_HOME={home} /usr/bin/python3 -m supervision hook post-edit"
    legacy_stop = f"PYTHONPATH=/old/repo SUPERVISION_HOME={home} /usr/bin/python3 -m supervision hook stop"
    path.write_text(json.dumps({"hooks": {
        "PostToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": legacy_post, "timeout": 30}]}],
        "Stop": [{"hooks": [{"type": "command", "command": legacy_stop, "timeout": 60}]}],
    }}, ensure_ascii=False), encoding="utf-8")
    assert agenthooks.installed_events(path, home) == ["PostToolUse", "Stop"]
    assert agenthooks.installed_events(path, tmp_path / "other-home") == []

    res = agenthooks.install_hooks(home, user_home=uh)
    assert res["ok"] is True and res["targets"][0]["installed"] is True
    data = json.loads(path.read_text(encoding="utf-8"))
    post_cmds = [h["command"] for g in data["hooks"]["PostToolUse"] for h in g["hooks"]]
    assert len(post_cmds) == 1 and "_hook_launcher.py" in post_cmds[0]
    assert len(data["hooks"]["Stop"]) == 1
    assert "_hook_launcher.py" in data["hooks"]["Stop"][0]["hooks"][0]["command"]

    # 再塞回一条旧格式 → 卸载也必须清掉（不残留）
    data["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": legacy_stop}]})
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    un = agenthooks.uninstall_hooks(home, user_home=uh)
    assert un["ok"] is True
    left = json.loads(path.read_text(encoding="utf-8"))
    leftovers = [
        h for groups in (left.get("hooks") or {}).values() if isinstance(groups, list)
        for g in groups if isinstance(g, dict) for h in (g.get("hooks") or []) if agenthooks._is_ours(h)
    ]
    assert leftovers == []
