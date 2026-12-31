"""P5: multi-strategy (策略) + multi-lane (多监理通道) + multi-project batch."""

import http.client
import json
import threading
import time

import pytest

from supervision.server import create_server

FUTURE = "2030-01-01"


def _make_game(write_files, root, big=False, bad_code=False):
    files = {
        "docs/PRD.md": "# PRD\n## 验收清单\n- [x] ok\n",
        "assets/item_sword.png": b"png32",
        "src/main.ts": 'declare function loadAsset(k: string): void;\nloadAsset("item_sword");\n',
    }
    write_files(root, files)
    return root


def _setup_art_game(run_cli, png_bytes, tmp_path, name="art-game", big=True):
    game = tmp_path / name
    (game / "docs").mkdir(parents=True)
    (game / "assets").mkdir()
    (game / "src").mkdir()
    (game / "docs" / "PRD.md").write_text("# PRD\n## 验收清单\n- [x] ok\n", encoding="utf-8")
    (game / "assets" / "item_sword.png").write_bytes(png_bytes(32, 32))
    if big:
        (game / "assets" / "huge_banner.png").write_bytes(png_bytes(1024, 1024))
    (game / "src" / "main.ts").write_text(
        'declare function loadAsset(k: string): void;\nloadAsset("item_sword");\n', encoding="utf-8"
    )
    return game


