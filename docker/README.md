# Docker 构建环境

在 Linux / macOS（Docker Desktop）上用容器复现构建环境。C-SKY 工具链不随仓库分发，需挂载。

## 1. 准备工具链

将官方 `csky-elfabiv2` 工具链解压到宿主机某目录，例如 `~/yoc_sdk/csky_toolchain`，确认存在：

```bash
ls ~/yoc_sdk/csky_toolchain/bin/csky-elfabiv2-gcc
```

## 2. 构建镜像

```bash
bash docker/build.sh          # 优先用 buildx 构建 linux/amd64 镜像
```

若本机没有 buildx 插件，脚本会直接报错（经典构建器会忽略 `--platform`，在 Apple Silicon 上
构建出 arm64 镜像，容器内 x86_64 工具链无法运行）。安装方法见仓库根 README「Docker 与加速构建」。
`DOCKER_PLATFORM=` / `IMAGE=` 可覆盖默认值。

## 3. 运行

```bash
docker run --rm -it \
  -v "$PWD":/work \
  -v "$HOME/yoc_workspace":/yoc_workspace \
  -v "$HOME/yoc_sdk/csky_toolchain":/opt/csky_toolchain \
  --device=/dev/ttyUSB0 \
  phy6220-yoc
```

或使用封装脚本（自动带上上述挂载）：

```bash
bash docker/run.sh /dev/ttyUSB0
```

一次性完成「编译 + 打包」（容器内默认 `JOBS=4`，比逐条 SSH wrapper 快）：

```bash
bash docker/build_solution.sh            # 默认 helloworld
bash docker/build_solution.sh myapp      # 产出 yoc_new.bin
```

容器内：

```bash
bash scripts/setup_env.sh          # 建工作区 + 打补丁（会自动检测到 /opt/csky_toolchain）
bash scripts/check_env.sh          # 自检
bash scripts/build.sh
bash scripts/make_prim_from_elf.sh
cd tools/flasher && python3 flash_new_prim.py
```

> Linux 直接跑工具链，无需 Colima/wrapper；`setup_env.sh` 会自动识别。
> 串口设备按实际替换（macOS 为 `/dev/cu.usbserial-*`，需 `--device` 或 `-v /dev:/dev`）。
> 路径都可通过仓库根 `.env`（参考 `.env.example`）覆盖。