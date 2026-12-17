#!/usr/bin/env bash
# 在 Linux 容器内编译 solution（macOS 上比逐条 SSH wrapper 快很多）
# 用法: bash docker/build_solution.sh [solution]
# 环境变量: IMAGE(phy6220-yoc) DOCKER_PLATFORM(可选，强制指定镜像平台)
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# 记录调用方是否显式给了 JOBS（env.sh 会把未设置的 JOBS 默认成 1，容器内默认 4）
JOBS_ENV="${JOBS:-}"
# shellcheck disable=SC1091
source "$PROJECT_DIR/scripts/env.sh"
JOBS_IN_CONTAINER="${JOBS_ENV:-4}"

SOLUTION="${1:-${SOLUTION:-helloworld}}"
IMAGE="${IMAGE:-phy6220-yoc}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "== 构建镜像 ${IMAGE}（首次较慢）=="
  bash "$SCRIPT_DIR/build.sh"
fi

echo "== 容器内编译 ${SOLUTION}（JOBS=${JOBS_IN_CONTAINER}）=="
args=(--rm)
# 镜像架构在构建时已确定；仅当显式设置 DOCKER_PLATFORM 时才指定平台
[ -n "${DOCKER_PLATFORM:-}" ] && args+=(--platform "$DOCKER_PLATFORM")
args+=(
  -v "$PROJECT_DIR":/work
  -v "$YOC_WORKSPACE":/yoc_workspace
  -v "$CSKY_TOOLCHAIN_DIR":/opt/csky_toolchain
  -e "JOBS=$JOBS_IN_CONTAINER"
  -e YOC_WORKSPACE=/yoc_workspace
  -e CSKY_TOOLCHAIN_DIR=/opt/csky_toolchain
  -w /work
  "$IMAGE"
  bash -c "bash scripts/build.sh '$SOLUTION' && bash scripts/make_prim_from_elf.sh '$SOLUTION'"
)
docker run "${args[@]}"

echo "== 完成: $YOC_WORKSPACE/solutions/$SOLUTION/yoc_new.bin =="