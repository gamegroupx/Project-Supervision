"""P2-1: llm rules against a local mock OpenAI/Anthropic-compatible server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = "sk-do-not-send-this-to-llm-987654"


def start_mock(protocol="openai", content="[]", status=200):
    state = {"protocol": protocol, "content": content, "status": status, "calls": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            try:
                body = json.loads(raw)
            except Exception:  # noqa: BLE001
                body = None
            state["calls"].append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
            )
            if state["status"] != 200:
                data = json.dumps({"error": {"message": "mock failure"}}).encode()
                self.send_response(state["status"])
            else:
                if state["protocol"] == "openai":
                    resp = {"choices": [{"message": {"content": state["content"]}}]}
                else:
                    resp = {"content": [{"type": "text", "text": state["content"]}]}
                data = json.dumps(resp).encode()
                self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def _write_llm_config(home, base_url, protocol="openai", enabled=True, max_calls=4, max_input_chars=4000):
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(
        "[llm]\n"
        f"enabled = {'true' if enabled else 'false'}\n"
        f'protocol = "{protocol}"\n'
        f'base_url = "{base_url}"\n'
        'api_key = "test-key"\n'
        'model = "mock-model"\n'
        f"max_calls = {max_calls}\n"
        f"max_input_chars = {max_input_chars}\n",
        encoding="utf-8",
    )


def _make_pack(tmp_path, rules, name="llm-pack"):
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "llm.pack",
        "name": "LLM Pack",
        "version": "1.0.0",
        "targets": ["prd", "any"],
        "rules": rules,
    }
    (base / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return base


def _llm_rule(rule_id="llm.todo_review", severity="block", when=None, rubric="检查是否有未完成 TODO"):
    return {
        "id": rule_id,
        "title": "LLM 评审",
        "severity": severity,
        "kind": "llm",
        "when": when or {"include": ["**/*.md"]},
        "check": {"prompt": "评审以下文档", "rubric": rubric},
        "message": "LLM 评审建议",
        "fix": "按建议修改",
    }


def _game(tmp_path, files=None, trust_llm=True, name="game", mounted=True):
    game = tmp_path / name
    for rel, content in (files or {"docs/notes.md": "# Notes\nTODO 待办\n"}).items():
        p = game / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    (game / ".supervision").mkdir(exist_ok=True)
    cfg = {"schema": "project/v0", "trust": {"llm": trust_llm}}
    if mounted:
        cfg["rulepacks"] = ["llm.pack"]
    (game / ".supervision" / "project.json").write_text(json.dumps(cfg), encoding="utf-8")
    return game


def _setup(run_cli, tmp_path, rules=None):
    pack = _make_pack(tmp_path, rules or [_llm_rule()])
    code, out, err = run_cli("rulepack", "import", str(pack))
    assert code == 0, err
    game = _game(tmp_path)
    assert run_cli("add", str(game))[0] == 0
    return game, pack


# ---------------------------------------------------------------- disabled / trust gates


def test_llm_disabled_without_config_is_skipped(run_cli, home, tmp_path):
    game, _pack = _setup(run_cli, tmp_path)
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert code == 0
    assert report["skipped"][0]["rule_id"] == "llm.todo_review"
    assert "LLM 未启用" in report["skipped"][0]["reason"]


def test_llm_config_enabled_but_project_untrusted_is_skipped(run_cli, home, tmp_path):
    _write_llm_config(home, "http://127.0.0.1:1/v1")
    pack = _make_pack(tmp_path, [_llm_rule()])
    assert run_cli("rulepack", "import", str(pack))[0] == 0
    game = _game(tmp_path, trust_llm=False)
    assert run_cli("add", str(game))[0] == 0
    code, out, _ = run_cli("check", "--project", str(game), "--json")
    report = json.loads(out)
    assert "trust.llm" in report["skipped"][0]["reason"]


# ---------------------------------------------------------------- openai protocol


def test_llm_openai_protocol_full_flow(run_cli, home, tmp_path):
    content = json.dumps(
        [
            {"file": "docs/notes.md", "line": 2, "message": "有一个未完成 TODO", "fix": "处理或标注负责人", "severity": "review"},
            {"message": "整体建议", "severity": "block"},  # llm 强制降级 warn
            {"file": "/etc/passwd", "message": "越界路径被清洗"},
            {"file": "../escape.md", "message": "相对逃逸也被清洗"},
        ]
    )
    # 重新构建带端口的 mock
    srv, st = start_mock("openai", content)
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1")
        game, _pack = _setup(run_cli, tmp_path)
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        assert code == 0  # 全部 advisory，不 block
        assert report["status"] == "yellow"
        assert report["summary"]["block"] == 0
        llm_findings = [f for f in report["findings"] if f["rule_id"] == "llm.todo_review"]
        assert len(llm_findings) == 4
        assert all(f.get("advisory") is True for f in llm_findings)
        assert llm_findings[0]["severity"] == "review" and llm_findings[0]["line"] == 2
        assert llm_findings[0]["fix"] == "处理或标注负责人"
        assert llm_findings[1]["severity"] == "warn"  # block 被降级
        assert llm_findings[2]["file"] is None and llm_findings[3]["file"] is None  # 非法路径清洗

        assert len(st["calls"]) == 1
        call = st["calls"][0]
        assert call["path"] == "/v1/chat/completions"
        assert call["headers"]["authorization"] == "Bearer test-key"
        assert call["body"]["model"] == "mock-model"
        assert call["body"]["messages"][0]["role"] == "system"
        user = call["body"]["messages"][1]["content"]
        assert "docs/notes.md" in user and "TODO 待办" in user and "检查是否有未完成 TODO" in user
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- anthropic protocol


def test_llm_anthropic_protocol(run_cli, home, tmp_path):
    srv, st = start_mock(
        "anthropic", json.dumps([{"file": "docs/notes.md", "message": "Anthropic 建议"}])
    )
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}", protocol="anthropic")
        game, _pack = _setup(run_cli, tmp_path)
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        finding = [f for f in report["findings"] if f["rule_id"] == "llm.todo_review"][0]
        assert finding["message"] == "Anthropic 建议" and finding["advisory"] is True
        call = st["calls"][0]
        assert call["path"] == "/v1/messages"
        assert call["headers"]["x-api-key"] == "test-key"
        assert call["headers"]["anthropic-version"] == "2023-06-01"
        assert call["body"]["system"] and call["body"]["messages"][0]["role"] == "user"
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- cache / budget / truncation / errors


def test_llm_same_snapshot_cached_no_second_spend(run_cli, home, tmp_path):
    srv, st = start_mock("openai", json.dumps([{"file": "docs/notes.md", "message": "缓存命中"} ]))
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1")
        game, _pack = _setup(run_cli, tmp_path)

        code, out, _ = run_cli("check", "--project", str(game), "--json")
        r1 = json.loads(out)
        assert len(st["calls"]) == 1
        assert r1["findings"][0]["message"] == "缓存命中"

        # 同一快照再查：命中持久化缓存，不再花钱
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        r2 = json.loads(out)
        assert len(st["calls"]) == 1
        assert r2["findings"][0]["message"] == "缓存命中"
        cache = json.loads((home / "projects" / "game" / "llm-cache.json").read_text(encoding="utf-8"))
        assert len(cache["entries"]) == 1

        # 内容变更 → 新快照 → 再次调用
        (game / "docs" / "notes.md").write_text("# Notes\nTODO 新内容\n", encoding="utf-8")
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        assert len(st["calls"]) == 2
        assert len(json.loads((home / "projects" / "game" / "llm-cache.json").read_text())["entries"]) == 2
    finally:
        srv.shutdown()
        srv.server_close()


def test_llm_budget_max_calls_per_run(run_cli, home, tmp_path):
    srv, st = start_mock("openai", "[]")
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1", max_calls=1)
        rules = [
            _llm_rule("llm.first", rubric="规则一"),
            _llm_rule("llm.second", rubric="规则二"),
        ]
        game, _pack = _setup(run_cli, tmp_path, rules=rules)

        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        assert len(st["calls"]) == 1
        assert len(report["skipped"]) == 1
        assert report["skipped"][0]["rule_id"] == "llm.second"
        assert "预算" in report["skipped"][0]["reason"]

        # 提高预算后重跑：第一条走缓存不花钱，第二条补齐调用
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1", max_calls=2)
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        assert len(st["calls"]) == 2
        assert report["skipped"] == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_llm_input_truncated_and_sensitive_never_sent(run_cli, home, tmp_path):
    srv, st = start_mock("openai", "[]")
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1", max_input_chars=600)
        game, _pack = _setup(
            run_cli,
            tmp_path,
            rules=[_llm_rule(when={"include": ["**/*"]}, rubric="通用评审")],
        )
        # _setup 已创建 game；追加超大文档与敏感文件
        (game / "docs" / "big.md").write_text("A" * 5000 + "\nTAIL_MARKER\n", encoding="utf-8")
        (game / ".env").write_text(f"API_KEY={SECRET}\n", encoding="utf-8")
        (game / "cert.pem").write_text(SECRET + "\n", encoding="utf-8")

        code, out, _ = run_cli("check", "--project", str(game), "--json")
        assert len(st["calls"]) == 1
        user = st["calls"][0]["body"]["messages"][1]["content"]
        assert "…（截断）" in user or "其余文件已截断" in user
        assert SECRET not in user
        assert ".env" not in user and "cert.pem" not in user
        # 总输入受 max_input_chars 限制（加上系统前缀开销留余量）
        assert len(user) < 600 + 1500
    finally:
        srv.shutdown()
        srv.server_close()


def test_llm_http_error_and_bad_output_become_error_findings(run_cli, home, tmp_path):
    srv, st = start_mock("openai", "x", status=500)
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1")
        game, _pack = _setup(run_cli, tmp_path)
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        finding = report["findings"][0]
        assert finding["status"] == "error"
        assert "HTTP 500" in finding["message"]
        assert code == 0  # error 不算 block
    finally:
        srv.shutdown()
        srv.server_close()

    srv2, st2 = start_mock("openai", "这不是 JSON")
    try:
        port = srv2.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1")
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        finding = report["findings"][0]
        assert finding["status"] == "error"
        assert "LLM 调用失败" in finding["message"]
    finally:
        srv2.shutdown()
        srv2.server_close()


def test_llm_no_matching_files_passes_without_call(run_cli, home, tmp_path):
    srv, st = start_mock("openai", "[]")
    try:
        port = srv.server_address[1]
        _write_llm_config(home, f"http://127.0.0.1:{port}/v1")
        game, _pack = _setup(
            run_cli, tmp_path, rules=[_llm_rule(when={"include": ["**/*.py"]})]
        )
        code, out, _ = run_cli("check", "--project", str(game), "--json")
        report = json.loads(out)
        assert code == 0
        assert report["findings"] == [] and report["skipped"] == []
        assert report["summary"]["pass"] == 1
        assert st["calls"] == []
    finally:
        srv.shutdown()
        srv.server_close()
