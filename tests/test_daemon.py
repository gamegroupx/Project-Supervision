"""Batch 3 (P4): daemon install/uninstall/status (launchd/systemd unit generation)."""

import json
import plistlib
import shlex
import sys

import pytest

from supervision import daemon
from supervision.config import ConfigError


def test_launchd_plist_content(tmp_path):
    home = tmp_path / "home"
    text = daemon.build_launchd_plist(home, 9300)
    data = plistlib.loads(text.encode("utf-8"))
    assert data["Label"] == "com.supervision.serve"
    assert data["ProgramArguments"][0] == sys.executable
    assert data["ProgramArguments"][1:6] == ["-m", "supervision", "serve", "--watch", "--port"]
    assert data["ProgramArguments"][6] == "9300"
    assert data["RunAtLoad"] is True and data["KeepAlive"] is True
    assert data["EnvironmentVariables"]["SUPERVISION_HOME"] == str(home)
    assert data["EnvironmentVariables"]["PYTHONPATH"] == str(daemon.package_root())
    assert data["StandardOutPath"].endswith("serve.log")
    assert (home / "logs").is_dir()


def test_systemd_unit_content(tmp_path):
    home = tmp_path / "home"
    text = daemon.build_systemd_unit(home, 9301)
    assert "ExecStart=" in text and "-m supervision serve --watch --port 9301" in text
    assert "Restart=always" in text
    # build_systemd_unit 对 env 值做 shlex.quote（POSIX 路径原样，Windows 含反斜杠会被引号包住）
    assert f"Environment=PYTHONPATH={shlex.quote(str(daemon.package_root()))}" in text
    assert f"Environment=SUPERVISION_HOME={shlex.quote(str(home))}" in text
    assert "WantedBy=default.target" in text


def test_render_system_validation(tmp_path):
    home = tmp_path / "home"
    kind, text = daemon.render_service_text(home, 9302, system="Linux")
    assert kind == "systemd" and "supervision.service" not in text  # 内容不含 unit 文件名也可
    kind, text = daemon.render_service_text(home, 9302, system="Darwin")
    assert kind == "launchd"
    with pytest.raises(ConfigError):
        daemon.render_service_text(home, 9302, system="Windows")


@pytest.mark.skipif(sys.platform == "win32", reason="daemon 仅 macOS launchd / Linux systemd，Windows 无实现")
def test_daemon_cli_print_install_file_and_status(run_cli, tmp_path):
    home = tmp_path / "home"
    # --print：只输出内容，不写任何文件（stderr 给提示）
    code, out, err = run_cli("daemon", "install", "--print", "--port", "9303")
    assert code == 0
    if sys.platform == "darwin":
        data = plistlib.loads(out.encode("utf-8"))
        assert data["ProgramArguments"][-1] == "9303"
    else:
        assert "ExecStart=" in out and "9303" in out
    assert "写入位置" in err
    assert not (tmp_path / "custom.plist").exists()

    # --file + 默认 --no-load 效果：写文件不加载
    target = tmp_path / "custom.plist"
    code, out, _ = run_cli(
        "daemon", "install", "--file", str(target), "--port", "9304", "--json"
    )
    assert code == 0
    info = json.loads(out)
    assert info["ok"] is True and info["path"] == str(target) and info["port"] == 9304
    assert target.is_file()
    assert "supervision" in target.read_text(encoding="utf-8")

    # uninstall --file 删除
    code, out, _ = run_cli("daemon", "uninstall", "--file", str(target), "--json")
    assert code == 0 and json.loads(out)["removed"] is True
    assert not target.exists()
    code, out, _ = run_cli("daemon", "uninstall", "--file", str(target), "--json")
    assert code == 0 and json.loads(out)["removed"] is False

    # status：不影响真实系统，仅查询（未监听的端口 → healthy false）
    code, out, _ = run_cli("daemon", "status", "--port", "19997", "--json")
    assert code == 0
    st = json.loads(out)
    assert st["ok"] is True and st["port"] == 19997
    assert st["healthy"] is False
    assert st["url"] == "http://127.0.0.1:19997/"
    assert "installed" in st and st["platform"]
    code, out, _ = run_cli("daemon", "status", "--port", "19997")
    assert "服务文件" in out and "健康检查" in out
