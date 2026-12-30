"""P1-1 command rules and P1-2 script rules."""

import json
import os
import sys

PY = sys.executable
PY_BIN = os.path.basename(PY)


def _base_manifest(pack_id, extra_rules, fixtures=True):
    manifest = {
        "schema": "rulepack/v0",
        "id": pack_id,
        "name": pack_id,
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": f"{pack_id}.marker_name",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.marker"]},
                "check": {"type": "naming", "pattern": "^[a-z0-9_]+$"},
            },
            *extra_rules,
        ],
    }
    files = {}
    if fixtures:
        manifest["fixtures"] = {"good": ["fixtures/good"], "bad": ["fixtures/bad"]}
        files = {"fixtures/good/a.marker": "x\n", "fixtures/bad/BAD.marker": "x\n"}
    return manifest, files


def _write_pack(tmp_path, pack_id, manifest, files, name="pack"):
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


def _game(tmp_path, files=None, project_json=None, name="game"):
    game = tmp_path / name
    for rel, content in (files or {"src/a.txt": "hello\n"}).items():
        p = game / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if project_json is not None:
        (game / ".supervision").mkdir(parents=True, exist_ok=True)
        (game / ".supervision" / "project.json").write_text(
            json.dumps(project_json, ensure_ascii=False), encoding="utf-8"
        )
    return game


def _allow(prefix, bin_name=PY_BIN):
    return [{"bin": bin_name, "args_prefix": prefix}]


def _cmd_rule(check, rule_id="cmd.test", severity="block"):
    return {
        "id": rule_id,
        "severity": severity,
        "kind": "command",
        "check": check,
        "message": "包内命令门禁",
        "fix": "按命令输出修复后重跑",
    }


def _install_and_check(run_cli, tmp_path, pack, game, extra_check_args=(), import_args=(), project_json=None):
    code, out, err = run_cli("rulepack", "import", str(pack), *import_args)
    assert code == 0, err
    (game / ".supervision").mkdir(parents=True, exist_ok=True)
    if project_json is not None:
        (game / ".supervision" / "project.json").write_text(json.dumps(project_json), encoding="utf-8")
    assert run_cli("add", str(game))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json", *extra_check_args)
    return code, json.loads(out)


# ---------------------------------------------------------------- P1-1 command


def test_command_exit_code_pass_and_fail(run_cli, tmp_path):
    allow = {"allow": _allow(["-c"])}
    manifest, files = _base_manifest(
        "cmd.ok",
        [_cmd_rule({"cmd": [PY, "-c", "print('gates ok')"], "parse": "exit_code", "timeout_sec": 10})],
    )
    pack = _write_pack(tmp_path, "cmd.ok", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(run_cli, tmp_path, pack, game, project_json={"schema": "project/v0", "rulepacks": ["cmd.ok"], "commands": allow})
    assert code == 0
    assert report["findings"] == []
    assert report["summary"]["pass"] == 2

    # 失败：exit 1 → block finding，message 带退出码与 stderr 尾部
    manifest["rules"][1] = _cmd_rule(
        {"cmd": [PY, "-c", "import sys; sys.stderr.write('gate exploded'); sys.exit(3)"], "parse": "exit_code"}
    )
    pack2 = _write_pack(tmp_path, "cmd.ok", manifest, files, name="pack2")
    assert run_cli("rulepack", "import", str(pack2))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    finding = [f for f in report["findings"] if f["rule_id"] == "cmd.test"][0]
    assert finding["severity"] == "block" and finding["status"] == "fail"
    assert "退出码 3" in finding["message"]
    assert "gate exploded" in finding["message"]
    assert finding["fix"] == "按命令输出修复后重跑"


def test_command_expect_exit(run_cli, tmp_path):
    manifest, files = _base_manifest(
        "cmd.expect",
        [_cmd_rule({"cmd": [PY, "-c", "import sys; sys.exit(2)"], "expect_exit": 2, "parse": "exit_code"})],
    )
    pack = _write_pack(tmp_path, "cmd.expect", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.expect"], "commands": {"allow": _allow(["-c"])}},
    )
    assert code == 0
    assert report["findings"] == []


def test_command_not_whitelisted_or_prefix_mismatch_is_error_without_execution(run_cli, tmp_path):
    marker = tmp_path / "ran.txt"
    cmd = [PY, "-c", f"open({str(marker)!r},'w').write('x')"]
    manifest, files = _base_manifest("cmd.blocked", [_cmd_rule({"cmd": cmd})])
    pack = _write_pack(tmp_path, "cmd.blocked", manifest, files)
    game = _game(tmp_path)

    # 空白名单
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game, project_json={"schema": "project/v0", "rulepacks": ["cmd.blocked"]}
    )
    finding = report["findings"][0]
    assert finding["status"] == "error" and "白名单" in finding["message"]
    assert code == 0 and not marker.exists()

    # args 前缀不匹配（允 -m，规则用 -c）
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    (game / ".supervision" / "project.json").write_text(
        json.dumps({"schema": "project/v0", "rulepacks": ["cmd.blocked"], "commands": {"allow": _allow(["-m"])}}),
        encoding="utf-8",
    )
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert report["findings"][0]["status"] == "error"
    assert not marker.exists()

    # bin 不匹配
    (game / ".supervision" / "project.json").write_text(
        json.dumps({"schema": "project/v0", "rulepacks": ["cmd.blocked"], "commands": {"allow": _allow(["-c"], bin_name="not-a-real-bin")}}),
        encoding="utf-8",
    )
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert json.loads(out)["findings"][0]["status"] == "error"
    assert not marker.exists()


