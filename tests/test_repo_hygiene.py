"""开源门禁自测：仓库卫生脚本（当前仓库干净 + 能识别脏内容）+ Release 打包脚本 + 社区文件齐全。"""

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HYGIENE = ROOT / "scripts" / "check_repo_hygiene.py"
PACKAGER = ROOT / "scripts" / "package_methodology_packs.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_repo_is_clean():
    r = subprocess.run([sys.executable, str(HYGIENE)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_hygiene_detects_machine_paths_and_keys():
    mod = _load(HYGIENE, "check_repo_hygiene")
    assert mod.scan_text("x.md", "open " + "/Users/" + "alice/secret/file.md")
    assert mod.scan_text("x.md", "C:" + "\\Users\\" + "alice\\notes.txt")
    hdr = "-----BEGIN " + "PRIVATE KEY-----"
    assert mod.scan_text("x.txt", hdr + "\n" + "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC")
    assert mod.scan_text("x.md", "clean text with /path/to/placeholders") == []


def test_package_methodology_packs_zip(tmp_path):
    mod = _load(PACKAGER, "package_methodology_packs")
    out = mod.build(tmp_path / "packs.zip")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
    assert any(n.startswith("methodologies/steel-frame/") and n.endswith("methodology.json") for n in names)
    assert any(n.endswith("methodologies/game-engineering-methodology/methodology.json") for n in names)
    assert any(n.endswith("methodologies/export-kit/methodology.json") for n in names)
    assert any(n.endswith("methodologies/rpg-design/methodology.json") for n in names)
    assert any(n.startswith("rulepacks/art.pixel-basics/") for n in names)
    assert not any("__pycache__" in n for n in names)


def test_open_source_community_files_present():
    for rel in ("LICENSE", "CONTRIBUTING.md", "GOVERNANCE.md", "SECURITY.md", "CODE_OF_CONDUCT.md",
                "CHANGELOG.md", ".github/pull_request_template.md", ".github/workflows/ci.yml",
                ".github/workflows/release.yml", "scripts/check_examples.py", "scripts/check_repo_hygiene.py"):
        assert (ROOT / rel).is_file(), rel
