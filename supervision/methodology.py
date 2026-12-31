"""Methodology import (template) — accept someone else's methodology and turn it into supervision.

Supported sources (目录 / zip / 单个 .md):
  - methodology.json (schema "methodology/v0", explicit manifest: gates / redlines / programs / rulepack_path)
  - SKILL.md          (Skill 目录：frontmatter + references/*.md + scripts/)
  - 单个 Markdown     (表格里的 G-* 门禁 / R* 红线 / 内嵌命令，自动提取)

Import produces an installed *template* under ~/.supervision/methodologies/<id>@<version>/:
  methodology.json (normalized) + CHECKLIST.md (human audit checklist) + source/ (原始文档与脚本)
and installs generated rulepack(s):
  - <id>.gates : 每个“方法论程序”（scripts/ 下的脚本）→ builtin exists（是否接入项目）+ command（白名单执行）
                 + 可选 llm review 规则（--with-llm-review，advisory）
  - methodology 自带的 rulepack/（或 methodology.json rulepack_path）→ 原样安装（走完整校验+fixtures）
`methodology apply <id> --project <path>` 把程序脚本（缺失时）拷入项目、把规则包与命令白名单写入
项目 .supervision/project.json、写入审计清单 docs/supervision/<id>-CHECKLIST.md（均不覆盖已有文件）。
"""

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import jsonschema_mini
from . import rulepack as rp
from .config import (
    ConfigError,
    default_project_json,
    get_home,
    load_project_config,
    load_registry,
    project_config_path,
    save_registry,
    write_json_atomic,
)
from .exec_rules import shebang_interpreter
from .snapshot import PathEscapeError, safe_join
from .state import now_iso, read_json_lenient

CODE_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".sh", ".rb", ".pl", ".php", ".lua"}
DEFAULT_RUNNERS = {
    ".js": "node", ".mjs": "node", ".cjs": "node",
    ".py": "python3", ".sh": "sh",
    ".rb": "ruby", ".pl": "perl", ".php": "php", ".lua": "lua",
}
GATE_ID_RE = re.compile(r"^G-[A-Z0-9]+(?:-[A-Z0-9]+)*$")
REDLINE_ID_RE = re.compile(r"^R\d+$")
GATE_TYPES = ("Block", "Warn", "Review", "Audit", "Redline")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
VERSION_HINT_RE = re.compile(r"v(\d+\.\d+(?:\.\d+)?)")
GENERIC_VERSION_RE = re.compile(r"通用版\s*v(\d+\.\d+(?:\.\d+)?)")
_SEP_CELL_RE = re.compile(r"^:?-{2,}:?$")


def methodologies_dir(home=None):
    return (home or get_home()) / "methodologies"


def methodologies_index_file(home=None):
    return methodologies_dir(home) / "index.json"


def load_methodology_index(home):
    data = read_json_lenient(methodologies_index_file(home))
    if not isinstance(data, dict) or not isinstance(data.get("methodologies"), dict):
        return {"schema": "methodology-index/v0", "methodologies": {}}
    return data


def save_methodology_index(home, index):
    write_json_atomic(methodologies_index_file(home), index)


# ---------------------------------------------------------------- markdown parsing


def _split_row(line):
    s = line.strip()
    if not s.startswith("|"):
        return None
    s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _is_separator(cells):
    return bool(cells) and all(_SEP_CELL_RE.match(c.replace(" ", "")) for c in cells)


def parse_tables(text):
    tables = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        header = _split_row(lines[i])
        if header is not None and i + 1 < len(lines):
            sep = _split_row(lines[i + 1])
            if sep is not None and len(sep) == len(header) and _is_separator(sep):
                rows = []
                j = i + 2
                while j < len(lines):
                    row = _split_row(lines[j])
                    if row is None:
                        break
                    rows.append(row)
                    j += 1
                tables.append({"headers": header, "rows": rows})
                i = j
                continue
        i += 1
    return tables


def _clean_cell(value):
    return re.sub(r"\s+", " ", (value or "").replace("✅", "").replace("📋", "")).strip()


def _type_of(cell):
    for t in GATE_TYPES:
        if re.search(rf"\b{t}\b", cell):
            return t
    return None


def extract_gates(docs):
    """Extract gate rows (id like G-ARCH-1) from markdown tables in docs [(relpath, text)]."""
    gates = []
    seen = set()
    for rel, text in docs:
        for table in parse_tables(text):
            headers = [h.lower() for h in table["headers"]]
            id_col = next((i for i, h in enumerate(headers) if "编号" in h or h in ("id", "gate")), 0)
            name_col = next((i for i, h in enumerate(headers) if "名称" in h or "name" in h), None)
            type_col = next((i for i, h in enumerate(headers) if "类型" in h or "级别" in h or "level" in h or "type" in h), None)
            check_col = next((i for i, h in enumerate(headers) if "检查" in h or "命令" in h or "check" in h), None)
            fix_col = next((i for i, h in enumerate(headers) if "失败" in h or "怎么改" in h or "fix" in h), None)
            sec_col = next((i for i, h in enumerate(headers) if "章节" in h or "section" in h), None)
            for row in table["rows"]:
                if len(row) <= id_col:
                    continue
                rid = _clean_cell(row[id_col])
                if not GATE_ID_RE.match(rid) or rid in seen:
                    continue

                def cell(idx):
                    if idx is None or idx >= len(row):
                        return ""
                    return _clean_cell(row[idx])

                gtype = _type_of(cell(type_col)) if type_col is not None else None
                if gtype is None:
                    for raw in row:
                        gtype = _type_of(_clean_cell(raw))
                        if gtype:
                            break
                seen.add(rid)
                gates.append(
                    {
                        "id": rid,
                        "name": cell(name_col if name_col is not None else 1),
                        "type": gtype or "Warn",
                        "checker": cell(check_col),
                        "fix": cell(fix_col),
                        "section": cell(sec_col),
                        "source": rel,
                    }
                )
    return gates


def extract_redlines(docs):
    out = []
    seen = set()
    for rel, text in docs:
        for table in parse_tables(text):
            headers = table["headers"]
            rl_col = next((i for i, h in enumerate(headers) if "红线" in h), None)
            if rl_col is None:
                continue
            why_col = next((i for i, h in enumerate(headers) if "为什么" in h or "why" in h.lower()), None)
            for row in table["rows"]:
                if not row:
                    continue
                rid = _clean_cell(row[0])
                if not REDLINE_ID_RE.match(rid) or rid in seen:
                    continue
                seen.add(rid)
                out.append(
                    {
                        "id": rid,
                        "text": _clean_cell(row[rl_col]) if rl_col < len(row) else "",
                        "why": _clean_cell(row[why_col]) if why_col is not None and why_col < len(row) else "",
                        "source": rel,
                    }
                )
    return out


def parse_frontmatter(text):
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta


def _first_heading(text):
    for line in text.splitlines():
        m = re.match(r"^#\s+(.*\S)\s*$", line)
        if m:
            return m.group(1).strip()
    return ""