def test_command_timeout_killed(run_cli, tmp_path):
    manifest, files = _base_manifest(
        "cmd.slow",
        [_cmd_rule({"cmd": [PY, "-c", "import time; time.sleep(10)"], "timeout_sec": 0.4})],
    )
    pack = _write_pack(tmp_path, "cmd.slow", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.slow"], "commands": {"allow": _allow(["-c"])}},
    )
    finding = report["findings"][0]
    assert finding["status"] == "error"
    assert "超时" in finding["message"]


def test_command_parse_json_merges_findings(run_cli, tmp_path):
    payload = {
        "findings": [
            {"file": "src/a.txt", "line": 1, "message": "外部规则命中", "fix": "改掉它"},
            {"message": "无文件位置的命中"},
        ]
    }
    script = f"import json; print(json.dumps({payload!r}))"
    manifest, files = _base_manifest("cmd.json", [_cmd_rule({"cmd": [PY, "-c", script], "parse": "json"})])
    pack = _write_pack(tmp_path, "cmd.json", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.json"], "commands": {"allow": _allow(["-c"])}},
    )
    assert code == 1
    found = [f for f in report["findings"] if f["rule_id"] == "cmd.test"]
    assert len(found) == 2
    assert found[0]["file"] == "src/a.txt" and found[0]["line"] == 1
    assert found[0]["message"] == "外部规则命中" and found[0]["fix"] == "改掉它"
    assert found[0]["severity"] == "block" and found[0]["rulepack"] == "cmd.json"
    assert found[1]["file"] is None


def test_command_parse_json_pass_empty_and_bad_output(run_cli, tmp_path):
    allow = {"allow": _allow(["-c"])}
    manifest, files = _base_manifest(
        "cmd.json2", [_cmd_rule({"cmd": [PY, "-c", "print('{\"findings\": []}')"], "parse": "json"})]
    )
    pack = _write_pack(tmp_path, "cmd.json2", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.json2"], "commands": allow},
    )
    assert code == 0 and report["findings"] == []

    manifest["rules"][1] = _cmd_rule({"cmd": [PY, "-c", "print('not json at all')"], "parse": "json"})
    pack2 = _write_pack(tmp_path, "cmd.json2", manifest, files, name="pack2")
    assert run_cli("rulepack", "import", str(pack2))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    finding = [f for f in report["findings"] if f["rule_id"] == "cmd.test"][0]
    assert finding["status"] == "error" and "输出解析失败" in finding["message"]


def test_command_parse_json_file(run_cli, tmp_path):
    script = (
        "import json, pathlib; p = pathlib.Path('reports'); p.mkdir(exist_ok=True); "
        "p.joinpath('supervision.json').write_text(json.dumps({'findings': [{'message': '文件清单不一致', 'file': 'data/x.json'}]}))"
    )
    manifest, files = _base_manifest(
        "cmd.file",
        [_cmd_rule({"cmd": [PY, "-c", script], "parse": "json_file", "json_file": "reports/supervision.json"})],
    )
    pack = _write_pack(tmp_path, "cmd.file", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.file"], "commands": {"allow": _allow(["-c"])}},
    )
    found = [f for f in report["findings"] if f["rule_id"] == "cmd.test"]
    assert len(found) == 1
    assert found[0]["file"] == "data/x.json" and found[0]["message"] == "文件清单不一致"

    # json_file 不存在 → error
    manifest["rules"][1] = _cmd_rule(
        {"cmd": [PY, "-c", "print('ok')"], "parse": "json_file", "json_file": "reports/missing.json"}
    )
    pack2 = _write_pack(tmp_path, "cmd.file", manifest, files, name="pack2")
    assert run_cli("rulepack", "import", str(pack2))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    finding = [f for f in json.loads(out)["findings"] if f["rule_id"] == "cmd.test"][0]
    assert finding["status"] == "error" and "json_file 不存在" in finding["message"]


