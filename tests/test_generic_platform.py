"""领域中立 / 通用执行：非游戏项目、任意语言检查程序、任意规则包/方法论/策略都接得住。"""

import json
import os
import stat
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from supervision import methodology as meth
from supervision import rulepack as rp
from supervision.mcp_server import call_tool
from supervision.server import create_server
from supervision.service import add_project, attach_methodology, perform_checks

# Windows 没有 python3 这个名字（只有 python / py）；用当前平台的等价命令名。
PY3 = "python" if os.name == "nt" else "python3"


def _write(base, files):
    base = Path(base)
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return base


def _app_project(tmp_path):
    """一个普通的 Python Web 应用（非游戏）：app/api.py、tests/、tools/check_api.py、README.md"""
    root = tmp_path / "shop-api"
    _write(
        root,
        {
            "README.md": "# Shop API\n",
            "app/api.py": 'def handler():\n    return {"ok": True}\n',
            "tests/test_api.py": "def test_ok():\n    assert True\n",
            "tools/check_api.py": (
                "import json\n"
                "from pathlib import Path\n"
                "p = Path('app/api.py')\n"
                "text = p.read_text(encoding='utf-8') if p.exists() else ''\n"
                "findings = []\n"
                "if 'eval(' in text:\n"
                "    findings.append({'file': 'app/api.py', 'line': 1, 'message': 'api.py 里禁止 eval（请换 ast.literal_eval）', 'fix': '去掉 eval'})\n"
                "print(json.dumps({'findings': findings}, ensure_ascii=False))\n"
            ),
        },
    )
    return root


def _web_manifest():
    return {
        "schema": "rulepack/v0",
        "id": "web.api-guard",
        "name": "Web API 基础规范（非游戏示例）",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "web.api.no_print",
                "title": "API 代码不许留 print 调试",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["app/**/*.py"]},
                "check": {"type": "forbidden_regex", "pattern": r"\bprint\("},
                "message": "app/ 下不许 print",
                "fix": "改用 logging",
            },
            {
                "id": "web.api.has_readme",
                "title": "必须有 README.md",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*"]},
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": "缺 README.md",
                "fix": "补一个 README.md",
            },
            {
                "id": "web.api.has_tests",
                "title": "至少一个测试文件",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*"]},
                "check": {"type": "glob_count", "include": ["tests/test_*.py"], "min": 1},
                "message": "缺测试",
                "fix": "在 tests/ 下加 test_*.py",
            },
            {
                "id": "web.api.no_eval_cmd",
                "title": "api.py 不许 eval（自定义检查程序）",
                "severity": "block",
                "kind": "command",
                "check": {"cmd": [PY3, "tools/check_api.py"], "parse": "json", "timeout_sec": 30},
                "message": "自定义检查：api.py 不许 eval",
                "fix": "换 ast.literal_eval",
            },
        ],
    }


def _import_web_pack(home, tmp_path):
    pack = tmp_path / "pack-web"
    _write(
        pack,
        {
            "rulepack.json": json.dumps(_web_manifest(), ensure_ascii=False, indent=2),
            "fixtures/good/README.md": "# ok\n",
            "fixtures/good/tests/test_ok.py": "def test_ok():\n    assert True\n",
            "fixtures/good/app/ok.py": "def f():\n    return 1\n",
            "fixtures/bad/README.md": "# bad\n",
            "fixtures/bad/tests/test_ok.py": "def test_ok():\n    assert True\n",
            "fixtures/bad/app/bad.py": "def f():\n    print('debug')\n",
        },
    )
    res = rp.import_rulepack(pack, home)
    assert res["pack"]["verified"] is True  # 只跑 builtin 规则的自证通过（command 规则不参与 fixtures）
    return pack


def _finding_by_rule(report, rule_id):
    return [f for f in report["findings"] if f["rule_id"] == rule_id]


