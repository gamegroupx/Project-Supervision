#!/usr/bin/env python3
"""Generate `docs/rules-catalog.md`: the full catalog of bundled generic rules & methodologies.

The catalog is derived from the manifests in `examples/rulepacks/`,
`examples/methodologies/` and `docs/methodology/` — never hand-edit the output.

Usage:
  python scripts/gen_rules_catalog.py            # regenerate docs/rules-catalog.md
  python scripts/gen_rules_catalog.py --check    # exit 1 if the file is stale (CI gate)
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supervision import methodology as meth  # noqa: E402
from supervision import rulepack as rp  # noqa: E402
from supervision.checks import REGISTRY  # noqa: E402

OUT = ROOT / "docs" / "rules-catalog.md"

KINDS = [
    ("builtin", "内置原子（进程内确定性检查，不依赖外部工具）", "11 个原子见下表；fixtures 试跑会执行"),
    ("command", "运行项目里的一条命令（`shell=False` + 超时 + 内容截断；先加进 `commands.allow` 白名单）", "需项目 `commands.allow` 白名单；支持 `exit_code` / `json` / `json_file` / `sarif` 解析"),
    ("script", "运行规则包自带的脚本（按扩展名用 python / node / sh 等解释器；需信任）", "需 `--trust-script` 或项目 `trust.scripts: true`"),
    ("llm", "请 AI 模型审阅文件（只给 `warn` / `review` 建议，永不 `block`）", "需全局 `[llm]` 配置 + 项目 `trust.llm: true`，默认关"),
    ("prompt", "提示词规则：写给 AI 的指引，**不是检查**（不执行、不进统计、不产生 finding）", "按需出现在 `supervision brief` / MCP 资源的「提示词/指引」段"),
]

ATOMS = [
    ("naming", "`pattern`、`strip_ext?`", "文件名基名必须 fullmatch 正则（默认去扩展名）"),
    ("forbidden_regex", "`pattern`、`flags?`、`max_lines?`", "逐行扫文本文件，命中即失败（报告 `file:line`）"),
    ("exists", "`paths`（字面路径 / 目录 / glob 列表）", "每条都必须存在；glob 在受管文件集合上匹配"),
    ("file_size", "`max_bytes` 或 `max_kb`", "单文件体积上限"),
    ("png_size", "`max_width?` `max_height?` `min_width?` `min_height?` `must_be_power_of_two?`（至少 1 项）", "PNG 尺寸约束（标准库解码 IHDR）"),
    ("png_palette", "`max_colors?`、`allowed_colors?`（色板文件）", "PNG 唯一颜色数 / 颜色必须在色板内"),
    ("glob_count", "`include`、`min?`、`max?`", "匹配的受管文件数必须在范围内"),
    ("json_schema", "`schema` 或 `schema_file`", "JSON 符合 Schema 子集（type / required / properties / items / enum / …）"),
    ("manifest_refs", "`manifest`、`fields`、`base_dir?`", "清单里登记的文件都必须存在"),
    ("text_contains", "`pattern`、`flags?`、`min_count?`", "命中的每个文本文件里 pattern 至少出现 N 次"),
    ("asset_refs", "`code_globs`、`asset_dir`、`ref_regex?`", "代码引用的素材 key 必须命中 `asset_dir` 下某文件"),
]

MATRIX = [
    ("任意软件项目 · 默认起步", "`common.anti-patterns`、`prd.docs`", "反模式（调试输出 / 硬编码密钥 / 无主 TODO）+ PRD 与真值表"),
    ("通用软件工程 · 整套做法", "方法论 `steel-frame`", "9 门禁（文档指针 / 治理 / 反模式 / i18n / 分层 / 归属…）+ 10 红线 + 零依赖门禁程序"),
    ("有美术素材的项目 / 游戏", "`art.pixel-basics`、`art.export-budget`", "素材命名 / 尺寸 / 体积 / 引用存在；导出数量 / 色板 / 清单引用"),
    ("游戏研发 · 整套做法", "方法论 `game-engineering-methodology`", "26 门禁（可玩空间 / 数值 / 回放 / 存档 / 美术 / 音频 / 触控…）+ 10 红线 + 3 个脚本模板"),
    ("想做一款 RPG 但没头绪", "指导型 `rpg-design` + 可选 `rpg.design-baseline`", "先按指南带做（世界观 / 地图 / 角色…）；想让缺失的设计文档被点名再绑底线包（提醒，不拦发布）"),
    ("导出 / 发布前卫生", "方法论 `export-kit`", "示例：导出目录无临时文件 + 发布命名人工评审（演示 `methodology apply`）"),
    ("只属于某个项目的检查", "**项目级**规则包（`scope: \"project\"` + `project: <项目 id>`）", "查该项目自己的文档 / 脚本 / 命令——由使用方（人 / AI）本地创建，不进本仓库"),
]


def _cell(value):
    text = "" if value is None else str(value)
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


def _code(value):
    text = _cell(value)
    return f"`{text}`" if text else "—"


def _when_desc(rule):
    when = rule.get("when") or {}
    parts = []
    inc = when.get("include")
    if isinstance(inc, list) and inc:
        parts.append("仅 " + "、".join(_code(g) for g in inc))
    exc = when.get("exclude")
    if isinstance(exc, list) and exc:
        parts.append("排除 " + "、".join(_code(g) for g in exc))
    tg = when.get("targets")
    if isinstance(tg, list) and tg:
        parts.append("目标 " + "、".join(_code(t) for t in tg))
    return "；".join(parts) if parts else "全部受管文件"


def _check_desc(rule):
    kind = rule.get("kind")
    check = rule.get("check") or {}
    if kind == "prompt":
        return "**提示词（不是检查）**：" + _cell(check.get("prompt") or "")
    if kind != "builtin":
        summary = {k: check[k] for k in ("cmd", "entry", "parse", "timeout_sec") if k in check}
        extra = f"（{_cell(json.dumps(summary, ensure_ascii=False))}）" if summary else ""
        return f"`{kind}` 规则{extra}，见 [rulepack-spec](rulepack-spec.md)"
    ctype = check.get("type")
    if ctype == "naming":
        strip = "（去扩展名）" if check.get("strip_ext", True) else "（含扩展名）"
        return f"文件名匹配 `{_cell(check.get('pattern'))}`{strip}"
    if ctype == "forbidden_regex":
        flags = check.get("flags") or ""
        return f"禁用正则 `{_cell(check.get('pattern'))}`" + (f" /{_cell(flags)}" if flags else "")
    if ctype == "exists":
        paths = check.get("paths") or []
        return "必须存在：" + "、".join(_code(p) for p in paths)
    if ctype == "file_size":
        if "max_bytes" in check:
            return f"单文件 ≤ {check.get('max_bytes')} 字节"
        return f"单文件 ≤ {check.get('max_kb')} KB"
    if ctype == "png_size":
        keys = ("max_width", "max_height", "min_width", "min_height", "must_be_power_of_two")
        return "PNG 尺寸：" + "，".join(f"{k}={check[k]}" for k in keys if k in check)
    if ctype == "png_palette":
        bits = []
        if "max_colors" in check:
            bits.append(f"颜色数 ≤ {check.get('max_colors')}")
        if "allowed_colors" in check:
            bits.append(f"颜色必须在色板 `{_cell(check.get('allowed_colors'))}` 内")
        return "PNG " + "，".join(bits)
    if ctype == "glob_count":
        inc = check.get("include")
        inc_s = "、".join(_code(x) for x in inc) if isinstance(inc, list) else _code(inc)
        lo, hi = check.get("min"), check.get("max")
        rng = f"{lo if lo is not None else '0'}–{hi if hi is not None else '∞'}"
        return f"匹配 {inc_s} 的文件数在 {rng}"
    if ctype == "json_schema":
        src = f"`{_cell(check.get('schema_file'))}`" if check.get("schema_file") else "内联 schema"
        return f"JSON 符合 {src}（Schema 子集）"
    if ctype == "manifest_refs":
        fields = check.get("fields") or []
        return (
            f"清单 `{_cell(check.get('manifest'))}` 中 {('、'.join(_code(f) for f in fields))} 登记的文件都必须存在"
            + (f"（base_dir=`{_cell(check.get('base_dir'))}`）" if check.get("base_dir") else "")
        )
    if ctype == "text_contains":
        flags = check.get("flags") or ""
        pat = f"/{_cell(check.get('pattern'))}/" + (f"{_cell(flags)}" if flags else "")
        return f"文档里必须出现 {pat} 至少 {check.get('min_count', 1)} 次"
    if ctype == "asset_refs":
        cg = check.get("code_globs") or []
        cg_s = "、".join(_code(g) for g in cg)
        return f"代码（{cg_s}）引用的素材 key 必须在 `{_cell(check.get('asset_dir'))}` 下存在"
    return _cell(json.dumps(check, ensure_ascii=False)) or "—"


def _pack_rule_rows(manifest):
    rows = []
    for r in manifest.get("rules") or []:
        kind = r.get("kind")
        sev = "—" if kind == "prompt" else _cell(r.get("severity"))
        what = f"{_when_desc(r)} → {_check_desc(r)}"
        fix = _cell(r.get("fix") or ("随 brief 按需交给 Agent" if kind == "prompt" else "")) or "—"
        rows.append(
            f"| {_code(r.get('id'))} | {_cell(r.get('title') or '—')} | {sev} | `{_cell(kind)}` | {what} | {fix} |"
        )
    return rows


def _rulepack_blocks():
    packs = []
    for d in sorted((ROOT / "examples" / "rulepacks").iterdir()):
        manifest_path = d / "rulepack.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        packs.append((d, manifest))
    return packs


def _methodology_blocks():
    dirs = sorted((ROOT / "examples" / "methodologies").iterdir()) + [ROOT / "docs" / "methodology"]
    out = []
    for d in dirs:
        if not d.is_dir() or not (d / "methodology.json").is_file():
            continue
        draft = meth.parse_methodology(d)
        out.append((d, draft))
    out.sort(key=lambda item: item[1]["id"])
    return out


def build_catalog():
    packs = _rulepack_blocks()
    meths = _methodology_blocks()

    pack_info = []
    for d, manifest in packs:
        test = rp.test_rulepack(d)
        sc = rp.manifest_scope(manifest)
        rules = manifest.get("rules") or []
        counts = {
            "block": sum(1 for r in rules if r.get("severity") == "block" and r.get("kind") != "prompt"),
            "warn": sum(1 for r in rules if r.get("severity") == "warn" and r.get("kind") != "prompt"),
            "review": sum(1 for r in rules if r.get("severity") == "review" and r.get("kind") != "prompt"),
            "prompt": sum(1 for r in rules if r.get("kind") == "prompt"),
        }
        pack_info.append({"dir": d, "manifest": manifest, "test": test, "scope": sc, "rules": rules, "counts": counts})

    meth_info = []
    for d, draft in meths:
        kind = "指导型" if not (draft["gates"] or draft["programs"]) else "门禁型"
        meth_info.append({"dir": d, "draft": draft, "kind": kind})

    lines = []
    add = lines.append

    add("# 通用规则总览（自带规则包与方法论）")
    add("")
    add("> 本文件由 `scripts/gen_rules_catalog.py` 从仓库清单**自动生成**，请勿手改；")
    add("> 改动自带规则包 / 方法论后运行 `python scripts/gen_rules_catalog.py` 重新生成，")
    add("> `python scripts/gen_rules_catalog.py --check` 校验是否同步（CI 会跑）。")
    add("")
    add("## 这份清单是什么")
    add("")
    add(
        f"- 收录仓库自带的**全部通用规则资源**：规则包 **{len(packs)} 个**"
        f"、方法论 **{len(meth_info)} 个**（门禁型 {sum(1 for m in meth_info if m['kind'] == '门禁型')} + 指导型 {sum(1 for m in meth_info if m['kind'] == '指导型')}），"
        f"以及平台内置的 **{len(REGISTRY)} 个检查原子**与 5 种规则类型。"
    )
    add("- 它们**全部是通用级（`scope: \"generic\"`）**：任何项目都能绑定；**不含任何具体项目的数据、路径、脚本或私有信息**。")
    add(
        "- **项目级**（`scope: \"project\"` + `project: <项目 id>`）是使用方（人 / AI）为**某个项目单独创建**的规则包 / 方法论："
        "只属于那个项目，别的项目不能绑定或引用；不在本仓库里。"
    )
    add("")
    add("### 通用级 vs 项目级")
    add("")
    add("| | 通用级 generic | 项目级 project |")
    add("| --- | --- | --- |")
    add("| 谁能绑 | 任何项目 | 只有 `project` 指定的那个项目 |")
    add("| 放什么 | 跨项目可复用的规则（命名 / 禁用词 / 体积 / 文档 / 基线清单…） | 查该项目自己的文档、脚本、命令的规则 |")
    add(f"| 本仓库自带 | 全部 {len(packs)} 个规则包 + {len(meth_info)} 个方法论 | 无（由使用方在本地创建） |")
    add("| 清单里怎么声明 | `\"scope\": \"generic\"` | `\"scope\": \"project\", \"project\": \"<项目 id>\"` |")
    add("| 跨项目引用 | 可以 | 会被拒绝（绑定 / 组合引用 / 方法论继承都会校验归属） |")
    add("")
    add("## 验收标准与结果")
    add("")
    add("每个自带规则包 / 方法论入库前都要过下面这些检查（`scripts/check_examples.py`、`scripts/gen_rules_catalog.py --check`、`scripts/check_repo_hygiene.py`、`tests/test_generic_catalog.py`）：")
    add("")
    add("- **层级干净**：清单显式写 `\"scope\": \"generic\"`，不得出现 `project` 字段；")
    add("- **规则包完整**：schema 校验通过、带 fixtures 且试跑通过（`verified`）；规则 id 全局唯一；每条检查规则都有标题 / 消息 / 修复建议，内置原子必须是已实现的 11 个之一，提示词规则必须有 `check.prompt`；")
    add("- **方法论可导入**：可解析；带程序的门禁型方法论导入后会生成 `<id>.gates` 规则包（每个检查程序两条：已接入项目 `*.installed` + 能跑通 `*.run`，均为 `block`）；")
    add("- **卫生干净**：仓库内没有本机绝对路径、私钥 / 云密钥、私有项目信息；")
    add("- **本清单与仓库同步**：`scripts/gen_rules_catalog.py --check` 无差异。")
    add("")
    add("复验命令：")
    add("")
    add("```bash")
    add("python scripts/check_examples.py")
    add("python scripts/gen_rules_catalog.py --check")
    add("python scripts/check_repo_hygiene.py")
    add("python -m pytest -q tests/test_generic_catalog.py")
    add("```")
    add("")
    add("### 一览")
    add("")
    add("| 资源 | id | 名称 | 版本 | 内容 | 验证 |")
    add("| --- | --- | --- | --- | --- | --- |")
    for info in pack_info:
        m = info["manifest"]
        c = info["counts"]
        content = (
            f"{len(info['rules'])} 条规则（拦截 {c['block']} · 提醒 {c['warn']} · 待确认 {c['review']}"
            + (f" · 提示词 {c['prompt']}" if c["prompt"] else "")
            + "）"
        )
        verified = "fixtures 通过（verified）" if info["test"].get("ok") else "**未通过/未验证**"
        add(
            f"| 规则包 | {_code(m.get('id'))} | {_cell(m.get('name'))} | {_cell(m.get('version'))} | "
            f"{content} | {verified} |"
        )
    for info in meth_info:
        d = info["draft"]
        if info["kind"] == "指导型":
            content = f"指导型（不是门禁）：{len(d['docs'])} 篇文档，主题词 {len(d.get('topics') or [])} 个"
            verified = "可检索（`supervision guide`）"
        else:
            content = f"门禁型：{len(d['gates'])} 门禁 · {len(d['redlines'])} 红线 · {len(d['programs'])} 程序"
            verified = f"导入生成 `{d['id']}.gates`" if d["programs"] else "仅审计清单"
        add(
            f"| 方法论（{info['kind']}） | {_code(d['id'])} | {_cell(d['name'])} | {_cell(d['version'])} | "
            f"{content} | {verified} |"
        )
    add("")
    add("## 怎么选（给 Agent / 用户的建议）")
    add("")
    add("| 场景 | 推荐（通用级） | 说明 |")
    add("| --- | --- | --- |")
    for scene, rec, why in MATRIX:
        add(f"| {scene} | {rec} | {why} |")
    add("")
    add("> 帮用户「立规矩」前先说清层级：上面这些自带资源都是**通用级**（任何项目可绑）；如果规则只查某个项目自己的文档 / 脚本 / 命令，就新建**项目级**规则包（`scope: \"project\"` + `project: \"<项目 id>\"`）。")
    add("")
    add("## 规则类型（`rulepack/v0`）")
    add("")
    add("| kind | 是什么 | 运行条件 |")
    add("| --- | --- | --- |")
    for kind, what, how in KINDS:
        add(f"| `{kind}` | {what} | {how} |")
    add("")
    add("## 内置原子（11 个 · `kind: builtin`）")
    add("")
    add("| type | 参数 | 行为 |")
    add("| --- | --- | --- |")
    for name, params, behavior in ATOMS:
        add(f"| `{name}` | {params} | {behavior} |")
    add("")
    add("完整参数与语义见 [rulepack-spec.md §5](rulepack-spec.md)。")
    add("")
    add(f"## 规则包（{len(pack_info)} 个 · 通用级）")
    add("")
    for info in pack_info:
        d, m = info["dir"], info["manifest"]
        rel = d.relative_to(ROOT).as_posix()
        href = os.path.relpath(d, OUT.parent).replace(os.sep, "/") + "/"
        add(f"### `{m.get('id')}` — {m.get('name')}")
        add("")
        add(f"- 版本：{m.get('version')} · 层级：**通用级**（`scope: \"generic\"`） · 目标类别：{'、'.join(m.get('targets') or []) or '—'}")
        add(f"- 规则数：{len(info['rules'])}（fixtures 试跑：{'通过，导入即 verified' if info['test'].get('ok') else '未通过'}） · 来源：[`{rel}/`]({href})")
        add(f"- 说明：{_cell(m.get('description'))}")
        add(f"- 导入：`supervision rulepack import {rel}`")
        add("")
        add("| 规则 id | 标题 | 级别 | 类型 | 查什么 | 怎么改 |")
        add("| --- | --- | --- | --- | --- | --- |")
        for row in _pack_rule_rows(m):
            add(row)
        add("")
    add(f"## 方法论（{len(meth_info)} 个 · 通用级）")
    add("")
    for info in meth_info:
        d, draft = info["dir"], info["draft"]
        rel = d.relative_to(ROOT).as_posix()
        href = os.path.relpath(d, OUT.parent).replace(os.sep, "/") + "/"
        if info["kind"] == "指导型":
            kind_line = (
                f"- 类型：**指导型**（不是门禁：0 门禁 · 0 红线 · 0 程序） · 层级：**通用级**（`scope: \"generic\"`） · 来源：[`{rel}/`]({href})"
            )
        else:
            kind_line = (
                f"- 类型：**门禁型**（{len(draft['gates'])} 门禁 · {len(draft['redlines'])} 红线 · {len(draft['programs'])} 程序）"
                f" · 层级：**通用级**（`scope: \"generic\"`） · 来源：[`{rel}/`]({href})"
            )
        add(f"### `{draft['id']}` — {draft['name']}")
        add("")
        add(f"- 版本：{draft['version']}")
        add(kind_line)
        add(f"- 说明：{_cell(draft.get('description'))}")
        add(f"- 导入：`supervision methodology import {rel}`")
        if info["kind"] == "指导型":
            topics = draft.get("topics") or []
            add(f"- 主题词：{'、'.join(_code(t) for t in topics) or '—'}")
            add(f"- 取用：`supervision guide <主题>` / `supervision guide --id {draft['id']}`（MCP `supervision_guidance`）——按需取用，不注入上下文；不生成规则包、不能绑定。")
            add("- 文档：")
            for doc in draft["docs"]:
                add(f"  - `{_cell(doc['path'])}` — {_cell(doc.get('title') or '')}")
            if draft["id"] == "rpg-design":
                add("- 配套可选底线规则包：`rpg.design-baseline`（见上方「规则包」：5 份设计文档提醒，不拦发布）。")
            add("")
            continue
        add("- 绑定 / 接入：`supervision methodology use <id> --project <项目>`（配置即加载）；`supervision methodology apply <id> --project <项目>`（复制检查程序进项目 + 加命令白名单）。")
        add("")
        if draft["gates"]:
            add(f"**门禁（{len(draft['gates'])}）**")
            add("")
            add("| 编号 | 名称 | 类型 | 怎么查 | 怎么改 |")
            add("| --- | --- | --- | --- | --- |")
            for g in draft["gates"]:
                add(
                    f"| {_code(g.get('id'))} | {_cell(g.get('name'))} | {_cell(g.get('type') or '—')} | "
                    f"{_cell(g.get('checker') or '—')} | {_cell(g.get('fix') or '—')} |"
                )
            add("")
        if draft["redlines"]:
            add(f"**红线（{len(draft['redlines'])}）**")
            add("")
            add("| 编号 | 内容 | 为什么 |")
            add("| --- | --- | --- |")
            for r in draft["redlines"]:
                add(f"| {_code(r.get('id'))} | {_cell(r.get('text'))} | {_cell(r.get('why') or '—')} |")
            add("")
        if draft["programs"]:
            base = f"{draft['id']}.gates"
            add(f"**检查程序（{len(draft['programs'])}）**")
            add("")
            add("| 程序 | 模板 | 安装到 | 运行命令 |")
            add("| --- | --- | --- | --- |")
            for p in draft["programs"]:
                add(
                    f"| {_cell(p.get('name'))} | `{_cell(p.get('source'))}` | `{_cell(p.get('install_to'))}` | "
                    f"`{_cell(' '.join(p.get('run') or []))}` |"
                )
            add("")
            add(f"导入时自动生成规则包 `{base}`（每个检查程序两条，`block`；带 fixtures → verified）：")
            add("")
            add("| 生成的规则 | 级别 / 类型 | 作用 |")
            add("| --- | --- | --- |")
            for p in draft["programs"]:
                slug = p["slug"]
                add(
                    f"| `{base}.program.{slug}.installed` | `block` / `builtin exists` | 检查程序 {_cell(p.get('name'))} 已接入项目（需要 `{_cell(p.get('install_to'))}`） |"
                )
                add(
                    f"| `{base}.program.{slug}.run` | `block` / `command` | 运行 `{_cell(' '.join(p.get('run') or []))}` 并须退出码 0（检查程序能跑通） |"
                )
            add("")
        add("**文档**")
        add("")
        for doc in draft["docs"]:
            add(f"- `{_cell(doc['path'])}` — {_cell(doc.get('title') or '')}")
        add("")
    add("---")
    add("")
    add("相关：[Rulepack 规范](rulepack-spec.md) · [接入你的方法论与规则包](authoring-methodology.md) · [MCP 与 Agent 接入](mcp.md) · [操作手册](OPERATIONS.md) · [README](../README.md)")
    add("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="只校验 docs/rules-catalog.md 是否与仓库同步（不写入）")
    args = ap.parse_args(argv)

    text = build_catalog()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if current != text:
            print(f"✗ {OUT.relative_to(ROOT)} 与仓库内容不一致；运行：python scripts/gen_rules_catalog.py")
            return 1
        print(f"✓ {OUT.relative_to(ROOT)} 与仓库内容一致")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"已生成 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
