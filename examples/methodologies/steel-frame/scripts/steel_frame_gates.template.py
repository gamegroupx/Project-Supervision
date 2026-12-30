#!/usr/bin/env python3
"""架构钢架 · 通用门禁（零依赖模板 · Python 3.10+ 标准库）

来源：Project Supervision 方法论「架构钢架 · 工程监理方法论（通用版）」（id: steel-frame）。
用法：把本文件拷为 <项目>/scripts/steel_frame_gates.py，按项目改下面 CONFIG，然后运行：

    python3 scripts/steel_frame_gates.py

六段检查（CONFIG 里留 None / 空 = 未启用，打印 [SKIP]）：
  ① 文档指针门   关键文档存在 + Markdown 相对链接不悬空
  ② 文档治理门   doc-registry/v1 登记表：现行/历史归类、索引覆盖
  ③ 不变量门     forbidden_patterns：把事故固化成规则（正则 + allow 白名单）
  ④ i18n 对齐门  多语言 JSON 键集合一致
  ⑤ 分层方向门   layers：Python import 级「低层不得依赖高层」
  ⑥ 模块归属门   modules.json 数据驱动：一模块一 owner/DAO，跨模块只能走 owner

退出码：0 全部通过（含跳过）；1 有段 FAIL（逐条打印明细）。门禁只读，不改任何项目文件。
"""
from __future__ import annotations

import ast
import fnmatch
import json
import posixpath
import re
import sys
from pathlib import Path
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — 捕获环境（如测试）下 stdout 不支持重配
        pass

ROOT = Path(__file__).resolve().parents[1]

# 这些目录不参与任何扫描
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__",
    ".venv", "venv", "build", "dist", ".supervision", ".pytest_cache",
}

# ====================================================================
# CONFIG  ← 按项目改这里
# ====================================================================
CONFIG = {
    # ① 文档指针门：关键文档必须存在；doc_globs 命中的 Markdown 相对链接不得悬空
    "required_docs": ["README.md"],
    "doc_globs": ["*.md", "docs/**/*.md"],
    "doc_ignore": [],          # 仓库相对路径的 glob，如 ["docs/archive/**"]

    # ② 文档治理门：设成登记表路径即启用（doc-registry/v1，见 docs/架构钢架.md §4）
    # 例："doc_registry": "docs/architecture/doc_registry.json",
    "doc_registry": None,

    # ③ 不变量门：每条 = 正则 + 为什么 + 可选 allow（路径前缀/glob 白名单）与 only（限定 glob）
    "forbidden_patterns": [
        {"re": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "why": "私钥不得进仓库"},
        {"re": r"\b(?:pdb\.set_trace|breakpoint)\s*\(\s*\)", "why": "遗留 Python 调试断点"},
        {"re": r"^\s*debugger\s*;?\s*$", "why": "遗留 JS 调试断点"},
    ],
    "forbidden_globs": ["**/*.py", "**/*.js", "**/*.mjs", "**/*.cjs", "**/*.ts", "**/*.tsx", "**/*.jsx", "**/*.sh"],
    "forbidden_ignore": ["scripts/steel_frame_gates.py"],   # 门禁脚本自身不参与扫描

    # ④ i18n 对齐门：多语言 JSON 键集合必须一致（None = 不启用）
    # 例：{"zh": "locales/zh.json", "en": "locales/en.json"}
    "i18n_locales": None,

    # ⑤ 分层方向门（Python import 级）：低层不得依赖高层（None = 不启用）
    # 例：[{"from": "app/services/", "forbid": ["app.blueprints", "app.web"], "why": "业务层不得依赖入口层"}]
    "layers": None,

    # ⑥ 模块归属门（数据驱动，Python 参考实现；None = 不启用）
    # 例：{"registry": "docs/architecture/modules.json", "services_dir": "app/services",
    #      "dao_dir": "app/dao", "dao_package": "app.dao",
    #      "scan_dirs": ["app", "web_app.py"], "dao_support": ["__init__.py"]}
    "ownership": None,
}

MAX_FAILS = 30


# ==================================================================== helpers


def _walk(globs, ignore=()):
    """Yield (rel_posix, Path) for files under ROOT matching globs, minus ignore globs."""
    seen = set()
    ignore = list(ignore or [])
    for pat in globs or []:
        for p in ROOT.glob(pat):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(ROOT).as_posix()
            except ValueError:
                continue
            if any(part in SKIP_DIRS for part in rel.split("/")):
                continue
            if any(fnmatch.fnmatchcase(rel, g) for g in ignore):
                continue
            if rel in seen:
                continue
            seen.add(rel)
            yield rel, p


