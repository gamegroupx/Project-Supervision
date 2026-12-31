"""规模化与稳健性：并发外部规则、跨进程规则缓存、指南分页、zip 上限、大规则包 / 多脚本方法论。"""

import json
import time
import zipfile
from pathlib import Path

import pytest

from supervision import methodology as meth
from supervision import rulepack as rp
from supervision import service
from supervision.mcp_server import call_tool


def _exists_pack(pid):
    return {
        "schema": "rulepack/v0",
        "id": pid,
        "name": "cache pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": f"{pid}.readme",
                "title": "有 README",
                "severity": "block",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": "缺 README",
                "fix": "补 README.md",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }


def test_rulecache_reused_across_checks_and_invalidated_by_change(home, tmp_path, write_pack, write_files):
    pack = write_pack(
        tmp_path / "pack",
        _exists_pack("cache.pack"),
        {"fixtures/good/README.md": "# ok\n", "fixtures/bad/notes.md": "no readme\n"},
    )
    assert rp.import_rulepack(pack, home)["pack"]["verified"] is True
    proj = tmp_path / "proj"
    write_files(proj, {"README.md": "# hi\n"})
    _created, entry = service.add_project(home, str(proj), rulepacks=["cache.pack"])

    _lanes, out1 = service.perform_checks(home, entry)
    assert out1[0].stats["rules_executed"] == 1 and out1[0].stats["rules_reused"] == 0
    assert (home / "projects" / entry["id"] / "rulecache.json").is_file()

    # 没有改动的下一次检查（新进程 / 新的 perform_checks，不传 previous）→ 命中持久化缓存，不重跑
    _lanes, out2 = service.perform_checks(home, entry)
    assert out2[0].stats["rules_executed"] == 0 and out2[0].stats["rules_reused"] == 1
    assert out2[0].report["status"] == "green"

    # 文件变了 → 缓存失效重跑，按新快照出结论
    (proj / "README.md").unlink()
    _lanes, out3 = service.perform_checks(home, entry)
    assert out3[0].stats["rules_executed"] == 1 and out3[0].stats["rules_reused"] == 0
    assert out3[0].report["status"] == "red" and out3[0].report["summary"]["block"] == 1


