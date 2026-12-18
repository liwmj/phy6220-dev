#!/usr/bin/env bash
# 构建 PHY6220 构建镜像
# 官方 C-SKY 工具链是 x86_64 Linux，必须构建 linux/amd64 镜像：
#   需要 docker buildx（经典构建器会忽略 --platform，在 Apple Silicon 上会构建出 arm64 镜像）
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE="${IMAGE:-phy6220-yoc}"
PLATFORM="${DOCKER_PLATFORM:-linux/amd64}"
HOST_ARCH="$(uname -m)"

if docker buildx version >/dev/null 2>&1; then
  docker buildx build --load --platform "$PLATFORM" -t "$IMAGE" \
    -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.."
elif [ "$PLATFORM" = "linux/amd64" ] && [ "$HOST_ARCH" = "x86_64" ]; then
  # x86_64 宿主机：经典构建器产出的就是 amd64 镜像，可安全回退
  echo "提示: 未安装 buildx，宿主机为 x86_64，直接用经典构建器构建 amd64 镜像。"
  docker build -t "$IMAGE" -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.."
else
  cat >&2 <<EOF
✗ 缺少 docker buildx 插件，无法构建 linux/amd64 镜像。
  经典构建器会忽略 --platform：在 Apple Silicon 上会构建出 arm64 镜像，
  容器内 x86_64 工具链无法运行（rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2）。

  安装 buildx：
    macOS (Homebrew):
      brew install docker-buildx
      mkdir -p ~/.docker/cli-plugins
      ln -sfn "\$(brew --prefix)/opt/docker-buildx/bin/docker-buildx" ~/.docker/cli-plugins/docker-buildx
    Linux (apt):  sudo apt-get install docker-buildx-plugin
    验证:          docker buildx version
EOF
  exit 1
fi