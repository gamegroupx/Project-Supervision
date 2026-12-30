"""Batch 1 (P4 arch): project lock, persisted filecache, LLM usage accounting, report retention."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import supervision.snapshot as snap_mod
from supervision import rulepack as rp
from supervision.config import ConfigError, load_registry
from supervision.gate import run_gate
from supervision.service import add_project, perform_check
from supervision.state import project_lock


# ---------------------------------------------------------------- cross-process lock


def test_project_lock_serializes_and_times_out(tmp_path):
    home = tmp_path / "home"
    with project_lock(home, "p1", timeout=1.0):
        result = {}

        def other():
            try:
                with project_lock(home, "p1", timeout=0.3):
                    result["got"] = True
            except ConfigError as e:
                result["err"] = str(e)

        t = threading.Thread(target=other)
        t.start()
        t.join(5)
        assert "err" in result and "占用" in result["err"]
    # 释放后可再次获取
    with project_lock(home, "p1", timeout=1.0):
        pass


def _demo_pack(tmp_path):
    base = tmp_path / "pack"
    base.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "rulepack/v0",
        "id": "arch.pack",
        "name": "Arch Pack",
        "version": "1.0.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "arch.no_debug",
                "severity": "warn",
                "kind": "builtin",
                "when": {"include": ["**/*.ts"]},
                "check": {"type": "forbidden_regex", "pattern": r"console\.log\("},
            }
        ],
    }
    (base / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
    return base


# ---------------------------------------------------------------- persisted filecache


def test_persisted_filecache_avoids_rehash_and_gate_uses_it(tmp_path, home, monkeypatch):
    pack_dir = _demo_pack(tmp_path)
    assert rp.import_rulepack(pack_dir, home)["installed"] is True

    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    for i in range(5):
        (game / "src" / f"f{i}.ts").write_text(f"export const v{i} = {i};\n", encoding="utf-8")
    created, entry = add_project(home, str(game), rulepacks=["arch.pack"])

    hashed = {"n": 0}
    real = snap_mod._sha256_file

    def counting(path):
        hashed["n"] += 1
        return real(path)

    monkeypatch.setattr(snap_mod, "_sha256_file", counting)

    first = perform_check(home, entry)
    assert hashed["n"] == 5
    assert (home / "projects" / entry["id"] / "filecache.json").is_file()
    assert first.exit_code == 0

    # 无变更的第二次 check：全部命中缓存，0 次重哈希，manifest 一致
    hashed["n"] = 0
    second = perform_check(home, entry)
    assert hashed["n"] == 0
    assert second.report["manifest_hash"] == first.report["manifest_hash"]

    # gate verify-only 也使用缓存
    hashed["n"] = 0
    config = __import__("supervision.config", fromlist=["ProjectConfig"]).ProjectConfig()
    result = run_gate(home, entry["id"], game, config, verify_only=True)
    assert hashed["n"] == 0
    assert result.payload["ok"] is True

    # 改一个文件 → 只重哈希 1 个，manifest 变化
    hashed["n"] = 0
    (game / "src" / "f0.ts").write_text("console.log('changed');\n", encoding="utf-8")
    third = perform_check(home, entry)
    assert hashed["n"] == 1
    assert third.report["manifest_hash"] != first.report["manifest_hash"]
    assert third.report["findings"][0]["rule_id"] == "arch.no_debug"


# ---------------------------------------------------------------- LLM usage accounting


def _start_llm_mock():
    state = {"calls": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            state["calls"] += 1
            data = json.dumps(
                {
                    "choices": [{"message": {"content": "[]"}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def test_llm_usage_recorded_and_cache_hit_not_double_counted(run_cli, home, tmp_path):
    srv, state = _start_llm_mock()
    try:
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.toml").write_text(
            "[llm]\nenabled = true\nprotocol = \"openai\"\n"
            f'base_url = "http://127.0.0.1:{srv.server_address[1]}/v1"\n'
            'api_key = "k"\nmodel = "mock-model"\n',
            encoding="utf-8",
        )
        pack = tmp_path / "llm-pack"
        pack.mkdir()
        manifest = {
            "schema": "rulepack/v0",
            "id": "llm.usage",
            "name": "LLM",
            "version": "1.0.0",
            "targets": ["any"],
            "rules": [
                {
                    "id": "llm.usage.review",
                    "severity": "review",
                    "kind": "llm",
                    "when": {"include": ["**/*.md"]},
                    "check": {"prompt": "p", "rubric": "r"},
                }
            ],
        }
        (pack / "rulepack.json").write_text(json.dumps(manifest), encoding="utf-8")
        assert run_cli("rulepack", "import", str(pack))[0] == 0
        game = tmp_path / "game"
        game.mkdir()
        (game / "notes.md").write_text("# notes\n", encoding="utf-8")
        (game / ".supervision").mkdir()
        (game / ".supervision" / "project.json").write_text(
            json.dumps({"schema": "project/v0", "rulepacks": ["llm.usage"], "trust": {"llm": True}}),
            encoding="utf-8",
        )
        assert run_cli("add", str(game), "--id", "usage-game")[0] == 0

        assert run_cli("check", "--project", "usage-game")[0] == 0
        usage_file = home / "projects" / "usage-game" / "llm-usage.json"
        usage = json.loads(usage_file.read_text(encoding="utf-8"))
        assert usage["calls"] == 1
        assert usage["prompt_tokens"] == 120 and usage["completion_tokens"] == 30
        assert usage["by_model"]["mock-model"]["calls"] == 1

        # 同快照再查 → 缓存命中，不再计费
        assert run_cli("check", "--project", "usage-game")[0] == 0
        usage = json.loads(usage_file.read_text(encoding="utf-8"))
        assert usage["calls"] == 1 and state["calls"] == 1

        # 内容变更 → 新调用累计
        (game / "notes.md").write_text("# notes v2\n", encoding="utf-8")
        assert run_cli("check", "--project", "usage-game")[0] == 0
        usage = json.loads(usage_file.read_text(encoding="utf-8"))
        assert usage["calls"] == 2 and usage["prompt_tokens"] == 240 and state["calls"] == 2
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- report retention


def test_report_retention_keeps_newest(run_cli, home, tmp_path):
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("[storage]\nkeep_reports = 5\n", encoding="utf-8")
    pack = _demo_pack(tmp_path)
    assert rp.import_rulepack(pack, home)["installed"] is True
    game = tmp_path / "game"
    (game / "src").mkdir(parents=True)
    (game / "src" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
    assert run_cli("add", str(game), "--rulepacks", "arch.pack")[0] == 0

    for i in range(8):
        (game / "src" / "a.ts").write_text(f"export const a = {i};\n", encoding="utf-8")
        assert run_cli("check", "--project", str(game))[0] == 0

    rdir = home / "projects" / "game" / "reports"
    assert len(list(rdir.glob("*.json"))) == 5
    assert len(list(rdir.glob("*.md"))) == 5
    state = json.loads((home / "projects" / "game" / "state.json").read_text(encoding="utf-8"))
    assert (rdir / state["last_report"].split("/")[-1]).is_file()
