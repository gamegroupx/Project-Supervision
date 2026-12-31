"""Check engine: schedule rules, isolate errors, apply waivers, summarize.

Supports incremental runs: pass `previous` (a rule cache from a prior
CheckOutcome.cache) and unchanged rules are reused without re-executing.
"""

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import exec_rules, llm
from .checks import CheckContext, RuleError, get_atom
from .config import ProjectConfig, write_json_atomic, write_text_atomic
from .globs import glob_match, match_any
from .reports import render_markdown
from .snapshot import build_snapshot, build_snapshot_with_cache, entries_to_hashes, safe_join
from .state import (
    load_baseline,
    load_mutes,
    load_signoffs,
    load_waivers,
    new_report_paths,
    now_iso,
    prune_reports,
    save_stamp,
    save_state,
    signoff_status,
    waiver_is_active,
)

KINDS_KNOWN = {"builtin", "command", "script", "llm", "prompt"}

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".tga", ".psd", ".aseprite"}
DOC_EXT = {".md", ".mdx", ".rst", ".txt", ".adoc"}
CODE_EXT = {
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".java", ".kt", ".cs",
    ".c", ".h", ".cpp", ".hpp", ".go", ".rs", ".rb", ".php", ".lua", ".swift",
    ".gd", ".sh", ".html", ".css", ".vue", ".svelte",
}
DATA_EXT = {".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".toml", ".xml"}
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac"}


@dataclass
class PackMeta:
    id: str
    version: str
    verified: bool
    data: dict = field(default_factory=dict)
    trusted_scripts: bool = False
    dir: str = None


def _rule_exec_pack(rule, pack):
    """组合包中的 ref 规则按来源规则包的信任、已验证、目标与目录执行，规则复用不改变行为。"""
    src = rule.get("_src") if isinstance(rule, dict) else None
    if not isinstance(src, dict):
        return pack
    return PackMeta(
        id=pack.id,
        version=pack.version,
        verified=bool(src.get("verified", pack.verified)),
        data={"targets": src.get("targets") or (pack.data.get("targets") or [])},
        trusted_scripts=bool(src.get("trusted_scripts", False)),
        dir=src.get("dir") or pack.dir,
    )


def classify_file(rel, config):
    """Best-effort target categories of a project file (set of target names)."""
    out = set()
    ext = os.path.splitext(rel)[1].lower()
    if ext in IMAGE_EXT:
        out.add("art")
    if ext in DOC_EXT:
        out.add("prd")
    if ext in CODE_EXT:
        out.update({"code", "arch"})
    if ext in DATA_EXT:
        out.add("data")
    if ext in AUDIO_EXT:
        out.add("audio")

    def under(prefix):
        p = str(prefix).strip("/")
        return bool(p) and (rel == p or rel.startswith(p + "/"))

    if any(under(a) for a in getattr(config, "assets", [])):
        out.add("art")
    if any(under(d) for d in getattr(config, "docs", [])):
        out.add("prd")
    if any(under(s) for s in getattr(config, "source", [])):
        out.update({"code", "arch"})
    if "adr" in rel.lower().split("/")[:-1]:
        out.add("arch")
    return out


def effective_severity(rule, pack_meta, overrides=None):
    sev = rule.get("severity", "warn")
    if overrides and rule.get("id") in overrides:
        ov = overrides[rule.get("id")]
        if ov in ("block", "warn", "review"):
            sev = ov
    if rule.get("kind") == "llm" and sev == "block":
        sev = "warn"
    if not pack_meta.verified and sev == "block":
        sev = "warn"
    return sev


def default_target(rule, pack_meta):
    when = rule.get("when") or {}
    targets = when.get("targets")
    if targets:
        return targets[0]
    pack_targets = pack_meta.data.get("targets") or []
    if pack_targets:
        return pack_targets[0]
    return "any"


def select_files(ctx, rule):
    when = rule.get("when") or {}
    includes = when.get("include") or ["**/*"]
    excludes = when.get("exclude") or []
    targets = when.get("targets")
    out = []
    for rel in ctx.files:
        if not match_any(rel, includes):
            continue
        if excludes and match_any(rel, excludes):
            continue
        if targets and "any" not in targets:
            if not (classify_file(rel, ctx.config) & set(targets)):
                continue
        out.append(rel)
    return out


def compose_message(rule, issue):
    base = rule.get("message") or rule.get("title")
    if base and issue.detail:
        return f"{base}：{issue.detail}"
    if base:
        return base
    if issue.detail:
        return issue.detail
    return rule.get("id")


def make_finding_factory(rule, pack_meta, overrides=None):
    """Build a Finding factory bound to this rule (severity/target resolved once)."""
    sev = effective_severity(rule, pack_meta, overrides)
    target = default_target(rule, pack_meta)
    rule_id = rule.get("id")
    kind = rule.get("kind")

    def make(status, file=None, line=None, message="", fix=None, severity=None, advisory=False):
        if severity in ("block", "warn", "review"):
            if severity == "block" and (kind == "llm" or not pack_meta.verified):
                severity = "warn"
            final_sev = severity
        else:
            final_sev = sev
        f = {
            "rule_id": rule_id,
            "rulepack": pack_meta.id,
            "severity": final_sev,
            "status": status,
            "target": target,
            "file": file,
            "line": line,
            "message": message,
            "fix": fix,
        }
        if advisory:
            f["advisory"] = True
        return f

    return make


def run_rule(rule, pack_meta, ctx, files=None, overrides=None):
    """Execute one builtin rule (or report unknown kinds); never raises.

    Returns {"status": "pass"|"fail"|"error", "findings": [Finding, ...]}.
    """
    make = make_finding_factory(rule, pack_meta, overrides)
    kind = rule.get("kind")
    if kind not in KINDS_KNOWN:
        return {
            "status": "error",
            "findings": [make("error", message=f"未知规则类型 kind={kind!r}，支持 builtin/command/script/llm。", fix=rule.get("fix"))],
        }
    if kind != "builtin":
        return {
            "status": "error",
            "findings": [make("error", message=f"规则类型 {kind} 需要完整的检查上下文，仅 builtin 类型可独立试跑。", fix=rule.get("fix"))],
        }
    check = rule.get("check") or {}
    ctype = check.get("type")
    atom = get_atom(ctype) if isinstance(ctype, str) else None
    if atom is None:
        return {
            "status": "error",
            "findings": [make("error", message=f"未知内置检查类型 check.type={ctype!r}。", fix=rule.get("fix"))],
        }
    if files is None:
        files = select_files(ctx, rule)
    try:
        issues = atom(ctx, check, files)
    except RuleError as e:
        return {"status": "error", "findings": [make("error", message=f"规则执行出错：{e}", fix=rule.get("fix"))]}
    except Exception as e:  # noqa: BLE001 — one rule must never break the whole check
        return {
            "status": "error",
            "findings": [make("error", message=f"规则内部异常：{type(e).__name__}: {e}", fix=rule.get("fix"))],
        }
    findings = [
        make(
            "fail",
            file=issue.file,
            line=issue.line,
            message=compose_message(rule, issue),
            fix=issue.fix if issue.fix is not None else rule.get("fix"),
        )
        for issue in issues
    ]
    return {"status": "fail" if findings else "pass", "findings": findings}


def execute_rule(rule, pack_meta, ctx, config, llm_ctx=None, overrides=None):
    """Dispatch a rule by kind: builtin / command / script / llm."""
    kind = rule.get("kind")
    if kind == "prompt":
        # 提示词规则属于按需交付给 Agent 的指引，不作为检查执行，也不产生判定
        return {"status": "skipped", "findings": [], "skip_reason": "提示词规则，不属于检查"}
    if kind == "builtin" or kind not in KINDS_KNOWN:
        return run_rule(rule, pack_meta, ctx, overrides=overrides)
    make = make_finding_factory(rule, pack_meta, overrides)
    try:
        if kind == "command":
            return exec_rules.run_command_rule(rule, make, ctx, config)
        if kind == "script":
            return exec_rules.run_script_rule(rule, make, ctx, config, pack_meta)
        if kind == "llm":
            files = select_files(ctx, rule)
            return llm.run_llm_rule(rule, make, ctx, config, files, llm_ctx)
    except Exception as e:  # noqa: BLE001
        return {
            "status": "error",
            "findings": [make("error", message=f"规则内部异常：{type(e).__name__}: {e}", fix=rule.get("fix"))],
        }
    return {"status": "error", "findings": [make("error", message=f"未知规则类型 kind={kind!r}")]}


def make_dir_context(root):
    """Synthetic context over any directory (used for fixtures trial runs)."""
    root = Path(root)
    files = []
    sizes = {}
    from .snapshot import effective_ignores, walk_project

    for rel in walk_project(root, effective_ignores([])):
        files.append(rel)
        try:
            sizes[rel] = (root / rel).stat().st_size
        except OSError:
            sizes[rel] = 0
    return CheckContext(root=root, files=files, sizes=sizes, config=ProjectConfig())


_RUNTIME_FINDING_KEYS = ("signed", "signoff", "waiver", "baseline")


def _cacheable_findings(findings):
    """Copy findings without per-run annotation (waiver/signoff/baseline) so cached results stay pure."""
    out = []
    for f in findings or []:
        if isinstance(f, dict):
            out.append({k: v for k, v in f.items() if k not in _RUNTIME_FINDING_KEYS})
    return out


def _waiver_glob_matches(glob, file_path):
    if file_path is None:
        return glob in ("*", "**", "**/*")
    return glob_match(file_path, glob)


# ---------------------------------------------------------------- incremental signatures


def _hash_lines(parts):
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _files_sig(hashes):
    return _hash_lines([f"{p}:{h}" for p, h in sorted(hashes.items())])


def dependency_signature(rule, pack_meta, ctx, snapshot_hashes):
    """Signature of the inputs a rule actually depends on (for incremental reuse)."""
    kind = rule.get("kind")
    if kind == "script":
        # 脚本内容也是依赖：同名规则包重新导入或替换脚本后必须重新执行，不复用旧缓存
        entry = (rule.get("check") or {}).get("entry")
        pack_dir = getattr(pack_meta, "dir", None)
        script_sig = ""
        if isinstance(entry, str) and entry and pack_dir:
            try:
                sp = safe_join(pack_dir, entry)
                script_sig = ":script:" + (exec_rules.file_sha256(sp) if sp.is_file() else "missing")
            except Exception:  # noqa: BLE001 — bad entry just falls back to the snapshot-only signature
                script_sig = ":script:invalid"
        return "all:" + _files_sig(snapshot_hashes) + script_sig
    if kind != "builtin":
        return "all:" + _files_sig(snapshot_hashes)
    check = rule.get("check") or {}
    ctype = check.get("type")
    if ctype in ("exists", "glob_count"):
        return "paths:" + _hash_lines(list(ctx.files))
    if ctype == "asset_refs":
        asset_dir = str(check.get("asset_dir") or "").strip("/")
        prefix = asset_dir + "/" if asset_dir else ""
        parts = [f"A:{rel}" for rel in ctx.files if rel.startswith(prefix)]
        code_globs = [g for g in (check.get("code_globs") or []) if isinstance(g, str)]
        for rel in ctx.files:
            if any(glob_match(rel, g) for g in code_globs):
                parts.append(f"C:{rel}:{snapshot_hashes.get(rel, '')}")
        return "asset:" + _hash_lines(sorted(parts))
    if ctype == "manifest_refs":
        manifest_rel = str(check.get("manifest") or "").lstrip("/")
        msig = snapshot_hashes.get(manifest_rel, "missing")
        return "manifest:" + msig + ":" + _hash_lines(list(ctx.files))
    selected = select_files(ctx, rule)
    base = _files_sig({rel: snapshot_hashes.get(rel, "") for rel in selected})
    if ctype == "json_schema" and isinstance(check.get("schema_file"), str):
        base += ":schema:" + snapshot_hashes.get(check["schema_file"].lstrip("/"), "missing")
    if ctype == "png_palette" and isinstance(check.get("allowed_colors"), str):
        base += ":palette:" + snapshot_hashes.get(check["allowed_colors"].lstrip("/"), "missing")
    return base


def rule_signature(rule, pack_meta, config, dep_sig, llm_cfg, severity_overrides=None):
    payload = {
        "pack": {
            "id": pack_meta.id,
            "version": pack_meta.version,
            "verified": pack_meta.verified,
            "trusted_scripts": bool(pack_meta.trusted_scripts),
            "targets": pack_meta.data.get("targets") or [],
        },
        "rule": rule,
        "dep": dep_sig,
        "overrides": severity_overrides or {},
        "cfg": {
            "assets": config.assets,
            "docs": config.docs,
            "source": config.source,
            "commands_allow": config.commands_allow,
            "trust_scripts": config.trust_scripts,
            "trust_llm": config.trust_llm,
        },
    }
    if rule.get("kind") == "llm":
        payload["llm"] = {
            k: llm_cfg.get(k)
            for k in ("enabled", "protocol", "base_url", "model", "max_input_chars", "max_calls")
        }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


# ---------------------------------------------------------------- check run


@dataclass
class CheckOutcome:
    report: dict
    exit_code: int
    report_json_path: object = None
    report_md_path: object = None
    internal_errors: list = field(default_factory=list)
    cache: dict = None
    stats: dict = None
    stat_cache: dict = None
    lane: str = "default"


def run_check(home, project_id, project_root, config, packs, write_snapshot=True, previous=None, stat_cache=None,
              lane=None, severity_overrides=None):
    entries, manifest, new_stat_cache = build_snapshot_with_cache(
        project_root, config.effective_ignores, stat_cache
    )
    sizes = {rel: e.size for rel, e in entries.items()}
    snapshot_hashes = entries_to_hashes(entries)
    ctx = CheckContext(
        root=Path(project_root), files=sorted(entries), sizes=sizes, config=config
    )

    llm_cfg = llm.get_llm_config(home)
    llm_ctx = {
        "cfg": llm_cfg,
        "manifest_hash": manifest,
        "cache": llm.load_cache(home, project_id),
        "budget": {"calls_left": int(llm_cfg.get("max_calls") or llm.DEFAULTS["max_calls"])},
        "dirty": False,
    }

    parallel_external = min(8, max(2, os.cpu_count() or 2))
    findings = []
    skipped = []
    passes = 0
    internal_errors = []
    total_rules = 0
    executed = 0
    reused = 0
    cache = {}
    prev = previous or {}
    items = []
    pack_errors = []
    for pack in packs:
        try:
            for rule in pack.data.get("rules", []):
                if rule.get("kind") == "prompt":
                    continue  # 提示词规则不作为检查：不计入统计、不执行，按需由 brief / MCP 资源交付给 Agent
                total_rules += 1
                key = f"{pack.id}::{rule.get('id')}"
                exec_pack = _rule_exec_pack(rule, pack)
                sig = None
                try:
                    dep_sig = dependency_signature(rule, exec_pack, ctx, snapshot_hashes)
                    sig = rule_signature(rule, exec_pack, config, dep_sig, llm_cfg, severity_overrides)
                except Exception:  # noqa: BLE001 — signature failure just forces re-execution
                    sig = None
                cached = prev.get(key) if (previous is not None and sig) else None
                was_cached = cached is not None and cached.get("sig") == sig
                res = None
                if was_cached:
                    res = {
                        "status": cached["status"],
                        "findings": _cacheable_findings(cached.get("findings")),
                        "skip_reason": cached.get("skip_reason"),
                    }
                items.append(
                    {
                        "pack": pack,
                        "rule": rule,
                        "key": key,
                        "exec_pack": exec_pack,
                        "sig": sig,
                        "cached": was_cached,
                        "res": res,
                    }
                )
        except Exception as e:  # noqa: BLE001 — pack-level isolation, engine continues
            detail = f"规则包 {pack.id} 执行异常：{type(e).__name__}: {e}"
            internal_errors.append(detail)
            pack_errors.append(
                {
                    "rule_id": f"{pack.id}.engine",
                    "rulepack": pack.id,
                    "severity": "warn",
                    "status": "error",
                    "target": (pack.data.get("targets") or ["any"])[0],
                    "file": None,
                    "line": None,
                    "message": detail,
                    "fix": None,
                }
            )

    def _execute_item(item):
        rule, exec_pack = item["rule"], item["exec_pack"]
        res = execute_rule(rule, exec_pack, ctx, config, llm_ctx, overrides=severity_overrides)
        if not isinstance(res, dict) or "status" not in res:
            res = {
                "status": "error",
                "findings": [
                    make_finding_factory(rule, exec_pack, severity_overrides)(
                        "error", message="规则执行返回非法结果。"
                    )
                ],
            }
        return res

    # 外部规则（command / script，各起一个子进程）并发执行并设上限，数百条脚本规则无需串行等待；
    # 内置检查在进程内执行且耗时极短，llm 规则共享单次调用预算，两者仍按原顺序在当前线程执行。
    # 结果按规则原始顺序回填，findings、缓存与统计与串行执行完全一致。
    external = [
        it for it in items if it["res"] is None and it["rule"].get("kind") in ("command", "script")
    ]
    use_pool = len(external) > 1 and parallel_external > 1
    executor = None
    futures = []
    if use_pool:
        from concurrent.futures import ThreadPoolExecutor

        executor = ThreadPoolExecutor(max_workers=min(parallel_external, len(external)))
        for item in external:
            futures.append((executor.submit(_execute_item, item), item))
    aborted_packs = set()

    def _abort_pack(pack, failed_item, exc):
        # 还原「规则包级隔离」：某条规则意外抛异常 → 同包后续规则不再执行，记一条 <pack>.engine error
        if pack.id in aborted_packs:
            return
        aborted_packs.add(pack.id)
        detail = f"规则包 {pack.id} 执行异常：{type(exc).__name__}: {exc}"
        internal_errors.append(detail)
        pack_errors.append(
            {
                "rule_id": f"{pack.id}.engine",
                "rulepack": pack.id,
                "severity": "warn",
                "status": "error",
                "target": (pack.data.get("targets") or ["any"])[0],
                "file": None,
                "line": None,
                "message": detail,
                "fix": None,
            }
        )
        seen_failed = False
        for it in items:
            if it["pack"] is not pack:
                continue
            if it is failed_item:
                seen_failed = True
                it["aborted"] = True
                continue
            if seen_failed:
                it["aborted"] = True

    for item in items:
        if item.get("aborted") or item["pack"].id in aborted_packs:
            continue
        if item["res"] is not None:
            continue
        if use_pool and item["rule"].get("kind") in ("command", "script"):
            continue
        try:
            item["res"] = _execute_item(item)
        except Exception as e:  # noqa: BLE001 — pack-level isolation, engine continues
            _abort_pack(item["pack"], item, e)
    if executor is not None:
        try:
            for fut, item in futures:
                try:
                    item["res"] = fut.result()
                except Exception as e:  # noqa: BLE001 — one rule must never break the whole check
                    rule, exec_pack = item["rule"], item["exec_pack"]
                    item["res"] = {
                        "status": "error",
                        "findings": [
                            make_finding_factory(rule, exec_pack, severity_overrides)(
                                "error", message=f"规则执行异常：{type(e).__name__}: {e}"
                            )
                        ],
                    }
        finally:
            executor.shutdown(wait=True)

    for item in items:
        if item.get("aborted"):
            continue
        res = item["res"]
        if res is None:  # 兜底：未拿到执行结果的规则记为 error，不静默丢弃
            res = {
                "status": "error",
                "findings": [
                    make_finding_factory(item["rule"], item["exec_pack"], severity_overrides)(
                        "error", message="规则未执行，内部调度异常。"
                    )
                ],
            }
        if item["cached"]:
            reused += 1
        else:
            executed += 1
        cache[item["key"]] = {
            "sig": item["sig"],
            "status": res["status"],
            "findings": _cacheable_findings(res["findings"]),
            "skip_reason": res.get("skip_reason"),
        }
        if res["status"] == "skipped":
            skipped.append(
                {
                    "rule_id": item["rule"].get("id"),
                    "rulepack": item["pack"].id,
                    "reason": res.get("skip_reason") or "规则已跳过，未提供原因。",
                }
            )
        elif res["status"] == "pass":
            passes += 1
        findings.extend(res["findings"])
    findings.extend(pack_errors)

    if llm_ctx["dirty"]:
        try:
            llm.save_cache(home, project_id, llm_ctx["cache"])
        except OSError:
            pass
    if llm_ctx.get("usage_dirty") and llm_ctx.get("usage"):
        try:
            llm.add_usage_totals(home, project_id, llm_ctx["usage"])
        except OSError:
            pass

    waiver_entries = load_waivers(home, project_id, config.waivers)
    active = [(w, src) for (w, src) in waiver_entries if waiver_is_active(w)]

    kept = []
    waived = []
    for f in findings:
        matched = None
        if f["status"] == "fail":
            for w, src in active:
                if w["rule"] == f["rule_id"] and _waiver_glob_matches(w["glob"], f.get("file")):
                    matched = (w, src)
                    break
        if matched:
            w, src = matched
            wf = dict(f)
            wf["waiver"] = {
                "rule": w["rule"],
                "glob": w["glob"],
                "reason": w.get("reason"),
                "owner": w.get("owner"),
                "expires": w["expires"],
                "source": src,
            }
            waived.append(wf)
        else:
            kept.append(f)

    # 已删除的检查项（mutes）：不进入问题列表，不计入拦截、提醒与已豁免；可在处理记录中恢复
    mute_entries = load_mutes(home, project_id)
    if mute_entries and kept:
        kept = [
            f
            for f in kept
            if not (
                f.get("status") == "fail"
                and any(
                    str(m.get("rule") or "") == str(f.get("rule_id") or "")
                    and _waiver_glob_matches(m.get("glob") or "**/*", f.get("file"))
                    for m in mute_entries
                )
            )
        ]

    # 存量基线（只减不增）：基线内的旧问题记入 baselined 列表，不计入拦截与提醒，也不进入当前问题；
    # 基线之后新增的问题照常报告。
    baselined = []
    baseline_entries = load_baseline(home, project_id)
    if baseline_entries:
        allowed = {}
        for e in baseline_entries:
            k = (e["rule_id"], e["file"])
            allowed[k] = allowed.get(k, 0) + e["count"]
        remain = []
        for f in kept:
            k = (str(f.get("rule_id") or ""), str(f.get("file") or ""))
            if f.get("status") == "fail" and not f.get("advisory") and allowed.get(k, 0) > 0:
                allowed[k] -= 1
                bf = dict(f)
                bf["baseline"] = True
                baselined.append(bf)
            else:
                remain.append(f)
        kept = remain

    block = sum(1 for f in kept if f["status"] == "fail" and f["severity"] == "block")
    warn = sum(1 for f in kept if f["status"] == "fail" and f["severity"] == "warn")
    review = sum(1 for f in kept if f["status"] == "fail" and f["severity"] == "review")
    error = sum(1 for f in kept if f["status"] == "error")

    # 人工签核：命中有效签核的人工确认项标注 signed，gate 的阶段策略据此判断是否阻断。
    active_signoffs = [s for s in load_signoffs(home, project_id) if signoff_status(s)[0] == "active"]
    if active_signoffs:
        for f in kept:
            if f["status"] != "fail" or f["severity"] != "review" or f.get("signed"):
                continue
            for s in active_signoffs:
                if s.get("rule") == f["rule_id"] and _waiver_glob_matches(s.get("glob") or "**/*", f.get("file")):
                    f["signed"] = True
                    f["signoff"] = {
                        "owner": s.get("owner"),
                        "reason": s.get("reason"),
                        "signed_at": s.get("signed_at"),
                        "expires": s.get("expires"),
                    }
                    break

    status = "red" if block else ("yellow" if (warn or review or error) else "green")

    report = {
        "schema": "report/v0",
        "project": project_id,
        "lane": lane or "default",
        "generated_at": now_iso(),
        "manifest_hash": manifest,
        "status": status,
        "rulepacks": [{"id": p.id, "version": p.version} for p in packs],
        "summary": {
            "block": block,
            "warn": warn,
            "review": review,
            "pass": passes,
            "waived": len(waived),
            "baselined": len(baselined),
            "error": error,
        },
        "findings": kept,
        "waived": waived,
        "baselined": baselined,
        "skipped": skipped,
    }

    ts, json_path, md_path = new_report_paths(home, project_id, lane)
    write_json_atomic(json_path, report)
    write_text_atomic(md_path, render_markdown(report))

    if write_snapshot:
        save_state(home, project_id, manifest, snapshot_hashes, status, f"reports/{ts}.json", lane=lane)
        try:
            from .config import storage_keep_reports

            prune_reports(home, project_id, storage_keep_reports(home), lane=lane)
        except OSError:
            pass
        if block == 0:
            save_stamp(
                home,
                project_id,
                manifest,
                report["rulepacks"],
                status=status,
                snapshot=snapshot_hashes,
                lane=lane,
            )

    if internal_errors:
        exit_code = 3
    elif block:
        exit_code = 1
    else:
        exit_code = 0
    return CheckOutcome(
        report=report,
        exit_code=exit_code,
        report_json_path=json_path,
        report_md_path=md_path,
        internal_errors=internal_errors,
        cache=cache,
        stats={
            "rules_total": total_rules,
            "rules_executed": executed,
            "rules_reused": reused,
            "skipped": len(skipped),
        },
        stat_cache=new_stat_cache,
        lane=lane or "default",
    )
