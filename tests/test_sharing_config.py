"""Item 6 (P3): rulepack sharing dir (integrity + signature) and config.toml editor."""

import hashlib
import json
import os
import stat
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from supervision.server import create_server


def _http(port, method, path, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ctype else raw.decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return e.code, raw.decode("utf-8", errors="replace")


def test_keygen_signed_share_browse_pull_flow(run_cli, home, tmp_path, examples_dir, monkeypatch):
    monkeypatch.delenv("SUPERVISION_SIGNING_KEY", raising=False)
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0

    # keygen：0600 密钥、key_id、重复需 --force
    code, out, _ = run_cli("keygen", "--json")
    assert code == 0
    info = json.loads(out)
    key_file = Path(info["path"])
    assert key_file == home / "signing.key" and key_file.is_file()
    assert len(info["key_id"]) == 8
    assert len(key_file.read_text().strip()) == 64
    if os.name == "posix":
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    code, out, err = run_cli("keygen")
    assert code == 2 and "已存在" in err
    assert run_cli("keygen", "--force")[0] == 0
    new_key_id = json.loads(run_cli("keygen", "--force", "--json")[1])["key_id"]

    # share → zip + index（完整性哈希 + HMAC 签名）
    share_dir = tmp_path / "shared-packs"
    code, out, _ = run_cli("rulepack", "share", "art.pixel-basics", "--dir", str(share_dir), "--json")
    assert code == 0
    res = json.loads(out)
    assert res["signed"] is True
    entry = res["entry"]
    assert entry["id"] == "art.pixel-basics" and entry["version"] == "1.0.0"
    assert len(entry["hash"]) == 64 and len(entry["signature"]) == 64
    assert entry["key_id"] == new_key_id and entry["sig_alg"] == "hmac-sha256"
    assert (share_dir / "art.pixel-basics-1.0.0.zip").is_file()
    assert (share_dir / "index.json").is_file()

    code, out, _ = run_cli("rulepack", "browse", "--dir", str(share_dir), "--json")
    packs = json.loads(out)["packs"]
    assert [p["id"] for p in packs] == ["art.pixel-basics"]
    code, out, _ = run_cli("rulepack", "browse", "--dir", str(share_dir))
    assert "art.pixel-basics" in out and new_key_id in out

    # 另一台机器（有同一密钥）pull → 完整性 + 签名 verified
    home2 = tmp_path / "home2"
    home2.mkdir()
    (home2 / "signing.key").write_text(key_file.read_text(), encoding="utf-8")
    monkeypatch.setenv("SUPERVISION_HOME", str(home2))
    code, out, _ = run_cli("rulepack", "pull", "art.pixel-basics", "--dir", str(share_dir), "--json")
    assert code == 0
    pulled = json.loads(out)
    assert pulled["integrity"] == "ok" and pulled["signature"] == "verified"
    assert pulled["imported"]["pack"]["verified"] is True
    code, out, _ = run_cli("rulepack", "list", "--json")
    assert [p["id"] for p in json.loads(out)["packs"]] == ["art.pixel-basics"]

    # 没有密钥的机器：签名跳过但明确提示，完整性仍校验
    home3 = tmp_path / "home3"
    monkeypatch.setenv("SUPERVISION_HOME", str(home3))
    code, out, _ = run_cli("rulepack", "pull", "art.pixel-basics", "--dir", str(share_dir), "--json")
    assert code == 0
    skipped = json.loads(out)
    assert skipped["signature"] == "skipped_no_key"
    assert any("未配置签名密钥" in w for w in skipped["warnings"])
    assert skipped["imported"]["pack"]["verified"] is True


def test_unsigned_share_and_tamper_detection(run_cli, home, tmp_path, examples_dir, monkeypatch):
    monkeypatch.delenv("SUPERVISION_SIGNING_KEY", raising=False)
    assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / "art.pixel-basics"))[0] == 0

    share_dir = tmp_path / "share2"
    # 无密钥 → 未签名分享
    code, out, _ = run_cli("rulepack", "share", "art.pixel-basics", "--dir", str(share_dir), "--json")
    assert code == 0
    res = json.loads(out)
    assert res["signed"] is False and "signature" not in res["entry"]
    zip_path = share_dir / "art.pixel-basics-1.0.0.zip"

    # 篡改 zip 内容 → 完整性校验失败
    original = zip_path.read_bytes()
    zip_path.write_bytes(original + b"tampered")
    home2 = tmp_path / "home2"
    monkeypatch.setenv("SUPERVISION_HOME", str(home2))
    code, out, err = run_cli("rulepack", "pull", "art.pixel-basics", "--dir", str(share_dir))
    assert code == 2 and "完整性校验失败" in err
    assert not (home2 / "rulepacks" / "art.pixel-basics@1.0.0").exists()

    # 恢复 zip → pull 成功，提示未签名
    zip_path.write_bytes(original)
    code, out, _ = run_cli("rulepack", "pull", "art.pixel-basics", "--dir", str(share_dir), "--json")
    assert code == 0
    res = json.loads(out)
    assert res["signature"] == "unsigned"
    assert any("未签名" in w for w in res["warnings"])

    # 未知规则包
    code, out, err = run_cli("rulepack", "pull", "ghost.pack", "--dir", str(share_dir))
    assert code == 2 and "没有该规则包" in err

    # 有签名时：篡改 zip 且同步改索引哈希（绕过完整性）→ 签名校验失败
    monkeypatch.setenv("SUPERVISION_HOME", str(home))
    assert run_cli("keygen")[0] == 0
    signed_dir = tmp_path / "share3"
    assert run_cli("rulepack", "share", "art.pixel-basics", "--dir", str(signed_dir))[0] == 0
    z2 = signed_dir / "art.pixel-basics-1.0.0.zip"
    z2.write_bytes(z2.read_bytes() + b"x")
    index_path = signed_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["packs"][0]["hash"] = hashlib.sha256(z2.read_bytes()).hexdigest()  # 攻击者重写哈希
    index_path.write_text(json.dumps(index), encoding="utf-8")
    home3 = tmp_path / "home3"
    home3.mkdir()
    (home3 / "signing.key").write_text((home / "signing.key").read_text(), encoding="utf-8")
    monkeypatch.setenv("SUPERVISION_HOME", str(home3))
    code, out, err = run_cli("rulepack", "pull", "art.pixel-basics", "--dir", str(signed_dir))
    assert code == 2 and "签名校验失败" in err


