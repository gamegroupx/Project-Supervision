"""P1-3: incremental engine cache + watch daemon (in-process and subprocess)."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from supervision.config import load_project_config, load_registry
from supervision.engine import PackMeta, run_check
from supervision.watcher import watch_loop

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- incremental engine


def _two_rule_pack():
    data = {
        "schema": "rulepack/v0",
        "id": "t.pack",
        "name": "T",
        "version": "1.0.0",
        "targets": ["code", "art"],
        "rules": [
            {
                "id": "t.ts_no_debug",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "message": "不许 console.log",
                "fix": "删掉",
            },
            {
                "id": "t.art_naming",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["assets/**/*.png"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
                "message": "命名 snake_case",
                "fix": "重命名",
            },
        ],
    }
    return PackMeta(id="t.pack", version="1.0.0", verified=True, data=data)


def _make_game(tmp_path, name="game"):
    root = tmp_path / name
    (root / "src").mkdir(parents=True)
    (root / "assets").mkdir(parents=True)
    (root / "src" / "app.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    (root / "assets" / "hero.png").write_bytes(b"png-ish")
    return root


def test_incremental_reuses_unaffected_rules_and_reruns_changed(home, tmp_path):
    root = _make_game(tmp_path)
    config = load_project_config(root)
    pack = _two_rule_pack()

    o1 = run_check(home, "tproj", root, config, [pack])
    assert o1.stats["rules_executed"] == 2 and o1.stats["rules_reused"] == 0
    assert o1.report["summary"]["pass"] == 2

    # 无变更 → 全部复用
    o2 = run_check(home, "tproj", root, config, [pack], previous=o1.cache)
    assert o2.stats["rules_executed"] == 0 and o2.stats["rules_reused"] == 2
    assert o2.report["summary"]["pass"] == 2

    # 只改 assets：naming 重跑，ts 规则复用
    (root / "assets" / "BadName.png").write_bytes(b"x")
    o3 = run_check(home, "tproj", root, config, [pack], previous=o2.cache)
    assert o3.stats["rules_executed"] == 1 and o3.stats["rules_reused"] == 1
    assert [f["rule_id"] for f in o3.report["findings"]] == ["t.art_naming"]
    assert o3.exit_code == 1

    # 再改 src：另一条重跑（assets 的 sig 未变 → 复用）
    (root / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
    o4 = run_check(home, "tproj", root, config, [pack], previous=o3.cache)
    assert o4.stats["rules_executed"] == 1 and o4.stats["rules_reused"] == 1
    assert {f["rule_id"] for f in o4.report["findings"]} == {"t.ts_no_debug", "t.art_naming"}

    # 无变更再跑：全部复用且结果一致
    o5 = run_check(home, "tproj", root, config, [pack], previous=o4.cache)
    assert o5.stats["rules_executed"] == 0 and o5.stats["rules_reused"] == 2
    assert o5.report["findings"] == o4.report["findings"]


def test_incremental_paths_only_rule_reused_when_paths_unchanged(home, tmp_path):
    root = _make_game(tmp_path)
    (root / "docs").mkdir()
    (root / "docs" / "PRD.md").write_text("# prd\n", encoding="utf-8")
    data = {
        "schema": "rulepack/v0",
        "id": "p.pack",
        "name": "P",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {"id": "p.exists", "severity": "warn", "kind": "builtin", "check": {"type": "exists", "paths": ["docs/PRD.md"]}},
            {
                "id": "p.assets",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["assets/**/*.png"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
            },
        ],
    }
    pack = PackMeta(id="p.pack", version="1.0.0", verified=True, data=data)
    config = load_project_config(root)
    o1 = run_check(home, "p", root, config, [pack])
    assert o1.stats["rules_executed"] == 2

    # 只改已有文件内容（路径集不变）：exists 复用，naming 因内容 sha 变化重跑
    (root / "assets" / "hero.png").write_bytes(b"changed content")
    o2 = run_check(home, "p", root, config, [pack], previous=o1.cache)
    assert o2.stats["rules_executed"] == 1 and o2.stats["rules_reused"] == 1
    # 新增文件（路径集变化）→ exists 也重跑
    (root / "docs" / "NEW.md").write_text("x", encoding="utf-8")
    o3 = run_check(home, "p", root, config, [pack], previous=o2.cache)
    assert o3.stats["rules_executed"] == 1  # exists 重跑；naming 复用


def test_command_rule_reruns_on_any_change(home, tmp_path):
    root = _make_game(tmp_path)
    data = {
        "schema": "rulepack/v0",
        "id": "c.pack",
        "name": "C",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "c.cmd",
                "severity": "warn",
                "kind": "command",
                "check": {"cmd": [sys.executable, "-c", "print('ok')"], "parse": "exit_code"},
            }
        ],
    }
    pack = PackMeta(id="c.pack", version="1.0.0", verified=True, data=data)
    from supervision.config import ProjectConfig

    config = ProjectConfig(commands_allow=[{"bin": os.path.basename(sys.executable), "args_prefix": ["-c"]}])
    o1 = run_check(home, "c", root, config, [pack])
    assert o1.stats["rules_executed"] == 1 and o1.report["findings"] == []
    o2 = run_check(home, "c", root, config, [pack], previous=o1.cache)
    assert o2.stats["rules_reused"] == 1
    (root / "docs").mkdir()
    (root / "docs" / "x.md").write_text("change", encoding="utf-8")
    o3 = run_check(home, "c", root, config, [pack], previous=o2.cache)
    assert o3.stats["rules_executed"] == 1  # command 依赖整份快照，任意变更都重跑


# ---------------------------------------------------------------- watch loop (in-process)


def _wait_until(predicate, timeout=6.0, step=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


def _setup_watch_project(run_cli, tmp_path, name="game"):
    pack_dir = tmp_path / "watch-pack"
    pack_dir.mkdir(exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "w.pack",
        "name": "W",
        "version": "1.0.0",
        "targets": ["code", "art"],
        "rules": [
            {
                "id": "w.no_debug",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
                "message": "不许 console.log",
                "fix": "删掉",
            },
            {
                "id": "w.art_naming",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["assets/**/*.png"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
                "message": "命名 snake_case",
                "fix": "重命名",
            },
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    (pack_dir / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, content in (
        ("fixtures/good/src/ok.ts", "ok\n"),
        ("fixtures/bad/src/bad.ts", "console.log(1);\n"),
    ):
        p = pack_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    assert run_cli("rulepack", "import", str(pack_dir))[0] == 0
    game = _make_game(tmp_path, name=name)
    assert run_cli("add", str(game), "--rulepacks", "w.pack")[0] == 0
    return game


def _report_count(home, project_id):
    return len(list((home / "projects" / project_id / "reports").glob("*.json")))


def test_watch_loop_incremental_and_multi_project(run_cli, home, tmp_path):
    game1 = _setup_watch_project(run_cli, tmp_path, name="game-one")
    game2 = tmp_path / "game-two"
    (game2 / "src").mkdir(parents=True)
    (game2 / "assets").mkdir()
    (game2 / "src" / "app.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    (game2 / "assets" / "hero.png").write_bytes(b"x")
    assert run_cli("add", str(game2), "--rulepacks", "w.pack")[0] == 0

    entries = load_registry(home)["projects"]
    assert [e["id"] for e in entries] == ["game-one", "game-two"]

    lines = []
    stop = threading.Event()
    t = threading.Thread(
        target=watch_loop,
        args=(home, entries),
        kwargs=dict(interval=0.1, debounce=0.15, notify_enabled=False, out=lines.append, stop_event=stop),
        daemon=True,
    )
    t.start()
    try:
        assert _wait_until(lambda: _report_count(home, "game-one") == 1 and _report_count(home, "game-two") == 1)
        assert any("初始检查完成" in ln and "执行 2 条规则，复用 0 条" in ln for ln in lines)

        # 只改 game-one → 只有 game-one 更新
        (game1 / "src" / "app.ts").write_text("console.log(1);\n", encoding="utf-8")
        assert _wait_until(lambda: _report_count(home, "game-one") == 2, timeout=5)
        time.sleep(0.3)
        assert _report_count(home, "game-two") == 1  # 未受影响项目不重算

        state = json.loads((home / "projects" / "game-one" / "state.json").read_text(encoding="utf-8"))
        report = json.loads((home / "projects" / "game-one" / state["last_report"]).read_text(encoding="utf-8"))
        assert report["status"] == "red"
        assert [f["rule_id"] for f in report["findings"]] == ["w.no_debug"]
        # 未改文件的规则复用：执行 1 / 复用 1
        assert any("执行 1 条规则，复用 1 条" in ln for ln in lines), lines
        assert any("状态变化：green 变为 red" in ln for ln in lines), lines
    finally:
        stop.set()
        t.join(timeout=3)
    assert not t.is_alive()


def test_watch_cli_usage_errors(run_cli, tmp_path):
    code, out, err = run_cli("watch", "--all")
    assert code == 2 and "没有已登记项目" in err
    stray = tmp_path / "stray"
    stray.mkdir()
    code, out, err = run_cli("watch", "--project", str(stray))
    assert code == 2


# ---------------------------------------------------------------- subprocess CLI test


def _example_setup(run_cli, tmp_path, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0


def test_watch_cli_subprocess_updates_report_and_logs_reuse(home, tmp_path, examples_dir, run_cli):
    _example_setup(run_cli, tmp_path, examples_dir)
    game = tmp_path / "quest"
    (game / "assets").mkdir(parents=True)
    (game / "src").mkdir()
    (game / "docs").mkdir()
    # 干净项目：初始 green
    (game / "assets" / "item_sword.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
    )
    # 用 examples 里合法的 png 以确保通过（直接复用 tiny-farm 素材）
    (game / "assets" / "item_sword.png").write_bytes(
        (examples_dir / "games" / "tiny-farm" / "assets" / "crop_carrot.png").read_bytes()
    )
    (game / "src" / "main.ts").write_text(
        'declare function loadAsset(k: string): void;\nloadAsset("item_sword");\n', encoding="utf-8"
    )
    (game / "docs" / "PRD.md").write_text("# Quest\n## 验收清单\n- [x] ok\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "art.pixel-basics,common.anti-patterns")[0] == 0

    env = dict(os.environ)
    env["SUPERVISION_HOME"] = str(Path(os.environ["SUPERVISION_HOME"]))
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "supervision", "watch", "--project", str(game),
            "--interval", "0.15", "--debounce", "0.2", "--no-notify",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        def _last_report_rel(pid):
            try:
                return json.loads((home / "projects" / pid / "state.json").read_text(encoding="utf-8")).get("last_report")
            except (OSError, json.JSONDecodeError):
                return None

        assert _wait_until(lambda: _report_count(home, "quest") == 1, timeout=8), "初始报告未生成"
        assert _wait_until(lambda: _last_report_rel("quest") is not None, timeout=5), "初始 state 未写入"
        initial_last = _last_report_rel("quest")
        # 引入违规：console.log
        (game / "src" / "main.ts").write_text(
            'declare function loadAsset(k: string): void;\nloadAsset("item_sword");\nconsole.log("x");\n',
            encoding="utf-8",
        )
        assert _wait_until(lambda: _last_report_rel("quest") not in (None, initial_last), timeout=5), "变更后 ≤5s 未出报告"
        state = json.loads((home / "projects" / "quest" / "state.json").read_text(encoding="utf-8"))
        report = json.loads((home / "projects" / "quest" / state["last_report"]).read_text(encoding="utf-8"))
        assert report["status"] == "red"
        assert any(f["rule_id"] == "common.no_debug_leftover" for f in report["findings"])
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
    assert "watch 已启动" in out
    assert "初始检查完成" in out
    assert "检测到变更，增量检查完成" in out
    assert "复用" in out
    # 第二次检查只重跑受影响规则（8 条中：asset_refs + 3 条代码正则重跑；3 条 PNG 规则 + exists 复用）
    assert any("执行 4 条规则，复用 4 条" in line for line in out.splitlines()), out


@pytest.mark.slow
def test_watch_default_timing_within_5s(home, tmp_path, examples_dir, run_cli):
    """Acceptance §10-4: with default interval=2s / debounce=2s, a change lands within 5s."""
    _example_setup(run_cli, tmp_path, examples_dir)
    game = tmp_path / "farm"
    (game / "assets").mkdir(parents=True)
    (game / "src").mkdir()
    (game / "docs").mkdir()
    (game / "assets" / "crop_carrot.png").write_bytes(
        (examples_dir / "games" / "tiny-farm" / "assets" / "crop_carrot.png").read_bytes()
    )
    (game / "src" / "main.ts").write_text(
        'declare function loadAsset(k: string): void;\nloadAsset("crop_carrot");\n', encoding="utf-8"
    )
    (game / "docs" / "PRD.md").write_text("# Farm\n## 验收清单\n- [x] ok\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "art.pixel-basics,common.anti-patterns")[0] == 0

    proc = subprocess.Popen(
        [sys.executable, "-m", "supervision", "watch", "--project", str(game), "--no-notify"],
        cwd=str(ROOT),
        env=dict(os.environ),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        assert _wait_until(lambda: _report_count(home, "farm") == 1, timeout=10), "初始报告未生成"
        t0 = time.monotonic()
        (game / "src" / "main.ts").write_text(
            'declare function loadAsset(k: string): void;\nloadAsset("crop_carrot");\nconsole.log("x");\n',
            encoding="utf-8",
        )
        ok = _wait_until(lambda: _report_count(home, "farm") == 2, timeout=6.0, step=0.05)
        elapsed = time.monotonic() - t0
        assert ok, "默认参数下 6s 内未更新报告"
        assert elapsed <= 5.0, f"变更到报告更新耗时 {elapsed:.2f}s > 5s"
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
