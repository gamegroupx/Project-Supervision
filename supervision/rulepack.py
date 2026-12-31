"""Rulepack v0: load, schema validation, fixtures trial run, install/import/export."""

import copy
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import jsonschema_mini
from .config import ConfigError, packs_dir, packs_index_file, write_json_atomic
from .engine import PackMeta, make_dir_context, run_rule
from .snapshot import PathEscapeError, safe_join
from .state import now_iso, read_json_lenient

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "rulepack.schema.json"
# Packaged copy (inside the wheel/installed package); kept identical by a parity test.
BUNDLED_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "rulepack.schema.json"
PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)*$")
SCOPES = ("generic", "project")


class PackError(Exception):
    """Rulepack validation / import / export failure."""

    def __init__(self, errors):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def load_schema():
    for candidate in (SCHEMA_PATH, BUNDLED_SCHEMA_PATH):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise PackError([f"无法读取规则包 schema（{candidate}）：{e}"])
    raise PackError([f"无法读取规则包 schema：未找到 {SCHEMA_PATH} 或 {BUNDLED_SCHEMA_PATH}"])


def manifest_scope(manifest):
    """(scope, project) of a rulepack / methodology manifest.

    Explicit ``scope`` wins; without it a non-empty ``project`` implies project scope.
    Anything else is a generic pack (usable by any project).
    """
    data = manifest if isinstance(manifest, dict) else {}
    project = data.get("project")
    project = project.strip() if isinstance(project, str) and project.strip() else None
    scope = data.get("scope")
    if scope == "project" or (scope is None and project):
        return {"scope": "project", "project": project}
    return {"scope": "generic", "project": None}


def _scope_errors(data):
    errors = []
    scope = data.get("scope")
    project = data.get("project")
    if scope is not None and scope not in SCOPES:
        errors.append('scope: 仅支持 "generic"（通用级）或 "project"（项目级）')
    if project is not None and (not isinstance(project, str) or not project.strip()):
        errors.append("project: 必须是非空的归属项目 id")
    if scope == "project" and not (isinstance(project, str) and project.strip()):
        errors.append("project: 项目级规则包（scope=project）需填写归属项目 id，例如 my-app")
    if scope == "generic" and isinstance(project, str) and project.strip():
        errors.append("project: 通用级规则包（scope=generic）不应填写归属项目 id")
    return errors


def scope_override(scope, project):
    """Normalize an explicit 通用级/项目级 choice for imports (None = keep the manifest's own).

    Returns {"scope": "generic"|"project", "project": id-or-None} or None.
    """
    if project is not None and not isinstance(project, str):
        raise PackError(["project: 必须是字符串类型的项目 id"])
    proj = project.strip() if isinstance(project, str) and project.strip() else None
    if scope is None and proj is None:
        return None
    if scope is None:
        scope = "project"
    if scope not in SCOPES:
        raise PackError(['scope: 仅支持 "generic"（通用级）或 "project"（项目级）'])
    if scope == "project" and not proj:
        raise PackError(["project: scope=project 时必须同时提供归属项目 id"])
    if scope == "generic" and proj:
        raise PackError(["project: 通用级规则包（scope=generic）不应提供归属项目 id"])
    return {"scope": scope, "project": proj}


