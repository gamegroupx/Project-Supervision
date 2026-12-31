"""Item 5 (P3): optional LLM extraction of prose gates/redlines during methodology import."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NARRATIVE_MD = """# 发布评审方法论 v1.0

## 核心规则

- 发布前必须核对发布清单（未核对不得发版）
- 回滚方案必须提前写清

## 门禁

| 编号 | 名称 | 类型 | 检查方式 / 命令 | 失败怎么改 | 章节 |
| --- | --- | --- | --- | --- | --- |
| G-REV-1 | 已有表格门禁 | Warn | 人工检查 | 补齐 | §2 |

## 红线

| # | 红线 | 为什么 |
| --- | --- | --- |
| R1 | 已有红线 | 原因 |
"""


def _start_mock(content, status=200):
    state = {"calls": [], "content": content, "status": status}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            try:
                state["calls"].append(json.loads(raw))
            except Exception:  # noqa: BLE001
                state["calls"].append(None)
            if state["status"] != 200:
                data = json.dumps({"error": "mock failure"}).encode()
                self.send_response(state["status"])
            else:
                data = json.dumps({"choices": [{"message": {"content": state["content"]}}]}).encode()
                self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def _write_llm_config(home, port):
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(
        "[llm]\n"
        "enabled = true\n"
        'protocol = "openai"\n'
        f'base_url = "http://127.0.0.1:{port}/v1"\n'
        'api_key = "test-key"\n'
        'model = "mock-model"\n',
        encoding="utf-8",
    )


MOCK_CONTENT = json.dumps(
    {
        "gates": [
            {"id": "G-REV-1", "name": "重复的表格门禁不应重复加入", "type": "Warn"},
            {"id": "G-PROSE-1", "name": "散文里的发布清单", "type": "block", "checker": "人工核对发布清单", "fix": "补齐发布清单后再发版", "section": "§3"},
            {"id": "bad id", "name": "非法 id 自动规范化", "type": "weird"},
            {"name": "缺 id 用名字生成", "type": "Review"},
        ],
        "redlines": [
            {"id": "R1", "text": "与已有 R1 冲突的条目自动分配新编号"},
            {"id": "R3", "text": "新红线三", "why": "why3"},
            {"text": "无 id 红线"},
        ],
    },
    ensure_ascii=False,
)


def test_extract_llm_requires_llm_config(run_cli, tmp_path):
    md = tmp_path / "guide.md"
    md.write_text(NARRATIVE_MD, encoding="utf-8")
    code, out, err = run_cli("methodology", "import", str(md), "--extract-llm")
    assert code == 2
    assert "[llm]" in err and "LLM" in err


def test_extract_llm_merges_proposed_gates_and_redlines(run_cli, home, tmp_path):
    srv, state = _start_mock(MOCK_CONTENT)
    try:
        port = srv.server_address[1]
        _write_llm_config(home, port)
        md = tmp_path / "guide.md"
        md.write_text(NARRATIVE_MD, encoding="utf-8")
        code, out, err = run_cli("methodology", "import", str(md), "--extract-llm")
        assert code == 0, err
        assert "待人工确认" in out

        index = json.loads((home / "methodologies" / "index.json").read_text(encoding="utf-8"))
        meta = index["methodologies"]["guide"]
        assert meta["gate_count"] == 4  # 原 1 条表格门禁 + LLM 3 条（重复的 G-REV-1 被跳过）
        assert meta["redline_count"] == 4  # 原 R1 + LLM 3 条

        code, out, _ = run_cli("methodology", "show", "guide", "--json")
        data = json.loads(out)["methodology"]
        assert data["llm_extract"]["gates_added"] == 3
        assert data["llm_extract"]["redlines_added"] == 3
        assert "G-PROSE-1" in data["llm_extract"]["proposed_ids"]

        gates = {g["id"]: g for g in data["gates"]}
        assert "G-REV-1" in gates and not gates["G-REV-1"].get("proposed")  # 原表格门禁保持
        prose = gates["G-PROSE-1"]
        assert prose["proposed"] is True and prose["source"] == "llm-extract"
        assert prose["type"] == "Block"  # block → 规范化
        assert prose["fix"] == "补齐发布清单后再发版"
        assert "G-BAD-ID" in gates and gates["G-BAD-ID"]["type"] == "Review"
        assert gates["G-BAD-ID"]["proposed"] is True
        assert "G-ID" in gates  # 缺 id → 用 name 规范化

        redlines = {r["id"]: r for r in data["redlines"]}
        assert redlines["R1"]["text"] == "已有红线"  # 原红线未被覆盖
        assert redlines["R2"]["proposed"] is True  # 冲突 id 重分配
        assert redlines["R3"]["text"] == "新红线三"
        assert redlines["R4"]["proposed"] is True  # 无 id 自动分配

        checklist = (home / "methodologies" / "guide@1.0.0" / "CHECKLIST.md").read_text(encoding="utf-8")
        assert "G-PROSE-1" in checklist
        assert "（LLM 抽取，待人工确认）" in checklist
        assert "需人工确认后方可作为审计依据" in checklist

        code, out, _ = run_cli("methodology", "show", "guide")
        assert "由 LLM 抽取，待人工确认" in out

        # 请求体包含文档正文
        assert len(state["calls"]) == 1
        sent = state["calls"][0]["messages"][1]["content"]
        assert "发布评审方法论" in sent and "核心规则" in sent
    finally:
        srv.shutdown()
        srv.server_close()


def test_extract_llm_failure_is_reported(run_cli, home, tmp_path):
    srv, state = _start_mock("x", status=500)
    try:
        _write_llm_config(home, srv.server_address[1])
        md = tmp_path / "guide.md"
        md.write_text(NARRATIVE_MD, encoding="utf-8")
        code, out, err = run_cli("methodology", "import", str(md), "--extract-llm")
        assert code == 2
        assert "LLM 抽取失败" in err and "HTTP 500" in err
    finally:
        srv.shutdown()
        srv.server_close()
