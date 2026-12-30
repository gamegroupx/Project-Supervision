"""方法论模板配套「不限量规则文件」：多份完整 Rulepack 清单 + 规则片段。"""

import json

# ---------------------------------------------------------------- helpers


def _pack_manifest(pack_id, rule_id, pattern):
    return {
        "schema": "rulepack/v0",
        "id": pack_id,
        "name": pack_id,
        "version": "1.0.0",
        "targets": ["code", "any"],
        "rules": [
            {
                "id": rule_id,
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": pattern},
                "message": f"命中 {pattern}",
                "fix": "删除违规语句",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }


def _write_pack(write_files, base, pack_id, rule_id, pattern, bad_line):
    write_files(
        base,
        {
            "rulepack.json": json.dumps(_pack_manifest(pack_id, rule_id, pattern), ensure_ascii=False),
            "fixtures/good/a.ts": "export const ok = 1;\n",
            "fixtures/bad/a.ts": bad_line,
        },
    )
    return base


def _fragment_rule(rule_id, pattern, severity="block"):
    return {
        "id": rule_id,
        "severity": severity,
        "kind": "builtin",
        "when": {"include": ["**/*.ts"]},
        "check": {"type": "forbidden_regex", "pattern": pattern},
        "message": f"片段规则 {rule_id} 命中 {pattern}",
        "fix": "按片段规则修复",
    }


# ---------------------------------------------------------------- mixed unlimited rule files


def test_methodology_with_unlimited_rule_files(run_cli, home, tmp_path):
    src = tmp_path / "mega-method"
    (src / "rules").mkdir(parents=True)
    (src / "README.md").write_text("# 多规则文件方法论\n\n正文说明。\n", encoding="utf-8")
    (src / "methodology.json").write_text(
        json.dumps(
            {
                "schema": "methodology/v0",
                "id": "mega.method",
                "name": "多规则文件方法论",
                "version": "1.0.0",
                "description": "一个模板带 3 份完整规则包 + 2 份规则片段",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    files = {}

    def add(rel, content):
        files[rel] = content

    # 完整 Rulepack 清单 ×3（三种摆放方式）
    add("rulepacks/stack_a/rulepack.json", json.dumps(_pack_manifest("stack.a", "stack.a.no_console", r"console\.log\("), ensure_ascii=False))
    add("rulepacks/stack_a/fixtures/good/a.ts", "export const ok = 1;\n")
    add("rulepacks/stack_a/fixtures/bad/a.ts", "console.log(1);\n")
    add("rulepacks/stack_b/rulepack.json", json.dumps(_pack_manifest("stack.b", "stack.b.no_debugger", r"\bdebugger\b"), ensure_ascii=False))
    add("rulepacks/stack_b/fixtures/good/a.ts", "export const ok = 1;\n")
    add("rulepacks/stack_b/fixtures/bad/a.ts", "debugger;\n")
    add("extra/stack_c.rulepack.json", json.dumps(_pack_manifest("stack.c", "stack.c.no_alert", r"\balert\("), ensure_ascii=False))
    add("extra/fixtures/good/a.ts", "export const ok = 1;\n")
    add("extra/fixtures/bad/a.ts", "alert(1);\n")
    # 规则片段 ×2（{rules:[...]} 与 裸数组）
    add("rules/style_rules.json", json.dumps({"rules": [_fragment_rule("mega.style.no_tabs", r"\t")]}, ensure_ascii=False))
    add("rules/array_rules.json", json.dumps([_fragment_rule("mega.style.todo_owner", r"TODO(?!\()", severity="warn")], ensure_ascii=False))
    for rel, content in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    code, out, err = run_cli("methodology", "import", str(src), "--json")
    assert code == 0, err
    res = json.loads(out)
    m = res["methodology"]
    assert m["rule_file_count"] == 5
    assert m["rulepacks"][0] == "mega.method.gates"
    assert set(m["rulepacks"]) == {"mega.method.gates", "stack.a", "stack.b", "stack.c"}

    # 安装状态：完整清单各自 verified；含片段的生成包 unverified
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    for pid in ("stack.a", "stack.b", "stack.c"):
        assert packs[pid]["verified"] is True, pid
    assert packs["mega.method.gates"]["verified"] is False
    gen_manifest = json.loads(
        (home / "rulepacks" / packs["mega.method.gates"]["dir"] / "rulepack.json").read_text(encoding="utf-8")
    )
    assert {r["id"] for r in gen_manifest["rules"]} == {"mega.style.no_tabs", "mega.style.todo_owner"}

    # 方法论存储：记录 5 个规则文件路径
    data = json.loads((home / "methodologies" / "mega.method@1.0.0" / "methodology.json").read_text(encoding="utf-8"))
    assert sorted(data["rule_files"]) == sorted(
        [
            "rulepacks/stack_a/rulepack.json",
            "rulepacks/stack_b/rulepack.json",
            "extra/stack_c.rulepack.json",
            "rules/style_rules.json",
            "rules/array_rules.json",
        ]
    )

    code, out, _ = run_cli("methodology", "show", "mega.method")
    assert "规则文件（5）" in out and "mega.method.gates" in out
    checklist = (home / "methodologies" / "mega.method@1.0.0" / "CHECKLIST.md").read_text(encoding="utf-8")
    assert "附带规则文件（5）" in checklist

    # 挂到项目检查：verified 包的 block 生效；片段所在生成包 unverified → block 降级 warn
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "a.ts").write_text("console.log(1);\n\tindent\n// TODO fix\n", encoding="utf-8")
    assert run_cli("add", str(game), "--id", "mega-game", "--rulepacks", ",".join(m["rulepacks"]))[0] == 0
    code, out, _ = run_cli("check", "--project", "mega-game", "--json")
    assert code == 1  # stack.a 的 block
    report = json.loads(out)
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    assert by_rule["stack.a.no_console"]["severity"] == "block"
    assert by_rule["mega.style.no_tabs"]["severity"] == "warn"  # 片段包 unverified → block 降级
    assert by_rule["mega.style.no_tabs"]["status"] == "fail"
    assert by_rule["mega.style.todo_owner"]["severity"] == "warn"


# ---------------------------------------------------------------- explicit rulepack_path list + stray json ignored


def test_explicit_rulepack_path_list_and_stray_json_ignored(run_cli, home, tmp_path):
    src = tmp_path / "explicit-method"
    (src / "packs").mkdir(parents=True)
    (src / "methodology.json").write_text(
        json.dumps(
            {
                "schema": "methodology/v0",
                "id": "explicit.method",
                "name": "显式规则路径",
                "rulepack_path": ["packs/one", "packs/two.rulepack.json"],
            }
        ),
        encoding="utf-8",
    )
    files = {}

    def add(rel, content):
        files[rel] = content

    add("packs/one/rulepack.json", json.dumps(_pack_manifest("one.pack", "one.no_console", r"console\.log\("), ensure_ascii=False))
    add("packs/one/fixtures/good/a.ts", "export const ok = 1;\n")
    add("packs/one/fixtures/bad/a.ts", "console.log(1);\n")
    add("packs/one/fixtures/good/data.json", json.dumps({"not": "a rule file"}))  # fixtures 内 json 不应被当片段
    add("packs/two.rulepack.json", json.dumps(_pack_manifest("two.pack", "two.no_alert", r"\balert\("), ensure_ascii=False))
    add("packs/fixtures/good/a.ts", "export const ok = 1;\n")
    add("packs/fixtures/bad/a.ts", "alert(1);\n")
    # 根目录随意 JSON：不属于 rules/ 也没有清单标记 → 自动发现忽略
    add("config.json", json.dumps({"arbitrary": True}))
    add("rules_like/notes.json", json.dumps({"also": "ignored"}))
    for rel, content in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    code, out, err = run_cli("methodology", "import", str(src), "--json")
    assert code == 0, err
    res = json.loads(out)
    assert sorted(res["methodology"]["rulepacks"]) == ["one.pack", "two.pack"]
    assert res["methodology"]["rule_file_count"] == 2
    packs = json.loads((home / "rulepacks" / "index.json").read_text(encoding="utf-8"))["packs"]
    assert packs["one.pack"]["verified"] is True and packs["two.pack"]["verified"] is True


# ---------------------------------------------------------------- errors


def _base_manifest(mid="err.method"):
    return {"schema": "methodology/v0", "id": mid, "name": "Err", "version": "1.0.0"}


def test_bad_rule_file_in_template_is_rejected_with_path(run_cli, tmp_path):
    src = tmp_path / "bad1"
    (src / "rulepacks" / "bad").mkdir(parents=True)
    (src / "methodology.json").write_text(json.dumps(_base_manifest("bad.rf1")), encoding="utf-8")
    bad = _pack_manifest("bad.pack", "bad.rule", "x")
    del bad["name"]
    (src / "rulepacks" / "bad" / "rulepack.json").write_text(json.dumps(bad), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(src))
    assert code == 2
    assert "rulepacks/bad/rulepack.json" in err and "name" in err


def test_duplicate_fragment_ids_and_invalid_rule_rejected(run_cli, tmp_path):
    # 重复 id
    src = tmp_path / "dup"
    (src / "rules").mkdir(parents=True)
    (src / "methodology.json").write_text(json.dumps(_base_manifest("dup.method")), encoding="utf-8")
    rule = _fragment_rule("dup.rule", "x")
    (src / "rules" / "a.json").write_text(json.dumps({"rules": [rule]}), encoding="utf-8")
    (src / "rules" / "b.json").write_text(json.dumps([rule]), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(src))
    assert code == 2 and "规则 id 重复" in err

    # 片段规则字段缺失 → 带字段路径
    src2 = tmp_path / "badrule"
    (src2 / "rules").mkdir(parents=True)
    (src2 / "methodology.json").write_text(json.dumps(_base_manifest("badrule.method")), encoding="utf-8")
    bad_rule = _fragment_rule("badrule.one", "x")
    del bad_rule["severity"]
    (src2 / "rules" / "a.json").write_text(json.dumps({"rules": [bad_rule]}), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(src2))
    assert code == 2 and "severity" in err

    # 片段 id 与生成规则（程序门禁）保留 id 冲突
    src3 = tmp_path / "clash"
    (src3 / "rules").mkdir(parents=True)
    (src3 / "scripts").mkdir()
    (src3 / "scripts" / "x.template.py").write_text("print('x')\n", encoding="utf-8")
    (src3 / "methodology.json").write_text(json.dumps(_base_manifest("clash.m")), encoding="utf-8")
    clash_rule = _fragment_rule("clash.m.gates.program.x.run", "x")
    (src3 / "rules" / "a.json").write_text(json.dumps({"rules": [clash_rule]}), encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(src3))
    assert code == 2 and "冲突" in err
