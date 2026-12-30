#!/bin/bash
# macOS：在访达里双击这个文件即可启动（自动打开终端窗口；缺运行环境会自动安装）
cd "$(dirname "$0")" || exit 1
./start.sh "$@"
rc=$?
echo
echo "（Project Supervision 已停止，退出码 $rc；按回车关闭窗口）"
read -r _ || true
exit $rc
