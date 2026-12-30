"""规则复用（ref）+ 组合规则包 + 策略并入规则包（迁移）：规则是原子可复用，规则包是唯一绑定单位。"""

import json
import shutil
import threading
import urllib.error
import urllib.request

import pytest

from supervision import rulepack as rp
from supervision import strategies as strat
from supervision.gate import review_required_for_stage
from supervision.server import create_server, project_rows
from supervision.service import add_project, attach_strategy, perform_checks


def _http(port, method, path, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    hdrs = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def _import_demo_packs(home, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        rp.import_rulepack(examples_dir / "rulepacks" / name, home)


def _pixel_quest(tmp_path, examples_dir):
    root = tmp_path / "pixel-quest"
    shutil.copytree(examples_dir / "games" / "pixel-quest", root)
    return root


def test_compose_rulepack_reuses_rules_with_overrides(home, tmp_path, examples_dir):
    """组合规则包：ref 引用已有规则（不复制定义）+ 单条升级为拦截 + 打包级「本人确认」要求。"""
    _import_demo_packs(home, examples_dir)
    res = rp.compose_rulepack(
        home,
        "上线严格版",
        "把超尺寸升成拦截",
        rules=[
            {"ref": "art.naming.snake_case"},
            {"ref": "art.png.max_size", "severity": "block"},
            {"ref": "common.no_debug_leftover"},
        ],
        require_review=["release"],
    )
    combo = res["pack"]["id"]
    assert res["pack"]["composed"] is True and res["pack"]["rule_count"] == 3
    # 磁盘上的组合包只有 ref，不抄规则定义
    _meta, manifest = rp.read_installed_manifest(home, combo)
    assert manifest["rules"][0] == {"ref": "art.naming.snake_case"}
    assert manifest["rules"][1] == {"ref": "art.png.max_size", "severity": "block"}
    assert manifest["gate"] == {"require_review": ["release"]}

    # 绑定到项目跑检查：规则照常执行；max_size 被升级为拦截；同 id 规则可以出现在多个规则包里
    root = _pixel_quest(tmp_path, examples_dir)
    _c, entry = add_project(home, str(root), rulepacks=[combo])
    lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    by = {f["rule_id"]: f for f in rep["findings"]}
    assert by["art.png.max_size"]["severity"] == "block"  # 原来是提醒（warn），组合包把它升成拦截
    assert by["common.no_debug_leftover"]["severity"] == "block"  # 来源包是已验证包，block 保持
    assert by["art.png.max_size"]["rulepack"] == combo  # 报告里归属仍是正在跑的规则包
    # 组合包的「本人确认」开关进入通道策略（发布前验收 release 阶段要求 review 签核）
    cfg_lanes = strat.resolve_lanes(home, entry, __import__("supervision.config", fromlist=["load_project_config"]).load_project_config(root))
    assert cfg_lanes[0].strategy == {"gate": {"require_review": ["release"]}}
    assert review_required_for_stage(home, "release", strategy=cfg_lanes[0].strategy) is True
    assert review_required_for_stage(home, "pack", strategy=cfg_lanes[0].strategy) is False


def test_cross_pack_duplicate_rule_runs_once_strictest(home, tmp_path, examples_dir):
    """同一条规则同时来自原包和组合包：只跑一条，级别按最严的算（不会重复报）。"""
    _import_demo_packs(home, examples_dir)
    combo = rp.compose_rulepack(
        home, "严格图片包", "", rules=[{"ref": "art.png.max_size", "severity": "block"}]
    )["pack"]["id"]
    root = _pixel_quest(tmp_path, examples_dir)
    _c, entry = add_project(home, str(root), rulepacks=["art.pixel-basics", combo])
    lanes, outcomes = perform_checks(home, entry)
    rep = outcomes[0].report
    hits = [f for f in rep["findings"] if f["rule_id"] == "art.png.max_size"]
    assert len(hits) == 1, rep["findings"]
    assert hits[0]["severity"] == "block"  # 原包是 warn，组合包升了 block → 取最严
    assert hits[0]["rulepack"] == combo  # 生效的是升级后的那条


def test_compose_http_api_delete_guard_and_detail(home, tmp_path, examples_dir):
    _import_demo_packs(home, examples_dir)
    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 引用不存在的规则 → 400
        code, err = _http(port, "POST", "/api/v1/rulepacks/compose", {"name": "坏包", "rules": [{"ref": "no.such.rule"}]})
        assert code == 400 and "找不到规则" in str(err.get("error"))
        code, err = _http(port, "POST", "/api/v1/rulepacks/compose", {"name": "", "rules": [{"ref": "art.png.max_size"}]})
        assert code == 400
        # 正常创建
        code, r = _http(
            port, "POST", "/api/v1/rulepacks/compose",
            {"name": "组合包A", "description": "d", "rules": [{"ref": "art.png.max_size", "severity": "block"}]},
        )
        assert code == 200 and r["ok"] is True and r["pack"]["composed"] is True
        combo = r["pack"]["id"]
        assert combo.startswith("combo-")
        # 详情：ref 已解析成完整规则，带 _src（来源包）
        code, d = _http(port, "GET", f"/api/v1/rulepacks/{combo}")
        assert code == 200 and d["manifest"]["rules"][0]["id"] == "art.png.max_size"
        assert d["manifest"]["rules"][0]["severity"] == "block"
        assert d["manifest"]["rules"][0]["_src"]["pack"] == "art.pixel-basics"
        # 被复用的原包不能删（409 并点名组合包）
        code, err = _http(port, "DELETE", "/api/v1/rulepacks/art.pixel-basics")
        assert code == 409 and combo in err.get("error", "")
        # 删掉组合包后原包可删
        code, r2 = _http(port, "DELETE", f"/api/v1/rulepacks/{combo}")
        assert code == 200 and r2["ok"] is True
        code, r3 = _http(port, "DELETE", "/api/v1/rulepacks/art.pixel-basics")
        assert code == 200 and r3["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


def test_migrate_strategies_to_rulepacks(home, tmp_path, examples_dir):
    """旧策略 → 组合规则包（引用复用）+ 项目改绑规则包；幂等；策略文件归档。"""
    _import_demo_packs(home, examples_dir)
    root = _pixel_quest(tmp_path, examples_dir)
    strat.save_strategy(
        home,
        {
            "schema": "strategy/v0",
            "id": "art-strict-demo",
            "name": "美术严格",
            "rulepacks": ["art.pixel-basics"],
            "severity_overrides": {"art.png.max_size": "block"},
            "gate": {"require_review": ["release"]},
        },
    )
    _c, entry = add_project(home, str(root), rulepacks=["common.anti-patterns"])
    attach_strategy(home, entry["id"], "art-strict-demo")

    # 另有一条「裸策略」（单包、无调严——旧版可直接写入）：迁移应直接绑原规则包，不再包一层组合包
    (home / "strategies" / "art-plain.json").write_text(
        json.dumps({"schema": "strategy/v0", "id": "art-plain", "name": "纯包", "rulepacks": ["art.pixel-basics"]}),
        encoding="utf-8",
    )
    attach_strategy(home, entry["id"], "art-plain")

    res = strat.migrate_strategies_to_rulepacks(home)
    assert res["migrated_any"] is True and res["projects"] == [entry["id"]]
    by_id = {m["id"]: m for m in res["migrated"]}
    assert by_id["art-strict-demo"]["pack"] == "art-strict-demo"
    assert by_id["art-plain"].get("direct") is True and by_id["art-plain"]["targets"] == ["art.pixel-basics"]
    assert "art-plain" not in rp.load_index(home)["packs"]  # 没有生成多余组合包

    row = [r for r in project_rows(home) if r["id"] == entry["id"]][0]
    assert {"art-strict-demo", "art.pixel-basics"} <= set(row["rulepacks"]) and row["strategies"] == []
    _meta, manifest = rp.read_installed_manifest(home, "art-strict-demo")
    refs = {r["ref"]: r.get("severity") for r in manifest["rules"]}
    assert refs["art.png.max_size"] == "block" and "art.naming.snake_case" in refs
    assert manifest["gate"] == {"require_review": ["release"]}
    # 策略文件归档，不再列出；再次调用无事发生
    assert strat.list_strategies(home) == []
    assert (home / "strategies-migrated" / "art-strict-demo.json").is_file()
    assert strat.migrate_strategies_to_rulepacks(home)["migrated_any"] is False

    # 迁移后的项目照常检查：原 common 规则 + 组合包规则都在默认通道里
    lanes, outcomes = perform_checks(home, entry)
    assert [o.lane for o in outcomes] == ["default"]
    rep = outcomes[0].report
    by = {f["rule_id"]: f for f in rep["findings"]}
    assert by["art.png.max_size"]["severity"] == "block"
    assert "common.no_debug_leftover" in by


def test_mcp_compose_rulepack_tool(home, examples_dir):
    from supervision.mcp_server import call_tool

    rp.import_rulepack(examples_dir / "rulepacks" / "art.pixel-basics", home)
    res = call_tool(
        home,
        "supervision_compose_rulepack",
        {"name": "MCP 组合包", "rules": [{"ref": "art.png.max_size", "severity": "block"}], "require_review": ["release"]},
    )
    assert res["ok"] is True and res["pack"]["composed"] is True
    assert res["manifest"]["gate"] == {"require_review": ["release"]}
    bad = call_tool(home, "supervision_compose_rulepack", {"name": "坏包", "rules": [{"ref": "no.such.rule"}]})
    assert bad["ok"] is False and "找不到规则" in bad["error"]


def test_rulepack_list_shows_full_path_and_command_count(home, tmp_path, examples_dir):
    """规则包列表/详情带安装全路径（install_path）与命令规则条数（command_count）——项目专属包一眼可辨。"""
    rp.import_rulepack(examples_dir / "rulepacks" / "art.pixel-basics", home)
    pack = tmp_path / "cmd.pack"
    pack.mkdir()
    manifest = {
        "schema": "rulepack/v0",
        "id": "cmd.demo",
        "name": "跑项目内脚本的包",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "cmd.demo.script",
                "title": "跑项目自己的检查脚本",
                "severity": "block",
                "kind": "command",
                "when": {"include": ["**/*"]},
                "check": {"cmd": ["python3", "tools/check_docs.py"], "expect_exit": 0},
            }
        ],
    }
    (pack / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    rp.import_rulepack(pack, home)

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        code, d = _http(port, "GET", "/api/v1/rulepacks")
        rows = {p["id"]: p for p in d["packs"]}
        plain = rows["art.pixel-basics"]
        assert plain["command_count"] == 0
        assert plain["install_path"].endswith("art.pixel-basics@1.0.0") and plain["install_path"].startswith("/")
        cmdp = rows["cmd.demo"]
        assert cmdp["command_count"] == 1
        code, detail = _http(port, "GET", "/api/v1/rulepacks/cmd.demo")
        assert detail["pack"]["install_path"].endswith("cmd.demo@1.0.0")
        # 详情里能看到规则在项目目录里跑的命令
        assert detail["manifest"]["rules"][0]["check"]["cmd"] == ["python3", "tools/check_docs.py"]
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)
