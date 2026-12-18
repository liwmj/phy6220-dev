#!/usr/bin/env bash
# 生成 macOS 工具链 wrapper 到 ~/csky_wrapper（幂等，可重复执行）
# 由 setup_env.sh / doctor.sh 调用，不要手改 ~/csky_wrapper 下的文件
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "非 macOS，跳过 wrapper 生成"
  exit 0
fi

# VM 重建后 SSH 端口/密钥会变，wrapper 依赖这份配置，每次重新生成
colima ssh-config > "$HOME/.colima/colima_ssh_config" 2>/dev/null || true

# aarch64 VM 通过 Rosetta 执行 x86_64 工具链，VM 内必须有 x86_64 运行库；
# 缺失时自动补装（幂等，仅首次需要，约 30–60s）
if colima status >/dev/null 2>&1 \
   && ! colima ssh -- test -e /lib64/ld-linux-x86-64.so.2 >/dev/null 2>&1; then
  echo "→ 为 Colima VM 安装 x86_64 运行库（Rosetta 需要）..."
  colima ssh -- sudo sh -c '
    . /etc/os-release
    # lima 镜像默认用 ports.ubuntu.com（只有 arm64 包）：pin 成 arm64，并补一个 amd64 源
    if [ -f /etc/apt/sources.list.d/ubuntu.sources ] \
       && ! grep -q "Architectures: arm64" /etc/apt/sources.list.d/ubuntu.sources; then
      sed -i "/^Types: deb$/a Architectures: arm64" /etc/apt/sources.list.d/ubuntu.sources
    fi
    if [ ! -f /etc/apt/sources.list.d/amd64-archive.list ]; then
      printf "deb [arch=amd64] http://archive.ubuntu.com/ubuntu %s main\ndeb [arch=amd64] http://archive.ubuntu.com/ubuntu %s-updates main\n" \
        "$VERSION_CODENAME" "$VERSION_CODENAME" > /etc/apt/sources.list.d/amd64-archive.list
    fi
    dpkg --add-architecture amd64
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libc6:amd64 libstdc++6:amd64 libgcc-s1:amd64
  ' || echo "⚠ VM 内 x86_64 运行库安装失败，编译可能报 rosetta error"
fi

mkdir -p "$HOME/csky_wrapper"
for t in gcc g++ cpp ld as ar nm objcopy objdump ranlib readelf size strings strip addr2line elfedit gcov gprof; do
  W="$HOME/csky_wrapper/csky-abiv2-elf-$t"
  cat > "$W" <<'WRAP'
#!/bin/bash
# CSKY toolchain wrapper: 在 macOS 上通过 Colima 运行 x86_64 Linux 工具
: "${HOME:=$(eval echo "~$(id -un)")}"   # SCons 等调用方可能清空 HOME
: "${CSKY_TOOLCHAIN_DIR:=$HOME/yoc_sdk/csky_toolchain}"
: "${COLIMA_SSH_CONFIG:=$HOME/.colima/colima_ssh_config}"
: "${QEMU_LD_PREFIX:=$HOME/x86_64-rootfs}"
export QEMU_LD_PREFIX
TOOL_NAME=$(basename "$0")
CWD="$(pwd)"
cmd="cd '$CWD' && exec '$CSKY_TOOLCHAIN_DIR/bin/$TOOL_NAME'"
for arg in "$@"; do
    esc=${arg//\'/\'\\\'\'}
    cmd="$cmd '$esc'"
done
exec ssh -F "$COLIMA_SSH_CONFIG" colima "$cmd"
WRAP
  chmod +x "$W"
done
echo "✓ 已生成 18 个 wrapper: $HOME/csky_wrapper (toolchain: $CSKY_TOOLCHAIN_DIR)"