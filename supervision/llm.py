"""LLM advisory rules (P2-1).

- Global config: ~/.supervision/config.toml [llm] protocol/base_url/api_key/model,
  enabled (default false), timeout_sec, max_input_chars, max_calls.
- Rules only ever produce warn / review findings, marked `advisory: true`.
- Inputs: files matched by `when` (sensitive files are never in the snapshot).
- Result cache keyed by snapshot + rule + model + input so the same snapshot
  never pays twice. Per-run call budget `max_calls`.
- Protocols: "openai" (POST {base}/chat/completions) and "anthropic"
  (POST {base}/v1/messages).
"""

import hashlib
import json
import urllib.error
import urllib.request

from .config import load_global_config, write_json_atomic
from .state import now_iso, read_json_lenient

MAX_FILE_CHARS = 8000
MAX_CACHE_ENTRIES = 200
DEFAULTS = {
    "enabled": False,
    "protocol": "openai",
    "base_url": "",
    "api_key": "",
    "model": "",
    "timeout_sec": 60,
    "max_input_chars": 24000,
    "max_calls": 4,
}


class LlmError(Exception):
    pass


def get_llm_config(home):
    cfg = dict(DEFAULTS)
    section = load_global_config(home).get("llm")
    if isinstance(section, dict):
        cfg.update(section)
    return cfg


def llm_problem(cfg, config):
    """Return a skip reason string if LLM rules cannot run, else None."""
    if not cfg.get("enabled"):
        return "LLM 未启用：在 ~/.supervision/config.toml 配置 [llm] 并设 enabled = true"
    if not cfg.get("base_url") or not cfg.get("model"):
        return "LLM 配置不完整：需要 base_url 与 model（config.toml [llm]）"
    if not getattr(config, "trust_llm", False):
        return "项目未开启 trust.llm（.supervision/project.json trust.llm=true）"
    return None


# ---------------------------------------------------------------- cache


def cache_file(home, project_id):
    from .config import project_state_dir

    return project_state_dir(home, project_id) / "llm-cache.json"


def load_cache(home, project_id):
    data = read_json_lenient(cache_file(home, project_id))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        return {"schema": "llm-cache/v0", "entries": {}}
    return data


