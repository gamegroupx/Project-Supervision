"""小白界面 + 纯对话配置：文件夹选择 API、导出全部规则包、MCP 配置工具链、页面关键入口。"""

import io
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from supervision.mcp_server import call_tool
from supervision.pages import INDEX_HTML, LIBRARY_HTML, PROJECT_HTML, REGISTER_HTML, SETTINGS_HTML
from supervision.server import create_server


def _http(port, method, path, payload=None, raw=False):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if raw:
                return resp.status, body, resp.headers.get("Content-Type", "")
            return resp.status, json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return e.code, body.decode("utf-8", errors="replace")


@pytest.fixture
def server(home):
    srv = create_server(home, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield {"port": srv.server_address[1], "home": home}
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=3)


def test_newbie_pages_have_guided_entries():
    for token in ('id="new-project-btn"', 'id="list"', 'id="demo-btn"', "生成示例项目", "快速上手", "我的项目",
                  'id="agent-strip"', 'id="agent-strip-items"', 'id="agent-modal"', 'id="agent-modal-close"', "查看详情",
                  'id="agent-panel"', "Agent 连接", 'id="agent-rows"', "检查次数", "发现问题", "已解决",
                  "指标说明", "文件修改后自动检查", 'class="funnel-note"', "可交付", "deliver-tag", "AI 钩子未安装",
                  "监理中", 'id="live-ind"', 'id="env-banner"', "AI 助手对话（MCP）", "① 自动监理钩子", "② AI 助手对话（MCP）",
                  "已配置，近期无调用", "未配置"):
        assert token in INDEX_HTML, token
    for token in ('id="pick-btn"', 'id="fs-modal"', 'id="fs-list"', 'id="pick-list"', 'id="add-path"', "选择文件夹", 'id="add-hooks"', "自动检查钩子"):
        assert token in REGISTER_HTML, token
    for token in ('id="progress-sec"', 'id="p-verdict"', 'id="p-deliver"', 'id="p-funnel"', 'id="p-funnel-note"',
                  "监理进度", "与首页卡片为同一组累计数据", "自动更新", "指标说明", "文件修改后自动检查",
                  "当前可交付", "不可交付", "自动判定", 'id="btn-check-fallback"', "重新检查",
                  'id="hook-warn"', "为 AI 安装自动检查钩子", "自动检查钩子",
                  'id="waive-term"', "长期有效（直至恢复检查）", "原因（可留空）", "手动忽略", "w-unwaive", "恢复检查",
                  'id="journal"', 'id="j-pager"', 'id="btn-pause"', 'id="btn-bind"', "监理日志",
                  "豁免记录", 'id="live-sec"', 'id="auto-line"', 'id="btn-hook"', 'id="auto-diff"',
                  'id="live-feed"', 'id="ctl-last"', 'id="ctl-progs"', 'id="checks-sec"', "检查内容与规则",
                  'id="p-sup-pill"', "监理中", "已暂停监理", "条拦截", "条规则通过",
                  "chk-path", "运行命令", "运行脚本", "每个检查程序", "为对照用文字标准，不自动检查",
                  "项目级 · 仅本项目可用", "属于其他项目的项目级内容，不在此列出"):
        assert token in PROJECT_HTML, token
    # 手动「检查一下 / 做一次验收」按钮已撤掉（全自动）
    for gone in ('id="btn-check"', 'id="btn-gate"', 'id="gate-sec"', 'id="gate-last"'):
        assert gone not in PROJECT_HTML, gone
    assert 'class="btn-check"' not in INDEX_HTML and 'class="btn-pause"' not in INDEX_HTML
    for token in (
        'id="rp-drop"', 'id="rp-files"', 'id="rp-export-all"', 'id="rp-modal"', 'id="rp-compose"', 'id="compose-modal"',
        'id="cm-name"', 'id="cm-rules"', 'id="cm-save"', 'id="cm-req"',
        'id="m-drop"', 'id="m-files"',
        "规则包：一组检查规则，绑定到项目的唯一单位", "方法论：可导入的检查知识来源",
        'id="lib-map"', "层级关系", "规则 · 最小单元 · 可复用", "规则包 · 唯一绑定单位",
        "绑定到项目", "组合规则包", "规则复用", "来自方法论",
        "编写方式", "也可由 AI 协助编写", "仅单个项目使用时无需编写方法论，直接编写规则包即可",
        "lib-path", "位置：", "项目专属", "通用",
        "通用级", "项目级", "任何项目均可绑定", "仅属于某个项目", "不能勾选",
    ):
        assert token in LIBRARY_HTML, token
    # 「策略」从产品里退休：监理库不再有策略页签 / 策略弹框
    assert "st-modal" not in LIBRARY_HTML and "st-packs" not in LIBRARY_HTML and "策略 = 规则包套餐" not in LIBRARY_HTML
    assert "multiple" in LIBRARY_HTML
    # 禁用词（面向小白）：不再出现 挂载 / 卸载 / 移除 / 门禁验证 / pack 阶段选择
    visible = {"INDEX_HTML": INDEX_HTML, "REGISTER_HTML": REGISTER_HTML, "PROJECT_HTML": PROJECT_HTML, "LIBRARY_HTML": LIBRARY_HTML}
    for banned in ("挂载", "卸载", "移除", "门禁验证"):
        for name, html in visible.items():
            assert banned not in html, f"{banned} in {name}"
    for token in (
        'id="llm-save"', 'id="gate-save"', 'id="gate-req"', 'id="mcp-copy"', 'id="mcp-text"',
        'id="ai-prompt"', 'id="ai-copy"', "模型设置", "AI 助手接入",
        'id="sec-auto"', 'id="auto-install-all"', 'id="auto-status-line"', "Agent 钩子",
        'id="auto-prompt"', 'id="auto-copy"', "supervision_agent_hooks",
        'id="sec-env"', 'id="env-line"', 'id="env-list"', 'id="env-install-all"', "运行环境",
    ):
        assert token in SETTINGS_HTML, token


