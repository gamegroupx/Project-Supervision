"""steel-frame：从实战架构体系抽象出的通用方法论（文档 + 通用门禁脚本 + 门禁/红线清单）。"""

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STEEL_DIR = REPO / "examples" / "methodologies" / "steel-frame"
SCRIPT = STEEL_DIR / "scripts" / "steel_frame_gates.template.py"


def _load_gates_module():
    spec = importlib.util.spec_from_file_location("steel_frame_gates_tpl", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cfg(mod, **over):
    cfg = dict(mod.CONFIG)
    cfg.update(
        {
            "required_docs": [],
            "doc_ignore": [],
            "doc_registry": None,
            "forbidden_patterns": [],
            "i18n_locales": None,
            "layers": None,
            "ownership": None,
        }
    )
    cfg.update(over)
    return cfg


def _prep(mod, tmp_path, files, **cfg_over):
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    mod.ROOT = tmp_path
    mod.CONFIG = _cfg(mod, **cfg_over)


# ---------------------------------------------------------------- 方法论导入 / 绑定 / 接入


def test_steel_frame_methodology_imports_with_gates_redlines_and_program(run_cli, home):
    code, out, _ = run_cli("methodology", "import", str(STEEL_DIR), "--json")
    assert code == 0, out
    m = json.loads(out)["methodology"]
    assert m["id"] == "steel-frame"
    assert m["gate_count"] == 9
    assert m["redline_count"] == 10
    assert m["program_count"] == 1
    assert m["rulepacks"] == ["steel-frame.gates"]

    code, out, _ = run_cli("methodology", "show", "steel-frame", "--json")
    assert code == 0
    data = json.loads(out)["methodology"]
    assert [g["id"] for g in data["gates"]] == [f"G-SF-{i}" for i in range(1, 10)]
    assert [r["id"] for r in data["redlines"]] == [f"R{i}" for i in range(1, 11)]
    prog = data["programs"][0]
    assert prog["install_to"] == "scripts/steel_frame_gates.py"
    assert prog["run"] == ["python3", "scripts/steel_frame_gates.py"]
    # 通用版文档三篇随模板保存
    assert {d["path"] for d in data["docs"]} == {
        "README.md", "docs/架构钢架.md", "docs/工程监理.md", "docs/规则与脚本详解.md",
    }


def test_steel_frame_bind_apply_check_end_to_end(run_cli, home, tmp_path):
    proj = tmp_path / "proj"
    (proj / "docs").mkdir(parents=True)
    (proj / "README.md").write_text("# Demo\n\n见 [指南](docs/guide.md)。\n", encoding="utf-8")
    (proj / "docs" / "guide.md").write_text("# 指南\n\n正文。\n", encoding="utf-8")

    assert run_cli("methodology", "import", str(STEEL_DIR))[0] == 0
    assert run_cli("add", str(proj), "--id", "sf-proj")[0] == 0
    assert run_cli("methodology", "use", "steel-frame", "--project", "sf-proj")[0] == 0

    # 程序未接入前：block 段失败（缺 scripts/steel_frame_gates.py）
    code, out, _ = run_cli("check", "--project", "sf-proj", "--json")
    assert code == 1
    report = json.loads(out)
    assert report["lane"] == "steel-frame"
    by_rule = {f["rule_id"]: f for f in report["findings"]}
    assert by_rule["steel-frame.gates.program.steel_frame_gates.installed"]["status"] == "fail"

    # apply 拷入脚本 + 白名单 → 全绿（默认 CONFIG：README / 链接 / 反模式三段）
    assert run_cli("methodology", "apply", "steel-frame", "--project", "sf-proj")[0] == 0
    assert (proj / "scripts" / "steel_frame_gates.py").is_file()
    code, out, _ = run_cli("check", "--project", "sf-proj", "--json")
    assert code == 0, out
    assert json.loads(out)["status"] == "green"

    # 弄坏一个链接 → 门禁脚本以退出码 1 拦截，问题回传
    (proj / "docs" / "guide.md").write_text("# 指南\n\n见 [不存在](missing.md)。\n", encoding="utf-8")
    code, out, _ = run_cli("check", "--project", "sf-proj", "--json")
    assert code == 1
    report = json.loads(out)
    msg = "\n".join(f.get("message") or "" for f in report["findings"])
    assert "链接悬空" in msg and "missing.md" in msg


# ---------------------------------------------------------------- 六段检查（直接驱动模板模块）


def test_gates_docs_pointer_and_link_rules(tmp_path):
    mod = _load_gates_module()
    _prep(
        mod,
        tmp_path,
        {
            "README.md": "# R\n\n[ok](docs/a.md) [ext](https://example.com/x) [锚](#x)\n\n```\n[fence](nope-fenced.md)\n```\n",
            "docs/a.md": "# A\n\n[bad](missing.md) 与 `[code](nope-code.md)`\n",
        },
        required_docs=["README.md"],
    )
    ok, _summary, fails, _ = mod.check_docs_pointer()
    assert ok is False
    assert any("docs/a.md" in f and "missing.md" in f for f in fails)
    assert not any("nope-fenced" in f or "nope-code" in f for f in fails)

    (tmp_path / "docs" / "a.md").write_text("# A\n\n[ok](../README.md)\n", encoding="utf-8")
    ok, _summary, fails, _ = mod.check_docs_pointer()
    assert ok is True and fails == []

    (tmp_path / "README.md").unlink()
    ok, _summary, fails, _ = mod.check_docs_pointer()
    assert ok is False and any("README.md" in f for f in fails)


def test_gates_doc_registry_classification_and_index(tmp_path):
    mod = _load_gates_module()
    reg = {
        "schema": "doc-registry/v1",
        "index": "docs/index.md",
        "historical_dirs": ["docs/archive"],
        "current_docs": ["README.md", "docs/index.md", "docs/cur.md"],
    }
    _prep(
        mod,
        tmp_path,
        {
            "README.md": "# R\n",
            "docs/index.md": "# 索引\n\n- [cur](cur.md)\n- [README](../README.md)\n",
            "docs/cur.md": "# 现行\n",
            "docs/archive/old.md": "# 旧\n",
            "docs/hist.md": "> **历史文档** 已归档\n\n# 旧方案\n",
            "docs/new.md": "# 忘了登记\n",
            "docs/doc_registry.json": json.dumps(reg, ensure_ascii=False),
        },
        doc_registry="docs/doc_registry.json",
    )
    ok, _summary, fails, _ = mod.check_doc_registry()
    assert ok is False
    assert any("docs/new.md" in f and "未归类" in f for f in fails)

    # 登记进 current_docs 并列入索引 → 通过
    reg["current_docs"].append("docs/new.md")
    (tmp_path / "docs" / "doc_registry.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "docs" / "index.md").write_text(
        "# 索引\n\n- [cur](cur.md)\n- [new](new.md)\n- [README](../README.md)\n", encoding="utf-8"
    )
    ok, _summary, fails, _ = mod.check_doc_registry()
    assert ok is True, fails


def test_gates_forbidden_patterns_with_allow(tmp_path):
    mod = _load_gates_module()
    _prep(
        mod,
        tmp_path,
        {
            "src/app.py": "import pdb\npdb.set_trace()\n",
            "src/web.js": "debugger;\n",
            "tests/t_debug.py": "pdb.set_trace()\n",
            "README.md": "# x\n",
        },
        forbidden_patterns=[
            {"re": r"\bpdb\.set_trace\s*\(\s*\)", "why": "遗留 Python 调试断点", "allow": ["tests/"]},
            {"re": r"^\s*debugger\s*;?\s*$", "why": "遗留 JS 调试断点"},
        ],
        forbidden_globs=["**/*.py", "**/*.js"],
        forbidden_ignore=[],
    )
    ok, _summary, fails, _ = mod.check_forbidden()
    assert ok is False
    assert any("src/app.py:2" in f and "调试断点" in f for f in fails)
    assert any("src/web.js:1" in f for f in fails)
    assert not any("tests/t_debug.py" in f for f in fails)

    # 可选 skip：i18n 未配置时整段跳过
    assert mod.check_i18n() is None
    assert mod.check_layers() is None
    assert mod.check_ownership() is None
    assert mod.check_doc_registry() is None


def test_gates_i18n_key_parity(tmp_path):
    mod = _load_gates_module()
    _prep(
        mod,
        tmp_path,
        {
            "locales/zh.json": json.dumps({"a": {"b": "乙", "c": "丙"}, "d": "丁"}, ensure_ascii=False),
            "locales/en.json": json.dumps({"a": {"b": "B"}, "d": "D"}, ensure_ascii=False),
        },
        i18n_locales={"zh": "locales/zh.json", "en": "locales/en.json"},
    )
    ok, _summary, fails, _ = mod.check_i18n()
    assert ok is False and any("en 缺 1 个键" in f and "a.c" in f for f in fails)

    (tmp_path / "locales" / "en.json").write_text(
        json.dumps({"a": {"b": "B", "c": "C"}, "d": "D"}), encoding="utf-8"
    )
    ok, _summary, fails, _ = mod.check_i18n()
    assert ok is True and fails == []


def test_gates_layers_dependency_direction(tmp_path):
    mod = _load_gates_module()
    _prep(
        mod,
        tmp_path,
        {
            "app/services/order_service.py": "import json\nfrom app.dao import order_dao\n",
            "app/services/bad_service.py": "from app.blueprints import api\n",
            "app/services/bad_rel.py": "from ..web import handler\n",
            "app/core/util.py": "from app.services import order_service\n",
        },
        layers=[
            {"from": "app/services/", "forbid": ["app.blueprints", "app.web"], "why": "业务层不得依赖入口层"},
            {"from": "app/core/", "forbid": ["app.services"], "why": "内核不得依赖业务层"},
        ],
    )
    ok, _summary, fails, _ = mod.check_layers()
    assert ok is False
    assert any("bad_service.py" in f and "app.blueprints" in f for f in fails)
    assert any("bad_rel.py" in f and "app.web" in f for f in fails)
    assert any("app/core/util.py" in f and "app.services" in f for f in fails)
    assert not any("order_service.py" in f for f in fails)  # import dao 不在 forbid 里


def test_gates_ownership_data_driven(tmp_path):
    mod = _load_gates_module()
    modules = {
        "version": 1,
        "modules": [
            {"module": "order", "owner_service": "order_service", "services": ["order_service", "order_helper"], "dao": "order_dao", "exceptions": {}},
            {"module": "user", "owner_service": "user_service", "services": ["user_service"], "dao": "user_dao"},
        ],
    }
    own_cfg = {
        "registry": "docs/architecture/modules.json",
        "services_dir": "app/services",
        "dao_dir": "app/dao",
        "dao_package": "app.dao",
        "scan_dirs": ["app"],
        "dao_support": ["__init__.py"],
    }
    files = {
        "docs/architecture/modules.json": json.dumps(modules),
        "app/services/order_service.py": "from app.dao.order_dao import OrderDao\n",
        "app/services/order_helper.py": "from app.dao.order_dao import x\n",
        "app/services/user_service.py": "from app.dao.user_dao import U\nfrom app.dao.order_dao import O\n",
        "app/api/entry.py": "from app.dao.user_dao import U\n",
        "app/dao/order_dao.py": "class OrderDao: ...\n",
        "app/dao/user_dao.py": "from app.dao.order_dao import OrderDao\n",
        "app/dao/stray.py": "# 未登记的 dao\n",
    }
    _prep(mod, tmp_path, files, ownership=own_cfg)
    ok, _summary, fails, _ = mod.check_ownership()
    assert ok is False
    assert any("user_service.py" in f and "order_dao" in f and "跨模块 DAO 访问" in f for f in fails)
    assert any("app/api/entry.py" in f and "user_dao" in f for f in fails)
    assert any("user_dao.py" in f and "DAO 之间不得互调" in f for f in fails)
    assert any("stray.py" in f and "未登记" in f for f in fails)
    assert not any("order_service.py" in f for f in fails)
    assert not any("order_helper.py" in f for f in fails)

    # 修好 → 通过；例外只提示不拦截
    modules["modules"][0]["exceptions"] = {"some_service": "approved"}
    (tmp_path / "docs" / "architecture" / "modules.json").write_text(json.dumps(modules), encoding="utf-8")
    (tmp_path / "app" / "services" / "user_service.py").write_text("from app.dao.user_dao import U\n", encoding="utf-8")
    (tmp_path / "app" / "api" / "entry.py").write_text("from app.services.user_service import f\n", encoding="utf-8")
    (tmp_path / "app" / "dao" / "user_dao.py").write_text("class UserDao: ...\n", encoding="utf-8")
    (tmp_path / "app" / "dao" / "stray.py").unlink()
    ok, _summary, fails, notes = mod.check_ownership()
    assert ok is True, fails
    assert any("受控例外" in n for n in notes)


def test_gates_run_exit_codes(tmp_path, capsys):
    mod = _load_gates_module()
    _prep(mod, tmp_path, {"README.md": "# R\n"}, required_docs=["README.md"])
    assert mod.run() == 0
    out = capsys.readouterr().out
    assert "[PASS] 文档指针门" in out and "[SKIP] 模块归属门" in out and "结果：通过" in out

    (tmp_path / "README.md").write_text("[坏链](nope.md)\n", encoding="utf-8")
    assert mod.run() == 1
    out = capsys.readouterr().out
    assert "[FAIL] 文档指针门" in out and "nope.md" in out and "结果：未通过" in out


def test_steel_frame_template_is_zero_dependency():
    src = SCRIPT.read_text(encoding="utf-8")
    for banned in ("import requests", "import yaml", "import click"):
        assert banned not in src
    # 模板不含任何项目专属内容（无本机绝对路径 / 无特定项目名）
    for word in ("/" + "Users" + "/", "C:\\" + "Users", "my-app"):
        assert word not in src
