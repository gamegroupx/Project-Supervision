"""存量基线（只减不增）· 项目重定位 · doctor 孤儿状态 · 趋势区块。"""

import json

import pytest

from supervision.config import ConfigError, load_registry
from supervision.doctor import run_doctor
from supervision.mcp_server import call_tool
from supervision.service import add_project, relocate_project
from supervision.watcher import WatcherService


def _todo_pack(write_pack, tmp):
    manifest = {
        "schema": "rulepack/v0",
        "id": "t.todo",
        "name": "不能有 TODO",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "t.todo.no_todo",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/*.txt"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "发现 TODO",
                "fix": "删掉 TODO",
            }
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    return write_pack(
        tmp / "t.todo",
        manifest,
        {
            "fixtures/good/src/ok.txt": "fine\n",
            "fixtures/bad/src/bad.txt": "TODO bad\n",
        },
    )


def _proj(home, run_cli, write_pack, tmp_path, pid="bl"):
    pack = _todo_pack(write_pack, tmp_path)
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    root = tmp_path / f"{pid}-root"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("TODO one\n", encoding="utf-8")
    (root / "src" / "b.txt").write_text("TODO two\n", encoding="utf-8")
    assert run_cli("add", str(root), "--id", pid, "--rulepacks", "t.todo")[0] == 0
    return root


# ---------------------------------------------------------------- 存量基线（只减不增）


def test_baseline_accepts_old_blocks_new_and_only_shrinks(home, tmp_path, write_pack, run_cli):
    root = _proj(home, run_cli, write_pack, tmp_path)
    code, out, _ = run_cli("check", "--project", "bl", "--json")
    rep = json.loads(out)
    assert code == 1 and rep["summary"]["block"] == 2 and rep["summary"]["baselined"] == 0

    code, out, err = run_cli("baseline", "update", "--project", "bl", "--json")
    assert code == 0, err
    info = json.loads(out)
    assert info["count"] == 2 and info["previous_count"] == 0

    # 基线内的旧问题不再阻断 / 不计入当前问题；gate 放行
    code, out, _ = run_cli("check", "--project", "bl", "--json")
    rep = json.loads(out)
    assert code == 0 and rep["status"] == "green"
    assert rep["summary"]["block"] == 0 and rep["summary"]["baselined"] == 2
    assert rep["findings"] == [] and len(rep["baselined"]) == 2
    assert run_cli("gate", "--project", "bl", "--verify-only")[0] == 0

    # 新增违规 → 照常拦截（只拦新增）
    (root / "src" / "c.txt").write_text("TODO new\n", encoding="utf-8")
    code, out, _ = run_cli("check", "--project", "bl", "--json")
    rep = json.loads(out)
    assert code == 1 and rep["summary"]["block"] == 1 and rep["summary"]["baselined"] == 2
    assert rep["findings"][0]["file"] == "src/c.txt"

    # 只减不增：不带 --force 的 update 被拒；--force 接受新增
    code, _out, err = run_cli("baseline", "update", "--project", "bl")
    assert code == 2 and "只减不增" in err
    code, out, _ = run_cli("baseline", "update", "--project", "bl", "--force", "--json")
    assert code == 0 and json.loads(out)["count"] == 3 and json.loads(out)["forced"] is True

    # 修掉一个 → update 可以收紧（3 → 2，不需要 force）
    (root / "src" / "c.txt").unlink()
    run_cli("check", "--project", "bl")
    code, out, _ = run_cli("baseline", "update", "--project", "bl", "--json")
    assert code == 0 and json.loads(out)["count"] == 2

    # show 能列出条目；clear 之后剩余问题恢复拦截
    code, out, _ = run_cli("baseline", "show", "--project", "bl", "--json")
    assert code == 0 and json.loads(out)["count"] == 2
    assert run_cli("baseline", "clear", "--project", "bl")[0] == 0
    code, out, _ = run_cli("check", "--project", "bl", "--json")
    assert code == 1 and json.loads(out)["summary"]["block"] == 2


def test_mcp_baseline_tool(home, tmp_path, write_pack, run_cli):
    root = _proj(home, run_cli, write_pack, tmp_path, pid="mcpbl")
    run_cli("check", "--project", "mcpbl")

    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "show"})
    assert res["ok"] is True and res["count"] == 0
    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "update"})
    assert res["ok"] is True and res["count"] == 2
    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "show"})
    assert res["count"] == 2 and len(res["entries"]) == 2

    (root / "src" / "d.txt").write_text("TODO d\n", encoding="utf-8")
    call_tool(home, "supervision_check", {"project": "mcpbl"})
    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "update"})
    assert res["ok"] is False and "只减不增" in res["error"]
    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "update", "force": True})
    assert res["ok"] is True and res["count"] == 3
    res = call_tool(home, "supervision_baseline", {"project": "mcpbl", "action": "clear"})
    assert res["ok"] is True and res["count"] == 0


# ---------------------------------------------------------------- 项目重定位 + watcher 同步


def test_relocate_moves_path_and_rejects_bad_targets(home, tmp_path, run_cli):
    a = tmp_path / "projA"
    a.mkdir()
    (a / "README.md").write_text("# x\n", encoding="utf-8")
    b = tmp_path / "projB"
    b.mkdir()
    assert run_cli("add", str(a), "--id", "pa")[0] == 0
    assert run_cli("add", str(b), "--id", "pb")[0] == 0

    moved = tmp_path / "projA-moved"
    a.rename(moved)
    code, out, _ = run_cli("relocate", "pa", str(moved), "--json")
    assert code == 0 and json.loads(out)["changed"] is True and json.loads(out)["path"] == str(moved.resolve())

    with pytest.raises(ConfigError):
        relocate_project(home, "pa", str(b))  # 该目录已登记为 pb
    code, _out, err = run_cli("relocate", "pa", str(tmp_path / "ghost"))
    assert code == 2 and "不存在" in err

    code, out, _ = run_cli("relocate", "pa", str(moved), "--json")  # 原地 → no-op
    assert code == 0 and json.loads(out)["changed"] is False

    # MCP 工具同样可用（把 pb 移到新目录）
    moved_b = tmp_path / "projB-moved"
    b.rename(moved_b)
    res = call_tool(home, "supervision_relocate_project", {"project": "pb", "path": str(moved_b)})
    assert res["ok"] is True and res["changed"] is True
    entries = {e["id"]: e for e in load_registry(home)["projects"]}
    assert entries["pb"]["path"] == str(moved_b.resolve())


def test_watcher_sync_updates_root_after_relocate(home, tmp_path, run_cli):
    a = tmp_path / "watchme"
    a.mkdir()
    (a / "README.md").write_text("# x\n", encoding="utf-8")
    assert run_cli("add", str(a), "--id", "wp")[0] == 0

    svc = WatcherService(home, out=lambda s: None)
    svc._sync_projects()
    assert svc.watchers["wp"].root == a.resolve()

    moved = tmp_path / "watchme-moved"
    a.rename(moved)
    relocate_project(home, "wp", str(moved))
    svc._sync_projects()
    w = svc.watchers["wp"]
    assert w.root == moved.resolve()
    assert w.initial_done is False  # 新目录会重新做初始检查


# ---------------------------------------------------------------- doctor：孤儿状态目录 / relocate 提示


def test_doctor_reports_orphan_state_and_relocate_hint(home, tmp_path):
    (home / "projects" / "ghost").mkdir(parents=True)
    res = run_doctor(home)
    texts = " ".join(i["text"] for i in res["global"]["items"])
    assert "状态目录" in texts and "ghost" in texts

    gone = tmp_path / "gone"
    gone.mkdir()
    add_project(home, str(gone), project_id="gone")
    gone.rmdir()
    res2 = run_doctor(home, project_key="gone")
    fixes = " ".join((i.get("fix") or "") for i in res2["projects"][0]["items"])
    assert "relocate" in fixes


# ---------------------------------------------------------------- 看板：趋势/排行区块


def test_trend_section_ui_tokens():
    from supervision.pages import NAV, PROJECT_HTML

    for token in ('id="trend-sec"', 'id="trend-bars"', 'id="top-rules"', "趋势与规则排行", "条基线内", "loadTrend"):
        assert token in PROJECT_HTML, token
    assert 'href="/insights"' in NAV


# ---------------------------------------------------------------- brief / MCP resources / prompts（按需拉取）


def test_brief_and_mcp_resources_and_prompts(home, tmp_path, write_pack, run_cli):
    from supervision.mcp_server import handle_request

    _proj(home, run_cli, write_pack, tmp_path, pid="br")
    run_cli("check", "--project", "br")

    code, out, _ = run_cli("brief", "--project", "br", "--json")
    assert code == 0
    info = json.loads(out)
    text = info["text"]
    assert "项目监理简报" in text and "br" in text
    assert "t.todo.no_todo" in text and "src/a.txt" in text and "检查内容" in text

    res = call_tool(home, "supervision_brief", {"project": "br"})
    assert res["ok"] is True and "项目监理简报" in res["text"]

    init = handle_request(home, "initialize", {})
    assert "resources" in init["capabilities"] and "prompts" in init["capabilities"]

    listing = handle_request(home, "resources/list", {})
    uris = [r["uri"] for r in listing["resources"]]
    assert "supervision://rulepacks" in uris and "supervision://methodologies" in uris
    assert "supervision://projects/br/brief" in uris
    read = handle_request(home, "resources/read", {"uri": "supervision://projects/br/brief"})
    assert "项目监理简报" in read["contents"][0]["text"]
    packs_md = handle_request(home, "resources/read", {"uri": "supervision://rulepacks"})["contents"][0]["text"]
    assert "t.todo" in packs_md

    plist = handle_request(home, "prompts/list", {})
    assert any(p["name"] == "project-review" for p in plist["prompts"])
    got = handle_request(home, "prompts/get", {"name": "project-review", "arguments": {"project": "br"}})
    body = got["messages"][0]["content"]["text"]
    assert "supervision_brief" in body and "br" in body and "supervision_gate" in body

    from supervision.mcp_server import MethodNotFound

    with pytest.raises(MethodNotFound):
        handle_request(home, "resources/read", {"uri": "supervision://nope"})


# ---------------------------------------------------------------- 提示词规则（kind: prompt）—— 规则包里的「给 Agent 的指引」


def test_prompt_rule_is_guidance_not_a_check(home, tmp_path, write_pack, run_cli):
    from supervision.mcp_server import handle_request

    manifest = {
        "schema": "rulepack/v0",
        "id": "t.guide",
        "name": "带提示词的规则包",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "t.guide.good",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/*.txt"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "发现 TODO",
                "fix": "删掉",
            },
            {
                "id": "t.guide.note",
                "title": "给 AI 的施工须知",
                "severity": "warn",
                "kind": "prompt",
                "check": {"prompt": "先读 docs/架构.md 再改；不要动 public API。"},
            },
        ],
        "fixtures": {"good": ["fixtures/good"], "bad": ["fixtures/bad"]},
    }
    pack = write_pack(
        tmp_path / "t.guide",
        manifest,
        {"fixtures/good/src/ok.txt": "fine\n", "fixtures/bad/src/bad.txt": "TODO x\n"},
    )
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    root = tmp_path / "pr-root"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("ok\n", encoding="utf-8")
    assert run_cli("add", str(root), "--id", "pr", "--rulepacks", "t.guide")[0] == 0

    # 提示词规则不是检查：不执行、不进统计、不产生 Finding/跳过项
    code, out, _ = run_cli("check", "--project", "pr", "--json")
    rep = json.loads(out)
    assert code == 0 and rep["status"] == "green"
    assert rep["findings"] == [] and rep["skipped"] == []
    assert rep["summary"]["pass"] == 1

    # 提示词按需出现在简报 / MCP 资源里（随规则包走）
    code, out, _ = run_cli("brief", "--project", "pr", "--json")
    text = json.loads(out)["text"]
    assert "提示词与指引" in text and "t.guide.note" in text and "先读 docs/架构.md 再改" in text
    read = handle_request(home, "resources/read", {"uri": "supervision://projects/pr/brief"})["contents"][0]["text"]
    assert "先读 docs/架构.md 再改" in read
