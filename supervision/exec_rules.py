"""command / script rule executors (P1-1, P1-2).

- command: 校验白名单（bin + args 前缀，shell=False），子进程执行，超时终止，
  输出截断至 2 KB，解析模式 exit_code / json / json_file。
- script: 规则包自带脚本，未受信任则跳过；stdout 输出 JSON Lines。
  .py 使用当前解释器；.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua 按解释器映射；
  其他语言按首行 `#!` 指明的解释器执行，或直接运行可执行文件。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from urllib.parse import unquote

from .snapshot import PathEscapeError, safe_join

MAX_OUTPUT_MSG = 2048
DEFAULT_COMMAND_TIMEOUT = 120
DEFAULT_SCRIPT_TIMEOUT = 60
INTERPRETERS = {
    ".js": "node",
    ".mjs": "node",
    ".cjs": "node",
    ".sh": "sh",
    ".rb": "ruby",
    ".pl": "perl",
    ".php": "php",
    ".lua": "lua",
}


def tail_output(data, limit=MAX_OUTPUT_MSG):
    text = data.decode("utf-8", errors="replace").strip()
    if len(text) > limit:
        text = "…" + text[-limit:]
    return text


def _msg(rule, detail):
    base = rule.get("message") or rule.get("title")
    if base and detail:
        return f"{base}：{detail}"
    return base or detail or rule.get("id")


def _err(make, rule, detail):
    return {"status": "error", "findings": [make("error", message=_msg(rule, detail), fix=rule.get("fix"))]}


def command_allowed(cmd, allow_list):
    """bin + args_prefix whitelist check. Returns (ok, reason)."""
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) and c for c in cmd):
        return False, "check.cmd 必须是非空字符串数组"
    exe = cmd[0]
    exe_base = os.path.basename(exe.replace("\\", "/"))
    for entry in allow_list or []:
        if not isinstance(entry, dict):
            continue
        bin_name = entry.get("bin")
        if not isinstance(bin_name, str) or not bin_name:
            continue
        if exe != bin_name and exe_base != os.path.basename(bin_name.replace("\\", "/")):
            continue
        prefix = [str(x) for x in (entry.get("args_prefix") or [])]
        if cmd[1 : 1 + len(prefix)] != prefix:
            continue
        return True, None
    hint = '{"bin": %s, "args_prefix": %s}' % (
        json.dumps(cmd[0], ensure_ascii=False),
        json.dumps(cmd[1:], ensure_ascii=False),
    )
    return False, (
        f"命令未列入 commands.allow 白名单，需 bin 与 args 前缀匹配：{' '.join(cmd)}。"
        f"可让 AI 调用 supervision_allow_command 放行，或将 {hint} 加入项目的 commands.allow。"
    )


def _timeout_of(check, default):
    timeout = check.get("timeout_sec", default)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("check.timeout_sec 必须为正数")
    return float(timeout)


def parse_external_findings(text):
    """Parse `{findings: [...]}` / a single Finding object / JSON Lines. Raises ValueError."""
    stripped = (text or "").strip()
    if not stripped:
        return []
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        data = None
        lines = stripped.splitlines()
        out = []
        for i, line in enumerate(lines, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"第 {i} 行不是合法 JSON：{e.msg}")
            if not isinstance(obj, dict):
                raise ValueError(f"第 {i} 行应为 JSON 对象")
            out.append(obj)
        return out
    if isinstance(data, dict):
        if isinstance(data.get("findings"), list):
            return data["findings"]
        return [data]
    if isinstance(data, list):
        return data
    raise ValueError("输出应为 {findings: [...]} 或 JSON Lines")


def merge_external_findings(items, rule, make):
    """Validate external Finding objects and convert via the engine finding factory."""
    out = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第 {idx + 1} 条 Finding 不是对象")
        message = item.get("message")
        if not isinstance(message, str) or not message:
            message = rule.get("message") or rule.get("title") or "外部检查报告了问题"
        file_v = item.get("file")
        if file_v is not None and not isinstance(file_v, str):
            raise ValueError(f"第 {idx + 1} 条 Finding 的 file 必须是字符串")
        line_v = item.get("line")
        if line_v is not None and (not isinstance(line_v, int) or isinstance(line_v, bool) or line_v < 0):
            raise ValueError(f"第 {idx + 1} 条 Finding 的 line 必须是非负整数")
        sev = item.get("severity")
        if sev is not None and sev not in ("block", "warn", "review"):
            raise ValueError(f"第 {idx + 1} 条 Finding 的 severity 非法：{sev!r}")
        status = item.get("status") if item.get("status") in ("fail", "error") else "fail"
        fix_v = item.get("fix") if isinstance(item.get("fix"), str) else rule.get("fix")
        out.append(
            make(status, file=file_v, line=line_v, message=message, fix=fix_v, severity=sev)
        )
    return out


def _sarif_path(uri, root):
    """Normalize a SARIF artifactLocation.uri to a project-relative posix path when possible."""
    u = str(uri or "").strip()
    if u.startswith("file://"):
        u = unquote(u[len("file://"):])
    u = u.replace("\\", "/")
    is_abs = u.startswith("/") or (len(u) >= 3 and u[1] == ":" and u[2] == "/")
    if is_abs:
        try:
            from pathlib import Path as _P

            return _P(u).resolve().relative_to(_P(root).resolve()).as_posix()
        except Exception:  # noqa: BLE001 — outside the project root: keep the uri as-is
            return u
    return u[2:] if u.startswith("./") else u


def parse_sarif_findings(text, root):
    """Parse SARIF 2.1.0 JSON (e.g. from eslint/semgrep/ruff --format sarif) into finding dicts."""
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError as e:
        raise ValueError(f"不是合法 JSON：{e.msg}")
    if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
        raise ValueError("SARIF 顶层应含 runs 数组")
    out = []
    for run in data.get("runs") or []:
        if not isinstance(run, dict):
            continue
        for res in run.get("results") or []:
            if not isinstance(res, dict):
                continue
            if res.get("kind") in ("informational", "notApplicable") or res.get("suppressions"):
                continue
            msg_obj = res.get("message")
            message = (msg_obj.get("text") if isinstance(msg_obj, dict) else str(msg_obj or "")).strip()
            rule_id = str(res.get("ruleId") or "").strip()
            if rule_id and message and not message.startswith(rule_id):
                message = f"[{rule_id}] {message}"
            if not message:
                message = rule_id or "外部检查报告了问题"
            file_v = None
            line_v = None
            locs = res.get("locations") or []
            if isinstance(locs, list) and locs and isinstance(locs[0], dict):
                pl = locs[0].get("physicalLocation") if isinstance(locs[0].get("physicalLocation"), dict) else {}
                art = pl.get("artifactLocation") if isinstance(pl.get("artifactLocation"), dict) else {}
                uri = art.get("uri")
                if isinstance(uri, str) and uri:
                    file_v = _sarif_path(uri, root)
                region = pl.get("region") if isinstance(pl.get("region"), dict) else {}
                sl = region.get("startLine")
                if isinstance(sl, int) and not isinstance(sl, bool) and sl >= 0:
                    line_v = sl
            out.append({"file": file_v, "line": line_v, "message": message})
    return out


def run_command_rule(rule, make, ctx, config):
    check = rule.get("check") or {}
    cmd = check.get("cmd")
    allowed, why = command_allowed(cmd, getattr(config, "commands_allow", []))
    if not allowed:
        return _err(make, rule, f"未执行：{why}")

    parse = check.get("parse", "exit_code")
    if parse not in ("exit_code", "json", "json_file", "sarif"):
        return _err(make, rule, f"check.parse 非法：{parse!r}，支持 exit_code/json/json_file/sarif。")
    try:
        timeout = _timeout_of(check, DEFAULT_COMMAND_TIMEOUT)
    except ValueError as e:
        return _err(make, rule, str(e))
    expect_exit = check.get("expect_exit", 0)
    if not isinstance(expect_exit, int) or isinstance(expect_exit, bool):
        return _err(make, rule, "check.expect_exit 必须是整数")

    cwd_rel = check.get("cwd", ".")
    try:
        cwd = safe_join(ctx.root, cwd_rel)
    except PathEscapeError as e:
        return _err(make, rule, f"未执行：{e}")
    if not cwd.is_dir():
        return _err(make, rule, f"check.cwd 不存在：{cwd_rel}")

    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), shell=False, capture_output=True, timeout=timeout
        )
    except FileNotFoundError:
        return _err(make, rule, f"命令不存在：{cmd[0]}")
    except subprocess.TimeoutExpired:
        return _err(make, rule, f"命令执行超时，超过 {timeout:g} 秒被终止：{' '.join(cmd)}。")
    except OSError as e:
        return _err(make, rule, f"命令执行失败：{e}")

    combined = proc.stdout + (b"\n" + proc.stderr if proc.stderr else b"")
    tail = tail_output(combined)

    if parse == "exit_code":
        if proc.returncode == expect_exit:
            return {"status": "pass", "findings": []}
        detail = f"命令退出码 {proc.returncode}，期望 {expect_exit}。"
        if tail:
            detail += f"：{tail}"
        return {"status": "fail", "findings": [make("fail", message=_msg(rule, detail), fix=rule.get("fix"))]}

    if proc.returncode != expect_exit:
        detail = f"命令退出码 {proc.returncode}，期望 {expect_exit}，其输出不可采用。"
        if tail:
            detail += f"：{tail}"
        return _err(make, rule, detail)

    if parse == "sarif":
        text = proc.stdout.decode("utf-8", errors="replace")
        try:
            items = parse_sarif_findings(text, ctx.root)
            findings = merge_external_findings(items, rule, make)
        except ValueError as e:
            return _err(make, rule, f"SARIF 输出解析失败：{e}")
        status = "fail" if any(f["status"] == "fail" for f in findings) else ("error" if findings else "pass")
        return {"status": status, "findings": findings}

    if parse == "json":
        text = proc.stdout.decode("utf-8", errors="replace")
    else:
        json_file = check.get("json_file")
        if not isinstance(json_file, str) or not json_file:
            return _err(make, rule, "check.json_file 需为相对项目根的路径，parse=json_file 时必填。")
        try:
            target = safe_join(ctx.root, json_file)
        except PathEscapeError as e:
            return _err(make, rule, str(e))
        if not target.is_file():
            return _err(make, rule, f"json_file 不存在：{json_file}")
        try:
            text = target.read_text(encoding="utf-8")
        except OSError as e:
            return _err(make, rule, f"json_file 读取失败：{e}")

    try:
        items = parse_external_findings(text)
        findings = merge_external_findings(items, rule, make)
    except ValueError as e:
        return _err(make, rule, f"输出解析失败：{e}")
    status = "fail" if any(f["status"] == "fail" for f in findings) else ("error" if findings else "pass")
    return {"status": status, "findings": findings}


def shebang_interpreter(script_path):
    """Parse the `#!` line -> interpreter word (handles `#!/usr/bin/env -S python3 -u`)."""
    try:
        with open(script_path, "rb") as f:
            first = f.readline(256)
    except OSError:
        return None
    if not first.startswith(b"#!"):
        return None
    words = first[2:].decode("utf-8", errors="replace").strip().split()
    if not words:
        return None
    if os.path.basename(words[0]) == "env":
        rest = [w for w in words[1:] if not w.startswith("-")]
        return rest[0] if rest else None
    return words[0]


def run_script_rule(rule, make, ctx, config, pack):
    check = rule.get("check") or {}
    entry = check.get("entry")
    if not isinstance(entry, str) or not entry:
        return _err(make, rule, "check.entry 必须是规则包内脚本相对路径")

    trusted = bool(getattr(pack, "trusted_scripts", False)) or bool(
        getattr(config, "trust_scripts", False)
    )
    if not trusted:
        return {
            "status": "skipped",
            "findings": [],
            "skip_reason": "script 规则未受信任，导入时可加 --trust-script，或在项目配置中设置 trust.scripts=true。",
        }

    pack_dir = getattr(pack, "dir", None)
    if not pack_dir:
        return _err(make, rule, "规则包安装目录未知，无法定位脚本")
    try:
        script_path = safe_join(pack_dir, entry)
    except PathEscapeError as e:
        return _err(make, rule, f"脚本路径逃逸：{e}")
    if not script_path.is_file():
        return _err(make, rule, f"脚本不存在：{entry}")

    suffix = script_path.suffix.lower()
    cmd = None
    if suffix == ".py":
        cmd = [sys.executable, str(script_path)]
    else:
        interp = INTERPRETERS.get(suffix)
        if interp:
            found = shutil.which(interp)
            if not found:
                return _err(make, rule, f"找不到解释器：{interp}，运行 {entry} 需要该解释器。")
            cmd = [found, str(script_path)]
        else:
            # 其他语言：按首行 #! 指明的解释器执行，可执行文件由系统按 shebang 直接运行。
            shebang = shebang_interpreter(script_path)
            if shebang:
                found = shutil.which(shebang) or (
                    shebang if os.path.isabs(shebang) and os.path.exists(shebang) else None
                )
                if not found and shebang.startswith("/"):
                    # Windows: POSIX paths like `#!/bin/sh` don't exist -> resolve by interpreter name.
                    found = shutil.which(os.path.basename(shebang))
                if not found:
                    return _err(make, rule, f"找不到解释器：{shebang}，由 {entry} 首行 #! 指定。")
                cmd = [found, str(script_path)]
            elif os.access(str(script_path), os.X_OK):
                cmd = [str(script_path)]
            else:
                return _err(
                    make,
                    rule,
                    f"不支持的脚本类型：{suffix or '无扩展名'}。"
                    "支持 .py/.js/.mjs/.cjs/.sh/.rb/.pl/.php/.lua，或首行声明 #! 解释器，或提供可执行文件。",
                )

    try:
        timeout = _timeout_of(check, DEFAULT_SCRIPT_TIMEOUT)
    except ValueError as e:
        return _err(make, rule, str(e))

    env = os.environ.copy()
    env["SUPERVISION_PROJECT_ROOT"] = str(ctx.root)
    env["SUPERVISION_PACK_DIR"] = str(pack_dir)
    env["SUPERVISION_RULE_ID"] = str(rule.get("id"))

    try:
        proc = subprocess.run(
            cmd, cwd=str(ctx.root), shell=False, capture_output=True, timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired:
        return _err(make, rule, f"脚本执行超时，超过 {timeout:g} 秒被终止：{entry}。")
    except OSError as e:
        return _err(make, rule, f"脚本执行失败：{e}")

    if proc.returncode != 0:
        detail = f"脚本退出码 {proc.returncode}"
        tail = tail_output(proc.stderr or proc.stdout)
        if tail:
            detail += f"：{tail}"
        return _err(make, rule, detail)

    text = proc.stdout.decode("utf-8", errors="replace")
    try:
        items = parse_external_findings(text)
        findings = merge_external_findings(items, rule, make)
    except ValueError as e:
        return _err(make, rule, f"脚本输出解析失败，输出需为 JSON Lines：{e}。")
    status = "fail" if any(f["status"] == "fail" for f in findings) else ("error" if findings else "pass")
    return {"status": status, "findings": findings}


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