def save_cache(home, project_id, cache):
    entries = cache.get("entries", {})
    if len(entries) > MAX_CACHE_ENTRIES:
        ordered = sorted(entries.items(), key=lambda kv: kv[1].get("created_at", ""))
        cache["entries"] = dict(ordered[-MAX_CACHE_ENTRIES // 2 :])
    write_json_atomic(cache_file(home, project_id), cache)


# ---------------------------------------------------------------- HTTP


def _endpoint(base_url, protocol):
    b = str(base_url).rstrip("/")
    if protocol == "openai":
        if b.endswith("/chat/completions"):
            return b
        return b + "/chat/completions"
    if protocol == "anthropic":
        if b.endswith("/messages"):
            return b
        if b.endswith("/v1"):
            return b + "/messages"
        return b + "/v1/messages"
    raise LlmError(f"不支持的 LLM protocol：{protocol!r}（支持 openai / anthropic）")


def _post_json(url, headers, payload, timeout):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        if v:
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        snippet = ""
        try:
            snippet = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise LlmError(f"HTTP {e.code}：{snippet}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LlmError(f"请求失败：{e}") from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise LlmError(f"响应不是 JSON：{e}") from None


def call_model(cfg, system, user, usage_out=None):
    timeout = float(cfg.get("timeout_sec") or 60)
    protocol = str(cfg.get("protocol") or "openai").lower()
    url = _endpoint(cfg.get("base_url"), protocol)
    if protocol == "openai":
        data = _post_json(
            url,
            {"Authorization": f"Bearer {cfg.get('api_key', '')}"},
            {
                "model": cfg.get("model"),
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout,
        )
        if usage_out is not None:
            u = data.get("usage") or {}
            usage_out["prompt_tokens"] = int(u.get("prompt_tokens") or 0)
            usage_out["completion_tokens"] = int(u.get("completion_tokens") or 0)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LlmError("OpenAI 响应缺少 choices[0].message.content") from None
    if protocol == "anthropic":
        data = _post_json(
            url,
            {"x-api-key": cfg.get("api_key", ""), "anthropic-version": "2023-06-01"},
            {
                "model": cfg.get("model"),
                "max_tokens": 1024,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout,
        )
        if usage_out is not None:
            u = data.get("usage") or {}
            usage_out["prompt_tokens"] = int(u.get("input_tokens") or 0)
            usage_out["completion_tokens"] = int(u.get("output_tokens") or 0)
        try:
            blocks = data.get("content") or []
            return "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        except (AttributeError, TypeError):
            raise LlmError("Anthropic 响应缺少 content 文本块") from None
    raise LlmError(f"不支持的 LLM protocol：{protocol!r}")


# ---------------------------------------------------------------- usage accounting


def usage_file(home, project_id):
    from .config import project_state_dir

    return project_state_dir(home, project_id) / "llm-usage.json"


def load_usage(home, project_id):
    data = read_json_lenient(usage_file(home, project_id))
    if not isinstance(data, dict):
        data = {}
    data.setdefault("schema", "llm-usage/v0")
    data.setdefault("calls", 0)
    data.setdefault("prompt_tokens", 0)
    data.setdefault("completion_tokens", 0)
    data.setdefault("by_model", {})
    return data


def _record_usage(llm_ctx, model, usage):
    if not llm_ctx or not usage:
        return
    totals = llm_ctx.setdefault(
        "usage", {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "by_model": {}}
    )
    p = int(usage.get("prompt_tokens") or 0)
    c = int(usage.get("completion_tokens") or 0)
    totals["calls"] += 1
    totals["prompt_tokens"] += p
    totals["completion_tokens"] += c
    m = totals["by_model"].setdefault(
        str(model or "unknown"), {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    )
    m["calls"] += 1
    m["prompt_tokens"] += p
    m["completion_tokens"] += c
    llm_ctx["usage_dirty"] = True


def add_usage_totals(home, project_id, usage):
    totals = load_usage(home, project_id)
    totals["calls"] += int(usage.get("calls") or 0)
    totals["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
    totals["completion_tokens"] += int(usage.get("completion_tokens") or 0)
    bm = totals.setdefault("by_model", {})
    for model, m in (usage.get("by_model") or {}).items():
        t = bm.setdefault(model, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0})
        t["calls"] += int(m.get("calls") or 0)
        t["prompt_tokens"] += int(m.get("prompt_tokens") or 0)
        t["completion_tokens"] += int(m.get("completion_tokens") or 0)
    totals["updated_at"] = now_iso()
    write_json_atomic(usage_file(home, project_id), totals)
    return totals


# ---------------------------------------------------------------- parsing


def _extract_json(text):
    s = (text or "").strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("[", "]"), ("{", "}")):
        i, j = s.find(open_ch), s.rfind(close_ch)
        if i != -1 and j > i:
            try:
                return json.loads(s[i : j + 1])
            except json.JSONDecodeError:
                continue
    raise LlmError("模型输出不是可解析的 JSON")


extract_json = _extract_json


def _clean_file(value):
    if not isinstance(value, str) or not value:
        return None
    v = value.replace("\\", "/")
    if v.startswith("/") or ".." in v.split("/") or (len(v) > 1 and v[1] == ":"):
        return None
    return v


def parse_model_findings(text):
    data = _extract_json(text)
    if isinstance(data, dict) and isinstance(data.get("findings"), list):
        items = data["findings"]
    elif isinstance(data, list):
        items = data
    else:
        raise LlmError("模型输出应为 Finding 数组或 {findings: [...]}")
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        message = item.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        severity = item.get("severity") if item.get("severity") in ("warn", "review") else "warn"
        line_v = item.get("line")
        if not isinstance(line_v, int) or isinstance(line_v, bool) or line_v < 0:
            line_v = None
        out.append(
            {
                "file": _clean_file(item.get("file")),
                "line": line_v,
                "message": message.strip(),
                "fix": item.get("fix") if isinstance(item.get("fix"), str) else None,
                "severity": severity,
            }
        )
    return out


SYSTEM_PROMPT = (
    "You are a supervision rule checker. Review the provided files against the rule "
    "and rubric. Reply with ONLY a JSON array of findings, each: "
    '{"file": "<relative path>", "line": <int or null>, "message": "<problem>", '
    '"fix": "<how to fix>", "severity": "warn" | "review"}. '
    "Output [] when there are no issues."
)


def collect_input(ctx, files, max_chars):
    parts = []
    total = 0
    for rel in files:
        text = ctx.read_text(rel)
        if text is None:
            continue
        snippet = text[:MAX_FILE_CHARS]
        suffix = "…（截断）" if len(text) > MAX_FILE_CHARS else ""
        block = f"### file: {rel}\n{snippet}{suffix}\n\n"
        if total + len(block) > max_chars:
            parts.append("…（其余文件已截断）\n")
            break
        parts.append(block)
        total += len(block)
    return "".join(parts), total


def cache_key(manifest_hash, rule, cfg, input_text):
    payload = {
        "manifest": manifest_hash,
        "rule": rule.get("id"),
        "prompt": (rule.get("check") or {}).get("prompt"),
        "rubric": (rule.get("check") or {}).get("rubric"),
        "model": cfg.get("model"),
        "protocol": cfg.get("protocol"),
        "input": hashlib.sha256(input_text.encode("utf-8")).hexdigest(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run_llm_rule(rule, make, ctx, config, files, llm_ctx):
    cfg = (llm_ctx or {}).get("cfg") or DEFAULTS
    problem = llm_problem(cfg, config)
    if problem:
        return {"status": "skipped", "findings": [], "skip_reason": problem}

    check = rule.get("check") or {}
    rubric = check.get("rubric")
    if not isinstance(rubric, str) or not rubric.strip():
        return {
            "status": "error",
            "findings": [make("error", message="llm 规则缺少 check.rubric", fix=rule.get("fix"))],
        }
    prompt = check.get("prompt") if isinstance(check.get("prompt"), str) else ""

    max_chars = int(cfg.get("max_input_chars") or DEFAULTS["max_input_chars"])
    input_text, _used = collect_input(ctx, files, max_chars)
    if not input_text.strip():
        return {"status": "pass", "findings": []}

    key = cache_key(llm_ctx.get("manifest_hash", ""), rule, cfg, input_text)
    cache = llm_ctx["cache"]
    cached = cache.get("entries", {}).get(key)

    if cached is not None:
        items = cached.get("findings") or []
    else:
        budget = llm_ctx["budget"]
        if budget["calls_left"] <= 0:
            return {
                "status": "skipped",
                "findings": [],
                "skip_reason": f"超出单次运行 LLM 调用预算（max_calls={cfg.get('max_calls')}）",
            }
        budget["calls_left"] -= 1
        system = SYSTEM_PROMPT
        user = (
            f"## Rule\n{rule.get('id')}: {rule.get('message') or rule.get('title') or ''}\n"
            f"{prompt}\n\n## Rubric\n{rubric}\n\n## Files\n{input_text}"
        )
        usage = {}
        try:
            reply = call_model(cfg, system, user, usage_out=usage)
            items = parse_model_findings(reply)
        except LlmError as e:
            return {
                "status": "error",
                "findings": [make("error", message=f"LLM 调用失败：{e}", fix=rule.get("fix"))],
            }
        _record_usage(llm_ctx, cfg.get("model"), usage)
        cache.setdefault("entries", {})[key] = {
            "findings": items,
            "created_at": now_iso(),
            "model": cfg.get("model"),
        }
        llm_ctx["dirty"] = True

    findings = [
        make(
            "fail",
            file=item.get("file"),
            line=item.get("line"),
            message=item.get("message") or rule.get("message") or "LLM 建议",
            fix=item.get("fix") or rule.get("fix"),
            severity=item.get("severity") if item.get("severity") in ("warn", "review") else "warn",
            advisory=True,
        )
        for item in items
    ]
    return {"status": "fail" if findings else "pass", "findings": findings}