def _http(port, method, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = None
    headers = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        return resp.status, json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return resp.status, raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- strategy CLI


def test_strategy_cli_crud_and_validation(run_cli, home, tmp_path, examples_dir):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0

    code, out, _ = run_cli(
        "strategy", "set", "art-strict", "--name", "美术严格", "--rulepacks", "art.pixel-basics",
        "--override", "art.png.max_size=block", "--require-review", "release", "--json",
    )
    assert code == 0
    data = json.loads(out)
    assert data["strategy"]["severity_overrides"] == {"art.png.max_size": "block"}
    assert data["strategy"]["gate"] == {"require_review": ["release"]}
    spec_file = home / "strategies" / "art-strict.json"
    assert spec_file.is_file()
    assert json.loads(spec_file.read_text(encoding="utf-8"))["name"] == "美术严格"

    code, out, _ = run_cli("strategy", "list", "--json")
    rows = json.loads(out)["strategies"]
    assert [r["id"] for r in rows] == ["art-strict"]
    assert rows[0]["require_review"] == ["release"]
    code, out, _ = run_cli("strategy", "list")
    assert "art-strict" in out and "ov:art.png.max_size=block" in out

    code, out, _ = run_cli("strategy", "show", "art-strict")
    assert "美术严格" in out and "art.png.max_size→block" in out

    # 更新（保留未传字段）
    code, out, _ = run_cli("strategy", "set", "art-strict", "--require-review", "all", "--json")
    assert code == 0 and json.loads(out)["strategy"]["gate"]["require_review"] is True
    assert json.loads(out)["strategy"]["rulepacks"] == ["art.pixel-basics"]

    # 校验错误
    code, out, err = run_cli("strategy", "set", "no-packs", "--name", "x")
    assert code == 2 and "rulepacks" in err
    code, out, err = run_cli(
        "strategy", "set", "bad-ov", "--rulepacks", "art.pixel-basics", "--override", "x=fatal"
    )
    assert code == 2 and "block、warn 或 review" in err
    code, out, err = run_cli("strategy", "set", "bad-ov2", "--rulepacks", "x", "--override", "noequals")
    assert code == 2
    code, out, err = run_cli("strategy", "set", "someid", "--file", str(tmp_path / "missing.json"))
    assert code == 2

    # --file 导入
    spec = {
        "schema": "strategy/v0",
        "id": "docs-only",
        "name": "文档策略",
        "rulepacks": ["art.pixel-basics"],
        "severity_overrides": {"art.png.max_size": "block"},
    }
    f = tmp_path / "docs-only.json"
    f.write_text(json.dumps(spec), encoding="utf-8")
    code, out, _ = run_cli("strategy", "set", "--file", str(f), "--json")
    assert code == 0 and json.loads(out)["strategy"]["id"] == "docs-only"

    code, out, _ = run_cli("strategy", "remove", "docs-only", "--json")
    assert json.loads(out)["removed"] is True
    assert run_cli("strategy", "show", "docs-only")[0] == 2


# ---------------------------------------------------------------- multi-lane core


def test_multi_lane_check_override_reports_gate(run_cli, home, tmp_path, examples_dir, png_bytes):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0
    assert run_cli(
        "strategy", "set", "art-strict", "--name", "美术严格",
        "--rulepacks", "art.pixel-basics", "--override", "art.png.max_size=block",
    )[0] == 0
    game = _setup_art_game(run_cli, png_bytes, tmp_path)
    assert run_cli("add", str(game), "--id", "art-game", "--rulepacks", "art.pixel-basics")[0] == 0
    code, out, _ = run_cli("use", "art-strict", "--project", "art-game", "--json")
    assert code == 0 and json.loads(out)["strategies"] == ["art-strict"]

    # 全通道检查：default 只 warn（yellow），art-strict 把同一条规则升为 block（red）→ 总退出 1
    code, out, _ = run_cli("check", "--project", "art-game", "--json")
    assert code == 1
    multi = json.loads(out)
    assert multi["schema"] == "multi-report/v0"
    lanes = multi["lanes"]
    assert set(lanes.keys()) == {"default", "art-strict"}
    default_f = [f for f in lanes["default"]["findings"] if f["rule_id"] == "art.png.max_size"][0]
    strict_f = [f for f in lanes["art-strict"]["findings"] if f["rule_id"] == "art.png.max_size"][0]
    assert default_f["severity"] == "warn" and lanes["default"]["status"] == "yellow"
    assert strict_f["severity"] == "block" and lanes["art-strict"]["status"] == "red"
    assert lanes["default"]["lane"] == "default" and lanes["art-strict"]["lane"] == "art-strict"

    # 独立状态/报告/通过戳：default 有 stamp（无 block），art-strict 没有
    assert (home / "projects" / "art-game" / "state.json").is_file()
    assert (home / "projects" / "art-game" / "stamp.json").is_file()
    lane_dir = home / "projects" / "art-game" / "lanes" / "art-strict"
    assert (lane_dir / "state.json").is_file()
    assert not (lane_dir / "stamp.json").exists()
    assert len(list((lane_dir / "reports").glob("*.json"))) == 1

    # --lane 单通道
    code, out, _ = run_cli("check", "--project", "art-game", "--lane", "default", "--json")
    assert code == 0 and json.loads(out)["lane"] == "default" and json.loads(out)["status"] == "yellow"
    code, out, _ = run_cli("check", "--project", "art-game", "--lane", "art-strict", "--json")
    assert code == 1 and json.loads(out)["lane"] == "art-strict"
    code, out, err = run_cli("check", "--project", "art-game", "--lane", "ghost")
    assert code == 2 and "不存在通道" in err

    # gate：默认多通道聚合（strict 阻断）；--lane 单通道
    code, out, _ = run_cli("gate", "--project", "art-game", "--format", "json", "--verify-only")
    assert code == 1
    g = json.loads(out)
    assert g["multi_lane"] is True and g["ok"] is False
    assert g["lanes"]["default"]["ok"] is True
    assert g["lanes"]["art-strict"]["ok"] is False
    assert any(r.get("lane") == "art-strict" for r in g["reasons"])
    code, out, _ = run_cli("gate", "--project", "art-game", "--lane", "default", "--verify-only")
    assert code == 0 and "通过" in out
    code, out, _ = run_cli("gate", "--project", "art-game", "--lane", "art-strict", "--verify-only")
    assert code == 1
    code, out, _ = run_cli("gate", "--project", "art-game", "--verify-only")
    assert code == 1 and "多监理通道" in out and "lane art-strict" in out

    # report --lane
    code, out, _ = run_cli("report", "--project", "art-game", "--lane", "art-strict")
    assert code == 0 and "art-strict" in out and "art.png.max_size" in out
    code, out, _ = run_cli("report", "--project", "art-game")
    assert code == 0 and "default" in out

    # insights 展示通道与最差状态
    from supervision.insights import build_insights

    ins = build_insights(home)
    proj = ins["projects"][0]
    assert proj["status"] == "red"
    assert {l["lane"]: l["status"] for l in proj["lanes"]} == {"default": "yellow", "art-strict": "red"}

    # 修复（去掉超尺寸图）→ 全通道绿 → gate 通过
    (game / "assets" / "huge_banner.png").unlink()
    code, out, _ = run_cli("check", "--project", "art-game", "--json")
    assert code == 0
    assert json.loads(out)["lanes"]["art-strict"]["status"] == "green"
    code, out, _ = run_cli("gate", "--project", "art-game", "--format", "json", "--verify-only")
    assert code == 0 and json.loads(out)["ok"] is True
    assert (lane_dir / "stamp.json").is_file()


def test_strategy_lane_from_project_json_and_single_strategy_lane(run_cli, home, tmp_path, examples_dir, png_bytes):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0
    assert run_cli(
        "strategy", "set", "art-strict", "--rulepacks", "art.pixel-basics",
        "--override", "art.png.max_size=block",
    )[0] == 0
    # 只有策略、没有 default 挂载：project.json strategies 字段
    game = _setup_art_game(run_cli, png_bytes, tmp_path, name="only-strat", big=False)
    (game / ".supervision").mkdir()
    (game / ".supervision" / "project.json").write_text(
        json.dumps({"schema": "project/v0", "strategies": ["art-strict"]}), encoding="utf-8"
    )
    assert run_cli("add", str(game), "--id", "only-strat")[0] == 0
    code, out, _ = run_cli("check", "--project", "only-strat", "--json")
    assert code == 0
    report = json.loads(out)
    assert report["lane"] == "art-strict" and report["status"] == "green"  # 单通道 → 直接输出 report
    code, out, _ = run_cli("gate", "--project", "only-strat", "--verify-only")
    assert code == 0

    # 未知策略 → 明确报错
    assert run_cli("use", "ghost-strategy", "--project", "only-strat")[0] == 2
    code, out, err = run_cli("unuse", "art-strict", "--project", "only-strat", "--json")
    assert code == 0 and json.loads(out)["strategies"] == []
    # project.json 仍声明 strategies → 通道继续生效
    code, out, _ = run_cli("check", "--project", "only-strat", "--json")
    assert code == 0 and json.loads(out)["lane"] == "art-strict"
    # 把 project.json 的策略也去掉 → 无任何通道 → 配置错误 2
    (game / ".supervision" / "project.json").write_text(
        json.dumps({"schema": "project/v0"}), encoding="utf-8"
    )
    code, out, err = run_cli("check", "--project", "only-strat")
    assert code == 2 and ("策略" in err or "规则包" in err)


# ---------------------------------------------------------------- watcher + SSE + server API


def test_watcher_sse_and_strategy_api_lanes(home, tmp_path, examples_dir, run_cli, png_bytes, monkeypatch):
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0
    game = _setup_art_game(run_cli, png_bytes, tmp_path, name="sse-game", big=True)
    assert run_cli("add", str(game), "--id", "sse-game", "--rulepacks", "art.pixel-basics")[0] == 0

    srv = create_server(home, host="127.0.0.1", port=0, watch=True, interval=0.1, debounce=0.15, notify_enabled=False)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # 策略 API：创建 → 挂到项目（在 watcher 运行中动态生效）
        code, data = _http(
            port, "POST", "/api/v1/strategies",
            {"strategy": {"id": "art-strict", "name": "美术严格", "rulepacks": ["art.pixel-basics"],
                          "severity_overrides": {"art.png.max_size": "block"}}},
        )
        assert code == 200 and data["ok"] is True
        code, listed = _http(port, "GET", "/api/v1/strategies")
        assert [s["id"] for s in listed["strategies"]] == ["art-strict"]

        # 打开 SSE；把策略挂上项目（attach 不影响已跑结果，但下次检查两通道）
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.connect()
        conn.sock.settimeout(8.0)
        conn.request("GET", "/api/v1/events")
        resp = conn.getresponse()
        assert resp.status == 200

        code, att = _http(port, "POST", "/api/v1/projects/sse-game/strategies", {"add": ["art-strict"]})
        assert code == 200 and att["strategies"] == ["art-strict"]

        # 触发一次修改 → 增量检查（初始检查已在 attach 前完成，仅 default）
        (game / "src" / "main.ts").write_text(
            'declare function loadAsset(k: string): void;\nloadAsset("item_sword");\n// touched\n',
            encoding="utf-8",
        )
        deadline = time.monotonic() + 8
        found = None
        while time.monotonic() < deadline:
            line = resp.fp.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").strip()
            if text.startswith("data:"):
                payload = json.loads(text[5:].strip())
                if payload.get("project") == "sse-game" and "art-strict" in (payload.get("lanes") or {}):
                    found = payload
                    break
        conn.close()
        assert found is not None, "未收到包含多通道 lanes 的 SSE 事件"
        assert found["lanes"] == {"default": "yellow", "art-strict": "red"}
        assert found["status"] == "red"

        # projects 行含 lanes；report?lane / report.html?lane / gate?lane
        code, rows = _http(port, "GET", "/api/v1/projects")
        row = [p for p in rows["projects"] if p["id"] == "sse-game"][0]
        lane_map = {l["lane"]: l["status"] for l in row["lanes"]}
        assert lane_map == {"default": "yellow", "art-strict": "red"}
        assert row["status"] == "red" and row["strategies"] == ["art-strict"]

        code, rep = _http(port, "GET", "/api/v1/projects/sse-game/report?lane=art-strict")
        assert code == 200 and rep["lane"] == "art-strict" and rep["status"] == "red"
        code, md = _http(port, "GET", "/api/v1/projects/sse-game/report.md?lane=art-strict")
        assert code == 200 and "art-strict" in md
        code, html = _http(port, "GET", "/api/v1/projects/sse-game/report.html?lane=art-strict")
        assert code == 200 and "评审卡 — sse-game" in html
        code, g = _http(port, "GET", "/api/v1/projects/sse-game/gate?stage=pack&lane=default")
        assert code == 200 and g["ok"] is True and g["lane"] == "default"
        code, g = _http(port, "GET", "/api/v1/projects/sse-game/gate?stage=pack")
        assert code == 200 and g["ok"] is False and g["multi_lane"] is True

        # POST check 多通道返回 lanes 结构；指定 lane 返回单报告
        code, res = _http(port, "POST", "/api/v1/projects/sse-game/check", {})
        assert code == 200 and res.get("multi_lane") is True
        assert res["lanes"]["art-strict"]["status"] == "red"
        code, single = _http(port, "POST", "/api/v1/projects/sse-game/check", {"lane": "default"})
        assert code == 200 and single["lane"] == "default" and single["status"] == "yellow"

        # 页面：/strategies 与首页通道 UI 元素
        code, page = _http(port, "GET", "/strategies")
        assert code == 200 and 'id="rp-list"' in page and "组合规则包" in page  # 旧 /strategies 链接仍可打开监理库
        code, index = _http(port, "GET", "/")
        assert "策略" in index and "/rulepacks" in index
        code, detail = _http(port, "GET", "/project/sse-game")
        assert "lane-sel" in detail and "检查通道" in detail

        # 删除策略（彻底删）：自动从项目解绑，项目退回只剩默认通道
        code, d = _http(port, "DELETE", "/api/v1/strategies/art-strict")
        assert code == 200 and d["ok"] is True and d.get("unbound_from") == ["sse-game"]
        code, rows = _http(port, "GET", "/api/v1/projects")
        row = [p for p in rows["projects"] if p["id"] == "sse-game"][0]
        assert row["strategies"] == []
        code, rep = _http(port, "POST", "/api/v1/projects/sse-game/check", {})
        assert code == 200 and rep["status"] == "yellow"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)


