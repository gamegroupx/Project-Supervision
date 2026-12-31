"""Setup UX: init --detect, quickstart detection, doctor diagnostics, start alias, MCP config/instructions."""

import json
from pathlib import Path

from supervision.cli import build_parser


def test_init_detect_autofills_directories(run_cli, home, tmp_path):
    game = tmp_path / "mygame"
    for d in ("assets/art", "docs", "src", "scripts", "dist", ".godot", "screenshots"):
        (game / d).mkdir(parents=True, exist_ok=True)
    (game / "README.md").write_text("# mygame\n", encoding="utf-8")

    code, out, _ = run_cli("init", str(game), "--detect")
    assert code == 0
    assert "自动探测" in out
    cfg = json.loads((game / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg["assets"] == ["assets"]
    assert "docs" in cfg["docs"] and "README.md" in cfg["docs"]
    assert cfg["source"] == ["src", "scripts"]
    assert "dist" in cfg["ignore"] and ".godot" in cfg["ignore"] and "screenshots" in cfg["ignore"]
    assert cfg["schema"] == "project/v0"
    # 已存在不覆盖；--force --detect 重写
    (game / ".supervision" / "project.json").write_text('{"schema":"project/v0"}', encoding="utf-8")
    assert run_cli("init", str(game), "--detect")[0] == 0
    assert json.loads((game / ".supervision" / "project.json").read_text()) == {"schema": "project/v0"}
    assert run_cli("init", str(game), "--force", "--detect")[0] == 0
    assert json.loads((game / ".supervision" / "project.json").read_text())["assets"] == ["assets"]


def test_quickstart_uses_detected_config(run_cli, tmp_path):
    game = tmp_path / "qs-detect"
    (game / "assets").mkdir(parents=True)
    (game / "src").mkdir()
    (game / "docs").mkdir()
    (game / "docs" / "PRD.md").write_text("# PRD\n## 验收清单\n- [x] ok\n", encoding="utf-8")
    (game / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    code, out, _ = run_cli("quickstart", str(game), "--json")
    assert code == 0
    data = json.loads(out)
    init_step = [s for s in data["steps"] if s["step"] == "init"][0]
    assert init_step["status"] == "created"
    assert init_step["detected"]["assets"] == ["assets"]
    assert "docs" in init_step["detected"]["docs"]
    cfg = json.loads((game / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg["assets"] == ["assets"] and cfg["source"] == ["src"]
    code, out, _ = run_cli("quickstart", str(game))
    assert "自动探测配置" in out or "init" in out


# ---------------------------------------------------------------- doctor


def _healthy_project(run_cli, examples_dir, tmp_path, name="ok-game"):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    game = tmp_path / name
    (game / "src").mkdir(parents=True)
    (game / "docs").mkdir()
    (game / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (game / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    assert run_cli("init", str(game), "--detect")[0] == 0
    assert run_cli("add", str(game), "--id", name, "--rulepacks", "common.anti-patterns")[0] == 0
    assert run_cli("check", "--project", name)[0] == 0
    return game


def test_doctor_healthy_and_text(run_cli, home, tmp_path, examples_dir):
    _healthy_project(run_cli, examples_dir, tmp_path)
    code, out, _ = run_cli("doctor", "--json")
    assert code == 0
    res = json.loads(out)
    assert res["ok"] is True
    proj = res["projects"][0]
    assert proj["project"] == "ok-game" and proj["ok"] is True
    texts = [i["text"] for i in proj["items"]]
    assert any("监理通道：default(默认)" in t or "监理通道：default" in t for t in texts)
    assert any("已绑定的规则包均已安装" in t for t in texts)
    assert any("最近状态 green" in t for t in texts)
    code, out, _ = run_cli("doctor")
    assert code == 0 and "环境健康：无阻断问题" in out and "== 项目 ok-game " in out


def test_doctor_reports_unconfigured_project_with_fix(run_cli, home, tmp_path):
    game = tmp_path / "bare"
    game.mkdir()
    assert run_cli("add", str(game), "--id", "bare")[0] == 0
    code, out, _ = run_cli("doctor", "--project", "bare")
    assert code == 1
    assert "无法加载监理通道" in out
    assert "绑定规则包需配置" in out
    assert "尚未检查" not in out  # 通道都没加载，不进入后续检查
    # 项目配置缺 .supervision/project.json 仅提示（warn）
    code, out, _ = run_cli("doctor", "--project", "bare", "--json")
    assert code == 1
    items = json.loads(out)["projects"][0]["items"]
    assert any(i["level"] == "warn" and "project.json" in i["text"] for i in items)


def test_doctor_detects_missing_template_pack_and_config_error(run_cli, home, tmp_path, examples_dir):
    # 1) 绑定的方法论模板被移除了
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "tpl-game"
    game.mkdir()
    assert run_cli("add", str(game), "--id", "tpl-game")[0] == 0
    assert run_cli("methodology", "use", "export-kit", "--project", "tpl-game")[0] == 0
    assert run_cli("methodology", "remove", "export-kit")[0] == 0
    # 删除会自动解绑；这里模拟一份「仍引用不存在模板」的损坏登记，验证 doctor 能诊断出来
    reg_path = home / "projects.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    for e in reg["projects"]:
        if e["id"] == "tpl-game":
            e["methodologies"] = ["ghost-tpl"]
    reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    code, out, _ = run_cli("doctor", "--project", "tpl-game")
    assert code == 1
    assert "方法论模板未导入：ghost-tpl" in out

    # 2) 挂了未安装的规则包
    game2 = tmp_path / "ghost-game"
    game2.mkdir()
    assert run_cli("add", str(game2), "--id", "ghost-game", "--rulepacks", "ghost.pack")[0] == 0
    code, out, _ = run_cli("doctor", "--project", "ghost-game")
    assert code == 1
    assert "规则包未安装：ghost.pack" in out

    # 3) 项目配置 JSON 非法 → 错误 + 修复建议
    game3 = tmp_path / "broken-game"
    (game3 / ".supervision").mkdir(parents=True)
    (game3 / ".supervision" / "project.json").write_text("{broken", encoding="utf-8")
    assert run_cli("add", str(game3), "--id", "broken-game")[0] == 0
    code, out, _ = run_cli("doctor", "--project", "broken-game")
    assert code == 1
    assert "项目配置无效" in out and "init --force" in out

    # 4) 全局 config.toml 语法错误
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("[llm]\nthis is not toml\n", encoding="utf-8")
    code, out, _ = run_cli("doctor", "--project", "ghost-game", "--json")
    res = json.loads(out)
    assert any(i["level"] == "error" and "config.toml" in i["text"] for i in res["global"]["items"])

    # 5) doctor 未知项目 → 2
    assert run_cli("doctor", "--project", "nope")[0] == 2


# ---------------------------------------------------------------- start alias + mcp config/instructions


def test_start_command_parser_defaults():
    ns = build_parser().parse_args(["start"])
    assert ns.func.__name__ == "cmd_start"
    assert ns.no_open is False and ns.no_notify is False
    assert ns.port is None


def test_mcp_config_clients_and_instructions(run_cli, home, tmp_path, examples_dir):
    code, out, _ = run_cli("mcp-config")
    assert code == 0
    generic = json.loads(out)
    assert generic["mcpServers"]["supervision"]["args"] == ["-m", "supervision", "mcp"]

    code, out, _ = run_cli("mcp-config", "--client", "vscode")
    assert code == 0
    vs = json.loads(out)
    entry = vs["servers"]["supervision"]
    assert entry["type"] == "stdio"
    assert entry["args"] == ["-m", "supervision", "mcp"]

    # 仓库根 .mcp.json 可直接被 MCP 客户端发现
    repo_mcp = Path(__file__).resolve().parent.parent / ".mcp.json"
    data = json.loads(repo_mcp.read_text(encoding="utf-8"))
    assert data["mcpServers"]["supervision"]["command"] == "python3"
    assert data["mcpServers"]["supervision"]["args"] == ["-m", "supervision", "mcp"]

    # initialize 返回 instructions（MCP 规则）
    from supervision.mcp_server import MCP_INSTRUCTIONS, handle_request

    init = handle_request(home, "initialize", {"protocolVersion": "2024-11-05"})
    assert init["instructions"] == MCP_INSTRUCTIONS
    assert "gate" in init["instructions"] and "签核" in init["instructions"]
    assert "waive" in init["instructions"]
