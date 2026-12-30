"""Methodology import: parse someone else's methodology → template → manage its programs."""

import json
import shutil
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- skill directory (docs/methodology)


def test_import_docs_methodology_skill_turns_into_template(run_cli, home, examples_dir):
    src = ROOT / "docs" / "methodology"
    code, out, err = run_cli("methodology", "import", str(src))
    assert code == 0, err
    assert "已导入方法论 game-engineering-methodology@2.0.0" in out
    assert "门禁 26 条" in out and "红线 10 条" in out and "程序 1 个" in out

    index = json.loads((home / "methodologies" / "index.json").read_text(encoding="utf-8"))
    m = index["methodologies"]["game-engineering-methodology"]
    assert m["source_kind"] == "manifest"
    assert m["version"] == "2.0.0"
    assert m["gate_count"] == 26 and m["redline_count"] == 10 and m["program_count"] == 1
    assert m["rulepacks"] == ["game-engineering-methodology.gates"]

    # 模板落盘：methodology.json + CHECKLIST.md + source/
    store = home / "methodologies" / "game-engineering-methodology@2.0.0"
    assert (store / "methodology.json").is_file()
    checklist = (store / "CHECKLIST.md").read_text(encoding="utf-8")
    assert "G-ARCH-1" in checklist and "红线" in checklist and "governance-gates.mjs" in checklist
    assert (store / "source" / "SKILL.md").is_file()
    assert (store / "source" / "scripts" / "governance-gates.template.mjs").is_file()
    assert (store / "source" / "methodology.json").is_file()
    assert (store / "source" / "references" / "pitfall-playbook.md").is_file()
    assert (store / "source" / "scripts" / "playability-bfs.template.mjs").is_file()

    code, out, _ = run_cli("methodology", "show", "game-engineering-methodology", "--json")
    shown = json.loads(out)
    data = shown["methodology"]
    gates = {g["id"]: g for g in data["gates"]}
    assert len(gates) == 26
    assert gates["G-ARCH-1"]["type"] == "Block"
    assert "越界" in gates["G-ARCH-1"]["fix"]
    assert gates["G-DOC"]["type"] == "Audit"
    assert gates["G-REDLINE"]["type"] == "Redline"
    redlines = {r["id"]: r for r in data["redlines"]}
    assert len(redlines) == 10 and "硬通货" in redlines["R1"]["text"]
    assert "造假" in redlines["R9"]["text"]
    assert "重画" in redlines["R10"]["text"]
    assert "PLAYABLE" in "".join(gates) and "AUDIO-QA" in "".join(gates) and "REPLAY" in "".join(gates)
    assert "密钥" in redlines["R6"]["text"]
    prog = data["programs"][0]
    assert prog["name"] == "governance-gates"
    assert prog["source"] == "scripts/governance-gates.template.mjs"
    assert prog["install_to"] == "scripts/governance-gates.mjs"
    assert prog["run"] == ["node", "scripts/governance-gates.mjs"]
    assert prog["allow"] == {"bin": "node", "args_prefix": ["scripts/governance-gates.mjs"]}
    assert any(d["path"] == "SKILL.md" for d in data["docs"])
    assert any(d["path"] == "references/pitfall-playbook.md" for d in data["docs"])

    # 生成的模板规则包：verified，含 接入(exists) + 执行(command) 两条规则
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    gen = packs["game-engineering-methodology.gates"]
    assert gen["verified"] is True
    manifest = json.loads(
        (home / "rulepacks" / gen["dir"] / "rulepack.json").read_text(encoding="utf-8")
    )
    rules = {r["id"]: r for r in manifest["rules"]}
    installed = rules["game-engineering-methodology.gates.program.governance_gates.installed"]
    assert installed["kind"] == "builtin" and installed["severity"] == "block"
    assert installed["check"] == {"type": "exists", "paths": ["scripts/governance-gates.mjs"]}
    run_rule = rules["game-engineering-methodology.gates.program.governance_gates.run"]
    assert run_rule["kind"] == "command" and run_rule["severity"] == "block"
    assert run_rule["check"]["cmd"] == ["node", "scripts/governance-gates.mjs"]
    assert run_rule["check"]["parse"] == "exit_code"

    # 重复导入幂等：仍只有一条记录、一个存储目录
    code, out, _ = run_cli("methodology", "import", str(src))
    assert code == 0
    dirs = [p.name for p in (home / "methodologies").iterdir() if p.is_dir()]
    assert dirs == ["game-engineering-methodology@2.0.0"]


