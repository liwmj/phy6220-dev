#!/usr/bin/env bash
# 构建 PHY6220 构建镜像
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
docker build -t phy6220-yoc -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.."