def test_config_command_and_gui_api(run_cli, home, tmp_path):
    # CLI：文件不存在 → 输出示例
    code, out, _ = run_cli("config", "--json")
    data = json.loads(out)
    assert data["exists"] is False and data["parsed"] == {}
    assert data["path"].endswith("config.toml")
    code, out, _ = run_cli("config")
    assert "不存在" in out and "require_review" in out and "[llm]" in out

    # 写一个带语法错误的配置 → CLI 报告行号
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("[llm]\nthis is not toml\n", encoding="utf-8")
    code, out, _ = run_cli("config", "--json")
    data = json.loads(out)
    assert data["exists"] is True and any("第 2 行" in e for e in data["errors"])

    srv = create_server(home, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        code, cfg = _http(port, "GET", "/api/v1/config")
        assert code == 200 and cfg["ok"] is True and cfg["exists"] is True
        assert any("第 2 行" in e for e in cfg["errors"])

        good = (
            "[llm]\n"
            "enabled = true\n"
            'protocol = "anthropic"\n'
            'base_url = "http://127.0.0.1:1"\n'
            'model = "m"\n'
            "[gate]\n"
            'require_review = ["release", "export"]\n'
            "[server]\n"
            "port = 9300\n"
        )
        code, saved = _http(port, "POST", "/api/v1/config", {"text": good})
        assert code == 200 and saved["ok"] is True
        assert saved["parsed"]["llm"]["enabled"] is True
        assert saved["parsed"]["llm"]["protocol"] == "anthropic"
        assert saved["parsed"]["gate"]["require_review"] == ["release", "export"]
        assert saved["parsed"]["server"]["port"] == 9300
        assert (home / "config.toml").read_text(encoding="utf-8") == good

        code, cfg2 = _http(port, "GET", "/api/v1/config")
        assert cfg2["exists"] is True and cfg2["errors"] == []
        assert cfg2["parsed"]["gate"]["require_review"] == ["release", "export"]

        code, err = _http(port, "POST", "/api/v1/config", {"text": "broken line without equals\n"})
        assert code == 400 and any("第 1 行" in e for e in err["errors"])
        code, err = _http(port, "POST", "/api/v1/config", {"text": 123})
        assert code == 400

        code, html = _http(port, "GET", "/settings")
        for token in ("模型设置", 'id="llm-save"', 'id="gate-save"', 'id="gate-req"', "require_review", 'id="mcp-copy"'):
            assert token in html, token
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)
