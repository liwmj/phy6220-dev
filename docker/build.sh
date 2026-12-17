#!/usr/bin/env bash
# 构建 PHY6220 构建镜像
# 官方 C-SKY 工具链是 x86_64 Linux，优先用 buildx 构建 linux/amd64 镜像
# （Apple Silicon 上走 Rosetta；无 buildx 时回退经典构建器，构建宿主架构镜像）
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE="${IMAGE:-phy6220-yoc}"
PLATFORM="${DOCKER_PLATFORM:-linux/amd64}"

if docker buildx version >/dev/null 2>&1; then
  docker buildx build --load --platform "$PLATFORM" -t "$IMAGE" \
    -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.."
else
  echo "提示: 未安装 docker buildx 插件，回退经典构建器（忽略 DOCKER_PLATFORM=${PLATFORM}）。"
  echo "      Apple Silicon 将构建 arm64 镜像，x86_64 工具链通过 Rosetta binfmt 运行。"
  docker build -t "$IMAGE" -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.."
fi