def _slug_id(value, fallback="methodology"):
    slug = re.sub(r"[^a-z0-9._-]+", "-", str(value or "").lower()).strip("-._")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug or not slug[0].isalnum():
        slug = fallback
    return slug


def _normalize_version(raw, override=None):
    if override:
        v = str(override).strip().lstrip("v")
        if not SEMVER_RE.match(v):
            raise rp.PackError([f"--version 非法：{override!r}；需为 semver 格式，如 1.2.0"])
        return v
    if isinstance(raw, str) and raw.strip():
        v = raw.strip().lstrip("v")
        parts = v.split(".")
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            v += ".0"
        if SEMVER_RE.match(v):
            return v
    return None


def _validate_rel_path(value, what):
    if not isinstance(value, str) or not value.strip():
        raise rp.PackError([f"{what}: 必须是非空相对路径"])
    p = value.replace("\\", "/")
    if p.startswith("/") or (len(p) > 1 and p[1] == ":"):
        raise rp.PackError([f"{what}: 必须为项目内相对路径，不允许绝对路径：{value!r}"])
    parts = [s for s in p.split("/") if s not in ("", ".")]
    if not parts or ".." in parts:
        raise rp.PackError([f"{what}: 路径逃逸，不允许使用 ..：{value!r}"])
    return "/".join(parts)


# ---------------------------------------------------------------- programs


def program_from_file(rel, source_dir, override=None):
    """Derive a normalized program entry from a script file inside the methodology."""
    override = dict(override or {})
    rel = _validate_rel_path(rel, "program.file")
    try:
        src = safe_join(source_dir, rel)
    except PathEscapeError as e:
        raise rp.PackError([f"program.file: {e}"])
    if not src.is_file():
        raise rp.PackError([f"program.file: 方法论内不存在该文件：{rel}"])

    install_to = override.pop("install_to", None) or rel.replace(".template.", ".").replace(".tmpl.", ".")
    install_to = _validate_rel_path(install_to, "program.install_to")
    suffix = Path(install_to).suffix.lower()
    runner = DEFAULT_RUNNERS.get(suffix)
    if runner:
        default_run = [runner, install_to]
    else:
        # 任意语言：看脚本首行 #!（如 #!/usr/bin/env ruby / #!/usr/bin/env node）
        shebang = shebang_interpreter(src)
        default_run = [os.path.basename(shebang), install_to] if shebang else None
    run = override.pop("run", None) or default_run
    if not isinstance(run, list) or not run or not all(isinstance(x, str) and x for x in run):
        raise rp.PackError([f"program.run: 无法为 {rel} 推导出可执行命令，需显式提供 run"])
    allow = override.pop("allow", None)
    if allow is None:
        allow = {"bin": run[0], "args_prefix": run[1:]}
    if not isinstance(allow, dict) or not isinstance(allow.get("bin"), str) or not allow.get("bin"):
        raise rp.PackError(["program.allow 必须包含非空 bin"])
    args_prefix = allow.get("args_prefix", [])
    if not isinstance(args_prefix, list) or not all(isinstance(x, str) for x in args_prefix):
        raise rp.PackError(["program.allow.args_prefix 必须是字符串数组"])

    reported_name = override.pop("name", None) or Path(install_to).name.split(".")[0]
    slug = override.pop("slug", None) or (re.sub(r"[^a-z0-9]+", "_", reported_name.lower()).strip("_") or "program")
    return {
        **override,
        "name": reported_name,
        "slug": slug,
        "source": rel,
        "install_to": install_to,
        "run": list(run),
        "allow": {"bin": allow["bin"], "args_prefix": list(args_prefix)},
    }


