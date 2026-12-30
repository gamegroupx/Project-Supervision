import json
import shutil

from supervision.config import default_project_json


def _copy_game(tmp_path, examples_dir, name):
    dest = tmp_path / name
    shutil.copytree(examples_dir / "games" / name, dest)
    return dest


def _import_example_packs(run_cli, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        code, out, err = run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))
        assert code == 0, err


# ---------------------------------------------------------------- P0-3 add/remove/list/init


def test_add_is_idempotent_and_updates_fields(run_cli, home, tmp_path):
    game = tmp_path / "my-game"
    game.mkdir()
    code, out, _ = run_cli("add", str(game), "--json")
    assert code == 0
    first = json.loads(out)
    assert first["created"] is True
    assert first["project"]["id"] == "my-game"
    assert first["project"]["path"] == str(game.resolve())
    assert first["project"]["rulepacks"] == []

    code, out, _ = run_cli("add", str(game), "--json")
    assert code == 0
    second = json.loads(out)
    assert second["created"] is False
    assert second["project"]["id"] == "my-game"

    code, out, _ = run_cli(
        "add", str(game), "--name", "我的游戏", "--rulepacks", "art.pixel-basics,common.anti-patterns", "--json"
    )
    third = json.loads(out)
    assert third["project"]["name"] == "我的游戏"
    assert third["project"]["rulepacks"] == ["art.pixel-basics", "common.anti-patterns"]

    registry = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    assert len(registry["projects"]) == 1
    assert registry["projects"][0]["name"] == "我的游戏"


def test_add_custom_id_and_conflict(run_cli, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert run_cli("add", str(a), "--id", "proj-a")[0] == 0
    # same id for a different path → conflict
    code, out, err = run_cli("add", str(b), "--id", "proj-a")
    assert code == 2
    assert "已被占用" in err
    # same directory registered as different id → refused (idempotent by path)
    code, out, err = run_cli("add", str(a), "--id", "proj-other")
    assert code == 2


def test_init_generates_minimal_project_json(run_cli, tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    code, out, _ = run_cli("init", str(game))
    assert code == 0
    cfg_path = game / ".supervision" / "project.json"
    assert cfg_path.is_file()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg == default_project_json()

    # existing file is not overwritten without --force
    cfg_path.write_text('{"schema": "project/v0", "rulepacks": ["x"]}', encoding="utf-8")
    code, out, _ = run_cli("init", str(game))
    assert code == 0 and "未覆盖" in out
    assert json.loads(cfg_path.read_text())["rulepacks"] == ["x"]

    code, out, _ = run_cli("init", str(game), "--force")
    assert code == 0
    assert json.loads(cfg_path.read_text()) == default_project_json()


def test_list_and_remove(run_cli, home, tmp_path):
    game = tmp_path / "demo-game"
    game.mkdir()
    (game / "keep.txt").write_text("project files stay")
    assert run_cli("add", str(game))[0] == 0

    code, out, _ = run_cli("list", "--json")
    projects = json.loads(out)["projects"]
    assert [p["id"] for p in projects] == ["demo-game"]

    code, out, _ = run_cli("list")
    assert "demo-game" in out

    # state dir exists after add
    state_dir = home / "projects" / "demo-game"
    assert state_dir.is_dir()

    code, out, _ = run_cli("remove", "demo-game")
    assert code == 0
    assert not state_dir.exists()
    assert (game / "keep.txt").is_file()  # project files untouched
    code, out, _ = run_cli("list", "--json")
    assert json.loads(out)["projects"] == []
    code, out, err = run_cli("remove", "demo-game")
    assert code == 2


# ---------------------------------------------------------------- P0-7 multi-project isolation


def test_two_example_projects_are_isolated(run_cli, home, tmp_path, examples_dir):
    _import_example_packs(run_cli, examples_dir)
    bad = _copy_game(tmp_path, examples_dir, "pixel-quest")
    good = _copy_game(tmp_path, examples_dir, "tiny-farm")

    assert run_cli("add", str(bad))[0] == 0
    assert run_cli("add", str(good))[0] == 0

    # 坏项目 → red，退出码 1
    code, out, _ = run_cli("check", "--project", "pixel-quest", "--json")
    bad_report = json.loads(out)
    assert code == 1
    assert bad_report["status"] == "red"
    assert bad_report["summary"]["block"] == 3
    assert {f["rule_id"] for f in bad_report["findings"] if f["severity"] == "block"} == {
        "art.naming.snake_case",
        "art.refs.exist",
        "common.no_debug_leftover",
    }

    # 好项目 → green，退出码 0
    code, out, _ = run_cli("check", "--project", "tiny-farm", "--json")
    good_report = json.loads(out)
    assert code == 0
    assert good_report["status"] == "green"
    assert good_report["summary"] == {"block": 0, "warn": 0, "review": 0, "pass": 8, "waived": 0, "baselined": 0, "error": 0}

    # state/report 按项目隔离
    bad_state = home / "projects" / "pixel-quest" / "state.json"
    good_state = home / "projects" / "tiny-farm" / "state.json"
    assert bad_state.read_text() != good_state.read_text()
    assert json.loads(bad_state.read_text())["project"] == "pixel-quest"
    assert json.loads(good_state.read_text())["project"] == "tiny-farm"
    assert len(list((home / "projects" / "pixel-quest" / "reports").glob("*.json"))) == 1
    assert len(list((home / "projects" / "tiny-farm" / "reports").glob("*.json"))) == 1
    assert bad_report["manifest_hash"] != good_report["manifest_hash"]

    # 修改好项目后重跑，不影响坏项目的 state 与 stamp
    before_bad_state = bad_state.read_text()
    (good / "docs" / "PRD.md").write_text("# changed\n", encoding="utf-8")
    assert run_cli("check", "--project", "tiny-farm")[0] == 0
    assert bad_state.read_text() == before_bad_state
    assert (home / "projects" / "tiny-farm" / "stamp.json").exists()
    assert not (home / "projects" / "pixel-quest" / "stamp.json").exists()  # 坏项目从未通过

    # --rulepacks 覆盖：只挂通用反模式包时，坏项目的违规数减少
    code, out, _ = run_cli(
        "check", "--project", "pixel-quest", "--rulepacks", "common.anti-patterns", "--json"
    )
    override = json.loads(out)
    assert override["rulepacks"] == [{"id": "common.anti-patterns", "version": "1.0.0"}]
    assert override["summary"]["block"] == 1
    assert {f["rule_id"] for f in override["findings"]} <= {
        "common.no_debug_leftover",
        "common.no_hardcoded_secret",
        "common.todo_owner",
        "common.prd.exists",
    }


def test_check_and_gate_default_project_from_cwd(run_cli, tmp_path, monkeypatch, examples_dir):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    game = tmp_path / "cwd-game"
    (game / "docs").mkdir(parents=True)
    (game / "docs" / "PRD.md").write_text("# ok\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "common.anti-patterns")[0] == 0

    monkeypatch.chdir(game)
    code, out, _ = run_cli("check", "--json")
    assert code == 0
    assert json.loads(out)["project"] == "cwd-game"
    assert json.loads(out)["status"] == "green"
    code, out, _ = run_cli("gate")
    assert code == 0
    assert "cwd-game" in out


def test_init_defaults_to_cwd(run_cli, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, out, _ = run_cli("init")
    assert code == 0
    cfg = json.loads((tmp_path / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg["schema"] == "project/v0"
    assert cfg["rulepacks"] == []
