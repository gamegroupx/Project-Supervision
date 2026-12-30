#!/usr/bin/env python3
"""Smoke test for the supervision MCP stdio server (P2-5).

Spawns `python -m supervision mcp`, speaks newline-delimited JSON-RPC 2.0:
initialize → tools/list → tools/call (rulepack_list / status) → unknown method.
Exit 0 when every check passes.

Usage:
    python scripts/smoke_mcp.py
    SUPERVISION_HOME=/tmp/sup-home python scripts/smoke_mcp.py
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(ROOT))
    proc = subprocess.Popen(
        [sys.executable, "-m", "supervision", "mcp"],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    def send(obj):
        proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        proc.stdin.flush()

    def recv():
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP server closed stdout unexpectedly")
        return json.loads(line)

    failures = []

    def check(name, cond, detail=""):
        if cond:
            print(f"  ✓ {name}")
        else:
            failures.append(f"{name}: {detail}")
            print(f"  ✗ {name} {detail}")

    try:
        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "smoke_mcp", "version": "1.0"},
                },
            }
        )
        resp = recv()
        init_result = resp.get("result", {})
        check("initialize → serverInfo", init_result.get("serverInfo", {}).get("name") == "supervision", resp)
        instr = init_result.get("instructions") or ""
        check("initialize → instructions（MCP 规则）", "gate" in instr and "签核" in instr, instr[:80])

        send({"jsonrpc": "2.0", "method": "notifications/initialized"})  # notification: no reply

        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        resp = recv()
        names = [t["name"] for t in resp.get("result", {}).get("tools", [])]
        expected = [
            "supervision_status",
            "supervision_check",
            "supervision_report",
            "supervision_rulepack_list",
            "supervision_methodology_list",
            "supervision_methodology_apply",
            "supervision_add_project",
            "supervision_import_rulepack",
            "supervision_import_methodology",
            "supervision_attach",
            "supervision_gate",
            "supervision_waive",
            "supervision_baseline",
            "supervision_relocate_project",
            "supervision_signoff",
            "supervision_remove_project",
            "supervision_doctor",
            "supervision_insights",
            "supervision_demo",
            "supervision_config",
            "supervision_rulepack_create",
            "supervision_rulepack_export",
            "supervision_rulepack_remove",
            "supervision_compose_rulepack",
            "supervision_methodology_remove",
            "supervision_set_paused",
            "supervision_journal",
            "supervision_agent_hooks",
            "supervision_allow_command",
            "supervision_brief",
            "supervision_guidance",
        ]
        check("tools/list → 31 tools", names == expected, names)

        send(
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {"name": "supervision_methodology_list", "arguments": {}},
            }
        )
        resp = recv()
        payload = json.loads(resp["result"]["content"][0]["text"])
        check("tools/call methodology_list", payload.get("ok") is True and "methodologies" in payload, payload)

        send(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "supervision_rulepack_list", "arguments": {}},
            }
        )
        resp = recv()
        payload = json.loads(resp["result"]["content"][0]["text"])
        check("tools/call rulepack_list", payload.get("ok") is True and "packs" in payload, payload)

        send(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "supervision_status", "arguments": {}},
            }
        )
        resp = recv()
        payload = json.loads(resp["result"]["content"][0]["text"])
        check("tools/call status", payload.get("ok") is True and "projects" in payload, payload)

        send(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "supervision_check", "arguments": {"project": "no-such-project"}},
            }
        )
        resp = recv()
        payload = json.loads(resp["result"]["content"][0]["text"])
        check("tools/call check unknown project → isError", resp["result"].get("isError") is True and payload.get("ok") is False, resp)

        send({"jsonrpc": "2.0", "id": 61, "method": "resources/list"})
        resp = recv()
        uris = [r.get("uri") for r in (resp.get("result") or {}).get("resources", [])]
        check("resources/list → 含 rulepacks 资源", "supervision://rulepacks" in uris, uris)

        send({"jsonrpc": "2.0", "id": 62, "method": "prompts/list"})
        resp = recv()
        pnames = [p.get("name") for p in (resp.get("result") or {}).get("prompts", [])]
        check("prompts/list → project-review", "project-review" in pnames, pnames)

        send({"jsonrpc": "2.0", "id": 6, "method": "nope/unknown"})
        resp = recv()
        check("unknown method → -32601", resp.get("error", {}).get("code") == -32601, resp)
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if failures:
        print(f"\nFAILED: {len(failures)} check(s)")
        return 1
    print("\nsmoke_mcp: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
