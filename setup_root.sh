#!/bin/bash
# DST 服务器 + 网页面板 root 环境准备脚本
# 用法: sudo bash setup_root.sh
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/panel/backend"

if [[ "$EUID" -ne 0 ]]; then
    echo "请使用 root 或 sudo 运行"
    exit 1
fi

echo "==> 启用 i386 架构并安装运行依赖..."
dpkg --add-architecture i386
apt-get update
apt-get install -y lib32gcc-s1 lib32stdc++6 tmux curl unzip python3-venv

if ! id steam >/dev/null 2>&1; then
    echo "==> 创建 steam 运行用户..."
    useradd --create-home --shell /bin/bash steam
fi

echo "==> 创建 2GB swap（已存在则跳过）..."
if ! swapon --show | grep -q swapfile; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    sysctl -w vm.swappiness=10
    grep -q 'vm.swappiness' /etc/sysctl.conf || echo 'vm.swappiness=10' >> /etc/sysctl.conf
else
    echo "swap 已存在，跳过"
fi

echo "==> 安装 dst-panel systemd 服务..."
sed "s|__BACKEND_DIR__|$BACKEND_DIR|g" \
    "$ROOT_DIR/panel/dst-panel.service.example" > /etc/systemd/system/dst-panel.service
chown -R steam:steam "$ROOT_DIR"
systemctl daemon-reload
systemctl enable dst-panel.service

if [[ -x "$BACKEND_DIR/.venv/bin/uvicorn" && -f "$ROOT_DIR/panel/frontend/dist/index.html" ]]; then
    systemctl restart dst-panel.service
else
    echo "==> 后端虚拟环境或前端构建尚未完成，按 README 安装后执行: sudo systemctl restart dst-panel"
fi

echo "==> 环境准备完成"
echo "    面板地址: http://<服务器IP>:8080"
echo "    防火墙放行: TCP 8080（面板），UDP 10998-10999（游戏）"
