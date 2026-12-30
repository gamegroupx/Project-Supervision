"""运行环境检查 + 一键安装：缺什么在 doctor / 启动 / 页面 / MCP 里能看出来，并有一键安装入口。"""

import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from supervision import envcheck
from supervision import rulepack as rp
from supervision.doctor import render_doctor_text, run_doctor
from supervision.mcp_server import call_tool
from supervision.server import create_server


def _write(base, files):
    base = Path(base)
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


def _lua_pack(tmp_path):
    """规则包：script 规则要 lua；command 规则要 mytool —— 都是外部运行环境。"""
    pack = tmp_path / "pack-env"
    manifest = {
        "schema": "rulepack/v0",
        "id": "env.demo",
        "name": "需要外部运行环境的检查",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "env.demo.lua",
                "title": "lua 脚本检查",
                "severity": "block",
                "kind": "script",
                "check": {"entry": "scripts/check.lua"},
                "message": "lua 检查",
                "fix": "按输出修",
            },
            {
                "id": "env.demo.mytool",
                "title": "自定义命令检查",
                "severity": "warn",
                "kind": "command",
                "check": {"cmd": ["mytool", "--check"], "parse": "exit_code"},
                "message": "mytool 检查",
                "fix": "按输出修",
            },
        ],
    }
    _write(
        pack,
        {
            "rulepack.json": json.dumps(manifest, ensure_ascii=False, indent=2),
            "scripts/check.lua": "print('[]')\n",
        },
    )
    return pack


@pytest.fixture
def fake_env(monkeypatch):
    """假机器：只装了 python3/node，缺 lua 和 mytool；包管理器当作 macOS Homebrew（可一键装）。"""
    state = {"installed": {"python3", "node", "sh", "bash"}, "runs": [], "manager": "brew"}

    def fake_which(name):
        return f"/fake/bin/{name}" if (name in state["installed"] or name == "brew") else None

    def fake_run(cmd, timeout=900):
        state["runs"].append(list(cmd))
        # 模拟「brew install xxx」成功
        if len(cmd) >= 3 and cmd[0] == "brew" and cmd[1] == "install":
            state["installed"].add({"python": "python3"}.get(cmd[2], cmd[2]))
        return {"exit_code": 0, "output": "ok"}

    monkeypatch.setattr(envcheck, "which", fake_which)
    monkeypatch.setattr(envcheck, "_manager", lambda: state["manager"])
    monkeypatch.setattr(envcheck, "run_install_command", fake_run)
    return state


def test_env_report_doctor_and_fix(home, tmp_path, fake_env, run_cli):
    assert rp.import_rulepack(_lua_pack(tmp_path), home, trust_script=True)["pack"]["verified"] is False

    rep = envcheck.env_report(home)
    assert rep["ok"] is False
    missing = {m["tool"]: m for m in rep["missing"]}
    assert set(missing) == {"lua", "mytool"}
    lua = missing["lua"]
    assert lua["needed_by"][0]["kind"] == "规则包" and lua["needed_by"][0]["id"] == "env.demo"
    assert "check.lua" in lua["needed_by"][0]["detail"]
    # 有 Homebrew → 可一键装，命令就是 brew install lua
    assert lua["install"]["can_auto"] is True and lua["install"]["command"] == "brew install lua"
    assert missing["mytool"]["install"]["can_auto"] is True and missing["mytool"]["install"]["command"] == "brew install mytool"
    # 已装好的工具不在 missing 里，但仍列在 requirements（页面显示 ✓ 已装）
    assert all(r["tool"] not in ("python3", "node") for r in rep["requirements"])

    # doctor：缺运行环境是一条 warn，fix 直接给「一键安装」命令
    res = run_doctor(home)
    env_items = [it for it in res["global"]["items"] if "运行环境缺" in it["text"]]
    assert len(env_items) == 2
    fix = env_items[0]["fix"]
    assert "supervision doctor --fix" in fix and "brew install" in fix
    text = render_doctor_text(res)
    assert "运行环境缺 lua" in text and "一键安装" in text

    # MCP：supervision_doctor 看得到缺失；传 fix:true 一键装
    doc = call_tool(home, "supervision_doctor", {})
    assert doc["ok"] is True and any("运行环境缺 lua" in it["text"] for it in doc["global"]["items"])
    fixed = call_tool(home, "supervision_doctor", {"fix": True})
    assert fixed["env_fix"]["ok"] is True
    assert [r["tool"] for r in fixed["env_fix"]["results"]] == ["lua", "mytool"]
    assert ["brew", "install", "lua"] in fake_env["runs"] and ["brew", "install", "mytool"] in fake_env["runs"]
    # 装完之后环境齐了：再 doctor 不再报缺
    assert envcheck.env_report(home)["ok"] is True
    doc2 = call_tool(home, "supervision_doctor", {})
    assert not any("运行环境缺" in it["text"] for it in doc2["global"]["items"])

    # CLI：doctor --fix 同样能一键装（重新缺的情况下）
    fake_env["installed"].discard("lua")
    fake_env["installed"].discard("mytool")
    code, out, _ = run_cli("doctor", "--fix")
    assert code == 0 and "已安装 lua" in out and "已安装 mytool" in out


