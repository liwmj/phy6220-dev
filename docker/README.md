# Docker 构建环境

在 Linux / macOS（Docker Desktop）上用容器复现构建环境。C-SKY 工具链不随仓库分发，需挂载。

## 1. 准备工具链

将官方 `csky-elfabiv2` 工具链解压到宿主机某目录，例如 `~/yoc_sdk/csky_toolchain`，确认存在：

```bash
ls ~/yoc_sdk/csky_toolchain/bin/csky-elfabiv2-gcc
```

## 2. 构建镜像

```bash
docker build -t phy6220-yoc -f docker/Dockerfile .
```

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

容器内：

```bash
bash scripts/setup_env.sh          # 建工作区 + 打补丁（会自动检测到 /opt/csky_toolchain）
bash scripts/check_env.sh          # 自检
bash scripts/build_helloworld.sh
bash scripts/make_prim_from_elf.sh
cd tools/flasher && python3 flash_new_prim.py
```

> Linux 直接跑工具链，无需 Colima/wrapper；`setup_env.sh` 会自动识别。
> 串口设备按实际替换（macOS 为 `/dev/cu.usbserial-*`，需 `--device` 或 `-v /dev:/dev`）。
> 路径都可通过仓库根 `.env`（参考 `.env.example`）覆盖。