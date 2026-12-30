"""Batch 4 (P4): governance insights + standalone HTML report card."""

import datetime
import json
import shutil
import threading
import urllib.request

from supervision.insights import build_insights, render_report_html
from supervision.server import create_server

SOON = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
SLIGHT = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()


def test_insights_cli_and_gate_ledgers(run_cli, home, tmp_path, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    quest = tmp_path / "pixel-quest"
    farm = tmp_path / "tiny-farm"
    shutil.copytree(examples_dir / "games" / "pixel-quest", quest)
    shutil.copytree(examples_dir / "games" / "tiny-farm", farm)
    assert run_cli("add", str(quest))[0] == 0
    assert run_cli("add", str(farm))[0] == 0
    assert run_cli("check", "--project", "pixel-quest")[0] == 1
    assert run_cli("check", "--project", "tiny-farm")[0] == 0
    assert run_cli(
        "waive", "common.no_debug_leftover", "--glob", "src/*.ts", "--reason", "临期豁免",
        "--expires", SOON, "--project", "pixel-quest",
    )[0] == 0
    assert run_cli(
        "signoff", "art.naming.snake_case", "--reason", "临期签核", "--expires", SLIGHT, "--project", "tiny-farm"
    )[0] == 0

    code, out, _ = run_cli("insights", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["schema"] == "insights/v0"
    projects = {p["id"]: p for p in data["projects"]}
    assert set(projects) == {"pixel-quest", "tiny-farm"}
    q = projects["pixel-quest"]
    assert q["status"] == "red" and len(q["history"]) == 1
    assert q["history"][0]["block"] == 3
    assert any(r["rule_id"] == "art.naming.snake_case" for r in q["top_rules"])
    t = projects["tiny-farm"]
    assert t["status"] == "green" and t["history"][-1]["block"] == 0
    assert t["llm_usage"]["calls"] == 0

    assert data["top_rules"], "全局高频规则不应为空"
    assert any(w["project"] == "pixel-quest" and w["rule"] == "common.no_debug_leftover" for w in data["expiring_waivers"])
    assert any(s["project"] == "tiny-farm" and s["rule"] == "art.naming.snake_case" for s in data["expiring_signoffs"])
    assert data["llm_usage"]["calls"] == 0

    code, out, _ = run_cli("insights")
    assert code == 0
    assert "项目总览" in out and "pixel-quest" in out
    assert "[豁免]" in out and "[签核]" in out
    assert "全局高频规则" in out


def test_report_html_export_and_escaping(run_cli, home, tmp_path, examples_dir):
    for name in ("art.pixel-basics", "common.anti-patterns"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    quest = tmp_path / "quest"
    shutil.copytree(examples_dir / "games" / "pixel-quest", quest)
    assert run_cli("add", str(quest), "--id", "quest")[0] == 0
    assert run_cli("check", "--project", "quest")[0] == 1

    # CLI 导出 HTML
    out_file = tmp_path / "card.html"
    code, out, _ = run_cli("report", "--project", "quest", "--html", "--out", str(out_file), "--json")
    assert code == 0 and json.loads(out)["ok"] is True
    html_text = out_file.read_text(encoding="utf-8")
    assert html_text.startswith("<!doctype html>")
    assert "评审卡 — quest" in html_text
    assert "art.naming.snake_case" in html_text
    assert "重命名为小写" in html_text  # fix 在卡片里
    assert 'class="status">red' in html_text

    # 默认输出路径：报告旁路 .html
    code, out, _ = run_cli("report", "--project", "quest", "--html")
    assert code == 0
    assert "已导出 HTML 评审卡" in out

    # 逃逸测试：消息/修复里的 HTML 必须被转义
    evil = {
        "schema": "report/v0",
        "project": "evil",
        "generated_at": "2026-12-28T00:00:00Z",
        "manifest_hash": "sha256:x",
        "status": "red",
        "rulepacks": [],
        "summary": {"block": 1, "warn": 0, "review": 0, "pass": 0, "waived": 0, "error": 0},
        "findings": [
            {
                "rule_id": "x.y<script>",
                "rulepack": "p",
                "severity": "block",
                "status": "fail",
                "target": "any",
                "file": "<img src=x onerror=alert(1)>",
                "line": None,
                "message": "<script>alert(1)</script>",
                "fix": "<b>fix</b>",
            }
        ],
        "waived": [],
        "skipped": [],
    }
    rendered = render_report_html(evil)
    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "<img src=x" not in rendered and "&lt;img src=x" in rendered
    assert "&lt;b&gt;fix&lt;/b&gt;" in rendered


def test_insights_gui_page_and_report_html_endpoint(home, tmp_path, examples_dir, run_cli):
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "common.anti-patterns"))[0] == 0
    game = tmp_path / "g"
    (game / "src").mkdir(parents=True)
    (game / "docs").mkdir()
    (game / "docs" / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (game / "src" / "a.ts").write_text("console.log(1);\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "common.anti-patterns")[0] == 0
    assert run_cli("check", "--project", str(game))[0] == 1

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/insights", timeout=5) as r:
            data = json.loads(r.read())
        assert data["projects"][0]["id"] == "g" and data["projects"][0]["status"] == "red"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/projects/g/report.html", timeout=5) as r:
            ctype = r.headers.get("Content-Type", "")
            html_text = r.read().decode("utf-8")
        assert ctype.startswith("text/html")
        assert "评审卡 — g" in html_text and "common.no_debug_leftover" in html_text

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/insights", timeout=5) as r:
            page = r.read().decode("utf-8")
        for token in ("跨项目统计", "loadInsights", "到期提醒", "全局高频规则", "/api/v1/insights"):
            assert token in page, token

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/project/g", timeout=5) as r:
            project_page = r.read().decode("utf-8")
        # 不再在页面里放「新窗口打开 HTML 版」链接；报告改为固定高度滚动区（后端 report.html 端点保留）
        assert "HTML 版" not in project_page
        assert 'id="report-body"' in project_page and "report-scroll" in project_page
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/settings", timeout=5) as r:
            settings_page = r.read().decode("utf-8")
        assert "/insights" in settings_page
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)
