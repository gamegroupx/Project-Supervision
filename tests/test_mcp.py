"""P2-5: MCP stdio server (in-process JSON-RPC + smoke_mcp.py subprocess)."""

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from supervision.mcp_server import serve_stdio

ROOT = Path(__file__).resolve().parent.parent


def _rpc(messages, home):
    stdin = io.StringIO("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages))
    stdout = io.StringIO()
    serve_stdio(home=home, stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _call(msg_id, name, args=None):
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": args or {}},
    }


def test_mcp_protocol_and_tools(run_cli, home, tmp_path, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    game = tmp_path / "tiny-farm"
    shutil.copytree(examples_dir / "games" / "tiny-farm", game)
    assert run_cli("add", str(game))[0] == 0

    responses = _rpc(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            _call(3, "supervision_rulepack_list"),
            _call(4, "supervision_status"),
            _call(5, "supervision_check", {"project": "tiny-farm"}),
            _call(6, "supervision_report", {"project": "tiny-farm"}),
            _call(7, "supervision_status", {"project": "tiny-farm"}),
            _call(8, "supervision_check", {"project": "ghost"}),
            _call(9, "nope_tool"),
            {"jsonrpc": "2.0", "id": 10, "method": "unknown/method"},
        ],
        home,
    )
    # 通知不产生响应；共 10 条带 id 的消息
    assert len(responses) == 10
    by_id = {r["id"]: r for r in responses}

    init = by_id[1]["result"]
    assert init["serverInfo"]["name"] == "supervision"
    assert "tools" in init["capabilities"]

    names = [t["name"] for t in by_id[2]["result"]["tools"]]
    assert names == [
        "supervision_status",
        "supervision_check",
        "supervision_report",
        "supervision_rulepack_list",
        "supervision_methodology_list",
        "supervision_methodology_apply",
        "supervision_add_project",
        "supervision_import_rulepack",
        "supervision_import_methodology",
        "supervision_attach",
        "supervision_gate",
        "supervision_waive",
        "supervision_baseline",
        "supervision_relocate_project",
        "supervision_signoff",
        "supervision_remove_project",
        "supervision_doctor",
        "supervision_insights",
        "supervision_demo",
        "supervision_config",
        "supervision_rulepack_create",
        "supervision_rulepack_export",
        "supervision_rulepack_remove",
        "supervision_compose_rulepack",
        "supervision_methodology_remove",
        "supervision_set_paused",
        "supervision_journal",
        "supervision_agent_hooks",
        "supervision_allow_command",
        "supervision_brief",
        "supervision_guidance",
    ]

    def tool_payload(msg_id):
        res = by_id[msg_id]["result"]
        return res["isError"], json.loads(res["content"][0]["text"])

    is_err, packs = tool_payload(3)
    assert is_err is False
    assert sorted(p["id"] for p in packs["packs"]) == ["art.pixel-basics", "common.anti-patterns"]

    is_err, status = tool_payload(4)
    assert status["ok"] is True and status["projects"][0]["id"] == "tiny-farm"
    # 自动监理：status 发现项目还没检查过 → 先自动补检再返回（不用任何人手点）
    assert status["auto_checked"] == ["tiny-farm"]
    assert status["projects"][0]["status"] == "green" and status["projects"][0]["summary"]["pass"] == 8

    is_err, checked = tool_payload(5)
    assert is_err is False
    assert checked["status"] == "green" and checked["exit_code"] == 0
    assert checked["summary"]["pass"] == 8
    assert checked["report_path"].endswith(".json")
    assert (home / "projects" / "tiny-farm" / "reports").glob("*.json")

    is_err, report = tool_payload(6)
    assert is_err is False and report["report"]["schema"] == "report/v0"
    assert report["report"]["status"] == "green"

    is_err, status2 = tool_payload(7)
    assert status2["project"]["status"] == "green"
    assert status2["project"]["summary"]["pass"] == 8
    assert status2["auto_checked"] == []  # 没有新改动 → 不重复检查

    is_err, ghost = tool_payload(8)
    assert is_err is True and ghost["ok"] is False and "未找到项目" in ghost["error"]

    is_err, nope = tool_payload(9)
    assert is_err is True and "未知工具" in nope["error"]

    assert by_id[10]["error"]["code"] == -32601


def test_mcp_check_on_bad_project_returns_red(run_cli, home, tmp_path, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    quest = tmp_path / "pixel-quest"
    shutil.copytree(examples_dir / "games" / "pixel-quest", quest)
    assert run_cli("add", str(quest))[0] == 0

    responses = _rpc([_call(1, "supervision_check", {"project": "pixel-quest"})], home)
    payload = json.loads(responses[0]["result"]["content"][0]["text"])
    assert payload["status"] == "red" and payload["exit_code"] == 1
    assert payload["summary"]["block"] == 3
    assert all(f["fix"] for f in payload["findings"] if f["severity"] == "block")


def test_mcp_methodology_tools(run_cli, home, tmp_path, examples_dir):
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "agent-game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "temp.tmp").write_text("x", encoding="utf-8")
    assert run_cli("add", str(game), "--id", "agent-game")[0] == 0

    responses = _rpc(
        [
            _call(1, "supervision_methodology_list"),
            _call(2, "supervision_methodology_apply", {"methodology": "export-kit", "project": "agent-game"}),
            _call(3, "supervision_check", {"project": "agent-game"}),
            _call(4, "supervision_methodology_apply", {"methodology": "ghost", "project": "agent-game"}),
        ],
        home,
    )
    by_id = {r["id"]: r for r in responses}

    def payload(i):
        res = by_id[i]["result"]
        return res["isError"], json.loads(res["content"][0]["text"])

    is_err, listed = payload(1)
    assert is_err is False
    assert [m["id"] for m in listed["methodologies"]] == ["export-kit"]

    is_err, applied = payload(2)
    assert is_err is False and applied["ok"] is True
    actions = applied["actions"]
    assert actions["programs"][0]["status"] == "copied"
    assert actions["mounted"] == ["export-kit.gates"]
    assert actions["allowed"] == [{"bin": "python3", "args_prefix": ["scripts/check_export.py"]}]
    assert (game / "scripts" / "check_export.py").is_file()

    is_err, checked = payload(3)
    assert checked["status"] == "red" and checked["exit_code"] == 1
    assert any(f["rule_id"] == "export-kit.gates.program.check_export.run" for f in checked["findings"])

    is_err, ghost = payload(4)
    assert is_err is True and ghost["ok"] is False


def test_mcp_config_command(run_cli, home, tmp_path):
    code, out, _ = run_cli("mcp-config")
    assert code == 0
    cfg = json.loads(out)
    entry = cfg["mcpServers"]["supervision"]
    assert entry["args"] == ["-m", "supervision", "mcp"]
    assert entry["command"]
    assert entry["env"]["SUPERVISION_HOME"] == str(home)
    assert entry["env"]["PYTHONPATH"] == str(ROOT)

    out_file = tmp_path / "mcp.json"
    code, out, _ = run_cli("mcp-config", "--out", str(out_file))
    assert code == 0 and out_file.is_file()
    assert json.loads(out_file.read_text(encoding="utf-8")) == cfg


def test_smoke_mcp_script_passes(home):
    env = dict(os.environ)
    env["SUPERVISION_HOME"] = str(home)
    env["PYTHONPATH"] = str(ROOT)
    p = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "smoke_mcp.py")],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert p.returncode == 0, p.stdout + p.stderr
    assert "smoke_mcp: all checks passed" in p.stdout
