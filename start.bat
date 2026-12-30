@echo off
REM Project Supervision 启动脚本（Windows）：找 Python 3.10+ → 启动看板（启动时会自动检查并安装缺的运行环境）
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
for %%P in (py python python3) do (
  if not defined PY (
    %%P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=%%P"
  )
)
if not defined PY (
  echo 找不到 Python 3.10+，请先安装：https://www.python.org/downloads/  ^(或 winget install Python.Python.3.12^)
  pause
  exit /b 1
)
%PY% -m supervision start %*
if errorlevel 1 pause
