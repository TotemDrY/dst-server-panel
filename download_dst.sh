#!/bin/bash
# DST 服务端下载（自动准备 SteamCMD、断点续传与重试）
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STEAMCMD_DIR="$ROOT_DIR/steamcmd"
DST_DIR="$ROOT_DIR/dst"

if [[ ! -x "$STEAMCMD_DIR/steamcmd.sh" ]]; then
    echo "==> 下载 SteamCMD..."
    mkdir -p "$STEAMCMD_DIR"
    curl -fsSL 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz' \
        | tar -xz -C "$STEAMCMD_DIR"
fi

cd "$ROOT_DIR"
for i in $(seq 1 30); do
    echo "===== 第 $i 轮 $(date '+%H:%M:%S') ====="
    "$STEAMCMD_DIR/steamcmd.sh" +force_install_dir "$DST_DIR" \
        +login anonymous +app_update 343050 validate +quit && {
        echo "===== 下载完成 $(date '+%H:%M:%S') ====="
        exit 0
    }
    echo "----- 本轮失败，10 秒后重试 -----"
    sleep 10
done
echo "===== 重试次数用尽，下载失败 ====="
exit 1