def test_fs_browse_api_lists_home_and_rejects_outside(server):
    port = server["port"]
    code, data = _http(port, "GET", "/api/v1/fs")
    assert code == 200 and data["ok"] is True
    assert data["path"] == str(Path.home().resolve())
    assert data["parent"] is None and isinstance(data["dirs"], list)
    assert all(d["name"] and not d["name"].startswith(".") for d in data["dirs"])
    in_home = sorted(p for p in Path.home().iterdir() if p.is_dir() and not p.name.startswith("."))
    if in_home:
        sub = in_home[0]
        code, data = _http(port, "GET", "/api/v1/fs?path=" + urllib.parse.quote(str(sub)))
        assert code == 200 and data["path"] == str(sub.resolve())
        assert data["parent"] == str(Path.home().resolve())
    code, data = _http(port, "GET", "/api/v1/fs?path=/etc")
    assert code == 403 and data["ok"] is False
    code, data = _http(port, "GET", "/api/v1/fs?path=" + urllib.parse.quote(str(Path.home() / "no-such-dir-xyz")))
    assert code == 400


def test_export_all_rulepacks_zip(server, examples_dir, run_cli):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    code, body, ctype = _http(server["port"], "GET", "/api/v1/rulepacks/export-all", raw=True)
    assert code == 200 and ctype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        names = sorted(zf.namelist())
        assert names == ["art.pixel-basics-1.0.0.zip", "common.anti-patterns-1.0.0.zip"]
        inner = zipfile.ZipFile(io.BytesIO(zf.read("art.pixel-basics-1.0.0.zip")))
        assert "rulepack.json" in inner.namelist()


def test_mcp_pure_conversation_configuration(home, tmp_path, examples_dir):
    rx = examples_dir / "rulepacks"
    game = tmp_path / "agent-game"
    (game / "assets").mkdir(parents=True)
    (game / "src").mkdir()
    (game / "docs").mkdir()

    res = call_tool(home, "supervision_import_rulepack", {"path": str(rx / "common.anti-patterns")})
    assert res["ok"] is True and res["pack"]["id"] == "common.anti-patterns"
    res = call_tool(
        home, "supervision_import_methodology", {"path": str(examples_dir / "methodologies" / "export-kit")}
    )
    assert res["ok"] is True and res["methodology"]["id"] == "export-kit"

    res = call_tool(
        home,
        "supervision_add_project",
        {"path": str(game), "name": "对话配置项目", "rulepacks": ["common.anti-patterns"]},
    )
    assert res["ok"] is True and res["created"] is True
    assert res["config_written"] and (game / ".supervision" / "project.json").is_file()
    assert res["detected"]["assets"] == ["assets"] and res["detected"]["source"] == ["src"]
    assert isinstance(res.get("check"), list) and res["check"][0]["status"] in ("green", "yellow", "red")
    pid = res["project"]["id"]

    res = call_tool(home, "supervision_attach", {"project": pid, "methodologies": ["export-kit"]})
    assert res["ok"] is True and res["methodologies"] == ["export-kit"]

    res = call_tool(home, "supervision_check", {"project": pid})
    assert res["ok"] is True and "lanes" in res and "export-kit" in res["lanes"]

    res = call_tool(home, "supervision_gate", {"project": pid, "stage": "pack"})
    assert "ok" in res and "reasons" in res and res.get("stage") == "pack"

    res = call_tool(
        home,
        "supervision_waive",
        {"project": pid, "rule": "common.todo_owner", "glob": "src/*", "reason": "示例", "expires": "2030-01-01", "owner": "me"},
    )
    assert res["ok"] is True and res["waiver"]["rule"] == "common.todo_owner"
    res = call_tool(home, "supervision_waive", {"project": pid, "rule": "x", "glob": "*", "reason": "r", "expires": "bad-date"})
    assert res["ok"] is False and "豁免参数非法" in res["error"]

    res = call_tool(home, "supervision_signoff", {"project": pid, "rule": "art.naming.snake_case", "reason": "人工复核通过", "owner": "me"})
    assert res["ok"] is True and res["signoff"]["rule"] == "art.naming.snake_case"

    res = call_tool(home, "supervision_add_project", {"path": str(tmp_path / "missing-dir")})
    assert res["ok"] is False


