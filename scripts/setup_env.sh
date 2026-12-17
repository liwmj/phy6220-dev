#!/usr/bin/env bash
# PHY6220 开发环境搭建（macOS / Linux）
# 安装：Colima(macOS) + Python venv + yoctools + SCons + 工具链 wrapper + YoC 工作区 + board 补丁
# 用法: bash scripts/setup_env.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"
YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
YOC_VENV="${YOC_VENV:-$HOME/yoc_venv}"
OS="$(uname -s)"

echo "========================================"
echo "  PHY6220 开发环境搭建 ($OS)"
echo "========================================"

# ---------- 1. macOS: Colima + Rosetta ----------
if [ "$OS" = "Darwin" ]; then
  command -v colima >/dev/null 2>&1 || brew install colima docker
  if ! colima status >/dev/null 2>&1; then
    colima start --arch x86_64 --cpu 4 --memory 4 --disk 20 --vz-rosetta
  fi
  mkdir -p "$HOME/.colima"
  colima ssh-config > "$HOME/.colima/colima_ssh_config"
  echo "✓ Colima 就绪"
fi

# ---------- 2. Python venv + yoctools + SCons ----------
PY=python3.11
command -v "$PY" >/dev/null 2>&1 || { [ "$OS" = "Darwin" ] && brew install python@3.11; }
[ -d "$YOC_VENV" ] || "$PY" -m venv "$YOC_VENV"
# shellcheck disable=SC1091
source "$YOC_VENV/bin/activate"
pip install -q --upgrade pip
pip install -q "yoctools==2.1.11" "scons==3.1.2"

# 修复 SCons 引擎路径（部分环境装到 site-packages/scons/SCons 子目录）
SP="$YOC_VENV/lib/python3.11/site-packages"
if [ -d "$SP/scons/SCons" ] && [ ! -f "$SP/scons_engine.pth" ]; then
  echo "$SP/scons" > "$SP/scons_engine.pth"
fi
python -c "import SCons, sys; print('✓ SCons', SCons.__version__)" || {
  echo "✗ import SCons 失败"; exit 1; }

# macOS 归档兼容 patch
python3 "$SCRIPT_DIR/patch_yoctools.py" || true
echo "✓ Python 环境就绪: $YOC_VENV"

# ---------- 3. C-SKY 工具链 wrapper (macOS) ----------
# 工具链默认放在 ~/yoc_sdk/csky_toolchain（不放仓库内），可用 CSKY_TOOLCHAIN_DIR 覆盖
CSKY_TOOLCHAIN_DIR="${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}"
export CSKY_TOOLCHAIN_DIR
if [ "$OS" = "Darwin" ]; then
  TC_BIN="$CSKY_TOOLCHAIN_DIR/bin"
  if [ -x "$TC_BIN/csky-elfabiv2-gcc" ] || [ -x "$TC_BIN/csky-abiv2-elf-gcc" ]; then
    mkdir -p "$HOME/csky_wrapper"
    for t in gcc g++ cpp ld as ar nm objcopy objdump ranlib readelf size strings strip addr2line elfedit gcov gprof; do
      W="$HOME/csky_wrapper/csky-abiv2-elf-$t"
      cat > "$W" <<'WRAP'
#!/bin/bash
# CSKY toolchain wrapper: 在 macOS 上通过 Colima 运行 x86_64 Linux 工具
: "${HOME:=$(cd && pwd)}"   # SCons 等调用方可能清空 HOME，回退到 passwd 家目录
: "${HOME:=$(eval echo "~$(id -un)")}"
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
    echo "✓ 已生成工具链 wrapper: $HOME/csky_wrapper (toolchain: $CSKY_TOOLCHAIN_DIR)"
  else
    echo "⚠ 未找到 C-SKY 工具链: $TC_BIN"
    echo "  请将官方 csky-elfabiv2 工具链解压到 $CSKY_TOOLCHAIN_DIR（应存在 $CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc）后重跑"
  fi
else
  [ -d "$CSKY_TOOLCHAIN_DIR/bin" ] && export PATH="$CSKY_TOOLCHAIN_DIR/bin:$PATH"
  command -v csky-abiv2-elf-gcc >/dev/null 2>&1 && echo "✓ 使用系统 C-SKY 工具链" \
    || echo "⚠ 未找到 csky-abiv2-elf-gcc，请安装工具链并加入 PATH（或设 CSKY_TOOLCHAIN_DIR）"
fi

# ---------- 4. YoC 工作区 ----------
if [ ! -d "$YOC_WORKSPACE/components" ]; then
  mkdir -p "$YOC_WORKSPACE"
  cd "$YOC_WORKSPACE"
  yoc init
  yoc install chip_phy6220        || yoc install sdk_chip_phy6220 || true
  yoc install phy6220_evb         || yoc install board_phy6220_evb || true
  yoc install helloworld          || true
else
  echo "✓ YoC 工作区已存在: $YOC_WORKSPACE"
fi

# ---------- 5. 应用官方 board 补丁 ----------
bash "$SCRIPT_DIR/apply_yoc_patches.sh" || true

echo ""
echo "========================================"
echo "  完成。下一步："
echo "    bash scripts/build_helloworld.sh"
echo "    bash scripts/make_prim_from_elf.sh"
echo "    cd tools/flasher && python3 flash_new_prim.py"
echo "========================================"