# ---------------------------------------------------------------- multi-project batch


def test_check_all_and_gate_all_across_projects(run_cli, tmp_path, examples_dir):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    bad = tmp_path / "bad-game"
    (bad / "src").mkdir(parents=True)
    (bad / "docs").mkdir()
    (bad / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (bad / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    good = tmp_path / "good-game"
    (good / "src").mkdir(parents=True)
    (good / "docs").mkdir()
    (good / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (good / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    assert run_cli("add", str(bad), "--id", "bad-game", "--rulepacks", "common.anti-patterns")[0] == 0
    assert run_cli("add", str(good), "--id", "good-game", "--rulepacks", "common.anti-patterns")[0] == 0

    code, out, _ = run_cli("check", "--all", "--json")
    assert code == 1
    payload = json.loads(out)["projects"]
    assert set(payload.keys()) == {"bad-game", "good-game"}
    assert payload["bad-game"]["status"] == "red"
    assert payload["good-game"]["status"] == "green"

    code, out, _ = run_cli("check", "--all")
    assert code == 1
    assert "== 项目 bad-game ==" in out and "== 项目 good-game ==" in out

    code, out, _ = run_cli("gate", "--all", "--verify-only", "--format", "json")
    assert code == 1
    g = json.loads(out)
    assert g["ok"] is False and g["projects"]["bad-game"]["ok"] is False
    assert g["projects"]["good-game"]["ok"] is True

    # 修复坏项目 → 全绿 → check --all / gate --all 通过
    (bad / "src" / "a.ts").write_text("export const ok = 1;\n", encoding="utf-8")
    code, out, _ = run_cli("check", "--all", "--json")
    assert code == 0
    code, out, _ = run_cli("gate", "--all", "--verify-only", "--format", "json")
    assert code == 0 and json.loads(out)["ok"] is True


def test_strategy_rejects_redundant_and_duplicate(run_cli, home, examples_dir):
    """没调严的单规则包策略（= 直接绑规则包）和与已有策略一模一样的重复策略都要被拦下。"""
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0

    # 1) 裸策略：1 个规则包、没升级、没要求本人确认 → 和直接绑规则包一模一样，不需要建策略
    code, out, err = run_cli("strategy", "set", "noop", "--rulepacks", "art.pixel-basics")
    assert code == 2 and "无需创建策略" in err and "art.pixel-basics" in err
    assert not (home / "strategies" / "noop.json").exists()

    # 2) 加一点调严（升级一条提醒）→ 允许建
    code, out, _ = run_cli(
        "strategy", "set", "strict", "--name", "严格版",
        "--rulepacks", "art.pixel-basics", "--override", "art.png.max_size=block",
    )
    assert code == 0

    # 3) 换一个 id、实质（规则包 + 升级 + 确认要求）完全相同 → 拦下，并指名已有那个
    code, out, err = run_cli(
        "strategy", "set", "strict-copy", "--name", "再来一个严格版",
        "--rulepacks", "art.pixel-basics", "--override", "art.png.max_size=block",
    )
    assert code == 2 and "配置相同" in err and "strict" in err
    assert not (home / "strategies" / "strict-copy.json").exists()

    # 4) 改点实质（再加「要求本人确认」）→ 允许
    code, out, _ = run_cli(
        "strategy", "set", "strict-2", "--rulepacks", "art.pixel-basics",
        "--override", "art.png.max_size=block", "--require-review", "release",
    )
    assert code == 0

    # 5) 同一个 id 自己改名字不算重复
    code, out, _ = run_cli(
        "strategy", "set", "strict", "--name", "严格版（改名）",
        "--rulepacks", "art.pixel-basics", "--override", "art.png.max_size=block",
    )
    assert code == 0