def _write_scope_into_manifest(manifest_path, override):
    path = Path(manifest_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PackError([f"rulepack.json 解析失败，无法写入层级：{e}"])
    data["scope"] = override["scope"]
    if override["scope"] == "project":
        data["project"] = override["project"]
    else:
        data.pop("project", None)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_rulepack(pack_dir):
    """Validate a pack directory.

    Returns (data, fixtures, errors):
      data     - parsed rulepack.json dict (None if unreadable)
      fixtures - {"good": [Path, ...], "bad": [Path, ...]} or None (no fixtures)
      errors   - list of field-path-prefixed messages
    """
    pack_dir = Path(pack_dir)
    manifest_path = pack_dir / "rulepack.json"
    if not manifest_path.is_file():
        return None, None, ["rulepack.json: 缺少规则包清单文件，规则包根目录必须包含 rulepack.json"]
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return None, None, [f"rulepack.json: 解析失败：{e}"]

    errors = jsonschema_mini.validate(data, load_schema())
    if errors:
        return None, None, errors
    errors = _scope_errors(data)
    if errors:
        return None, None, errors

    seen = {}
    for i, rule in enumerate(data["rules"]):
        rid = rule["id"]
        if rid in seen:
            errors.append(f"rules[{i}].id: 规则 id 重复：{rid!r}，首次出现于 rules[{seen[rid]}]")
        else:
            seen[rid] = i

    fixtures = None
    if "fixtures" in data:
        fixtures = {"good": [], "bad": []}
        fx = data["fixtures"]
        for bucket in ("good", "bad"):
            for j, rel in enumerate(fx.get(bucket, [])):
                try:
                    target = safe_join(pack_dir, rel)
                except PathEscapeError as e:
                    errors.append(f"fixtures.{bucket}[{j}]: {e}")
                    continue
                if not target.is_dir():
                    errors.append(f"fixtures.{bucket}[{j}]: 路径不存在或不是目录：{rel}")
                    continue
                fixtures[bucket].append(target)
    else:
        good_dir = pack_dir / "fixtures" / "good"
        bad_dir = pack_dir / "fixtures" / "bad"
        if good_dir.is_dir() and bad_dir.is_dir():
            fixtures = {"good": [good_dir], "bad": [bad_dir]}

    if errors:
        return None, None, errors
    return data, fixtures, []


def run_fixtures(data, fixtures):
    """Trial-run the pack's builtin rules against fixtures (positive + negative).

    Verdict:
      good: 0 block-severity fail findings, 0 error findings (warn/review allowed)
      bad:  at least 1 fail finding (any severity)
    Non-builtin rules are not executed during fixture trial runs.
    """
    meta = PackMeta(id=data["id"], version=data["version"], verified=True, data=data)
    buckets = {
        "good": {"fails": 0, "block_fails": 0, "errors": 0, "findings": []},
        "bad": {"fails": 0, "block_fails": 0, "errors": 0, "findings": []},
    }
    for bucket in ("good", "bad"):
        for fdir in fixtures[bucket]:
            ctx = make_dir_context(fdir)
            for rule in data.get("rules", []):
                if rule.get("kind") != "builtin":
                    continue
                res = run_rule(rule, meta, ctx)
                for f in res["findings"]:
                    entry = dict(f)
                    entry["fixture"] = bucket
                    entry["fixture_dir"] = str(fdir)
                    buckets[bucket]["findings"].append(entry)
                    if f["status"] == "error":
                        buckets[bucket]["errors"] += 1
                    else:
                        buckets[bucket]["fails"] += 1
                        if f["severity"] == "block":
                            buckets[bucket]["block_fails"] += 1

    problems = []
    good, bad = buckets["good"], buckets["bad"]
    if good["block_fails"]:
        problems.append(f"fixtures/good 命中 {good['block_fails']} 条拦截级失败项，期望为 0")
    if good["errors"]:
        first = next(f for f in good["findings"] if f["status"] == "error")
        problems.append(
            f"fixtures/good 出现 {good['errors']} 条检查出错，示例 {first['rule_id']}：{first['message']}"
        )
    if bad["fails"] < 1:
        problems.append("fixtures/bad 未命中任何失败项，期望至少 1 条，用于验证规则确实会拦截")

    return {
        "ok": not problems,
        "problems": problems,
        "good": {k: good[k] for k in ("fails", "block_fails", "errors")},
        "bad": {k: bad[k] for k in ("fails", "block_fails", "errors")},
        "findings": buckets["good"]["findings"] + buckets["bad"]["findings"],
    }


def fixture_summary(fixture_report):
    if fixture_report is None:
        return None
    return {
        "ok": fixture_report["ok"],
        "problems": fixture_report["problems"],
        "good": fixture_report["good"],
        "bad": fixture_report["bad"],
    }


# ---------------------------------------------------------------- index


def load_index(home):
    data = read_json_lenient(packs_index_file(home))
    if not isinstance(data, dict) or not isinstance(data.get("packs"), dict):
        return {"schema": "rulepack-index/v0", "packs": {}}
    return data


def save_index(home, index):
    write_json_atomic(packs_index_file(home), index)


def hash_dir(path):
    root = Path(path)
    files = []
    for p in root.rglob("*"):
        if p.is_file():
            files.append((p.relative_to(root).as_posix(), p))
    files.sort(key=lambda x: x[0])
    h = hashlib.sha256()
    for rel, p in files:
        digest = sha256_file(p)  # 流式读取，大文件不整体载入内存
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return "sha256:" + h.hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- zip helpers


MAX_ZIP_ENTRIES = 50000
MAX_ZIP_TOTAL_BYTES = 512 * 1024 * 1024  # 解压后总体积上限 512 MB，用于防止 zip 炸弹


def safe_extract_zip(zip_path, dest, max_entries=None, max_total_bytes=None):
    dest = Path(dest)
    max_entries = MAX_ZIP_ENTRIES if max_entries is None else int(max_entries)
    max_total_bytes = MAX_ZIP_TOTAL_BYTES if max_total_bytes is None else int(max_total_bytes)
    entries = 0
    total = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            parts = PurePosixPath(name).parts
            if name.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
                raise PackError([f"zip 条目路径非法，已拒绝路径穿越：{info.filename}"])
            entries += 1
            if entries > max_entries:
                raise PackError([f"zip 条目过多，超过上限 {max_entries} 个，已拒绝解压"])
            declared = int(getattr(info, "file_size", 0) or 0)
            if declared > 0 and total + declared > max_total_bytes:
                raise PackError([f"zip 解压后总体积超过上限 {max_total_bytes} 字节，已拒绝解压"])
            target = dest / "/".join(parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as srcf, open(target, "wb") as out:
                while True:
                    chunk = srcf.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_total_bytes:
                        raise PackError([f"zip 解压后总体积超过上限 {max_total_bytes} 字节，已拒绝解压"])
                    out.write(chunk)


class _PreparedSource:
    """Context manager resolving a dir or zip source to a pack directory."""

    def __init__(self, src):
        self.src = Path(src).expanduser()
        self.tmp_dir = None
        self.pack_dir = None

    def __enter__(self):
        if not self.src.exists():
            raise PackError([f"规则包源不存在：{self.src}"])
        if self.src.is_dir():
            self.pack_dir = self.src
            return self.pack_dir
        if self.src.is_file() and zipfile.is_zipfile(self.src):
            self.tmp_dir = Path(tempfile.mkdtemp(prefix="supervision-pack-"))
            try:
                safe_extract_zip(self.src, self.tmp_dir)
            except PackError:
                shutil.rmtree(self.tmp_dir, ignore_errors=True)
                self.tmp_dir = None
                raise
            self.pack_dir = self.tmp_dir
            return self.pack_dir
        raise PackError([f"规则包源必须是目录或 zip 文件：{self.src}"])

    def __exit__(self, *exc):
        if self.tmp_dir:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        return False


# ---------------------------------------------------------------- test / import / export


def test_rulepack(src):
    """Validate + trial-run fixtures without installing."""
    with _PreparedSource(src) as pack_dir:
        data, fixtures, errors = validate_rulepack(pack_dir)
        if errors:
            return {"ok": False, "status": "invalid", "errors": errors, "fixtures": None}
        if fixtures is None:
            return {
                "ok": False,
                "status": "no_fixtures",
                "errors": ["未提供 fixtures/good 与 fixtures/bad，无法试跑，导入后状态为 unverified"],
                "fixtures": None,
            }
        report = run_fixtures(data, fixtures)
        return {
            "ok": report["ok"],
            "status": "ok" if report["ok"] else "fixtures_failed",
            "errors": report["problems"],
            "fixtures": fixture_summary(report),
        }


def import_rulepack(src, home, trust_script=False, scope=None, project=None):
    override = scope_override(scope, project)
    with _PreparedSource(src) as pack_dir:
        data, fixtures, errors = validate_rulepack(pack_dir)
        if errors:
            raise PackError(errors)

        warnings = []
        fixture_report = None
        if fixtures is not None:
            fixture_report = run_fixtures(data, fixtures)
            if not fixture_report["ok"]:
                raise PackError(["fixtures 试跑失败，拒绝导入："] + fixture_report["problems"])
            verified = True
            unverified_reason = None
            warnings.append("fixtures 试跑通过，规则包已标记为 verified")
        else:
            verified = False
            unverified_reason = "未提供 fixtures/good 与 fixtures/bad"
            warnings.append(
                "未提供 fixtures，规则包标记为 unverified，拦截级规则将自动降级为提醒"
            )

        pack_id, version = data["id"], data["version"]
        non_builtin = []
        scripts_meta = []
        for r in data.get("rules", []):
            if r.get("kind") not in ("command", "script", "llm"):
                continue
            item = {
                "id": r.get("id"),
                "kind": r.get("kind"),
                "check": r.get("check") if r.get("kind") == "command" else None,
            }
            if r.get("kind") == "script":
                entry = (r.get("check") or {}).get("entry")
                item["entry"] = entry
                if isinstance(entry, str) and entry:
                    try:
                        sp = safe_join(pack_dir, entry)
                    except PathEscapeError:
                        sp = None
                    if sp is not None and sp.is_file():
                        item["sha256"] = sha256_file(sp)
                scripts_meta.append({"rule_id": r.get("id"), "entry": entry, "sha256": item.get("sha256")})
            non_builtin.append(item)
        script_rules = [r for r in non_builtin if r["kind"] == "script"]
        if non_builtin:
            kinds = sorted({r["kind"] for r in non_builtin})
            warnings.append(
                f"规则包声明了 {len(non_builtin)} 条非 builtin 规则：{'/'.join(kinds)}。"
                "command 规则需项目 commands.allow 白名单；script 规则需授予信任，"
                "可用 --trust-script 或项目配置 trust.scripts；llm 规则需全局 [llm] 配置，默认关闭。"
            )
        trusted_scripts = bool(trust_script) and bool(script_rules)
        if script_rules and not trust_script:
            warnings.append("包含 script 规则但未传入 --trust-script，脚本不受信任，不会执行。")

        root = packs_dir(home)
        root.mkdir(parents=True, exist_ok=True)
        for existing in root.iterdir():
            if existing.is_dir() and existing.name.startswith(pack_id + "@"):
                shutil.rmtree(existing)
        dest = root / f"{pack_id}@{version}"
        shutil.copytree(pack_dir, dest)
        if override is not None:
            _write_scope_into_manifest(dest / "rulepack.json", override)
            warnings.append(
                "层级已设为"
                + (f"项目级，仅归属项目 {override['project']}" if override["scope"] == "project" else "通用级")
            )
        pack_hash = hash_dir(dest)

        meta = {
            "id": pack_id,
            "name": data.get("name", pack_id),
            "version": version,
            "dir": dest.name,
            "verified": verified,
            "unverified_reason": unverified_reason,
            "trusted_scripts": trusted_scripts,
            "hash": pack_hash,
            "imported_at": now_iso(),
            "rule_count": len(data.get("rules", [])),
            "scripts": scripts_meta,
        }
        index = load_index(home)
        index["packs"][pack_id] = meta
        save_index(home, index)

        return {
            "installed": True,
            "pack": meta,
            "fixtures": fixture_summary(fixture_report),
            "non_builtin_rules": non_builtin,
            "warnings": warnings,
        }


def export_rulepack(pack_id, home, out=None):
    index = load_index(home)
    meta = index["packs"].get(pack_id)
    if not meta:
        raise PackError([f"规则包未安装：{pack_id}"])
    src = packs_dir(home) / meta["dir"]
    if not src.is_dir():
        raise PackError([f"规则包安装目录缺失：{src}，请重新 import。"])
    out_path = Path(out).expanduser() if out else Path.cwd() / f"{pack_id}-{meta['version']}.zip"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files = []
    for p in src.rglob("*"):
        if p.is_file():
            files.append((p.relative_to(src).as_posix(), p))
    files.sort(key=lambda x: x[0])

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, p in files:
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            zf.writestr(info, p.read_bytes())
    return out_path


def list_installed(home):
    index = load_index(home)
    out = []
    for pid in sorted(index["packs"]):
        meta = dict(index["packs"][pid])
        meta["installed"] = (packs_dir(home) / meta.get("dir", "")).is_dir()
        out.append(meta)
    return out


def get_installed(home, pack_id):
    index = load_index(home)
    meta = index["packs"].get(pack_id)
    if not meta:
        raise PackError([f"规则包未安装：{pack_id}"])
    return meta


def read_installed_manifest(home, pack_id):
    meta = get_installed(home, pack_id)
    path = packs_dir(home) / meta["dir"] / "rulepack.json"
    if not path.exists():
        raise PackError([f"规则包 {pack_id} 的 rulepack.json 缺失：{path}"])
    try:
        return meta, json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise PackError([f"规则包 {pack_id} 的 rulepack.json 损坏：{e}"])


def remove_pack(home, pack_id):
    users = referencing_packs(home, pack_id)
    if users:
        raise PackError(
            [
                f"规则包 {pack_id} 的规则正被以下组合规则包复用：{'、'.join(users)}。"
                "请先删除或修改这些组合规则包，再删除本规则包。"
            ]
        )
    index = load_index(home)
    meta = index["packs"].pop(pack_id, None)
    if meta is None:
        raise PackError([f"规则包未安装：{pack_id}"])
    d = packs_dir(home) / meta.get("dir", "")
    removed_dir = False
    if meta.get("dir") and d.is_dir():
        shutil.rmtree(d)
        removed_dir = True
    save_index(home, index)
    return {"pack": meta, "removed_dir": removed_dir}


def resolve_project_packs(pack_ids, home, project_id=None):
    """Load installed packs as PackMeta list for a check run.

    Project-level packs (``scope: project``) only resolve for their own project;
    referencing a project-level pack from another project is rejected here.
    """
    index = load_index(home)
    packs = []
    seen = set()
    for pid in pack_ids:
        if pid in seen:
            continue
        seen.add(pid)
        meta = index["packs"].get(pid)
        if not meta:
            raise ConfigError(
                f"规则包 {pid} 未安装，需先运行 supervision rulepack import <目录|zip>。"
            )
        d = packs_dir(home) / meta.get("dir", f"{pid}@{meta.get('version')}")
        manifest = d / "rulepack.json"
        if not manifest.exists():
            raise ConfigError(
                f"规则包 {pid} 安装目录不完整，缺少 rulepack.json：{d}，请重新 import。"
            )
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            raise ConfigError(f"规则包 {pid} 的 rulepack.json 损坏：{e}")
        sc = installed_pack_scope(home, meta)
        if sc["scope"] == "project" and sc["project"] != project_id:
            raise ConfigError(
                f"规则包《{data.get('name') or pid}》是项目级，仅归属项目 {sc['project'] or '未指定'}，"
                f"项目 {project_id or '未指定'} 不能绑定或引用它"
            )
        if any(isinstance(r, dict) and "ref" in r for r in (data.get("rules") or [])):
            rules, missing = expand_manifest_rules(home, data, index)
            if missing:
                raise ConfigError(
                    f"规则包 {pid} 引用的规则找不到：{'、'.join(missing)}，来源规则包可能已删除"
                )
            for r in rules:
                src_pack = (r.get("_src") or {}).get("pack") if isinstance(r, dict) else None
                if not src_pack or src_pack not in index["packs"]:
                    continue
                ssc = installed_pack_scope(home, index["packs"][src_pack])
                if ssc["scope"] == "project" and ssc["project"] != project_id:
                    raise ConfigError(
                        f"规则包《{data.get('name') or pid}》引用了项目级规则包 {src_pack}，"
                        f"该包仅归属项目 {ssc['project'] or '未指定'}，项目 {project_id or '未指定'} 不能使用"
                    )
            data = {**data, "rules": rules}
        packs.append(
            PackMeta(
                id=pid,
                version=meta.get("version") or data.get("version"),
                verified=bool(meta.get("verified", False)),
                data=data,
                trusted_scripts=bool(meta.get("trusted_scripts", False)),
                dir=str(d),
            )
        )
    # 同一规则出现在多个规则包中（复用或组合）时，按最严重级别保留一条，不重复执行
    best = {}
    for pi, pack in enumerate(packs):
        for r in pack.data.get("rules", []):
            rid = r.get("id")
            sev = _SEV_RANK.get(r.get("severity") or "warn", 1)
            cur = best.get(rid)
            if cur is None or sev > cur[1]:
                best[rid] = (pi, sev)
    for pi, pack in enumerate(packs):
        rules = pack.data.get("rules", [])
        if not rules:
            continue
        kept = [r for r in rules if (best.get(r.get("id")) or (pi, 0))[0] == pi]
        if len(kept) != len(rules):
            pack.data = {**pack.data, "rules": kept}
    return packs


# ---------------------------------------------------------------- 规则复用（ref）与组合规则包

COMPOSE_AUTHOR = "compose"
_SEV_RANK = {"warn": 1, "review": 2, "block": 3}


def _read_pack_manifest(home, meta):
    d = packs_dir(home) / meta.get("dir", "")
    try:
        return d, json.loads((d / "rulepack.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return d, None


def installed_pack_scope(home, meta):
    """{"scope","project"} for an installed rulepack.

    Manifest fields win; methodology-generated packs inherit their methodology's scope.
    """
    _d, manifest = _read_pack_manifest(home, meta)
    sc = manifest_scope(manifest)
    if sc["scope"] == "project":
        return sc
    author = str((manifest or {}).get("author") or "")
    if author.startswith("methodology:"):
        mid = author.split(":", 1)[1].strip()
        if mid:
            try:
                from . import methodology as _meth

                msc = _meth.methodology_scope(home, mid)
                if msc["scope"] == "project":
                    return msc
            except Exception:  # noqa: BLE001 — missing/broken methodology falls back to generic
                pass
    return {"scope": "generic", "project": None}


def rule_index(home, index=None):
    """{rule_id: {"pack": meta, "rule": dict, "dir": str}} — inline rules of all installed packs."""
    index = index if index is not None else load_index(home)
    out = {}
    for _pid, meta in index.get("packs", {}).items():
        d, data = _read_pack_manifest(home, meta)
        if not isinstance(data, dict):
            continue
        for r in data.get("rules") or []:
            if (
                isinstance(r, dict)
                and "ref" not in r
                and isinstance(r.get("id"), str)
                and r["id"] not in out
            ):
                out[r["id"]] = {"pack": meta, "rule": r, "dir": str(d)}
    return out


def expand_manifest_rules(home, data, index=None):
    """Resolve `{ref, severity?}` rule entries against installed packs.

    Returns (rules, missing). Each resolved rule is a copy of the source rule with an optional
    severity override and `_src` = {"pack", "dir", "verified", "trusted_scripts", "targets"}.
    """
    index = index if index is not None else load_index(home)
    src_index = None
    rules = []
    missing = []
    for r in data.get("rules") or []:
        if not isinstance(r, dict):
            continue
        ref = r.get("ref")
        if not isinstance(ref, str) or not ref:
            rules.append(r)
            continue
        if src_index is None:
            src_index = rule_index(home, index)
        hit = src_index.get(ref)
        if hit is None:
            missing.append(ref)
            continue
        rule = copy.deepcopy(hit["rule"])
        sev = r.get("severity")
        if sev in ("block", "warn", "review"):
            rule["severity"] = sev
        src_meta = hit["pack"]
        _d, src_manifest = _read_pack_manifest(home, src_meta)
        rule["_src"] = {
            "pack": src_meta.get("id"),
            "dir": hit["dir"],
            "verified": bool(src_meta.get("verified", False)),
            "trusted_scripts": bool(src_meta.get("trusted_scripts", False)),
            "targets": (src_manifest or {}).get("targets") or [],
        }
        rules.append(rule)
    return rules, missing


def compose_rulepack(home, name, description="", rules=None, require_review=None, pack_id=None):
    """Create an installed 组合规则包 — a pack whose rules reuse rules of other installed packs."""
    name = (name or "").strip()
    if not name:
        raise PackError(["请填写规则包名称"])
    items = [it for it in (rules or []) if isinstance(it, dict)]
    if not items:
        raise PackError(["至少选择 1 条规则"])
    refs = [str(it.get("ref") or "").strip() for it in items]
    if any(not r for r in refs):
        raise PackError(["rules[].ref 不能为空"])
    if len(set(refs)) != len(refs):
        raise PackError(["同一规则不能重复选择"])
    idx = rule_index(home)
    missing = [r for r in refs if r not in idx]
    if missing:
        raise PackError([f"找不到规则：{'、'.join(missing)}，来源规则包可能未安装"])
    # 引用项目级规则时，组合规则包继承该项目的项目级身份，仅可绑定该项目；不允许跨项目混合引用。
    sc_projects = []
    for r in refs:
        ssc = installed_pack_scope(home, idx[r]["pack"])
        if ssc["scope"] != "project":
            continue
        if not ssc["project"]:
            raise PackError([f"规则 {r} 来自项目级规则包，该包未填写归属项目 id"])
        if ssc["project"] not in sc_projects:
            sc_projects.append(ssc["project"])
    if len(sc_projects) > 1:
        raise PackError(
            [f"不能同时引用多个项目的项目级规则：{'、'.join(sc_projects)}，项目级规则仅可在同一项目内组合"]
        )
    rule_entries = []
    for it in items:
        entry = {"ref": str(it["ref"]).strip()}
        sev = it.get("severity")
        if sev in ("block", "warn", "review"):
            entry["severity"] = sev
        rule_entries.append(entry)
    index = load_index(home)
    if pack_id:
        pid = str(pack_id)
        if not PACK_ID_RE.match(pid):
            raise PackError([f"规则包 id 不合法：{pid}"])
        if pid in index["packs"]:
            raise PackError([f"规则包 id 已存在：{pid}"])
    else:
        import secrets as _secrets

        while True:
            pid = "combo-" + "".join(
                _secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(6)
            )
            if pid not in index["packs"]:
                break
    version = "1.0.0"
    manifest = {
        "schema": "rulepack/v0",
        "id": pid,
        "name": name,
        "version": version,
        "targets": ["any"],
        "author": COMPOSE_AUTHOR,
        "description": description or "组合规则包：引用已有规则组合而成，引用复用不复制定义。",
        "rules": rule_entries,
    }
    if sc_projects:
        manifest["scope"] = "project"
        manifest["project"] = sc_projects[0]
    if require_review is True:
        manifest["gate"] = {"require_review": True}
    elif isinstance(require_review, list) and require_review:
        manifest["gate"] = {"require_review": [str(x) for x in require_review]}
    dest_root = packs_dir(home)
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / f"{pid}@{version}"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "rulepack.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    meta = {
        "id": pid,
        "name": name,
        "version": version,
        "dir": dest.name,
        "verified": True,
        "unverified_reason": None,
        "trusted_scripts": False,
        "hash": hash_dir(dest),
        "imported_at": now_iso(),
        "rule_count": len(rule_entries),
        "scripts": [],
        "composed": True,
    }
    index["packs"][pid] = meta
    save_index(home, index)
    return {"pack": meta, "manifest": manifest}


def referencing_packs(home, pack_id):
    """Other installed packs whose `ref` entries reuse rules defined inline in `pack_id`."""
    index = load_index(home)
    meta = index["packs"].get(pack_id)
    if not meta:
        return []
    _d, data = _read_pack_manifest(home, meta)
    if not isinstance(data, dict):
        return []
    own_ids = {r.get("id") for r in (data.get("rules") or []) if isinstance(r, dict) and "ref" not in r}
    out = []
    for pid, m in index["packs"].items():
        if pid == pack_id:
            continue
        _d2, odata = _read_pack_manifest(home, m)
        if not isinstance(odata, dict):
            continue
        refs = {r.get("ref") for r in (odata.get("rules") or []) if isinstance(r, dict) and "ref" in r}
        if refs & own_ids:
            out.append(pid)
    return out