def test_command_output_truncated_to_2kb(run_cli, tmp_path):
    script = "import sys; sys.stderr.write('E' * 6000); sys.exit(1)"
    manifest, files = _base_manifest("cmd.long", [_cmd_rule({"cmd": [PY, "-c", script]})])
    pack = _write_pack(tmp_path, "cmd.long", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.long"], "commands": {"allow": _allow(["-c"])}},
    )
    finding = report["findings"][0]
    assert finding["status"] == "fail"
    assert len(finding["message"]) < 2300  # 2KB 尾部 + 前缀
    assert finding["message"].endswith("E" * 100)


# ---------------------------------------------------------------- P1-2 script


SCRIPT_FINDING = (
    "import json\n"
    "print(json.dumps({'file': 'src/a.txt', 'line': 1, 'message': 'script 发现问题', 'fix': '修复脚本命中'}))\n"
)


def _script_manifest(pack_id="scr.pack", a_id="scr.pack.script", check=None, severity="block"):
    return _base_manifest(
        pack_id,
        [
            {
                "id": a_id,
                "severity": severity,
                "kind": "script",
                "check": check or {"entry": "scripts/check.py", "timeout_sec": 15},
                "message": "脚本检查",
                "fix": "按脚本输出修复",
            }
        ],
    )


def test_script_untrusted_skipped_trusted_runs(run_cli, tmp_path):
    manifest, files = _script_manifest()
    files["scripts/check.py"] = SCRIPT_FINDING
    pack = _write_pack(tmp_path, "scr.pack", manifest, files)
    game = _game(tmp_path)
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    assert run_cli("add", str(game), "--rulepacks", "scr.pack")[0] == 0

    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["skipped"][0]["rule_id"] == "scr.pack.script"
    assert "未受信任" in report["skipped"][0]["reason"]

    # 导入时 --trust-script → 执行并合并 JSONL 输出
    code, out, _ = run_cli("rulepack", "import", str(pack), "--trust-script")
    assert code == 0
    assert "sha256=" in out  # 导入展示脚本哈希
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 1
    assert report["skipped"] == []
    found = [f for f in report["findings"] if f["rule_id"] == "scr.pack.script"]
    assert len(found) == 1
    assert found[0]["status"] == "fail" and found[0]["severity"] == "block"
    assert found[0]["message"] == "script 发现问题"
    assert found[0]["fix"] == "修复脚本命中"
    assert found[0]["file"] == "src/a.txt" and found[0]["line"] == 1


def test_script_trusted_via_project_config(run_cli, tmp_path):
    manifest, files = _script_manifest()
    files["scripts/check.py"] = SCRIPT_FINDING
    pack = _write_pack(tmp_path, "scr.pack", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["scr.pack"], "trust": {"scripts": True}},
    )
    assert code == 1
    assert report["findings"][0]["rule_id"] == "scr.pack.script"