def test_external_rules_run_concurrently_and_keep_rule_order(home, tmp_path, write_pack, write_files):
    scripts = {}
    rules = [
        {
            "id": "conc.pack.readme",
            "title": "有 README",
            "severity": "warn",
            "kind": "builtin",
            "check": {"type": "exists", "paths": ["README.md"]},
            "message": "缺 README",
            "fix": "补 README.md",
        }
    ]
    for i in range(1, 5):
        scripts[f"scripts/s{i}.py"] = (
            "import json, time\n"
            "time.sleep(0.5)\n"
            f"print(json.dumps({{'severity': 'warn', 'message': 'from-{i}'}}))\n"
        )
        rules.append(
            {
                "id": f"conc.pack.s{i}",
                "title": f"脚本 {i}",
                "severity": "warn",
                "kind": "script",
                "check": {"entry": f"scripts/s{i}.py", "timeout_sec": 30},
                "message": f"脚本 {i} 失败",
                "fix": "修",
            }
        )
    manifest = {
        "schema": "rulepack/v0",
        "id": "conc.pack",
        "name": "并发测试",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": rules,
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    files = dict(scripts)
    files.update({"fixtures/good/README.md": "# ok\n", "fixtures/bad/notes.md": "bad\n"})
    pack = write_pack(tmp_path / "pack", manifest, files)
    assert rp.import_rulepack(pack, home, trust_script=True)["pack"]["verified"] is True

    proj = tmp_path / "proj"
    write_files(proj, {"README.md": "# hi\n"})
    _created, entry = service.add_project(home, str(proj), rulepacks=["conc.pack"])

    t0 = time.monotonic()
    _lanes, outcomes = service.perform_checks(home, entry)
    elapsed = time.monotonic() - t0
    report = outcomes[0].report

    # 4 个各睡 0.5s 的脚本：串行 ≥ 2.0s；并发（≥2 路）应明显更快
    assert elapsed < 1.85, f"external rules did not run concurrently (took {elapsed:.2f}s)"
    messages = [f["message"] for f in report["findings"] if f["rule_id"].startswith("conc.pack.s")]
    assert messages == ["from-1", "from-2", "from-3", "from-4"]  # 结果按规则顺序回填
    assert report["summary"]["warn"] == 4 and report["summary"]["pass"] == 1


def test_guidance_paging_offset_and_cli_mcp(home, tmp_path, run_cli):
    src = tmp_path / "long-guide"
    src.mkdir()
    body = "开头标记\n" + ("这是很长的指导正文，包含世界观、地图、角色与数值。" * 400) + "\n结尾标记"
    (src / "GUIDE.md").write_text("# 长指南\n\n" + body, encoding="utf-8")
    (src / "methodology.json").write_text(
        json.dumps(
            {"schema": "methodology/v0", "id": "long-guide", "name": "长指南", "version": "1.0.0", "topics": ["测试"]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert meth.import_methodology(src, home)["methodology"]["gate_count"] == 0

    first = meth.read_guidance(home, "long-guide")
    assert first["truncated"] is True and first["offset"] == 0
    assert first["total_chars"] > 6000 and first["next_offset"] == 6000
    assert "已截断" in first["text"] and "开头标记" in first["text"]

    rest = meth.read_guidance(home, "long-guide", offset=first["next_offset"])
    assert rest["offset"] == 6000 and rest["truncated"] is False and rest["next_offset"] is None
    assert "结尾标记" in rest["text"]
    full = meth.read_guidance(home, "long-guide", full=True)
    assert full["truncated"] is False and "结尾标记" in full["text"] and full["offset"] == 0

    # 一页页翻能读完（不丢内容、offset 单调、最终 next_offset=None）
    pos, pages, seen = 0, 0, ""
    while True:
        page = meth.read_guidance(home, "long-guide", offset=pos, max_chars=1500)
        chunk = page["text"].split("\n…（已截断")[0]
        seen += chunk
        pages += 1
        if not page["truncated"]:
            break
        assert page["next_offset"] > pos
        pos = page["next_offset"]
        assert pages < 50
    assert "开头标记" in seen and "结尾标记" in seen and pages >= 3

    code, out, _ = run_cli("guide", "--id", "long-guide", "--offset", "100", "--max-chars", "500", "--json")
    assert code == 0
    cli_res = json.loads(out)
    assert cli_res["offset"] == 100 and cli_res["truncated"] is True and cli_res["total_chars"] > 6000

    mcp_res = call_tool(home, "supervision_guidance", {"id": "long-guide", "offset": 50, "max_chars": 300})
    assert mcp_res["ok"] is True and mcp_res["offset"] == 50 and mcp_res["truncated"] is True
    assert mcp_res["next_offset"] == 350


def test_safe_extract_zip_limits(tmp_path):
    z = tmp_path / "pack.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "hello")
        zf.writestr("b.txt", "world")
        zf.writestr("c.txt", "x")

    with pytest.raises(rp.PackError) as ei:
        rp.safe_extract_zip(z, tmp_path / "out1", max_entries=2)
    assert "条目过多" in str(ei.value)

    with pytest.raises(rp.PackError) as ei2:
        rp.safe_extract_zip(z, tmp_path / "out2", max_total_bytes=8)
    assert "总体积" in str(ei2.value)

    dest = tmp_path / "out3"
    rp.safe_extract_zip(z, dest, max_entries=3, max_total_bytes=12)
    assert (dest / "a.txt").read_text(encoding="utf-8") == "hello"
    assert (dest / "c.txt").read_text(encoding="utf-8") == "x"


def test_large_rulepack_with_hundreds_of_rules_imports_verified(home, tmp_path, write_pack):
    rules = []
    for i in range(1, 257):
        rules.append(
            {
                "id": f"big.rules.r{i:03d}",
                "title": f"规则 {i}",
                "severity": "warn",
                "kind": "builtin",
                "check": {"type": "exists", "paths": ["README.md"]},
                "message": f"缺文件 {i}",
                "fix": "补 README.md",
            }
        )
    manifest = {
        "schema": "rulepack/v0",
        "id": "big.rules",
        "name": "256 条规则的规则包",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": rules,
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    pack = write_pack(
        tmp_path / "pack",
        manifest,
        {"fixtures/good/README.md": "# ok\n", "fixtures/bad/notes.md": "bad\n"},
    )
    res = rp.import_rulepack(pack, home)
    assert res["pack"]["verified"] is True and res["pack"]["rule_count"] == 256


def test_many_program_methodology_import_apply_use_check(home, tmp_path, run_cli):
    src = tmp_path / "many.method"
    (src / "scripts").mkdir(parents=True)
    for i in range(1, 13):
        (src / "scripts" / f"c{i:02d}.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    rows = "\n".join(f"| G-MANY-{i} | 门禁 {i} | Block | 脚本 {i} | 修 {i} |" for i in range(1, 6))
    (src / "GUIDE.md").write_text(
        "# 多脚本方法论\n\n| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |\n| --- | --- | --- | --- | --- |\n" + rows + "\n",
        encoding="utf-8",
    )
    (src / "methodology.json").write_text(
        json.dumps(
            {"schema": "methodology/v0", "id": "many.method", "name": "多脚本方法论", "version": "1.0.0"},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proj = tmp_path / "proj"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "a.txt").write_text("x\n", encoding="utf-8")

    code, out, err = run_cli("methodology", "import", str(src), "--json")
    assert code == 0, err
    m = json.loads(out)["methodology"]
    assert m["gate_count"] == 5 and m["program_count"] == 12
    assert m["rulepacks"] == ["many.method.gates"]
    _meta, manifest = rp.read_installed_manifest(home, "many.method.gates")
    assert manifest["rules"] and len(manifest["rules"]) == 24

    code, out, err = run_cli("methodology", "apply", "many.method", "--project", str(proj), "--json")
    assert code == 0, err
    assert len(json.loads(out)["programs"]) == 12
    assert (proj / "scripts" / "c01.py").is_file()

    code, out, err = run_cli("add", str(proj), "--json")
    assert code == 0, err
    code, out, err = run_cli("methodology", "use", "many.method", "--project", str(proj), "--json")
    assert code == 0, err

    code, out, err = run_cli("check", "--project", str(proj), "--json")
    assert code == 0, (out[:300] + err[:300])
    data = json.loads(out)
    lane = (data.get("lanes") or {}).get("many.method") if "lanes" in data else data
    assert lane["status"] == "green"
    assert lane["summary"]["pass"] == 24 and lane["summary"]["error"] == 0
