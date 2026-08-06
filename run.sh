#!/usr/bin/env bash
# ============================================
#   ForgeUI Neo TUI - 启动脚本 (Linux/macOS)
# ============================================
set -e
cd "$(dirname "$0")"

echo "============================================"
echo "  ForgeUI Neo TUI"
echo "============================================"

echo "[1/2] 检查依赖环境 ..."
python3 install.py || {
    echo ""
    echo "依赖安装失败, 请手动执行: pip install -r requirements.txt"
    exit 1
}

echo "[2/2] 启动 TUI ..."
python3 TUI.py
