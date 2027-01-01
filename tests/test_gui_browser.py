"""Batch 6 (P4): page JS static syntax check + real browser walkthrough (Playwright + Chrome)."""

import json
import os
import re
import shutil
import zipfile
import subprocess
import threading
import time
from pathlib import Path

import pytest

from supervision import pages
from supervision.server import create_server

NODE = shutil.which("node")


@pytest.mark.parametrize("name", ["INDEX_HTML", "REGISTER_HTML", "PROJECT_HTML", "LIBRARY_HTML", "SETTINGS_HTML", "INSIGHTS_HTML"])
def test_page_scripts_parse(tmp_path, name):
    if not NODE:
        pytest.skip("node 不在环境中")
    html = getattr(pages, name)
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, f"{name} 没有 <script> 块"
    for i, js in enumerate(scripts):
        f = tmp_path / f"{name}_{i}.js"
        f.write_text(js, encoding="utf-8")
        r = subprocess.run([NODE, "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{name} script#{i}: {r.stderr[:600]}"


# ---------------------------------------------------------------- real browser walkthrough

pw_sync = pytest.importorskip("playwright.sync_api")


def _launch(p):
    for kwargs in ({"channel": "chrome"}, {}):
        try:
            return p.chromium.launch(headless=True, **kwargs)
        except Exception:  # noqa: BLE001
            continue
    pytest.skip("未找到可用的 Chromium/Chrome，跳过真实浏览器走查")


def _wait_file_contains(path, needle, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if needle in Path(path).read_text(encoding="utf-8"):
                return True
        except OSError:
            pass
        time.sleep(0.05)
    return False


def _zip_dir(src_dir, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(Path(src_dir).rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(src_dir).as_posix())
    return zip_path


def _make_demo_pack(base):
    pack = base / "ui.demo-src"
    (pack / "fixtures" / "good" / "src").mkdir(parents=True)
    (pack / "fixtures" / "bad" / "src").mkdir(parents=True)
    (pack / "fixtures" / "good" / "src" / "ok.txt").write_text("fine\n", encoding="utf-8")
    (pack / "fixtures" / "bad" / "src" / "bad.txt").write_text("TODO x\n", encoding="utf-8")
    manifest = {
        "schema": "rulepack/v0",
        "id": "ui.demo",
        "name": "UI 上传演示",
        "version": "0.1.0",
        "targets": ["any"],
        "rules": [
            {
                "id": "ui.demo.no_todo",
                "title": "不能有 TODO",
                "severity": "block",
                "kind": "builtin",
                "when": {"include": ["src/*.txt"]},
                "check": {"type": "forbidden_regex", "pattern": "TODO"},
                "message": "发现 TODO",
                "fix": "删掉 TODO",
            }
        ],
    }
    (pack / "rulepack.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return _zip_dir(pack, base / "ui.demo.zip")


def test_gui_real_browser_walkthrough(home, tmp_path, examples_dir, run_cli, monkeypatch):
    monkeypatch.setenv("SUPERVISION_NO_NOTIFY", "1")
    for name in ("art.pixel-basics", "common.anti-patterns", "prd.docs"):
        assert run_cli("rulepack", "import", str(examples_dir / "rulepacks" / name))[0] == 0
    game = tmp_path / "pixel-quest"
    shutil.copytree(examples_dir / "games" / "pixel-quest", game)

    srv = create_server(home, host="127.0.0.1", port=0, watch=True, interval=0.1, debounce=0.15, notify_enabled=False)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    shot_dir = Path(os.environ.get("SUPERVISION_SHOT_DIR") or tmp_path / "shots")
    shot_dir.mkdir(parents=True, exist_ok=True)
    page_errors = []
    console_errors = []
    try:
        from playwright.sync_api import expect

        with pw_sync.sync_playwright() as p:
            browser = _launch(p)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            base = f"http://127.0.0.1:{port}"

            # 1) 看板（空）→ 点「＋ 登记新项目」进入登记页
            page.goto(base + "/")
            expect(page).to_have_title("Project Supervision — 我的项目")
            page.wait_for_selector("#demo-btn", timeout=5000)
            expect(page.locator("#live-ind")).to_contain_text("运行中", timeout=5000)
            page.click("#new-project-btn")
            page.wait_for_url("**/register")
            expect(page).to_have_title("Project Supervision — 登记新项目")

            # 2) 登记：选文件夹路径 + 勾规则包卡片 → 登记后跳到项目详情页
            page.wait_for_selector("#pick-list input[value='art.pixel-basics']", timeout=6000)
            expect(page.locator("#pick-list")).to_contain_text("像素美术基础规范")
            page.fill("#add-path", str(game))
            page.fill("#add-name", "狗粮游戏")
            page.check("#pick-list input[value='art.pixel-basics']")
            page.check("#pick-list input[value='common.anti-patterns']")
            page.click("#add-btn")
            page.wait_for_url("**/project/pixel-quest", timeout=8000)
            # 登记与装钩子分开：登记不会自动装钩子，也不弹平台选择
            expect(page.locator("#hook-pick-modal")).to_be_hidden()
            assert not (game / ".qoder" / "settings.local.json").exists()

            # 3) 项目详情：监理状态开关、问题卡片、自动「可交付」判定（没有手动检查/验收按钮）
            expect(page.locator("#p-title")).to_have_text("狗粮游戏", timeout=6000)
            # 顶部状态 = 监理总开关（监理中 / 已暂停监理）；登记不自动装钩子 → 黄条提示 + 按钮为安装
            expect(page.locator("#p-sup-pill")).to_have_text("监理中", timeout=6000)
            expect(page.locator("#hook-warn")).to_contain_text("尚未为 AI 安装", timeout=6000)
            expect(page.locator("#auto-line")).to_contain_text("文件监听中", timeout=10000)
            expect(page.locator("#btn-hook")).to_contain_text("安装", timeout=5000)
            # 在项目页单独安装钩子：弹平台选择框，本机检测到的平台默认全选；取消其他平台只装 Qoder CN
            page.click("#btn-hook")
            expect(page.locator("#hook-pick-modal")).to_be_visible(timeout=5000)
            assert page.locator("#hook-pick-modal .hp-ag[value='qoder']").is_checked()
            for other in ("workbuddy", "trae", "codex"):
                cb = page.locator(f"#hook-pick-modal .hp-ag[value='{other}']")
                if cb.count():
                    assert cb.is_checked()
                    cb.uncheck()
            page.click("#hp-ok")
            expect(page.locator("#auto-line")).to_contain_text("Agent 钩子已安装", timeout=6000)
            expect(page.locator("#btn-hook")).to_have_text("删除 Agent 钩子", timeout=5000)
            assert (game / ".qoder" / "settings.local.json").is_file()
            for rel in (".codebuddy/settings.local.json", ".trae/hooks.json", ".codex/hooks.json"):
                assert not (game / rel).exists()
            hook_cfg = json.loads((game / ".qoder" / "settings.local.json").read_text(encoding="utf-8"))
            assert {"PostToolUse", "Stop", "SessionStart"} <= set(hook_cfg["hooks"])
            # 页面里明说「暂停监理」与「删除 Agent 钩子」的区别
            expect(page.locator("#auto-diff")).to_contain_text("暂停监理")
            expect(page.locator("#auto-diff")).to_contain_text("删除 Agent 钩子")
            expect(page.locator("#btn-pause")).to_have_text("暂停监理")
            # 指标条使用量词标签（均为「N 条」），问题卡片可见
            expect(page.locator("#p-counts")).to_contain_text("条拦截", timeout=10000)
            expect(page.locator("#p-counts")).to_contain_text("条规则通过")
            # 详情页包含首页卡片的进度维度（检查次数 / 发现问题 / 已解决）+ 指标说明 + 自动「可交付」判定
            expect(page.locator("#p-funnel")).to_contain_text("检查次数", timeout=6000)
            expect(page.locator("#p-funnel")).to_contain_text("发现问题")
            expect(page.locator("#p-funnel")).to_contain_text("已解决")
            expect(page.locator("#p-funnel")).not_to_contain_text("发布前验收")
            expect(page.locator("#p-funnel-note")).to_contain_text("指标说明")
            expect(page.locator("#p-funnel-note")).to_contain_text("可交付")
            expect(page.locator(".finding-card").first).to_be_visible(timeout=6000)
            # 手动检查与验收入口已取消；自动监理运行时备用「重新检查」按钮不显示
            expect(page.locator("#btn-check")).to_have_count(0)
            expect(page.locator("#btn-gate")).to_have_count(0)
            expect(page.locator("#btn-check-fallback")).to_be_hidden()
            # 自动判定：存在拦截项时判定为不可交付（无需手动触发）
            banner = page.locator("#p-deliver .gate-banner")
            expect(banner).to_be_visible(timeout=8000)
            expect(banner).to_contain_text("不可交付")
            expect(banner).to_contain_text("拦截")
            # 监理日志分页：第 1 页有日志 + 分页器
            expect(page.locator("#journal")).to_contain_text("检查", timeout=5000)
            expect(page.locator("#j-pager")).to_be_visible()
            # 控制台：最近一次检查 + 实时动态有数据
            expect(page.locator("#ctl-last")).to_contain_text("触发", timeout=6000)
            expect(page.locator("#live-feed")).to_contain_text("检查", timeout=6000)
            # 这个项目在查什么：按层级列出规则（策略/规则包 → 每一条规则 → 解绑）
            expect(page.locator("#checks-tree")).to_contain_text("规则包", timeout=6000)
            expect(page.locator("#checks-tree")).to_contain_text("解绑", timeout=6000)

            # 4) 查看报告（Markdown 渲染在固定高度滚动区；不再有「新窗口 HTML 版」链接）
            page.click("#btn-report")
            report_body = page.locator("#report-body")
            expect(report_body.locator("table").first).to_be_visible(timeout=6000)
            assert "art.naming.snake_case" in report_body.inner_text()
            assert page.locator("#html-link").count() == 0

            # 5) 交付结论已自动给出（上面 #p-deliver），这里截图留档
            page.screenshot(path=str(shot_dir / "project.png"), full_page=True)

            # 6) 从问题卡片「先不管…」→ 豁免弹框 → 保存 → 记录出现
            page.locator(".f-waive").first.click()
            expect(page.locator("#waive-modal")).to_be_visible(timeout=4000)
            page.fill("#waive-reason", "UI 添加的豁免")
            # 默认是「一直不管（直到我恢复）」，日期不用填；这里测自定义日期路径
            expect(page.locator("#waive-expires-wrap")).to_be_hidden()
            page.select_option("#waive-term", "custom")
            expect(page.locator("#waive-expires")).to_be_visible(timeout=2000)
            page.fill("#waive-expires", "2030-01-01")
            page.click("#waive-save")
            expect(page.locator("#w-list")).to_contain_text("UI 添加的豁免", timeout=8000)
            expect(page.locator("#w-list")).to_contain_text("恢复检查", timeout=4000)
            expect(page.locator("#w-count")).to_have_text("1", timeout=5000)

            # 7) 绑定弹框：再绑定一个规则包（prd.docs），chip 出现
            page.click("#btn-bind")
            expect(page.locator("#bind-modal")).to_contain_text("可绑定多个规则包，全部生效", timeout=4000)
            page.wait_for_selector("#bind-pick input[data-kind='rulepack'][value='prd.docs']", timeout=6000)
            page.check("#bind-pick input[data-kind='rulepack'][value='prd.docs']")
            page.click("#bind-save")
            expect(page.locator("#checks-tree")).to_contain_text("prd.docs", timeout=8000)

            # 8) 解绑：点 chip ✕ → 确认弹框先取消（不生效）→ 再确认（解绑成功）
            page.locator("#checks-tree .chip-x[data-id='prd.docs']").click()
            expect(page.locator("#ui-confirm")).to_be_visible(timeout=4000)
            expect(page.locator("#ui-confirm")).to_contain_text("解绑")
            page.click("#uc-cancel")
            expect(page.locator("#checks-tree")).to_contain_text("prd.docs")
            page.locator("#checks-tree .chip-x[data-id='prd.docs']").click()
            page.click("#uc-ok")
            expect(page.locator("#checks-tree")).not_to_contain_text("prd.docs", timeout=8000)

            # 9) 暂停（要确认弹框）/ 启动（直接恢复）；暂停时只留「启动监理」，不再并排出现「立即重查」
            page.click("#btn-pause")
            expect(page.locator("#ui-confirm")).to_be_visible(timeout=4000)
            expect(page.locator("#ui-confirm")).to_contain_text("暂停监理")
            page.click("#uc-cancel")
            expect(page.locator("#p-sup-pill")).to_have_text("监理中", timeout=3000)
            page.click("#btn-pause")
            expect(page.locator("#ui-confirm")).to_be_visible(timeout=4000)
            page.click("#uc-ok")
            expect(page.locator("#p-sup-pill")).to_have_text("已暂停监理", timeout=5000)
            expect(page.locator("#auto-line")).to_contain_text("已暂停", timeout=6000)
            expect(page.locator("#btn-check-fallback")).to_be_hidden()
            expect(page.locator("#btn-pause")).to_have_text("启动监理")
            page.click("#btn-pause")
            expect(page.locator("#p-sup-pill")).to_have_text("监理中", timeout=5000)
            expect(page.locator("#btn-check-fallback")).to_be_hidden()

            # 9b) 自动监理：删除并重新安装 Agent 钩子（项目页按钮 → 平台选择弹框）
            page.click("#btn-hook")
            expect(page.locator("#hook-pick-modal")).to_be_visible(timeout=5000)
            page.click("#hp-ok")
            expect(page.locator("#auto-line")).to_contain_text("Agent 钩子未安装", timeout=6000)
            expect(page.locator("#auto-msg")).to_contain_text("已删除所选的 Agent 钩子", timeout=5000)
            assert not (game / ".qoder" / "settings.local.json").read_text(encoding="utf-8").count("supervision hook")
            page.click("#btn-hook")
            expect(page.locator("#hook-pick-modal")).to_be_visible(timeout=5000)
            page.click("#hp-ok")
            expect(page.locator("#auto-line")).to_contain_text("Agent 钩子已安装", timeout=6000)
            expect(page.locator("#auto-msg")).to_contain_text("已安装所选的 Agent 钩子", timeout=5000)
            assert "Stop" in json.loads((game / ".qoder" / "settings.local.json").read_text(encoding="utf-8"))["hooks"]

            # 10) 回「我的项目」：顶部 Agent 连接小状态条（点击弹框看详情）+ 项目卡片（监理中 + 最新结论 + 漏斗）
            page.goto(base + "/")
            expect(page.locator("#agent-strip")).to_be_visible(timeout=8000)
            expect(page.locator("#agent-strip-items")).to_contain_text("钩子", timeout=8000)
            expect(page.locator("#agent-strip-items")).to_contain_text("文件监听 · 运行中", timeout=8000)
            expect(page.locator("#agent-modal")).to_be_hidden()
            page.click("#agent-strip")
            expect(page.locator("#agent-modal")).to_be_visible(timeout=4000)
            expect(page.locator("#agent-panel")).to_contain_text("Agent 连接", timeout=4000)
            expect(page.locator("#live-ind")).to_contain_text("文件监听：运行中", timeout=8000)
            expect(page.locator("#agent-rows")).to_contain_text("已安装", timeout=8000)
            page.click("#agent-modal-close")
            expect(page.locator("#agent-modal")).to_be_hidden()
            card = page.locator(".proj-card[data-card='pixel-quest']")
            expect(card).to_be_visible(timeout=6000)
            expect(card.locator(".proj-name")).to_have_text("狗粮游戏")
            expect(card).to_contain_text("监理中")
            expect(card.locator(".proj-latest")).to_contain_text("拦截")
            expect(card.locator(".proj-latest")).to_contain_text("不可交付")
            expect(card.locator(".deliver-tag")).to_be_visible(timeout=4000)
            expect(card.locator(".proj-funnel")).to_contain_text("检查次数")
            expect(card.locator(".proj-funnel")).not_to_contain_text("发布前验收")
            expect(card.locator(".funnel-note")).to_contain_text("指标说明")
            expect(card.locator(".btn-check")).to_have_count(0)
            expect(card.locator(".btn-pause")).to_have_count(0)
            page.screenshot(path=str(shot_dir / "home.png"), full_page=True)

            # 11) 监理库 · 规则包：列表 → 详情弹框（人话规则卡片）→ 上传 zip → 删除（确认弹框）
            page.goto(base + "/rulepacks")
            expect(page.locator("#rp-list")).to_contain_text("像素美术基础规范", timeout=6000)
            page.click(".rp-detail[data-id='art.pixel-basics']")
            expect(page.locator("#rp-modal")).to_be_visible(timeout=5000)
            expect(page.locator("#rp-modal-body")).to_contain_text("检查内容")
            expect(page.locator("#rp-modal-body")).to_contain_text("art.naming.snake_case")
            expect(page.locator("#rp-modal-body")).to_contain_text("修复方法")
            page.click("#rp-modal-close")
            zip_path = _make_demo_pack(tmp_path)
            page.set_input_files("#rp-files", str(zip_path))
            expect(page.locator("#rp-list")).to_contain_text("ui.demo", timeout=10000)
            expect(page.locator("#rp-imp-msg")).to_contain_text("已导入", timeout=5000)
            page.screenshot(path=str(shot_dir / "library.png"), full_page=True)
            page.click(".rp-rm[data-id='ui.demo']")
            expect(page.locator("#ui-confirm")).to_be_visible(timeout=4000)
            page.click("#uc-ok")
            expect(page.locator("#rp-list")).not_to_contain_text("ui.demo", timeout=8000)

            # 12) 监理库 · 方法论：空导入温和提醒；上传 export-kit zip；绑定（自动接入程序）；看详情弹框
            page.click(".tab-btn[data-tab='methodologies']")
            page.click("#m-import-btn")
            expect(page.locator("#m-imp-msg")).to_contain_text("先选择 zip 文件", timeout=4000)
            meth_zip = _zip_dir(examples_dir / "methodologies" / "export-kit", tmp_path / "export-kit.zip")
            page.set_input_files("#m-files", str(meth_zip))
            expect(page.locator("#m-list")).to_contain_text("export-kit", timeout=10000)
            page.click(".m-bind[data-id='export-kit']")
            expect(page.locator("#bind-proj-modal")).to_be_visible(timeout=4000)
            page.check("#bp-list input[value='pixel-quest']")
            page.click("#bp-save")
            expect(page.locator("#m-imp-msg")).to_contain_text("已绑定到", timeout=8000)
            assert _wait_file_contains(game / "scripts" / "check_export.py", "check_export", timeout=5.0) or (
                game / "scripts" / "check_export.py"
            ).is_file()
            expect(page.locator("#m-list")).to_contain_text("pixel-quest", timeout=6000)
            page.click(".m-show[data-id='export-kit']")
            expect(page.locator("#m-modal")).to_be_visible(timeout=5000)
            expect(page.locator("#m-modal-body")).to_contain_text("门禁（文字要求")
            expect(page.locator("#m-modal-body")).to_contain_text("检查程序（自动检查）")
            expect(page.locator("#m-modal-body")).to_contain_text("check_export")
            page.click("#m-modal-close")
            page.screenshot(path=str(shot_dir / "methodologies.png"), full_page=True)

            # 13) 监理库 · 组合规则包（规则复用 + 调严）：挑一条已有规则、升级为拦截、要求本人确认 → 保存 → 绑定到项目
            page.click(".tab-btn[data-tab='rulepacks']")
            page.click("#rp-compose")
            expect(page.locator("#compose-modal")).to_be_visible(timeout=4000)
            page.wait_for_selector("#cm-rules input.cm-pick", timeout=8000)
            page.fill("#cm-name", "UI 严格包")
            page.fill("#cm-desc", "把超尺寸升级为拦截")
            page.check("#cm-rules input.cm-pick[value='art.png.max_size']")
            page.locator("#cm-rules .cm-row", has_text="art.png.max_size").locator(".cm-sev").select_option("block")
            page.check("#cm-req")
            page.click("#cm-save")
            expect(page.locator("#compose-modal")).to_be_hidden(timeout=6000)
            expect(page.locator("#rp-list")).to_contain_text("UI 严格包", timeout=6000)
            expect(page.locator("#rp-list")).to_contain_text("组合包 · 规则复用", timeout=6000)
            # 看规则：组合包解析出真正执行的规则（1 条，已是拦截级别）
            page.locator(".lib-row", has_text="UI 严格包").locator(".rp-detail").click()
            expect(page.locator("#rp-modal-body")).to_contain_text("组合规则包", timeout=6000)
            expect(page.locator("#rp-modal-body")).to_contain_text("art.png.max_size", timeout=5000)
            expect(page.locator("#rp-modal-body")).to_contain_text("拦截", timeout=5000)
            page.click("#rp-modal-close")
            # 把组合包绑到项目（绑定弹框只列规则包 + 方法论）
            page.goto(base + "/project/pixel-quest")
            page.click("#btn-bind")
            page.wait_for_selector("#bind-pick input[data-kind='rulepack'][value^='combo-']", timeout=6000)
            page.locator("#bind-pick input[data-kind='rulepack'][value^='combo-']").check()
            page.click("#bind-save")
            expect(page.locator("#checks-tree")).to_contain_text("UI 严格包", timeout=8000)
            expect(page.locator("#checks-tree")).to_contain_text("组合包", timeout=6000)
            page.screenshot(path=str(shot_dir / "compose.png"), full_page=True)

            # 14) 设置：模型设置 + 把关规则（勾选「待确认项必须我本人确认」）+ MCP 配置
            page.goto(base + "/settings")
            page.wait_for_function("document.getElementById('mcp-text').textContent.includes('mcpServers')", timeout=6000)
            page.check("#llm-enabled")
            page.fill("#llm-model", "gpt-test")
            page.fill("#llm-base", "https://api.example.com/v1")
            page.click("#llm-save")
            expect(page.locator("#llm-msg")).to_contain_text("已保存模型设置", timeout=5000)
            assert _wait_file_contains(home / "config.toml", "gpt-test"), "LLM 设置未落盘"
            page.check("#gate-req")
            page.click("#gate-save")
            expect(page.locator("#gate-msg")).to_contain_text("已保存", timeout=5000)
            assert "require_review = true" in (home / "config.toml").read_text(encoding="utf-8")
            # 自动监理设置：看板心跳状态 + 钩子状态 + 一键给所有项目装钩子
            expect(page.locator("#auto-status-line")).to_contain_text("文件监听运行中", timeout=6000)
            expect(page.locator("#auto-status-line")).to_contain_text("Agent 钩子（全局）", timeout=5000)
            expect(page.locator("#auto-targets")).to_contain_text("pixel-quest", timeout=5000)
            page.click("#auto-install-all")
            expect(page.locator("#hook-pick-modal")).to_be_visible(timeout=5000)
            page.click("#hp-ok")
            expect(page.locator("#auto-msg")).to_contain_text("已为所选平台安装", timeout=8000)
            # 「无脑复制」安装提示词：给 AI 助手，让 Agent 自己装钩子
            prompt_val = page.input_value("#auto-prompt")
            assert "supervision_agent_hooks" in prompt_val and "global" in prompt_val
            page.click("#auto-copy")
            expect(page.locator("#auto-prompt-msg")).not_to_be_empty(timeout=5000)
            # 运行环境区：本机检查程序要的运行时都在 → 齐全
            expect(page.locator("#env-line")).to_contain_text("齐全", timeout=6000)
            page.screenshot(path=str(shot_dir / "settings.png"), full_page=True)

            # 15) 跨项目统计页（隐藏的 insights）
            page.goto(base + "/insights")
            expect(page.locator("#ins")).to_contain_text("狗粮游戏", timeout=5000)
            expect(page.locator("#ins")).to_contain_text("全局高频规则", timeout=5000)

            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)
    assert page_errors == [], f"页面未捕获 JS 错误：{page_errors}"
    assert console_errors == [], f"浏览器控制台错误：{console_errors}"