def test_mcp_covers_rest_of_platform(home, tmp_path, examples_dir):
    manifest = {
        "schema": "rulepack/v0",
        "id": "mcp.demo",
        "name": "MCP 演示",
        "version": "0.1.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "mcp.demo.no_todo",
                "title": "notes 里不能有 TODO",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.md"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "notes 里不能有 TODO",
                "fix": "删掉 TODO",
            }
        ],
    }
    res = call_tool(
        home,
        "supervision_rulepack_create",
        {
            "manifest": manifest,
            "fixtures": {"good": {"notes/a.md": "ok\n"}, "bad": {"notes/a.md": "TODO later\n"}},
        },
    )
    assert res["ok"] is True and res["pack"]["id"] == "mcp.demo" and res["pack"]["verified"] is True

    out = tmp_path / "mcp.demo.zip"
    res = call_tool(home, "supervision_rulepack_export", {"id": "mcp.demo", "out": str(out)})
    assert res["ok"] is True and out.is_file()

    res = call_tool(
        home,
        "supervision_strategy_save",
        {
            "id": "mcp-strict",
            "name": "MCP 严格",
            "rulepacks": ["mcp.demo"],
            "severity_overrides": {"mcp.demo.no_todo": "block"},
            "require_review": "release,export",
        },
    )
    assert res["ok"] is True and res["strategy"]["gate"]["require_review"] == ["release", "export"]
    res = call_tool(home, "supervision_strategy_list", {})
    assert res["ok"] is True and any(s["id"] == "mcp-strict" for s in res["strategies"])

    game = tmp_path / "full-game"
    (game / "notes").mkdir(parents=True)
    (game / "notes" / "a.md").write_text("TODO later\n", encoding="utf-8")
    res = call_tool(home, "supervision_add_project", {"path": str(game), "name": "全流程", "rulepacks": ["mcp.demo"]})
    assert res["ok"] is True and res["check"][0]["status"] == "red"
    pid = res["project"]["id"]
    res = call_tool(home, "supervision_attach", {"project": pid, "strategies": ["mcp-strict"]})
    assert res["ok"] is True and res["strategies"] == ["mcp-strict"]
    res = call_tool(home, "supervision_check", {"project": pid})
    assert res["ok"] is True and "mcp-strict" in res["lanes"]

    res = call_tool(home, "supervision_insights", {})
    assert res["ok"] is True and res.get("projects")
    res = call_tool(home, "supervision_doctor", {})
    assert res["ok"] is True and "projects" in res
    res = call_tool(home, "supervision_config", {})
    assert res["ok"] is True and "exists" in res
    res = call_tool(home, "supervision_config", {"text": '[gate]\nrequire_review = ["export"]\n'})
    assert res["ok"] is True and res["parsed"]["gate"]["require_review"] == ["export"]
    res = call_tool(home, "supervision_config", {"text": "broken line\n"})
    assert res["ok"] is False and "语法" in res["error"]

    res = call_tool(home, "supervision_remove_project", {"project": pid})
    assert res["ok"] is True and res["removed_state"] is True
    res = call_tool(home, "supervision_strategy_remove", {"id": "mcp-strict"})
    assert res["ok"] is True and res["removed"] is True
    res = call_tool(home, "supervision_rulepack_remove", {"id": "mcp.demo"})
    assert res["ok"] is True and res["removed_dir"] is True

    res = call_tool(home, "supervision_import_methodology", {"path": str(examples_dir / "methodologies" / "export-kit")})
    assert res["ok"] is True
    res = call_tool(home, "supervision_methodology_remove", {"id": "export-kit"})
    assert res["ok"] is True and "export-kit.gates" in res["removed_rulepacks"]


def test_mcp_demo_tool_and_mcp_config_api(server, home):
    res = call_tool(home, "supervision_demo", {})
    assert res["ok"] is True and len(res["projects"]) == 2
    code, data = _http(server["port"], "GET", "/api/v1/mcp-config")
    assert code == 200 and data["ok"] is True and "mcpServers" in data["config"]
    assert data["config"]["mcpServers"]["supervision"]["args"] == ["-m", "supervision", "mcp"]
    code, data = _http(server["port"], "GET", "/api/v1/mcp-config?client=vscode")
    assert code == 200 and data["config"]["servers"]["supervision"]["type"] == "stdio"