# ---------------------------------------------------------------- manifest methodology: program management


def test_apply_manages_foreign_program_and_check_blocks_passes(run_cli, home, tmp_path, examples_dir):
    src = examples_dir / "methodologies" / "export-kit"
    code, out, err = run_cli("methodology", "import", str(src))
    assert code == 0, err
    assert "enabled" not in err
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    assert packs["export-kit.gates"]["verified"] is True

    game = tmp_path / "game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "shot.png").write_bytes(b"png")
    (game / "export" / "temp.tmp").write_text("leftover", encoding="utf-8")

    code, out, _ = run_cli("methodology", "apply", "export-kit", "--project", str(game), "--json")
    assert code == 0
    actions = json.loads(out)
    assert actions["programs"] == [{"name": "check_export", "install_to": "scripts/check_export.py", "status": "copied"}]
    assert actions["mounted"] == ["export-kit.gates"]
    assert actions["allowed"] == [{"bin": "python3", "args_prefix": ["scripts/check_export.py"]}]
    assert actions["checklist"]["status"] == "copied"

    # 程序脚本与配置写入了项目（模板内容原样拷贝）
    script = game / "scripts" / "check_export.py"
    assert script.is_file()
    assert "G-EXP-1" in script.read_text(encoding="utf-8")
    cfg = json.loads((game / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg["rulepacks"] == ["export-kit.gates"]
    assert {"bin": "python3", "args_prefix": ["scripts/check_export.py"]} in cfg["commands"]["allow"]
    assert (game / "docs" / "supervision" / "export-kit-CHECKLIST.md").is_file()

    # 再次 apply：幂等、不覆盖、不重复配置
    code, out, _ = run_cli("methodology", "apply", "export-kit", "--project", str(game), "--json")
    actions2 = json.loads(out)
    assert actions2["programs"][0]["status"] == "exists"
    assert actions2["mounted"] == [] and actions2["allowed"] == []
    assert actions2["checklist"]["status"] == "exists"
    cfg2 = json.loads((game / ".supervision" / "project.json").read_text(encoding="utf-8"))
    assert cfg2["rulepacks"] == ["export-kit.gates"]
    assert len(cfg2["commands"]["allow"]) == 1

    # 登记 + 检查：项目里的临时文件被人家的程序拦下（block，带程序输出）
    assert run_cli("add", str(game), "--id", "kit-game")[0] == 0
    code, out, _ = run_cli("check", "--project", "kit-game", "--json")
    report = json.loads(out)
    assert code == 1
    assert report["status"] == "red"
    assert report["summary"]["block"] == 1 and report["summary"]["pass"] == 1
    finding = report["findings"][0]
    assert finding["rule_id"] == "export-kit.gates.program.check_export.run"
    assert finding["severity"] == "block" and finding["status"] == "fail"
    assert "临时文件未清理" in finding["message"]
    assert "1 项阻断" in finding["message"]
    assert "python3 scripts/check_export.py" in finding["fix"]
    assert "export-kit.gates.program.check_export.installed" not in {f["rule_id"] for f in report["findings"]}

    # gate 同步拒绝
    assert run_cli("gate", "--project", "kit-game", "--stage", "export")[0] == 1

    # 清理临时文件 → 程序通过 → 全绿 → gate 通过
    (game / "export" / "temp.tmp").unlink()
    code, out, _ = run_cli("check", "--project", "kit-game", "--json")
    report = json.loads(out)
    assert code == 0 and report["status"] == "green"
    assert report["summary"]["pass"] == 2
    assert run_cli("gate", "--project", "kit-game", "--stage", "export")[0] == 0


def test_check_without_apply_blocks_on_missing_program(run_cli, tmp_path, examples_dir):
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "raw-game"
    (game / "export").mkdir(parents=True)
    (game / "export" / "shot.png").write_bytes(b"x")
    assert run_cli("add", str(game), "--rulepacks", "export-kit.gates")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    installed = by_rule["export-kit.gates.program.check_export.installed"]
    assert installed["status"] == "fail" and installed["severity"] == "block"
    assert "尚未接入项目" in installed["message"]
    assert "methodology apply export-kit" in installed["fix"]
    run_f = by_rule["export-kit.gates.program.check_export.run"]
    assert run_f["status"] == "error" and "白名单" in run_f["message"]


def test_apply_via_registered_id_and_errors(run_cli, tmp_path, examples_dir):
    assert run_cli("methodology", "import", str(examples_dir / "methodologies" / "export-kit"))[0] == 0
    game = tmp_path / "reg-game"
    game.mkdir()
    assert run_cli("add", str(game), "--id", "reg-game")[0] == 0
    code, out, _ = run_cli("methodology", "apply", "export-kit", "--project", "reg-game")
    assert code == 0
    assert "下一步：supervision check --project reg-game" in out

    code, out, err = run_cli("methodology", "apply", "export-kit", "--project", str(tmp_path / "nope"))
    assert code == 2
    code, out, err = run_cli("methodology", "apply", "ghost-method", "--project", str(game))
    assert code == 2 and "未导入" in err


# ---------------------------------------------------------------- plain markdown + llm review


def test_markdown_methodology_and_llm_review_flag(run_cli, home, tmp_path):
    md = tmp_path / "team-review.md"
    md.write_text(
        "# 团队评审方法论 v1.2\n\n"
        "## 核心规则\n\n- 改动必须写测试\n- 禁止无主待办\n\n"
        "## 门禁\n\n"
        "| 编号 | 名称 | 类型 | 检查方式 / 命令 | 失败怎么改 | 章节 |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| G-REV-1 | 无主待办 | Warn | 正则扫描 TODO | 标注负责人 | §2 |\n"
        "| G-REV-2 | 无测试改动 | Review | 人工评审 | 补测试或写豁免 | §3 |\n",
        encoding="utf-8",
    )
    # 不带 flag：只保存为审计模板，不生成规则包
    code, out, _ = run_cli("methodology", "import", str(md))
    assert code == 0
    assert "已导入方法论 team-review@1.2.0" in out
    index = json.loads((home / "methodologies" / "index.json").read_text(encoding="utf-8"))
    meta = index["methodologies"]["team-review"]
    assert meta["source_kind"] == "markdown"
    assert meta["gate_count"] == 2 and meta["program_count"] == 0
    assert meta["rulepacks"] == []

    # 带 --with-llm-review：生成 advisory 审阅规则包（unverified 可导入；默认 LLM 未配置 → 跳过）
    code, out, _ = run_cli("methodology", "import", str(md), "--with-llm-review")
    assert code == 0
    index = json.loads((home / "methodologies" / "index.json").read_text(encoding="utf-8"))
    meta = index["methodologies"]["team-review"]
    assert meta["rulepacks"] == ["team-review.gates"]
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    assert packs["team-review.gates"]["verified"] is False  # 无 fixtures（llm 规则不参与试跑）
    manifest = json.loads(
        (home / "rulepacks" / packs["team-review.gates"]["dir"] / "rulepack.json").read_text(encoding="utf-8")
    )
    assert len(manifest["rules"]) == 1
    llm_rule = manifest["rules"][0]
    assert llm_rule["kind"] == "llm" and llm_rule["severity"] == "review"
    assert "G-REV-1" in llm_rule["check"]["rubric"]

    game = tmp_path / "note-game"
    (game / "docs").mkdir(parents=True)
    (game / "docs" / "notes.md").write_text("# 随笔\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "team-review.gates")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["findings"] == []
    assert report["skipped"][0]["rule_id"] == "team-review.gates.llm.review"
    assert "LLM 未启用" in report["skipped"][0]["reason"]


# ---------------------------------------------------------------- manifest llm_review + validation errors


def test_manifest_llm_review_and_program_escape_rejected(run_cli, home, tmp_path):
    base = tmp_path / "notes-method"
    base.mkdir()
    good_manifest = {
        "schema": "methodology/v0",
        "id": "notes.method",
        "name": "笔记方法论",
        "version": "2.0.0",
        "gates": [{"id": "G-NOTE-1", "name": "笔记有结论", "type": "Warn"}],
        "llm_review": True,
    }
    (base / "methodology.json").write_text(json.dumps(good_manifest, ensure_ascii=False), encoding="utf-8")
    code, out, _ = run_cli("methodology", "import", str(base))
    assert code == 0
    index = json.loads((home / "methodologies" / "index.json").read_text(encoding="utf-8"))
    assert index["methodologies"]["notes.method"]["rulepacks"] == ["notes.method.gates"]

    # 程序 install_to 逃逸 → 拒绝导入
    evil = tmp_path / "evil-method"
    evil.mkdir()
    (evil / "scripts").mkdir()
    (evil / "scripts" / "x.py").write_text("print('x')\n", encoding="utf-8")
    evil_manifest = {
        "schema": "methodology/v0",
        "id": "evil.mark",
        "name": "Evil",
        "programs": [{"name": "x", "file": "scripts/x.py", "install_to": "../outside.py", "run": ["python3", "../outside.py"]}],
    }
    (evil / "methodology.json").write_text(json.dumps(evil_manifest), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(evil))
    assert code == 2
    assert "逃逸" in err
    assert not (tmp_path / "outside.py").exists()

    # 程序源码不存在 → 拒绝
    bad_src = tmp_path / "bad-src"
    bad_src.mkdir()
    m2 = {"schema": "methodology/v0", "id": "bad.src", "name": "Bad", "programs": [{"name": "x", "file": "scripts/missing.py"}]}
    (bad_src / "methodology.json").write_text(json.dumps(m2), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(bad_src))
    assert code == 2 and "不存在" in err

    # schema 校验带字段路径
    bad_manifest = tmp_path / "bad-manifest"
    bad_manifest.mkdir()
    (bad_manifest / "methodology.json").write_text(
        json.dumps({"schema": "methodology/v9", "id": "Bad ID", "name": "", "gates": [{"id": "NOPE"}]}),
        encoding="utf-8",
    )
    code, out, err = run_cli("methodology", "import", str(bad_manifest))
    assert code == 2
    for field in ("schema:", "id:", "name:", "gates[0].id:"):
        assert field in err, err


# ---------------------------------------------------------------- zip / list / remove


def test_zip_import_list_and_remove_uninstalls_packs(run_cli, home, tmp_path, examples_dir):
    src = examples_dir / "methodologies" / "export-kit"
    z = tmp_path / "export-kit.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(src).as_posix())
    code, out, err = run_cli("methodology", "import", str(z))
    assert code == 0, err

    code, out, _ = run_cli("methodology", "list", "--json")
    rows = json.loads(out)["methodologies"]
    assert [r["id"] for r in rows] == ["export-kit"]
    assert rows[0]["rulepacks"] == ["export-kit.gates"]
    code, out, _ = run_cli("methodology", "list")
    assert "export-kit" in out and "export-kit.gates" in out

    # remove：默认同时卸载其规则包
    code, out, _ = run_cli("methodology", "remove", "export-kit", "--json")
    removed = json.loads(out)
    assert removed["ok"] is True
    assert removed["removed_rulepacks"] == ["export-kit.gates"]
    assert not (home / "methodologies" / "export-kit@1.0.0").exists()
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    assert "export-kit.gates" not in packs

    # --keep-rulepacks 保留规则包
    assert run_cli("methodology", "import", str(src))[0] == 0
    code, out, _ = run_cli("methodology", "remove", "export-kit", "--keep-rulepacks", "--json")
    assert json.loads(out)["removed_rulepacks"] == []
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    assert "export-kit.gates" in packs

    code, out, err = run_cli("methodology", "remove", "ghost-method")
    assert code == 2 and "未导入" in err


def test_import_bad_sources(run_cli, tmp_path):
    code, out, err = run_cli("methodology", "import", str(tmp_path / "missing"))
    assert code == 2 and "不存在" in err
    empty = tmp_path / "empty-dir"
    empty.mkdir()
    code, out, err = run_cli("methodology", "import", str(empty))
    assert code == 2 and "未发现方法论内容" in err
