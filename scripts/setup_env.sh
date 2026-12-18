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
    # aarch64 + vz + Rosetta：x86_64 工具链由 Rosetta 直接执行，比 QEMU 模拟整机快
    # （已有 VM 的 arch 不能改，如需切换先 colima delete）
    colima start --arch aarch64 --cpu 4 --memory 4 --disk 20 --vm-type vz --vz-rosetta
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

# ---------- 3. C-SKY 工具链（缺失时自动下载官方包） + macOS wrapper ----------
# 工具链默认放在 ~/yoc_sdk/csky_toolchain（不放仓库内），可用 CSKY_TOOLCHAIN_DIR 覆盖
CSKY_TOOLCHAIN_DIR="${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}"
export CSKY_TOOLCHAIN_DIR
bash "$SCRIPT_DIR/install_toolchain.sh"
if [ "$OS" = "Darwin" ]; then
  bash "$SCRIPT_DIR/gen_csky_wrapper.sh"
else
  export PATH="$CSKY_TOOLCHAIN_DIR/bin:$PATH"
  command -v csky-abiv2-elf-gcc >/dev/null 2>&1 && echo "✓ 使用系统 C-SKY 工具链" \
    || echo "⚠ 未找到 csky-abiv2-elf-gcc，请检查 $CSKY_TOOLCHAIN_DIR/bin"
fi

# ---------- 4. YoC 工作区 ----------
# yoc 从 gitee 拉取索引/组件，网络抖动很常见：失败自动重试，最多重试 3 次（共 4 次尝试）。
# 交互式终端下直连执行，保留彩色输出与进度条；非交互环境（CI/重定向）走 tee 落盘，
# 失败时打印最后一次输出的末尾，便于区分超时 / 404 / 认证问题。
yoc_retry() {
  local desc="$1"; shift
  local retries=3 attempt=1 start rc elapsed
  local out=""
  while :; do
    start=$SECONDS
    set +e
    if [ -t 1 ]; then
      "$@"                       # 本地终端：直连，保留彩色/进度条
      rc=$?
    else
      [ -n "$out" ] || out="$(mktemp 2>/dev/null || true)"
      "$@" 2>&1 | tee "${out:-/dev/null}"
      rc=${PIPESTATUS[0]}
    fi
    set -e
    if [ "$rc" -eq 0 ]; then
      [ -n "$out" ] && rm -f "$out"
      return 0
    fi
    elapsed=$((SECONDS - start))
    if [ "$rc" -eq 127 ]; then
      echo "✗ ${desc} 无法执行（命令不存在，退出码 127），不重试"
      printf '%s\n' "  请确认 yoc 已安装：$YOC_VENV/bin/yoc（重跑 setup_env.sh 会自动装）"
      [ -n "$out" ] && rm -f "$out"
      return 1
    fi
    if [ "$attempt" -gt "$retries" ]; then
      echo "✗ ${desc} 失败：共尝试 $((retries + 1)) 次，最后一次耗时 ${elapsed}s，退出码 ${rc}"
      if [ -n "$out" ]; then
        echo "  最后一次失败输出（末尾 10 行）："
        tail -n 10 "$out" | sed 's/^/    /'
        rm -f "$out"
      else
        echo "  （本地终端已实时输出，失败详情见上方）"
      fi
      return 1
    fi
    echo "⚠ ${desc} 失败（退出码 ${rc}，耗时 ${elapsed}s），第 ${attempt}/${retries} 次重试…"
    attempt=$((attempt + 1))
    sleep 5
  done
}

if [ ! -d "$YOC_WORKSPACE/components" ]; then
  mkdir -p "$YOC_WORKSPACE"
  cd "$YOC_WORKSPACE"
  yoc_retry "yoc init" yoc init || { echo "✗ yoc init 失败（检查网络 / git 配置）"; exit 1; }
  yoc_retry "yoc install sdk_chip_phy6220" yoc install sdk_chip_phy6220 \
    || yoc_retry "yoc install chip_phy6220" yoc install chip_phy6220 || true
  yoc_retry "yoc install phy6220_evb" yoc install phy6220_evb \
    || yoc_retry "yoc install board_phy6220_evb" yoc install board_phy6220_evb || true
  yoc_retry "yoc install helloworld" yoc install helloworld || true
else
  echo "✓ YoC 工作区已存在: $YOC_WORKSPACE"
fi

# 校验安装结果：缺组件直接失败，避免“半装工作区”被当成成功
missing=0
for d in \
  "$YOC_WORKSPACE/components/sdk_chip_phy6220" \
  "$YOC_WORKSPACE/boards/phy6220_evb" \
  "$YOC_WORKSPACE/solutions/helloworld"; do
  [ -d "$d" ] || { echo "✗ 缺少: $d"; missing=1; }
done
if [ "$missing" -ne 0 ]; then
  echo "  yoc install 可能因网络/镜像失败；修复后重跑 bash scripts/setup_env.sh"
  exit 1
fi

# ---------- 5. 应用官方 board 补丁 ----------
bash "$SCRIPT_DIR/apply_yoc_patches.sh"

echo ""
echo "========================================"
echo "  完成。下一步："
echo "    bash scripts/build.sh"
echo "    bash scripts/make_prim_from_elf.sh"
echo "    cd tools/flasher && python3 flash_new_prim.py"
echo "========================================"