def _historical_prefixes():
    """historical_dirs from the doc registry (if configured and readable)."""
    reg_rel = CONFIG.get("doc_registry")
    if not reg_rel:
        return []
    try:
        reg = json.loads((ROOT / str(reg_rel)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    dirs = reg.get("historical_dirs") if isinstance(reg, dict) else None
    if not isinstance(dirs, list):
        return []
    return [str(d).replace("\\", "/").strip("/") for d in dirs if str(d).strip()]


def _is_historical(rel, hist):
    return any(rel == h or rel.startswith(h + "/") for h in hist)


def _matches_prefix(mod, prefix):
    return mod == prefix or mod.startswith(prefix + ".")


# ==================================================================== ① 文档指针门

LINK_RE = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def _md_links(text):
    """Yield (lineno, raw_target) for Markdown links outside fenced code blocks."""
    in_fence = False
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in LINK_RE.finditer(INLINE_CODE_RE.sub("", line)):
            yield i, m.group(1)


def _link_ok(md_rel, target):
    t = target.strip()
    if not t or t.startswith("#"):
        return True, None
    if SCHEME_RE.match(t):
        return True, None
    if "{{" in t or "{%" in t or "${" in t:
        return True, None
    t = unquote(t.split("#", 1)[0].split("?", 1)[0]).strip()
    if not t or t.startswith("/"):
        return True, None
    if ((ROOT / md_rel).parent / t).exists():
        return True, None
    return False, t


def check_docs_pointer():
    fails = []
    required = CONFIG.get("required_docs") or []
    for d in required:
        if not (ROOT / d).exists():
            fails.append(f"缺少关键文档：{d}")
    hist = _historical_prefixes()
    checked = 0
    for rel, p in _walk(CONFIG.get("doc_globs"), CONFIG.get("doc_ignore")):
        if _is_historical(rel, hist):
            continue
        checked += 1
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            fails.append(f"{rel}: 读取失败（{e}）")
            continue
        for ln, target in _md_links(text):
            ok, bad = _link_ok(rel, target)
            if not ok:
                fails.append(f"{rel}:{ln} 链接悬空 → {bad}")
    ok = not fails
    summary = (
        f"关键文档 {len(required)} 个齐全；检查 {checked} 个 Markdown，无悬空链接"
        if ok
        else f"{len(fails)} 处问题"
    )
    return ok, summary, fails, []


# ==================================================================== ② 文档治理门

HISTORY_BANNER_RE = re.compile(r"^\s*>\s*\*\*(?:历史|已冻结|归档)")


def check_doc_registry():
    reg_rel = CONFIG.get("doc_registry")
    if not reg_rel:
        return None
    reg_rel = str(reg_rel).replace("\\", "/")
    reg_path = ROOT / reg_rel
    if not reg_path.is_file():
        return False, f"缺少登记表 {reg_rel}", [f"缺少文档治理登记表：{reg_rel}"], []
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, "登记表无法解析", [f"{reg_rel} 解析失败：{e}"], []
    if not isinstance(reg, dict):
        return False, "登记表格式错误", [f"{reg_rel} 顶层必须是对象"], []
    fails = []
    current = reg.get("current_docs")
    hist = reg.get("historical_dirs")
    if not isinstance(current, list) or not all(isinstance(x, str) for x in current):
        fails.append(f"{reg_rel}: current_docs 必须是路径字符串数组")
        current = []
    if not isinstance(hist, list) or not all(isinstance(x, str) for x in hist):
        fails.append(f"{reg_rel}: historical_dirs 必须是路径字符串数组")
        hist = []
    current = [c.replace("\\", "/") for c in current]
    hist = [h.replace("\\", "/").strip("/") for h in hist if h.strip()]
    seen = set()
    for c in current:
        if c in seen:
            fails.append(f"current_docs 重复：{c}")
        seen.add(c)
        if _is_historical(c, hist):
            fails.append(f"现行文档不得位于历史目录：{c}")
        elif not (ROOT / c).is_file():
            fails.append(f"现行文档不存在：{c}")
    for rel, p in _walk(CONFIG.get("doc_globs"), CONFIG.get("doc_ignore")):
        if rel in seen or _is_historical(rel, hist):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace").splitlines()[:15]
        except OSError:
            head = []
        if any(HISTORY_BANNER_RE.match(line) for line in head):
            continue
        fails.append(f"未归类文档（不在 current_docs、不在 historical_dirs、无历史横幅）：{rel}")
    index_rel = reg.get("index")
    if index_rel:
        index_rel = str(index_rel).replace("\\", "/")
        ip = ROOT / index_rel
        if not ip.is_file():
            fails.append(f"文档索引不存在：{index_rel}")
        else:
            idx_text = unquote(ip.read_text(encoding="utf-8", errors="replace"))
            idx_dir = posixpath.dirname(index_rel) or "."
            for c in current:
                if c == index_rel:
                    continue
                rel_link = posixpath.relpath(c, idx_dir)
                if c not in idx_text and rel_link not in idx_text:
                    fails.append(f"现行文档未列入索引 {index_rel}：{c}")
    ok = not fails
    summary = (
        f"登记表有效；现行 {len(current)} 篇 · 历史目录 {len(hist)} 个 · 归类完整"
        if ok
        else f"{len(fails)} 处问题"
    )
    return ok, summary, fails, []


# ==================================================================== ③ 不变量门


def check_forbidden():
    pats = CONFIG.get("forbidden_patterns") or []
    if not pats:
        return None
    fails = []
    rules = []
    for i, item in enumerate(pats):
        try:
            rules.append(
                (
                    re.compile(item["re"]),
                    item.get("why") or "",
                    list(item.get("allow") or []),
                    item.get("only"),
                )
            )
        except (KeyError, TypeError, re.error) as e:
            fails.append(f"forbidden_patterns[{i}] 配置错误：{e}")
    if fails:
        return False, "配置错误", fails, []
    scanned = 0
    for rel, p in _walk(CONFIG.get("forbidden_globs"), CONFIG.get("forbidden_ignore")):
        scanned += 1
        active = []
        for rx, why, allow, only in rules:
            if any(rel == a or rel.startswith(a) or fnmatch.fnmatchcase(rel, a) for a in allow):
                continue
            if only:
                onlys = [only] if isinstance(only, str) else list(only)
                if not any(fnmatch.fnmatchcase(rel, o) for o in onlys):
                    continue
            active.append((rx, why))
        if not active:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ln, line in enumerate(text.splitlines(), 1):
            for rx, why in active:
                if rx.search(line):
                    fails.append(f"{rel}:{ln} 命中 /{rx.pattern}/：{why} — {line.strip()[:80]}")
    ok = not fails
    summary = (
        f"{len(rules)} 条反模式规则，扫描 {scanned} 个文件，无命中"
        if ok
        else f"{len(fails)} 处命中"
    )
    return ok, summary, fails, []


# ==================================================================== ④ i18n 对齐门


def _flatten_keys(obj, prefix=""):
    keys = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                keys |= _flatten_keys(v, full)
            else:
                keys.add(full)
    return keys


def check_i18n():
    loc = CONFIG.get("i18n_locales")
    if not loc:
        return None
    if not isinstance(loc, dict) or len(loc) < 2:
        return (
            False,
            "配置错误",
            ['i18n_locales 需形如 {"zh": "locales/zh.json", "en": "locales/en.json"}（至少两种语言）'],
            [],
        )
    fails = []
    keys_by = {}
    for name, rel in loc.items():
        p = ROOT / str(rel)
        if not p.is_file():
            fails.append(f"locale 文件不存在：{name} → {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            fails.append(f"locale 文件无法解析：{rel}（{e}）")
            continue
        if not isinstance(data, dict):
            fails.append(f"locale 文件顶层应为对象：{rel}")
            continue
        keys_by[name] = _flatten_keys(data)
    if not fails and len(keys_by) >= 2:
        union = set().union(*keys_by.values())
        for name in sorted(keys_by):
            missing = sorted(union - keys_by[name])
            if missing:
                shown = ", ".join(missing[:6]) + (" …" if len(missing) > 6 else "")
                fails.append(f"{name} 缺 {len(missing)} 个键：{shown}")
    ok = not fails
    if ok:
        total = len(set().union(*keys_by.values())) if keys_by else 0
        summary = "语言 " + "、".join(sorted(keys_by)) + f" 键集合一致（{total} 个键）"
    else:
        summary = f"{len(fails)} 处问题"
    return ok, summary, fails, []


# ==================================================================== ⑤ 分层方向门


def _module_name(rel):
    parts = rel[:-3].split("/") if rel.endswith(".py") else rel.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _iter_imports(py_path, rel):
    """Yield (lineno, dotted_module) for imports (absolute + relative resolved)."""
    try:
        source = py_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=rel)
    except (OSError, SyntaxError):
        return
    mod = _module_name(rel)
    is_init = rel.endswith("__init__.py")
    pkg = mod.split(".") if is_init else mod.split(".")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
                base = ".".join(base_parts)
                if node.module:
                    base = f"{base}.{node.module}" if base else node.module
            else:
                base = node.module or ""
            if base:
                yield node.lineno, base
            for alias in node.names:
                if alias.name == "*":
                    continue
                yield node.lineno, (f"{base}.{alias.name}" if base else alias.name)


def check_layers():
    layers = CONFIG.get("layers") or []
    if not layers:
        return None
    fails = []
    seen = set()
    scanned = 0
    for layer in layers:
        src = str(layer.get("from") or "").replace("\\", "/").strip("/")
        forbids = [str(x).strip(".") for x in (layer.get("forbid") or [])]
        why = layer.get("why") or ""
        if not src or not forbids:
            fails.append(f"layers 配置缺 from/forbid：{layer}")
            continue
        base = ROOT / src
        if base.is_dir():
            files = sorted(base.rglob("*.py"))
        elif base.is_file():
            files = [base]
        else:
            files = []
        if not files:
            fails.append(f"layers.from 下没有 Python 文件：{src}")
            continue
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            if any(part in SKIP_DIRS for part in rel.split("/")):
                continue
            scanned += 1
            for ln, mod in _iter_imports(p, rel):
                for fb in forbids:
                    if not _matches_prefix(mod, fb):
                        continue
                    key = (rel, ln, mod, fb)
                    if key in seen:
                        continue
                    seen.add(key)
                    suffix = f"；{why}" if why else ""
                    fails.append(f"{rel}:{ln} 违反分层方向：import {mod}（禁止 {fb}{suffix}）")
    ok = not fails
    summary = (
        f"{len(layers)} 条方向规则，扫描 {scanned} 个 .py，无违规"
        if ok
        else f"{len(fails)} 处违规"
    )
    return ok, summary, fails, []


# ==================================================================== ⑥ 模块归属门


def _service_of(rel, services_dir):
    prefix = services_dir + "/"
    if rel.startswith(prefix) and rel.endswith(".py"):
        rest = rel[len(prefix):]
        if "/" not in rest:
            return rest[:-3]
    return None


def check_ownership():
    cfg = CONFIG.get("ownership")
    if not cfg:
        return None
    fails = []
    notes = []
    reg_rel = str(cfg.get("registry") or "").replace("\\", "/")
    services_dir = str(cfg.get("services_dir") or "").replace("\\", "/").strip("/")
    dao_dir = str(cfg.get("dao_dir") or "").replace("\\", "/").strip("/")
    dao_package = str(cfg.get("dao_package") or "").strip(".")
    scan_dirs = [str(x).replace("\\", "/").strip("/") for x in (cfg.get("scan_dirs") or [])]
    dao_support = {str(x) for x in (cfg.get("dao_support") or [])}
    if not (reg_rel and services_dir and dao_dir and dao_package and scan_dirs):
        return (
            False,
            "配置不完整",
            ["ownership 需要 registry / services_dir / dao_dir / dao_package / scan_dirs"],
            [],
        )
    try:
        reg = json.loads((ROOT / reg_rel).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, "归属清单无法读取", [f"归属清单缺失或无法解析：{reg_rel}（{e}）"], []
    modules = reg.get("modules") if isinstance(reg, dict) else None
    if not isinstance(modules, list):
        return False, "归属清单格式错误", [f'{reg_rel}: 需要 {{"modules": [...]}}'], []
    seen_mods = set()
    dao_owner = {}
    svc_daos = {}
    for i, m in enumerate(modules):
        if not isinstance(m, dict):
            fails.append(f"{reg_rel}: modules[{i}] 不是对象")
            continue
        name = str(m.get("module") or f"#{i}")
        owner = str(m.get("owner_service") or "")
        svcs = [str(x) for x in (m.get("services") or [])] if isinstance(m.get("services"), list) else []
        dao = str(m.get("dao") or "")
        if name in seen_mods:
            fails.append(f"模块重复登记：{name}")
        seen_mods.add(name)
        if not owner or not dao:
            fails.append(f"模块 {name} 缺 owner_service 或 dao")
            continue
        if owner not in svcs:
            fails.append(f"模块 {name}：owner_service「{owner}」不在 services 列表里")
        if dao in dao_owner and dao_owner[dao] != name:
            fails.append(f"DAO 重复归属：{dao}（模块 {dao_owner[dao]} 与 {name}）")
        dao_owner[dao] = name
        if not (ROOT / services_dir / f"{owner}.py").is_file():
            fails.append(f"模块 {name}：owner 服务文件不存在 {services_dir}/{owner}.py")
        for s in svcs:
            if not (ROOT / services_dir / f"{s}.py").is_file():
                fails.append(f"模块 {name}：服务文件不存在 {services_dir}/{s}.py")
            svc_daos.setdefault(s, set()).add(dao)
        if not (ROOT / dao_dir / f"{dao}.py").is_file():
            fails.append(f"模块 {name}：DAO 文件不存在 {dao_dir}/{dao}.py")
        exc = m.get("exceptions") or {}
        if isinstance(exc, dict) and exc:
            notes.append(f"模块 {name} 有 {len(exc)} 条受控例外（只允许移除，不允许新增/扩大）")

    dao_base = ROOT / dao_dir
    if dao_base.is_dir():
        for f in sorted(dao_base.glob("*.py")):
            if f.name in dao_support or f.stem in dao_support:
                continue
            if f.stem not in dao_owner:
                fails.append(f"DAO 目录有未登记（或命名不合规）的文件：{dao_dir}/{f.name}")
    else:
        fails.append(f"DAO 目录不存在：{dao_dir}")

    seen_viol = set()

    def _dao_imports(p, rel):
        for ln, mod in _iter_imports(p, rel):
            for dao in dao_owner:
                if _matches_prefix(mod, f"{dao_package}.{dao}"):
                    yield ln, mod, dao

    # 运行时代码：只有登记服务能访问本模块 DAO，其余一律越界
    scanned = 0
    for sd in scan_dirs:
        base = ROOT / sd
        if base.is_dir():
            files = sorted(base.rglob("*.py"))
        elif base.is_file():
            files = [base]
        else:
            fails.append(f"scan_dirs 路径不存在：{sd}")
            continue
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            if any(part in SKIP_DIRS for part in rel.split("/")) or rel.startswith(dao_dir + "/"):
                continue
            scanned += 1
            svc = _service_of(rel, services_dir)
            allowed = svc_daos.get(svc, set()) if svc else set()
            for ln, mod, dao in _dao_imports(p, rel):
                if dao in allowed or (rel, ln, dao) in seen_viol:
                    continue
                seen_viol.add((rel, ln, dao))
                fails.append(
                    f"{rel}:{ln} 跨模块 DAO 访问：{mod}（{dao} 只允许 {services_dir}/ 中登记的服务访问）"
                )
    # DAO 之间不得互调
    if dao_base.is_dir():
        for f in sorted(dao_base.glob("*.py")):
            if f.stem not in dao_owner:
                continue
            rel = f.relative_to(ROOT).as_posix()
            for ln, mod, dao in _dao_imports(f, rel):
                if dao == f.stem or (rel, ln, dao) in seen_viol:
                    continue
                seen_viol.add((rel, ln, dao))
                fails.append(f"{rel}:{ln} DAO 之间不得互调：{mod}")

    ok = not fails
    summary = (
        f"{len(modules)} 个模块归属合规，扫描 {scanned} 个文件"
        if ok
        else f"{len(fails)} 处问题"
    )
    return ok, summary, fails, notes


# ==================================================================== runner

CHECKS = [
    ("文档指针门", check_docs_pointer),
    ("文档治理门", check_doc_registry),
    ("不变量门", check_forbidden),
    ("i18n 对齐门", check_i18n),
    ("分层方向门", check_layers),
    ("模块归属门", check_ownership),
]


def run():
    print("== 架构钢架 · 通用门禁（steel_frame_gates）==")
    failed = 0
    for name, fn in CHECKS:
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001 — 门禁自身出错按 FAIL 处理，不静默
            res = (False, "检查脚本出错", [f"{type(e).__name__}: {e}"], [])
        if res is None:
            print(f"[SKIP] {name}：未配置")
            continue
        ok, summary, fails, notes = res
        print(f"[{'PASS' if ok else 'FAIL'}] {name}：{summary}")
        if not ok:
            failed += 1
            for line in fails[:MAX_FAILS]:
                print(f"  - {line}")
            if len(fails) > MAX_FAILS:
                print(f"  - ……其余 {len(fails) - MAX_FAILS} 条省略")
        for n in notes or []:
            print(f"  提示：{n}")
    if failed:
        print(f"== 结果：未通过（{failed} 段失败）==")
        return 1
    print("== 结果：通过 ==")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