def test_env_no_package_manager_gives_copyable_command(home, tmp_path, monkeypatch):
    monkeypatch.setattr(envcheck, "which", lambda name: None)
    monkeypatch.setattr(envcheck, "_manager", lambda: None)
    assert rp.import_rulepack(_lua_pack(tmp_path), home, trust_script=True)["pack"]["id"] == "env.demo"
    spec = envcheck.install_spec("lua")
    assert spec["can_auto"] is False and "brew install lua" in spec["command"] and spec["hint"]
    res = envcheck.install_missing(home)
    assert res["ok"] is False and all(r["can_auto"] is False and r["error"] for r in res["results"])
    # 没装包管理器时不瞎跑命令
    assert "sudo" not in spec["command"]


def test_start_script_and_startup_auto_install(home, tmp_path, fake_env):
    """启动脚本 + 启动时自动装缺的运行环境。"""
    assert rp.import_rulepack(_lua_pack(tmp_path), home, trust_script=True)["pack"]["id"] == "env.demo"

    # 启动时：缺的 lua/mytool 可自动装 → 直接装好，不需要用户再点
    fix = envcheck.auto_install_for_start(home)
    assert fix["auto"] == ["lua", "mytool"] and fix["manual"] == []
    assert [r["tool"] for r in fix["results"]] == ["lua", "mytool"] and all(r["ok"] for r in fix["results"])
    assert envcheck.env_report(home)["ok"] is True

    # 自动装不了（没有包管理器）→ 不执行安装，只列 manual 交给人/其他提示
    fake_env["installed"].discard("lua")
    fake_env["installed"].discard("mytool")
    fake_env["runs"].clear()
    fake_env["manager"] = None
    fix2 = envcheck.auto_install_for_start(home)
    assert fix2["auto"] == [] and fix2["results"] == [] and {m["tool"] for m in fix2["manual"]} == {"lua", "mytool"}
    assert fake_env["runs"] == []

    # 启动脚本齐全；Unix 用 start.sh，Windows 用 start.bat 跑 --help（= 找到 Python 3.10+ 并调 supervision start）
    root = Path(__file__).resolve().parent.parent
    for name in ("start.sh", "start.command", "start.bat"):
        assert (root / name).is_file(), name
    assert os.access(root / "start.sh", os.X_OK)
    if sys.platform == "win32":
        r = subprocess.run(
            ["cmd", "/c", str(root / "start.bat"), "--help"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
    else:
        r = subprocess.run(["bash", str(root / "start.sh"), "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "supervision start" in r.stdout, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    assert "--no-auto-env" in r.stdout


def test_env_http_endpoints(home, tmp_path, fake_env):
    assert rp.import_rulepack(_lua_pack(tmp_path), home, trust_script=True)["pack"]["id"] == "env.demo"
    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/env", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["ok"] is True and data["env_ok"] is False
        assert {m["tool"] for m in data["missing"]} == {"lua", "mytool"}

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/env/install",
            data=json.dumps({"tool": "lua"}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            r = json.loads(resp.read().decode("utf-8"))
        assert r["ok"] is True and r["results"][0]["tool"] == "lua" and r["results"][0]["ok"] is True
        assert ["brew", "install", "lua"] in fake_env["runs"]
        # 装完 lua 后：missing 只剩 mytool
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/env", timeout=10) as resp:
            data2 = json.loads(resp.read().decode("utf-8"))
        assert {m["tool"] for m in data2["missing"]} == {"mytool"}

        # 不传 tool = 一键装全部缺失
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/env/install",
            data=json.dumps({}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            r2 = json.loads(resp.read().decode("utf-8"))
        assert [x["tool"] for x in r2["results"]] == ["mytool"]
        assert r2["env"]["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)