def test_non_game_project_command_rule_needs_whitelist_then_runs(home, tmp_path, run_cli):
    """Python Web 应用（非游戏）+ command 检查程序：没白名单→不执行；允许后→真跑并出结果。"""
    _import_web_pack(home, tmp_path)
    root = _app_project(tmp_path)
    _created, entry = add_project(home, str(root), rulepacks=["web.api-guard"])
    pid = entry["id"]

    # 1) 未允许 → 该规则 error（不执行），其余 builtin 规则正常通过
    _lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    err = _finding_by_rule(rep, "web.api.no_eval_cmd")
    assert err and err[0]["status"] == "error" and "白名单" in err[0]["message"]
    assert "supervision_allow_command" in err[0]["message"]  # 报错直接告诉你/告诉 AI 怎么放行
    other = {f["rule_id"] for f in rep["findings"] if f["rule_id"] != "web.api.no_eval_cmd"}
    assert not other  # 其它 builtin 规则没被这条 error 连累

    # 2) 让 Agent 通过 MCP 放行该命令（幂等）
    r = call_tool(home, "supervision_allow_command", {"project": pid, "bin": PY3, "args_prefix": ["tools/check_api.py"]})
    assert r["ok"] is True and r["added"] is True
    assert {"bin": PY3, "args_prefix": ["tools/check_api.py"]} in r["allow"]
    r2 = call_tool(home, "supervision_allow_command", {"project": pid, "bin": PY3, "args_prefix": ["tools/check_api.py"]})
    assert r2["ok"] is True and r2["added"] is False

    # 3) 放行后再查 → 命令真跑了 → 全绿
    _lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    assert rep["status"] == "green", rep["findings"]
    assert rep["summary"]["pass"] == 4

    # 4) 项目里出现 eval → 自定义检查程序抓出拦截（带文件/行/怎么改）
    (root / "app" / "api.py").write_text('def handler():\n    return eval("1+1")\n', encoding="utf-8")
    _lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    assert rep["status"] == "red"
    bad = _finding_by_rule(rep, "web.api.no_eval_cmd")
    assert bad and bad[0]["status"] == "fail" and "禁止 eval" in bad[0]["message"]
    assert bad[0]["file"] == "app/api.py" and bad[0]["fix"]
    # 修好 → 回绿
    (root / "app" / "api.py").write_text('def handler():\n    return {"ok": 1 + 1}\n', encoding="utf-8")
    _lanes, outcomes = perform_checks(home, entry)
    assert outcomes[0].report["status"] == "green"

    # 5) CLI 与 HTTP 也能允许命令（三种入口等价）
    code, out, _ = run_cli("allow-command", "--project", pid, "--bin", "pytest", "--prefix=-q", "--prefix", "tests")
    assert code == 0 and "已允许" in out
    cfg = json.loads((root / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert {"bin": "pytest", "args_prefix": ["-q", "tests"]} in cfg["commands"]["allow"]

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/projects/{pid}/commands",
            data=json.dumps({"bin": "npm", "args_prefix": ["run", "lint"]}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["ok"] is True and data["added"] is True
        assert {"bin": "npm", "args_prefix": ["run", "lint"]} in data["allow"]
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX .sh / #! 可执行位语义，Windows 未验证")
def test_script_rule_runs_any_language_via_shebang(home, tmp_path):
    """script 规则不止 .py/.js/.sh：.sh + 无后缀可执行 #!/bin/sh 也能跑（任意语言按 #! 解释）。"""
    pack = tmp_path / "pack-anylang"
    checker_jsonline = (
        "import json,sys\n"
        "print(json.dumps({'message': 'python 检查发现问题', 'file': 'app/api.py'}) )\n"
        "sys.exit(0)\n"
    )
    _write(
        pack,
        {
            "rulepack.json": json.dumps(
                {
                    "schema": "rulepack/v0",
                    "id": "any.lang-scripts",
                    "name": "任意语言检查脚本",
                    "version": "1.0.0",
                    "targets": ["any"],
                    "rules": [
                        {
                            "id": "any.lang.py",
                            "title": "python 脚本规则",
                            "severity": "block",
                            "kind": "script",
                            "check": {"entry": "scripts/check.py"},
                            "message": "py 脚本检查",
                            "fix": "按脚本输出修",
                        },
                        {
                            "id": "any.lang.sh",
                            "title": "sh 脚本规则",
                            "severity": "block",
                            "kind": "script",
                            "check": {"entry": "scripts/check.sh"},
                            "message": "sh 脚本检查",
                            "fix": "按脚本输出修",
                        },
                        {
                            "id": "any.lang.raw",
                            "title": "无后缀可执行脚本（#!/bin/sh）",
                            "severity": "block",
                            "kind": "script",
                            "check": {"entry": "scripts/lint"},
                            "message": "raw 脚本检查",
                            "fix": "按脚本输出修",
                        },
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            "scripts/check.py": checker_jsonline,
            "scripts/check.sh": '#!/bin/sh\necho \'{"message": "sh 检查发现问题", "file": "app/api.py"}\'\n',
            "scripts/lint": '#!/bin/sh\necho \'{"message": "raw 检查发现问题", "file": "app/api.py"}\'\n',
        },
    )
    os.chmod(pack / "scripts" / "check.sh", 0o755)
    res = rp.import_rulepack(pack, home, trust_script=True)
    assert res["pack"]["verified"] is False  # 没带 fixtures → unverified（block 降级为提醒）

    root = _app_project(tmp_path)
    _created, entry = add_project(home, str(root), rulepacks=["any.lang-scripts"])
    _lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    by_id = {f["rule_id"]: f for f in rep["findings"]}
    # 三条 script 规则都真的跑起来了（不是 skipped / error），各自报了自己的问题
    for rid, text in (("any.lang.py", "python 检查发现问题"), ("any.lang.sh", "sh 检查发现问题"), ("any.lang.raw", "raw 检查发现问题")):
        assert rid in by_id, f"{rid} 没跑：{rep['findings']} {rep.get('skipped')}"
        assert by_id[rid]["status"] == "fail" and text in by_id[rid]["message"]
    # 未信任 → 跳过不执行（安全闸门）
    rep2 = call_tool(home, "supervision_check", {"project": entry["id"], "rulepacks": ["any.lang-scripts"]})
    assert rep2["ok"] is True


def test_non_game_methodology_with_program_runs(home, tmp_path):
    """非游戏方法论（带任意 Python 检查程序）：导入 → 绑定自动带白名单 → 真执行 → 修好变绿。"""
    kit = tmp_path / "ops-kit"
    _write(
        kit,
        {
            "methodology.json": json.dumps(
                {
                    "schema": "methodology/v0",
                    "id": "ops.release-kit",
                    "name": "发布前运维检查套件",
                    "version": "1.0.0",
                    "description": "非游戏示例：CHANGELOG 必须存在 + 自定义 python 检查程序",
                    "gates": [
                        {
                            "id": "G-OPS-1",
                            "name": "必须有 CHANGELOG.md",
                            "type": "Block",
                            "checker": "scripts/check_changelog.py",
                            "fix": "补一个 CHANGELOG.md",
                        }
                    ],
                    "redlines": [{"id": "R1", "text": "禁止把 .env 打进产物", "why": "泄密"}],
                    "programs": [{"file": "scripts/check_changelog.py", "run": [PY3, "scripts/check_changelog.py"]}],
                },
                ensure_ascii=False,
                indent=2,
            ),
            # 方法论程序的约定：退出码 0 = 通过；非 0 = 不通过（stdout/stderr 摘要进 finding）
            "scripts/check_changelog.py": (
                "import sys\n"
                "from pathlib import Path\n"
                "if not Path('CHANGELOG.md').is_file():\n"
                "    print('缺 CHANGELOG.md（发布前必须写变更记录）')\n"
                "    sys.exit(1)\n"
            ),
        },
    )
    res = meth.import_methodology(kit, home)
    assert res["methodology"]["id"] == "ops.release-kit"

    # 无后缀 shebang 脚本也能被自动识别成程序（任意语言）
    probe = tmp_path / "probe-kit"
    _write(probe, {"scripts/check_any": "#!/usr/bin/env python3\nprint('[]')\n", "scripts/plain.txt": "not a program\n"})
    progs = meth.detect_programs(probe)
    assert len(progs) == 1 and progs[0]["run"] == ["python3", "scripts/check_any"]

    root = _app_project(tmp_path)
    _created, entry = add_project(home, str(root))
    attach_methodology(home, entry["id"], "ops.release-kit")
    # 程序还没复制进项目 → installed 规则先报缺文件；apply 把程序接入项目
    meth.apply_methodology(home, "ops.release-kit", root)
    from supervision.config import find_project_entry, load_registry

    entry = find_project_entry(load_registry(home), entry["id"])  # 重新取（attach 改了 registry）
    _lanes, outcomes = perform_checks(home, entry)
    lanes = {o.lane: o.report for o in outcomes}
    assert "ops.release-kit" in lanes
    rep = lanes["ops.release-kit"]
    assert rep["status"] == "red"
    hit = [f for f in rep["findings"] if "缺 CHANGELOG.md" in (f.get("message") or "")]
    assert hit and hit[0]["status"] == "fail" and hit[0]["fix"]
    # 程序已接入（.installed 规则没有报缺文件）
    assert not [f for f in rep["findings"] if ".installed" in f["rule_id"]]
    assert rep["summary"]["pass"] >= 1 and rep["summary"]["block"] >= 1

    (root / "CHANGELOG.md").write_text("# Changelog\n## v1\n- init\n", encoding="utf-8")
    _lanes, outcomes = perform_checks(home, entry)
    lanes = {o.lane: o.report for o in outcomes}
    assert lanes["ops.release-kit"]["status"] == "green", lanes["ops.release-kit"]["findings"]
    # 方法论生成的规则包能看出「正在用」（方法论列表页显示「经方法论」）
    from supervision.server import rulepack_usage

    usage = rulepack_usage(home)
    assert any(u["via"] == "methodology" and u["via_id"] == "ops.release-kit" and u["project"] == entry["id"] for u in usage["ops.release-kit.gates"])


def test_non_game_strategy_overlay(home, tmp_path):
    """策略不挑项目类型：给非游戏项目建策略（升级 + 要求本人确认）→ 成为独立通道。"""
    _import_web_pack(home, tmp_path)
    root = _app_project(tmp_path)
    _created, entry = add_project(home, str(root), rulepacks=["web.api-guard"])
    # 让内置规则产生一条「提醒」→ 升级为「拦截」
    r = call_tool(
        home,
        "supervision_strategy_save",
        {
            "id": "web.strict",
            "name": "上线严格版",
            "rulepacks": ["web.api-guard"],
            "severity_overrides": {"web.api.no_print": "block"},
            "require_review": True,
        },
    )
    assert r["ok"] is True
    a = call_tool(home, "supervision_attach", {"project": entry["id"], "strategies": ["web.strict"]})
    assert a["ok"] is True
    call_tool(home, "supervision_allow_command", {"project": entry["id"], "bin": PY3, "args_prefix": ["tools/check_api.py"]})
    from supervision.config import find_project_entry, load_registry

    entry = find_project_entry(load_registry(home), entry["id"])  # 重新取（attach 改了 registry）
    _lanes, outcomes = perform_checks(home, entry)
    lanes = {o.lane: o.report for o in outcomes}
    assert {"default", "web.strict"} <= set(lanes)
    assert lanes["web.strict"]["status"] == "green"
    # 「谁在用这个规则包」要把经策略的算上（列表页不再显示「已绑定 0 个项目」）
    from supervision.server import create_server as _create_server, rulepack_usage

    usage = rulepack_usage(home)
    assert {"project": entry["id"], "via": "strategy", "via_id": "web.strict", "via_name": "上线严格版"} in usage["web.api-guard"]
    srv = _create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/rulepacks", timeout=10) as resp:
            packs = json.loads(resp.read().decode("utf-8"))["packs"]
        row = [p for p in packs if p["id"] == "web.api-guard"][0]
        assert any(u["via"] == "strategy" and u["via_id"] == "web.strict" and u["project"] == entry["id"] for u in row["used_by"])
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)