def test_script_pass_error_timeout_and_escape(run_cli, tmp_path):
    manifest, files = _script_manifest()
    files["scripts/check.py"] = "print('')\n"
    pack = _write_pack(tmp_path, "scr.pack", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(run_cli, tmp_path, pack, game, import_args=("--trust-script",),
                                      project_json={"schema": "project/v0", "rulepacks": ["scr.pack"]})
    assert code == 0 and report["findings"] == [] and report["summary"]["pass"] == 2

    # 非零退出 → error
    manifest, files = _script_manifest()
    files["scripts/check.py"] = "import sys; sys.stderr.write('script boom'); sys.exit(2)\n"
    pack = _write_pack(tmp_path, "scr.pack", manifest, files, name="pack2")
    assert run_cli("rulepack", "import", str(pack), "--trust-script")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    finding = json.loads(out)["findings"][0]
    assert finding["status"] == "error" and "退出码 2" in finding["message"] and "script boom" in finding["message"]

    # 超时 → error
    manifest, files = _script_manifest(check={"entry": "scripts/check.py", "timeout_sec": 0.4})
    files["scripts/check.py"] = "import time; time.sleep(10)\n"
    pack = _write_pack(tmp_path, "scr.pack", manifest, files, name="pack3")
    assert run_cli("rulepack", "import", str(pack), "--trust-script")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    finding = json.loads(out)["findings"][0]
    assert finding["status"] == "error" and "超时" in finding["message"]

    # entry 路径逃逸 → error
    manifest, files = _script_manifest(check={"entry": "../outside.py", "timeout_sec": 5})
    pack = _write_pack(tmp_path, "scr.pack", manifest, files, name="pack4")
    assert run_cli("rulepack", "import", str(pack), "--trust-script")[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    finding = json.loads(out)["findings"][0]
    assert finding["status"] == "error" and "逃逸" in finding["message"]


def test_script_remove_cleans_up(run_cli, home, tmp_path):
    manifest, files = _script_manifest()
    files["scripts/check.py"] = SCRIPT_FINDING
    pack = _write_pack(tmp_path, "scr.pack", manifest, files)
    assert run_cli("rulepack", "import", str(pack), "--trust-script")[0] == 0
    index = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))
    meta = index["packs"]["scr.pack"]
    assert meta["scripts"][0]["entry"] == "scripts/check.py"
    assert len(meta["scripts"][0]["sha256"]) == 64
    install_dir = home / "rulepacks" / "scr.pack@1.0.0"
    assert (install_dir / "scripts" / "check.py").is_file()

    assert run_cli("rulepack", "remove", "scr.pack")[0] == 0
    index = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))
    assert "scr.pack" not in index["packs"]
    assert not install_dir.exists()


def test_command_parse_sarif_external_linter_output(run_cli, tmp_path):
    sarif = {
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "demo-linter"}},
                "results": [
                    {
                        "ruleId": "no-console",
                        "level": "error",
                        "message": {"text": "不要 console.log"},
                        "locations": [{"physicalLocation": {"artifactLocation": {"uri": "src/a.txt"}, "region": {"startLine": 3}}}],
                    },
                    {"ruleId": "note-1", "kind": "informational", "message": {"text": "跳过这条"}},
                    {"ruleId": "supp", "message": {"text": "已抑制"}, "suppressions": [{"kind": "inSource"}]},
                    {"ruleId": "global-rule", "level": "warning", "message": {"text": "没有位置"}},
                ],
            }
        ],
    }
    script = f"import json; print(json.dumps({sarif!r}))"
    manifest, files = _base_manifest("cmd.sarif", [_cmd_rule({"cmd": [PY, "-c", script], "parse": "sarif"})])
    pack = _write_pack(tmp_path, "cmd.sarif", manifest, files)
    game = _game(tmp_path)
    code, report = _install_and_check(
        run_cli, tmp_path, pack, game,
        project_json={"schema": "project/v0", "rulepacks": ["cmd.sarif"], "commands": {"allow": _allow(["-c"])}},
    )
    assert code == 1
    found = [f for f in report["findings"] if f["rule_id"] == "cmd.test"]
    assert len(found) == 2
    assert found[0]["file"] == "src/a.txt" and found[0]["line"] == 3
    assert "[no-console]" in found[0]["message"] and "console.log" in found[0]["message"]
    assert found[1]["file"] is None and "没有位置" in found[1]["message"]

    # 空 results → 通过；非 SARIF 输出 → error finding
    empty = {"version": "2.1.0", "runs": [{"results": []}]}
    manifest["rules"][1] = _cmd_rule({"cmd": [PY, "-c", f"import json; print(json.dumps({empty!r}))"], "parse": "sarif"})
    pack2 = _write_pack(tmp_path, "cmd.sarif", manifest, files, name="pack2")
    assert run_cli("rulepack", "import", str(pack2))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    assert code == 0 and json.loads(out)["findings"] == []

    manifest["rules"][1] = _cmd_rule({"cmd": [PY, "-c", "print('not sarif')"], "parse": "sarif"})
    pack3 = _write_pack(tmp_path, "cmd.sarif", manifest, files, name="pack3")
    assert run_cli("rulepack", "import", str(pack3))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    finding = [f for f in report["findings"] if f["rule_id"] == "cmd.test"][0]
    assert finding["status"] == "error" and "SARIF 输出解析失败" in finding["message"]