def detect_programs(source_dir):
    source_dir = Path(source_dir)
    progs = []
    scripts_dir = source_dir / "scripts"
    if not scripts_dir.is_dir():
        return progs
    seen_slugs = set()
    for f in sorted(scripts_dir.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() not in CODE_SUFFIXES and shebang_interpreter(f) is None:
            continue
        rel = f.relative_to(source_dir).as_posix()
        prog = program_from_file(rel, source_dir)
        if prog["slug"] in seen_slugs:
            prog["slug"] = _slug_id(prog["slug"] + "-" + Path(rel).stem.replace(".", "_"), "program")
            prog["slug"] = prog["slug"].replace("-", "_").replace(".", "_")
        seen_slugs.add(prog["slug"])
        progs.append(prog)
    return progs


# ---------------------------------------------------------------- manifest validation


def _validate_manifest(manifest):
    errors = []
    if not isinstance(manifest, dict):
        return ["methodology.json: 必须是 JSON 对象"]
    if manifest.get("schema") != "methodology/v0":
        errors.append("schema: 必须等于 'methodology/v0'")
    if not isinstance(manifest.get("id"), str) or not rp.PACK_ID_RE.match(manifest["id"] or ""):
        errors.append("id: 必须为小写点分标识，如 my-team.method")
    if not isinstance(manifest.get("name"), str) or not manifest["name"].strip():
        errors.append("name: 必须是非空字符串")
    for key in ("gates", "redlines", "programs"):
        if key in manifest and not isinstance(manifest[key], list):
            errors.append(f"{key}: 必须是数组")
    for i, g in enumerate(manifest.get("gates") or [] if isinstance(manifest.get("gates"), list) else []):
        if not isinstance(g, dict) or not isinstance(g.get("id"), str) or not GATE_ID_RE.match(g["id"]):
            errors.append(f"gates[{i}].id: 必须形如 G-XXX-1")
    for i, r in enumerate(manifest.get("redlines") or [] if isinstance(manifest.get("redlines"), list) else []):
        if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not REDLINE_ID_RE.match(r["id"]):
            errors.append(f"redlines[{i}].id: 必须形如 R1")
    topics = manifest.get("topics")
    if topics is not None and (not isinstance(topics, list) or not all(isinstance(x, str) for x in topics)):
        errors.append("topics: 必须为字符串数组，供指导型方法论按主题检索")
    errors.extend(rp._scope_errors(manifest))
    return errors


# ---------------------------------------------------------------- parse a source


def parse_methodology(source_dir, source_label=None, id_override=None, version_override=None):
    """Parse a methodology directory into a draft dict (no installation)."""
    source_dir = Path(source_dir)
    docs = []
    for md in sorted(source_dir.rglob("*.md")):
        if not md.is_file():
            continue
        rel = md.relative_to(source_dir).as_posix()
        try:
            docs.append((rel, md.read_text(encoding="utf-8")))
        except OSError:
            continue

    manifest = None
    mjson = source_dir / "methodology.json"
    if mjson.is_file():
        source_kind = "manifest"
        try:
            manifest = json.loads(mjson.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            raise rp.PackError([f"methodology.json: 解析失败：{e}"])
        errors = _validate_manifest(manifest)
        if errors:
            raise rp.PackError(errors)
    elif (source_dir / "SKILL.md").is_file():
        source_kind = "skill"
    elif docs:
        source_kind = "markdown"
    else:
        raise rp.PackError([
            "未发现方法论内容：需包含 methodology.json、SKILL.md 或至少 1 个 .md 文件"
        ])

    skill_text = next((t for rel, t in docs if rel == "SKILL.md"), "")
    frontmatter = parse_frontmatter(skill_text) if skill_text else {}
    first_doc_text = docs[0][1] if docs else ""

    # id
    raw_id = id_override or (manifest or {}).get("id") or frontmatter.get("name") or source_label or source_dir.name
    mid = _slug_id(raw_id)
    if not rp.PACK_ID_RE.match(mid):
        raise rp.PackError([f"id: 无法从来源推导出合法规则包 id，当前得到 {mid!r}；需用 --id 指定"])

    # name
    heading = _first_heading(skill_text) if skill_text else ""
    if not heading:
        heading = _first_heading(first_doc_text)
    name = (manifest or {}).get("name") or ""
    if not name and heading:
        name = re.sub(r"\s*v\d+(?:\.\d+){1,2}\s*$", "", heading).strip()
    if not name:
        name = re.sub(r"\s+", " ", frontmatter.get("description") or "").strip()
        if len(name) > 80:
            name = name[:80].rstrip(" ,;") + "…"
    name = re.sub(r"\s+", " ", name or mid).strip()[:160]

    # version
    version = _normalize_version(version_override or (manifest or {}).get("version"))
    if version is None:
        hint = None
        m = GENERIC_VERSION_RE.search("\n".join(t for _r, t in docs))
        if m:
            hint = m.group(1)
        else:
            m2 = VERSION_HINT_RE.search(heading or "")
            if m2:
                hint = m2.group(1)
        version = _normalize_version(hint) or "1.0.0"

    # gates / redlines
    gates = []
    seen_g = set()
    for g in (manifest or {}).get("gates") or []:
        gates.append(
            {
                "id": g.get("id"),
                "name": g.get("name") or "",
                "type": g.get("type") or "Warn",
                "checker": g.get("checker") or "",
                "fix": g.get("fix") or "",
                "section": g.get("section") or "",
                "source": "methodology.json",
            }
        )
        seen_g.add(g.get("id"))
    for g in extract_gates(docs):
        if g["id"] in seen_g:
            continue
        seen_g.add(g["id"])
        gates.append(g)

    redlines = []
    seen_r = set()
    for r in (manifest or {}).get("redlines") or []:
        redlines.append({"id": r.get("id"), "text": r.get("text") or "", "why": r.get("why") or "", "source": "methodology.json"})
        seen_r.add(r.get("id"))
    for r in extract_redlines(docs):
        if r["id"] in seen_r:
            continue
        seen_r.add(r["id"])
        redlines.append(r)

    # programs
    if manifest is not None and "programs" in manifest:
        programs = []
        for i, p in enumerate(manifest.get("programs") or []):
            if not isinstance(p, dict) or not p.get("file"):
                raise rp.PackError([f"programs[{i}].file: 必须提供脚本相对路径"])
            override = {k: v for k, v in p.items() if k != "file"}
            try:
                programs.append(program_from_file(p["file"], source_dir, override))
            except rp.PackError as e:
                raise rp.PackError([f"programs[{i}]: {msg}" for msg in e.errors])
    else:
        programs = detect_programs(source_dir)

    description = (manifest or {}).get("description") or frontmatter.get("description") or ""
    llm_review = bool((manifest or {}).get("llm_review", False))
    sc = rp.manifest_scope(manifest or {})
    topics = [str(x).strip() for x in ((manifest or {}).get("topics") or []) if isinstance(x, str) and x.strip()]

    return {
        "schema": "methodology/v0",
        "id": mid,
        "name": name,
        "version": version,
        "description": re.sub(r"\s+", " ", str(description)).strip()[:400],
        "source_kind": source_kind,
        "docs": [{"path": rel, "title": _first_heading(text) or Path(rel).stem} for rel, text in docs],
        "gates": gates,
        "redlines": redlines,
        "programs": programs,
        "llm_review": llm_review,
        "rulepack_path": (manifest or {}).get("rulepack_path"),
        "scope": sc["scope"],
        "project": sc["project"],
        "topics": topics,
    }


# ---------------------------------------------------------------- template <-> project bindings (多对多 · 配置即加载)


def template_binding(home, methodology_id):
    """Resolved template lane: all installed rulepacks + programs' commands.allow (auto-whitelist)."""
    index = load_methodology_index(home)
    meta = index["methodologies"].get(methodology_id)
    if not meta:
        raise ConfigError(
            f"方法论模板未导入：{methodology_id}，需先执行 supervision methodology import <src>"
        )
    store = methodologies_dir(home) / meta.get("dir", "")
    data = read_json_lenient(store / "methodology.json")
    if not isinstance(data, dict):
        raise ConfigError(f"方法论模板 {methodology_id} 的安装目录已损坏：{store}")
    rulepacks = list(meta.get("rulepacks") or data.get("rulepacks") or [])
    allows = []
    for prog in data.get("programs", []):
        if isinstance(prog, dict) and isinstance(prog.get("allow"), dict):
            allow = prog["allow"]
            if isinstance(allow.get("bin"), str) and allow["bin"]:
                allows.append(
                    {"bin": allow["bin"], "args_prefix": list(allow.get("args_prefix") or [])}
                )
    return {
        "id": methodology_id,
        "name": meta.get("name") or data.get("name") or methodology_id,
        "rulepacks": rulepacks,
        "commands_allow": allows,
        "strategy": None,
    }


def template_projects(home):
    """Many-to-many matrix (registry + project.json): {projects: {pid: [tids]}, templates: {tid: [pids]}}."""
    registry = load_registry(home)
    projects_map = {}
    for entry in registry.get("projects", []):
        ids = []
        for mid in entry.get("methodologies", []) or []:
            if mid not in ids:
                ids.append(mid)
        try:
            cfg = load_project_config(Path(entry.get("path")))
            for mid in cfg.methodologies:
                if mid not in ids:
                    ids.append(mid)
        except Exception:  # noqa: BLE001 — broken project config shouldn't break the matrix
            pass
        projects_map[entry["id"]] = ids
    templates_map = {}
    for pid, mids in projects_map.items():
        for mid in mids:
            templates_map.setdefault(mid, []).append(pid)
    return {"projects": projects_map, "templates": templates_map}


# ---------------------------------------------------------------- optional LLM extraction (P3 #5)

LLM_EXTRACT_SYSTEM = (
    "You extract engineering supervision gates and redlines from methodology documents. "
    'Reply with ONLY JSON: {"gates": [{"id": "G-XXX-1", "name": "...", '
    '"type": "Block|Warn|Review|Audit|Redline", "checker": "how to check", '
    '"fix": "how to fix", "section": "§"}], '
    '"redlines": [{"id": "R1", "text": "...", "why": "..."}]}. '
    "Only extract items explicitly stated in the text; do not invent."
)


def _sanitize_gate_id(raw):
    s = re.sub(r"[^A-Za-z0-9-]+", "-", str(raw or "").upper()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    if not s:
        s = "G-LLM"
    if not s.startswith("G-"):
        s = "G-" + s
    return s if GATE_ID_RE.match(s) else None


def _canon_type(raw):
    if isinstance(raw, str):
        for t in GATE_TYPES:
            if raw.strip().lower() == t.lower():
                return t
    return "Review"


def extract_prose_gates_llm(cfg, doc_texts, draft):
    """Ask the model for gate/redline candidates from narrative docs; merge as `proposed`."""
    from . import llm as llm_mod

    max_chars = int(cfg.get("max_input_chars") or 24000)
    parts = []
    total = 0
    for rel, text in doc_texts:
        block = f"### document: {rel}\n{text[:8000]}\n\n"
        if total + len(block) > max_chars:
            parts.append("（其余文档未纳入本次输入）\n")
            break
        parts.append(block)
        total += len(block)
    reply = llm_mod.call_model(cfg, LLM_EXTRACT_SYSTEM, "".join(parts))
    data = llm_mod.extract_json(reply)
    if not isinstance(data, dict):
        raise llm_mod.LlmError("模型输出格式错误：应为 {gates: [...], redlines: [...]} 对象")

    existing_g = {g["id"] for g in draft["gates"]}
    existing_r = {r["id"] for r in draft["redlines"]}
    added_g, added_r = [], []
    for item in data.get("gates") or []:
        if not isinstance(item, dict):
            continue
        gid = _sanitize_gate_id(item.get("id") or item.get("name"))
        if not gid or gid in existing_g:
            continue
        existing_g.add(gid)
        added_g.append(
            {
                "id": gid,
                "name": str(item.get("name") or "")[:120],
                "type": _canon_type(item.get("type")),
                "checker": str(item.get("checker") or "")[:200],
                "fix": str(item.get("fix") or "")[:200],
                "section": str(item.get("section") or "")[:40],
                "source": "llm-extract",
                "proposed": True,
            }
        )
    next_n = 1 + max([int(r[1:]) for r in existing_r if REDLINE_ID_RE.match(r)] or [0])
    for item in data.get("redlines") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        rid = str(item.get("id") or "").strip().upper()
        if not REDLINE_ID_RE.match(rid) or rid in existing_r:
            rid = f"R{next_n}"
            while rid in existing_r:
                next_n += 1
                rid = f"R{next_n}"
        existing_r.add(rid)
        next_n += 1
        added_r.append(
            {
                "id": rid,
                "text": text[:200],
                "why": str(item.get("why") or "")[:200],
                "source": "llm-extract",
                "proposed": True,
            }
        )
    draft["gates"].extend(added_g)
    draft["redlines"].extend(added_r)
    return added_g, added_r


# ---------------------------------------------------------------- rule files (不限量)


def _classify_rule_json(path):
    """Return ("pack", data) for a full Rulepack v0 manifest, or ("fragment", [rules]) for a rule fragment."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise rp.PackError([f"规则文件解析失败：{Path(path).name}，{e}"])
    if isinstance(data, dict) and data.get("schema") == "rulepack/v0":
        return "pack", data
    if isinstance(data, list):
        return "fragment", data
    if isinstance(data, dict) and isinstance(data.get("rules"), list):
        return "fragment", data["rules"]
    raise rp.PackError(
        [f"规则文件 {Path(path).name} 既非 Rulepack v0 清单，也非规则片段；需为 {{\"rules\": [...]}} 或规则数组"]
    )


def _walk_rule_files(source_dir):
    """Auto-discover rule files anywhere under the methodology source.

    Markers:
      - 任意目录下的 rulepack.json      → 完整 Rulepack 清单（pack_dir = 其所在目录）
      - 任意位置的 *.rulepack.json      → 完整 Rulepack 清单（pack_dir = 其所在目录）
      - 名为 rules 的目录下的 *.json     → 完整清单或规则片段（按内容判断）
    fixtures/ scripts/ .git/ node_modules 等目录被跳过。
    """
    found = []
    for dirpath, dirnames, filenames in os.walk(source_dir, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if d not in ("fixtures", "scripts", ".git", "node_modules", "__pycache__")
        )
        d = Path(dirpath)
        in_rules_dir = d.name == "rules"
        for fn in sorted(filenames):
            p = d / fn
            if fn == "rulepack.json" or fn.endswith(".rulepack.json"):
                found.append(("pack", d, p))
            elif in_rules_dir and fn.endswith(".json"):
                kind, _ = _classify_rule_json(p)
                if kind == "pack":
                    found.append(("pack", d, p))
                else:
                    found.append(("fragment", None, p))
    return found


def collect_rule_sources(source_dir, explicit=None):
    """Collect ([(pack_dir, manifest_path, rel)], [fragment_path, rel]) from explicit rulepack_path + auto-discovery."""
    source_dir = Path(source_dir)
    packs = []
    fragments = []
    seen = set()

    def add_pack(pack_dir, manifest_path):
        key = ("pack", str(Path(manifest_path).resolve()))
        if key in seen:
            return
        seen.add(key)
        rel = Path(manifest_path).resolve().relative_to(source_dir.resolve()).as_posix()
        packs.append((Path(pack_dir), Path(manifest_path), rel))

    def add_fragment(path):
        key = ("frag", str(Path(path).resolve()))
        if key in seen:
            return
        seen.add(key)
        rel = Path(path).resolve().relative_to(source_dir.resolve()).as_posix()
        fragments.append((Path(path), rel))

    if explicit is not None:
        items = explicit if isinstance(explicit, list) else [explicit]
        for i, item in enumerate(items):
            if not isinstance(item, str) or not item.strip():
                raise rp.PackError([f"rulepack_path[{i}]: 必须是非空相对路径"])
            try:
                target = safe_join(source_dir, item)
            except PathEscapeError as e:
                raise rp.PackError([f"rulepack_path[{i}]: {e}"])
            if target.is_dir():
                if (target / "rulepack.json").is_file():
                    add_pack(target, target / "rulepack.json")
                else:
                    raise rp.PackError([f"rulepack_path[{i}]: 目录缺少 rulepack.json：{item}"])
            elif target.is_file():
                kind, _ = _classify_rule_json(target)
                if kind == "pack":
                    add_pack(target.parent, target)
                else:
                    add_fragment(target)
            else:
                raise rp.PackError([f"rulepack_path[{i}]: 路径不存在：{item}"])

    for kind, pack_dir, path in _walk_rule_files(source_dir):
        if kind == "pack":
            add_pack(pack_dir, path)
        else:
            add_fragment(path)
    return packs, fragments


# ---------------------------------------------------------------- template generation


def build_generated_pack(draft, with_llm_review=False, fragment_rules=None):
    """Build the generated Rulepack v0 (program gates + optional llm review + rule fragments).

    Returns (manifest, files, fixtures_dropped) or None.
    Rule fragments have no fixtures of their own; when fragments are present the auto
    fixtures (from programs) are dropped so the pack imports as `unverified`.
    """
    fragment_rules = list(fragment_rules or [])
    programs = draft["programs"]
    gates = draft["gates"]
    base_id = f"{draft['id']}.gates"
    rules = []
    files = {}
    for p in programs:
        slug = p["slug"]
        cmd_str = " ".join(p["run"])
        rules.append(
            {
                "id": f"{base_id}.program.{slug}.installed",
                "title": f"检查程序 {p['name']} 已接入项目",
                "severity": "block",
                "kind": "builtin",
                "check": {"type": "exists", "paths": [p["install_to"]]},
                "message": f"检查程序 {p['name']} 尚未接入项目，缺少文件 {p['install_to']}",
                "fix": (
                    f"运行 supervision methodology apply {draft['id']} --project <path> 接入检查程序与命令白名单，"
                    f"或将 {p['source']} 复制为 {p['install_to']}"
                ),
            }
        )
        rules.append(
            {
                "id": f"{base_id}.program.{slug}.run",
                "title": f"检查程序 {p['name']} 运行通过（运行命令）",
                "severity": "block",
                "kind": "command",
                "check": {"cmd": list(p["run"]), "cwd": ".", "timeout_sec": 120, "expect_exit": 0, "parse": "exit_code"},
                "message": f"检查程序 {p['name']} 运行未通过（命令：{cmd_str}）",
                "fix": f"运行 `{cmd_str}` 查看阻断项并按失败提示修复；模板脚本需先按本项目的实际情况调整配置区块",
            }
        )
        suffix = Path(p["install_to"]).suffix.lower()
        placeholder = "# methodology program placeholder (fixtures)\n" if suffix in (".py", ".sh") else "// methodology program placeholder (fixtures)\n"
        files[f"fixtures/good/{p['install_to']}"] = placeholder

    if with_llm_review:
        rubric_lines = [
            f"{g['id']} {g.get('name', '')} {('[' + g['type'] + ']') if g.get('type') else ''}".strip()
            for g in gates[:30]
        ] or ["按方法论的核心规则逐条自查"]
        rules.append(
            {
                "id": f"{base_id}.llm.review",
                "title": f"{draft['name']} · LLM 审阅（advisory）",
                "severity": "review",
                "kind": "llm",
                "when": {"include": ["**/*.md", "**/*.py", "**/*.ts", "**/*.js", "**/*.mjs"]},
                "check": {
                    "prompt": f"依据方法论《{draft['name']}》审阅下列文件，指出违反核心规则与门禁要求之处",
                    "rubric": "\n".join(rubric_lines),
                },
                "message": f"方法论《{draft['name']}》的 LLM 审阅建议，需人工复核",
                "fix": "人工复核 LLM 审阅建议；确认成立则按建议修复",
            }
        )

    if fragment_rules:
        rules.extend(fragment_rules)
    if not rules:
        return None
    fixtures_dropped = bool(programs and fragment_rules)
    manifest = {
        "schema": "rulepack/v0",
        "id": base_id,
        "name": f"{draft['name']} · 方法论门禁",
        "version": draft["version"],
        "author": f"methodology:{draft['id']}",
        "description": (
            f"由方法论 {draft['id']}@{draft['version']} 自动生成："
            f"{len(programs)} 个检查程序，各生成接入与运行门禁" + ("；另含 LLM 审阅规则（advisory）" if with_llm_review else "")
        ),
        "targets": ["any"],
        "rules": rules,
    }
    if programs and not fragment_rules:
        manifest["fixtures"] = {"good": ["fixtures/good"], "bad": ["fixtures/bad"]}
        files["fixtures/bad/README.md"] = "# 未接入检查程序的项目（fixtures 反例）\n"
    return manifest, files, fixtures_dropped


def render_checklist(meta):
    lines = [
        f"# 方法论监理清单 — {meta['name']}",
        "",
        f"- 方法论：`{meta['id']}@{meta['version']}`；来源：{meta['source_kind']}",
        f"- 自动检查：{len(meta['programs'])} 个检查程序 · 文字要求：{len(meta['gates'])} 条门禁、{len(meta['redlines'])} 条红线",
        f"- 已绑定规则包：{'、'.join('`' + p + '`' for p in meta['rulepacks']) or '无'}",
        f"- 生成时间：{meta.get('imported_at', '')}，由 `supervision methodology import` 自动生成",
        "",
    ]
    if meta.get("rule_files"):
        lines.insert(
            5,
            f"- 附带规则文件（{len(meta['rule_files'])}）："
            + "、".join(f"`{p}`" for p in meta["rule_files"]),
        )
    if meta["programs"]:
        lines.append("## 检查程序（由平台管理）")
        lines.append("")
        lines.append("| 程序 | 源码 | 接入到项目 | 执行命令 | 白名单 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for p in meta["programs"]:
            allow = p["allow"]
            lines.append(
                f"| {p['name']} | `{p['source']}` | `{p['install_to']}` | `{' '.join(p['run'])}` | bin `{allow['bin']}` · args_prefix `{allow.get('args_prefix', [])}` |"
            )
        lines.append("")
        lines.append("> 模板脚本通常需要按项目实际修改其中的 CONFIG / 路径区块；改 CONFIG 属豁免级动作，需在 PR 写理由并记台账。")
        lines.append("")
    if meta["gates"]:
        lines.append("## 门禁一览（审计清单）")
        lines.append("")
        lines.append("| 编号 | 名称 | 类型 | 检查方式 / 命令 | 失败怎么改 | 章节 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for g in meta["gates"]:
            name_cell = g.get("name", "") + ("（LLM 抽取，待人工确认）" if g.get("proposed") else "")
            row = [g.get("id", ""), name_cell, g.get("type", ""), g.get("checker", ""), g.get("fix", ""), g.get("section", "")]
            lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
        lines.append("")
        if any(g.get("proposed") for g in meta["gates"]):
            lines.append("> 标注「LLM 抽取，待人工确认」的门禁来自可选的 LLM 文本抽取，未经自动校验，需人工确认后方可作为审计依据。")
            lines.append("")
    if meta["redlines"]:
        lines.append("## 红线（不可豁免）")
        lines.append("")
        for r in meta["redlines"]:
            why = f" — {r['why']}" if r.get("why") else ""
            mark = "（LLM 抽取，待人工确认）" if r.get("proposed") else ""
            lines.append(f"- **{r['id']}** {r.get('text', '')}{why}{mark}")
        lines.append("")
    if meta["docs"]:
        lines.append("## 方法论原文")
        lines.append("")
        for d in meta["docs"]:
            lines.append(f"- `{d['path']}`" + (f" — {d['title']}" if d.get("title") else ""))
        lines.append("")
    lines.append("## 使用")
    lines.append("")
    lines.append(f"1. 接入项目：`supervision methodology apply {meta['id']} --project <path>`（写入自检脚本、绑定规则包与命令白名单、追加本清单）")
    lines.append(f"2. 登记并检查：`supervision add <path>` → `supervision check --project <id>`")
    lines.append(f"3. 出口门禁：`supervision gate --project <id> --stage pack`")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- source resolution


class _MethodologySource:
    """Resolve dir / zip / single .md into a source directory (with cleanup)."""

    def __init__(self, src):
        self.src = Path(src).expanduser()
        self.tmp_dir = None
        self.source_dir = None
        self.source_label = None

    def __enter__(self):
        if not self.src.exists():
            raise rp.PackError([f"方法论源不存在：{self.src}"])
        if self.src.is_dir():
            self.source_dir = self.src
            self.source_label = self.src.name
            return self
        if self.src.is_file() and self.src.suffix.lower() in (".md", ".markdown", ".txt"):
            self.tmp_dir = Path(tempfile.mkdtemp(prefix="supervision-method-"))
            shutil.copyfile(self.src, self.tmp_dir / self.src.name)
            self.source_dir = self.tmp_dir
            self.source_label = self.src.stem
            return self
        if self.src.is_file() and self.src.suffix.lower() == ".zip":
            self.tmp_dir = Path(tempfile.mkdtemp(prefix="supervision-method-"))
            from .rulepack import PackError, safe_extract_zip

            try:
                safe_extract_zip(self.src, self.tmp_dir)
            except PackError:
                shutil.rmtree(self.tmp_dir, ignore_errors=True)
                self.tmp_dir = None
                raise
            self.source_dir = self.tmp_dir
            self.source_label = self.src.stem
            return self
        raise rp.PackError([f"方法论源必须是目录、zip 或单个 .md 文件：{self.src}"])

    def __exit__(self, *exc):
        if self.tmp_dir:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        return False


# ---------------------------------------------------------------- import / list / show / remove / apply


def import_methodology(src, home, id_override=None, version_override=None, with_llm_review=False, trust_script=False, extract_llm=False, scope=None, project=None):
    override = rp.scope_override(scope, project)
    with _MethodologySource(src) as source:
        draft = parse_methodology(
            source.source_dir,
            source_label=source.source_label,
            id_override=id_override,
            version_override=version_override,
        )
        if override is not None:
            draft["scope"] = override["scope"]
            draft["project"] = override["project"]

        # optional: LLM extraction of prose gates/redlines (draft, needs human confirmation)
        llm_extract = None
        if extract_llm:
            from . import llm as llm_mod

            cfg = llm_mod.get_llm_config(home)
            if not cfg.get("enabled") or not cfg.get("base_url") or not cfg.get("model"):
                raise rp.PackError(
                    [
                        "LLM 抽取（--extract-llm）需要先在 ~/.supervision/config.toml 配置 [llm]"
                        "（enabled = true、base_url、api_key、model）"
                    ]
                )
            doc_texts = []
            for d in draft.get("docs", []):
                p = source.source_dir / d["path"]
                try:
                    doc_texts.append((d["path"], p.read_text(encoding="utf-8")))
                except OSError:
                    continue
            try:
                added_g, added_r = extract_prose_gates_llm(cfg, doc_texts, draft)
            except llm_mod.LlmError as e:
                raise rp.PackError([f"LLM 抽取失败：{e}"])
            llm_extract = {
                "model": cfg.get("model"),
                "gates_added": len(added_g),
                "redlines_added": len(added_r),
                "proposed_ids": [g["id"] for g in added_g] + [r["id"] for r in added_r],
            }

        want_llm = bool(with_llm_review or draft.get("llm_review"))
        installed_packs = []
        warnings = []

        # 1) 收集不限量规则文件：完整 Rulepack 清单（任意位置 rulepack.json / *.rulepack.json /
        #    rules/ 内完整清单）+ 规则片段（rules/*.json 的 {rules:[...]} 或数组）
        pack_sources, fragment_sources = collect_rule_sources(
            source.source_dir, draft.get("rulepack_path")
        )
        fragment_rules = []
        fragment_seen = set()
        pack_schema = rp.load_schema()
        rule_schema = pack_schema["$defs"]["rule"]
        for fpath, rel in fragment_sources:
            kind, rules = _classify_rule_json(fpath)
            if kind != "fragment":
                raise rp.PackError([f"{rel}: 规则片段应为 {{rules:[...]}} 或规则数组"])
            for i, rule in enumerate(rules):
                errs = jsonschema_mini.validate(rule, rule_schema, pack_schema)
                if errs:
                    raise rp.PackError([f"{rel}: rules[{i}]: {err}" for err in errs])
                rid = rule["id"]
                if rid in fragment_seen:
                    raise rp.PackError([f"{rel}: 规则 id 重复：{rid}（与其它规则片段冲突）"])
                fragment_seen.add(rid)
                fragment_rules.append(rule)

        # 2) 生成模板规则包（方法论程序 + 可选 LLM 审阅 + 规则片段）
        base_id = f"{draft['id']}.gates"
        reserved = set()
        for prog in draft["programs"]:
            reserved.add(f"{base_id}.program.{prog['slug']}.installed")
            reserved.add(f"{base_id}.program.{prog['slug']}.run")
        if want_llm:
            reserved.add(f"{base_id}.llm.review")
        clash = fragment_seen & reserved
        if clash:
            raise rp.PackError([f"规则片段 id 与生成规则冲突：{', '.join(sorted(clash))}"])

        generated = build_generated_pack(draft, with_llm_review=want_llm, fragment_rules=fragment_rules)
        if generated is not None:
            manifest, files, fixtures_dropped = generated
            tmp = Path(tempfile.mkdtemp(prefix="supervision-mpack-"))
            try:
                (tmp / "rulepack.json").write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                for rel, content in files.items():
                    p2 = tmp / rel
                    p2.parent.mkdir(parents=True, exist_ok=True)
                    p2.write_text(content, encoding="utf-8")
                try:
                    res = rp.import_rulepack(tmp, home, trust_script=trust_script)
                except rp.PackError as e:
                    raise rp.PackError(["生成的模板规则包安装失败："] + e.errors)
                installed_packs.append(res["pack"]["id"])
                warnings.extend(res.get("warnings", []))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            if fragment_rules and not draft["programs"]:
                warnings.append("规则片段未提供 fixtures：生成的规则包标记为 unverified（block 降级为 warn）")
            elif fixtures_dropped:
                warnings.append(
                    "含规则片段：生成的规则包不含程序门禁的自动 fixtures（片段规则无法由其覆盖），"
                    "标记为未验证（block 规则降级为 warn）"
                )

        # 3) 逐份安装完整规则文件（数量不限；各自带 fixtures 时独立验证）
        for pack_dir, manifest_path, rel in pack_sources:
            stage_tmp = None
            try:
                if manifest_path.name == "rulepack.json":
                    import_dir = pack_dir
                else:
                    # *.rulepack.json 等命名：暂存并把清单改名为 rulepack.json 后导入
                    stage_tmp = Path(tempfile.mkdtemp(prefix="supervision-rpack-"))
                    shutil.copytree(pack_dir, stage_tmp, dirs_exist_ok=True)
                    (stage_tmp / manifest_path.name).replace(stage_tmp / "rulepack.json")
                    import_dir = stage_tmp
                try:
                    res = rp.import_rulepack(
                        import_dir,
                        home,
                        trust_script=trust_script,
                        scope=override["scope"] if override else None,
                        project=override["project"] if override else None,
                    )
                except rp.PackError as e:
                    raise rp.PackError([f"方法论自带规则文件安装失败（{rel}）："] + e.errors)
                if res["pack"]["id"] not in installed_packs:
                    installed_packs.append(res["pack"]["id"])
                warnings.extend(res.get("warnings", []))
            finally:
                if stage_tmp is not None:
                    shutil.rmtree(stage_tmp, ignore_errors=True)

        rule_files = [rel for _d, _m, rel in pack_sources] + [rel for _p, rel in fragment_sources]

        if not installed_packs:
            if not draft["gates"] and not draft["programs"] and draft["docs"]:
                warnings.append(
                    "未生成规则包（没有门禁 / 程序 / 规则文件）：已按「指导型方法论」保存——"
                    "用 supervision guide <主题>（或 MCP supervision_guidance）按需取用"
                )
            else:
                warnings.append(
                    "未生成任何规则包（未发现可执行程序、规则文件，也未传 --with-llm-review）：本方法论以审计清单形式保存；"
                    "绑定到项目后可继续补充规则，或使用 --with-llm-review 生成 AI 审阅规则"
                )

        # 3) store the template
        meta = dict(draft)
        meta.update(
            {
                "rulepacks": installed_packs,
                "rule_files": rule_files,
                "checklist": "CHECKLIST.md",
                "imported_at": now_iso(),
                "source_label": source.source_label,
            }
        )
        if llm_extract is not None:
            meta["llm_extract"] = llm_extract
            warnings.append(
                f"LLM 抽取追加 {llm_extract['gates_added']} 条门禁、{llm_extract['redlines_added']} 条红线"
                "（均为待人工确认草稿，见 CHECKLIST.md 标注）"
            )
        root = methodologies_dir(home)
        root.mkdir(parents=True, exist_ok=True)
        for existing in root.iterdir():
            if existing.is_dir() and existing.name.startswith(meta["id"] + "@"):
                shutil.rmtree(existing)
        dest = root / f"{meta['id']}@{meta['version']}"
        dest.mkdir(parents=True)
        shutil.copytree(source.source_dir, dest / "source")
        meta["hash"] = rp.hash_dir(dest / "source")
        meta["dir"] = dest.name
        dest_meta = {
            k: v for k, v in meta.items() if k not in ("dir",)
        }
        (dest / "methodology.json").write_text(json.dumps(dest_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        (dest / "CHECKLIST.md").write_text(render_checklist(meta), encoding="utf-8")

        index = load_methodology_index(home)
        summary = {
            "id": meta["id"],
            "name": meta["name"],
            "version": meta["version"],
            "dir": dest.name,
            "description": meta["description"],
            "source_kind": meta["source_kind"],
            "gate_count": len(meta["gates"]),
            "redline_count": len(meta["redlines"]),
            "program_count": len(meta["programs"]),
            "rulepacks": installed_packs,
            "rule_file_count": len(rule_files),
            "topics": meta.get("topics") or [],
            "scope": meta.get("scope", "generic"),
            "project": meta.get("project"),
            "hash": meta["hash"],
            "imported_at": meta["imported_at"],
        }
        index["methodologies"][meta["id"]] = summary
        save_methodology_index(home, index)
        return {
            "installed": True,
            "methodology": summary,
            "checklist": str(dest / "CHECKLIST.md"),
            "warnings": warnings,
        }


def list_methodologies(home):
    index = load_methodology_index(home)
    out = []
    for mid in sorted(index["methodologies"]):
        meta = dict(index["methodologies"][mid])
        store = methodologies_dir(home) / meta.get("dir", "")
        meta["installed"] = store.is_dir()
        data = read_json_lenient(store / "methodology.json") if meta["installed"] else None
        sc = rp.manifest_scope(data if isinstance(data, dict) else meta)
        meta["scope"] = sc["scope"]
        meta["project"] = sc["project"]
        meta["topics"] = (data.get("topics") if isinstance(data, dict) else None) or meta.get("topics") or []
        out.append(meta)
    return out


def get_methodology_meta(home, mid):
    index = load_methodology_index(home)
    meta = index["methodologies"].get(mid)
    if not meta:
        raise ConfigError(f"方法论未导入：{mid}（supervision methodology import <dir|zip|md>）")
    return meta


def read_methodology_store(home, mid):
    meta = get_methodology_meta(home, mid)
    store = methodologies_dir(home) / meta["dir"]
    data = read_json_lenient(store / "methodology.json")
    if not isinstance(data, dict):
        raise ConfigError(f"方法论 {mid} 的安装目录损坏：{store}")
    return meta, data, store


def methodology_scope(home, mid):
    """{"scope","project"} of an installed methodology (generic packs are usable by any project)."""
    meta, data, _store = read_methodology_store(home, mid)
    return rp.manifest_scope(data if isinstance(data, dict) else meta)


def remove_methodology(home, mid, keep_rulepacks=False):
    meta = get_methodology_meta(home, mid)
    # 删除 = 彻底删除：先解除所有项目的绑定（registry + 项目配置），避免留下死引用
    unbound_from = []
    try:
        registry = load_registry(home)
        changed = False
        for entry in registry.get("projects", []):
            ids = list(entry.get("methodologies") or [])
            if mid in ids:
                entry["methodologies"] = [m for m in ids if m != mid]
                changed = True
                unbound_from.append(entry["id"])
            try:
                cfg_path = project_config_path(Path(entry["path"]))
                if cfg_path.exists():
                    cfg = read_json_lenient(cfg_path)
                    if isinstance(cfg, dict) and isinstance(cfg.get("methodologies"), list) and mid in cfg["methodologies"]:
                        cfg["methodologies"] = [m for m in cfg["methodologies"] if m != mid]
                        write_json_atomic(cfg_path, cfg)
                        if entry["id"] not in unbound_from:
                            unbound_from.append(entry["id"])
            except Exception:  # noqa: BLE001
                pass
        if changed:
            save_registry(registry, home)
        for pid in unbound_from:
            try:
                from .state import archive_lane

                archive_lane(home, pid, mid)
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass
    index = load_methodology_index(home)
    index["methodologies"].pop(mid, None)
    store = methodologies_dir(home) / meta["dir"]
    removed_dir = False
    if store.is_dir():
        shutil.rmtree(store)
        removed_dir = True
    save_methodology_index(home, index)
    removed_packs = []
    if not keep_rulepacks:
        for pid in meta.get("rulepacks", []):
            try:
                rp.remove_pack(home, pid)
                removed_packs.append(pid)
            except rp.PackError:
                pass
    return {
        "methodology": meta,
        "removed_dir": removed_dir,
        "removed_rulepacks": removed_packs,
        "unbound_from": unbound_from,
    }


def apply_methodology(home, mid, project_root):
    """Apply a methodology template to a project (only writes missing files / adds config entries)."""
    meta, data, store = read_methodology_store(home, mid)
    root = Path(project_root)
    if not root.is_dir():
        raise ConfigError(f"项目目录不存在：{root}")
    sc = rp.manifest_scope(data)
    if sc["scope"] == "project" and sc["project"]:
        try:
            target = str(root.resolve())
            ids = [
                e.get("id")
                for e in load_registry(home).get("projects", [])
                if str(Path(e.get("path", "")).resolve()) == target
            ]
        except Exception:  # noqa: BLE001 — registry unreadable → skip the guard
            ids = []
        if ids and ids[0] != sc["project"]:
            raise ConfigError(
                f"方法论《{data.get('name') or mid}》是项目级（只属于项目 {sc['project']}），"
                f"不能应用到项目 {ids[0]}"
            )
    src_root = store / "source"
    actions = {"methodology": mid, "project": str(root), "programs": [], "mounted": [], "allowed": [], "checklist": None, "warnings": []}

    # 1) copy program scripts (never overwrite)
    for p in data.get("programs", []):
        try:
            install_rel = _validate_rel_path(p.get("install_to"), "program.install_to")
        except rp.PackError as e:
            actions["warnings"].append(e.errors[0])
            continue
        src_file = src_root / p["source"]
        if not src_file.is_file():
            actions["warnings"].append(f"程序源码缺失：{p['source']}")
            continue
        dest = root / install_rel
        if dest.exists():
            actions["programs"].append({"name": p["name"], "install_to": install_rel, "status": "exists"})
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_file, dest)
            actions["programs"].append({"name": p["name"], "install_to": install_rel, "status": "copied"})

    # 2) project config: rulepacks + commands.allow
    cfg_path = project_config_path(root)
    if cfg_path.exists():
        data_cfg = read_json_lenient(cfg_path)
        if not isinstance(data_cfg, dict):
            raise ConfigError(f"project.json 无法解析：{cfg_path}")
    else:
        data_cfg = default_project_json()
    cfg_rulepacks = data_cfg.setdefault("rulepacks", [])
    if not isinstance(cfg_rulepacks, list):
        raise ConfigError("project.json 的 rulepacks 必须是数组")
    # 配置即加载：模板已绑定为独立通道（project.json 或 registry methodologies）时，
    # 其规则包不再重复绑定到 default 通道；apply 仅负责写入自检脚本、命令白名单与审计清单。
    bound = mid in (data_cfg.get("methodologies") or [])
    if not bound:
        try:
            root_str = str(root.resolve())
            for e in load_registry(home).get("projects", []):
                if str(e.get("path")) == root_str and mid in (e.get("methodologies") or []):
                    bound = True
                    break
        except Exception:  # noqa: BLE001 — registry issues shouldn't block file materialization
            pass
    actions["bound_template"] = bound
    if not bound:
        for pid in data.get("rulepacks", []):
            if pid not in cfg_rulepacks:
                cfg_rulepacks.append(pid)
                actions["mounted"].append(pid)
    allow = data_cfg.setdefault("commands", {}).setdefault("allow", [])
    if not isinstance(allow, list):
        raise ConfigError("project.json 的 commands.allow 必须是数组")
    for p in data.get("programs", []):
        entry = p.get("allow") or {}
        exists = any(
            isinstance(a, dict) and a.get("bin") == entry.get("bin") and list(a.get("args_prefix", [])) == list(entry.get("args_prefix", []))
            for a in allow
        )
        if not exists:
            allow.append({"bin": entry.get("bin"), "args_prefix": list(entry.get("args_prefix", []))})
            actions["allowed"].append({"bin": entry.get("bin"), "args_prefix": list(entry.get("args_prefix", []))})
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(cfg_path, data_cfg)

    # 3) checklist copy
    checklist_src = store / "CHECKLIST.md"
    checklist_dest = root / "docs" / "supervision" / f"{mid}-CHECKLIST.md"
    if checklist_dest.exists():
        actions["checklist"] = {"path": str(checklist_dest), "status": "exists"}
    elif checklist_src.is_file():
        checklist_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(checklist_src, checklist_dest)
        actions["checklist"] = {"path": str(checklist_dest), "status": "copied"}
    return actions


# ---------------------------------------------------------------- 指导型方法论（按主题检索 / 按需取用，不自动注入）


def guidance_index(home):
    """方法论「指导」目录：把每套方法论当成可检索的指南（含门禁型方法论里的说明文档）。"""
    out = []
    for meta in list_methodologies(home):
        mid = meta["id"]
        try:
            _m, data, _store = read_methodology_store(home, mid)
        except ConfigError:
            continue
        docs = data.get("docs") or []
        gates = len(data.get("gates") or [])
        programs = len(data.get("programs") or [])
        out.append(
            {
                "id": mid,
                "name": data.get("name") or meta.get("name") or mid,
                "description": data.get("description") or meta.get("description") or "",
                "topics": data.get("topics") or meta.get("topics") or [],
                "gates": gates,
                "programs": programs,
                "kind": "guidance" if not (gates or programs) else "gate",
                "docs": [{"path": d.get("path"), "title": d.get("title") or ""} for d in docs if isinstance(d, dict)],
            }
        )
    return out


def search_guidance(home, query=None):
    """按主题/名称/说明/文档标题搜方法论（空 query 返回全部目录）。"""
    rows = guidance_index(home)
    q = str(query or "").strip().lower()
    if not q:
        return rows
    tokens = [t for t in q.replace("，", " ").replace(",", " ").split() if t]
    matched = []
    for r in rows:
        hay = " ".join(
            [r["id"], r["name"], r["description"], " ".join(r["topics"]), " ".join(d["title"] for d in r["docs"])]
        ).lower()
        if q in hay or any(tok in hay for tok in tokens):
            matched.append(r)
    return matched


def read_guidance(home, mid, file=None, full=False, max_chars=6000, offset=0):
    """取一套方法论的指导正文（默认截断到 max_chars 字；可指定 file 只看某篇；大文档用 offset 翻页）。"""
    _meta, data, store = read_methodology_store(home, mid)
    src = store / "source"
    docs = [d.get("path") for d in (data.get("docs") or []) if isinstance(d, dict) and d.get("path")]
    if file:
        if file not in docs:
            raise ConfigError(f"这篇文档不在方法论 {mid} 里：{file}（可选：{', '.join(docs) or '（无）'}）")
        targets = [file]
    else:
        targets = docs
    try:
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        max_chars = int(max_chars or 6000)
    except (TypeError, ValueError):
        max_chars = 6000
    if max_chars < 1:
        max_chars = 6000
    pieces = []
    for rel in targets:
        try:
            text = (src / rel).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        pieces.append(f"===== {rel} =====\n{text}\n")
    full_text = "\n".join(pieces)
    total_chars = len(full_text)
    chunk = full_text[offset:] if full else full_text[offset : offset + max_chars]
    end = offset + len(chunk)
    truncated = end < total_chars
    text_out = chunk
    if truncated and not full:
        text_out = (
            f"{chunk}\n（内容已截断：当前返回第 {offset}–{end} 字，共 {total_chars} 字。"
            f"继续读取请传入 offset={end}，或使用 file 参数仅读取单篇）"
        )
    return {
        "id": mid,
        "name": data.get("name") or mid,
        "topics": data.get("topics") or [],
        "docs": docs,
        "text": text_out,
        "truncated": truncated,
        "offset": offset,
        "total_chars": total_chars,
        "next_offset": end if truncated else None,
    }
