# PHY6220 YoC Devkit

一套面向 **PHY6220（C-SKY CK802 BLE SoC）** 的 macOS / Linux 开发、构建、烧录与量产工具箱。
仓库只包含**自研工具与文档**；官方 YoC SDK、板级包、C-SKY 工具链通过脚本安装，不随仓库分发。

## 特性

- **一键环境**：`scripts/setup_env.sh`（macOS 走 Colima+Rosetta，Linux 用原生工具链）+ `scripts/apply_yoc_patches.sh`（给官方 board 打最小补丁）。
- **一键构建**：`scripts/build_helloworld.sh` / `scripts/make_prim_from_elf.sh` 生成可烧 `yoc_new.bin`。
- **全自动烧录**：`tools/flasher/flash_new_prim.py`
  - 软入口：APP 内 `AT+REBOOT` + `TM` 高，**不接 DTR 也能烧**；
  - 硬兜底：DTR 脉冲复位；
  - 支持 `--force soft|hard`，全程带耗时/状态日志。
- **量产工具**：FCDS/MAC 写入（`write_fcds.py`）、擦除保护（`fcds_guard.py`）、分区检查与恢复（`check_flash.py` / `recover.py`）。
- **新建工程脚手架**：`scripts/new_project.sh <name>`。

## 目录结构

```
phy6220-dev/
├── scripts/          # 环境/构建/补丁/脚手架
├── tools/flasher/    # 烧录、量产、串口工具（自研）
├── overlay/          # 对官方 board 的最小补丁（board_uart.c / gcc_csky.ld）
├── templates/        # 新建 solution 的模板
├── docker/           # 可复现的 Linux 构建镜像
├── firmware/         # 裸机示例（hello_world）
├── docs/             # 文档
└── NOTICE            # 第三方来源说明
```

> **本仓库不包含**：官方 C-SKY 工具链（默认 `~/yoc_sdk/csky_toolchain`）、`~/csky_wrapper`（setup 生成）、`sdk/`、`board/`（官方副本）、`docs/*.pdf`、`tools/flasher/archive/`（bring-up 诊断留档）。官方部分通过 `setup_env.sh` / `apply_yoc_patches.sh` 安装到 `~/yoc_workspace` 等位置。

## 环境要求

- **macOS（Apple Silicon）**：Colima + Rosetta 2 运行 x86_64 Linux 工具链（脚本会配置）。
- **Linux x86_64**：可直接用 C-SKY 工具链（或使用 `docker/`）。
- Python 3.11、`yoctools==2.1.11`、`SCons==3.1.2`（setup 自动安装）。
- USB-TTL 接线：`DTR→RST`，`RTS→TM`（TM 内部弱下拉，悬空跑 APP）。

## 快速开始

```bash
git clone https://github.com/liwmj/phy6220-dev.git
cd phy6220-dev

# 0) 个性化配置（可选）：复制 .env 改串口/路径；不复制则用默认值
cp .env.example .env

# 1) 搭建官方环境（安装 SDK / 工具链包装 / Python 依赖）
bash scripts/setup_env.sh
bash scripts/check_env.sh                # 自检：打印解析后的配置 + 依赖检查

# 2) 给官方 board 打补丁（UART 注册 + CliRegion）
bash scripts/apply_yoc_patches.sh

# 3) 构建示例固件
bash scripts/build_helloworld.sh          # scons --board=phy6220_evb -j1 -> yoc.elf
bash scripts/make_prim_from_elf.sh        # objcopy -> yoc_new.bin

# 4) 烧录（自动进/出下载模式；串口可用 SERIAL_PORT 覆盖）
cd tools/flasher
SERIAL_PORT=/dev/cu.usbserial-XXXX python3 flash_new_prim.py
```

> 所有路径/串口只有一个来源：`scripts/env.sh`。优先级 **已导出环境变量 > 仓库根 `.env` > 默认值**。
> 变量清单见 `.env.example`：`YOC_SDK_HOME`、`CSKY_TOOLCHAIN_DIR`、`YOC_WORKSPACE`、`YOC_VENV`、`SERIAL_PORT`、`SERIAL_BAUD`、`JOBS`。

### Docker（可选，Linux 可复现）

```bash
docker build -t phy6220-yoc -f docker/Dockerfile .
docker run --rm -it -v "$PWD":/work -v "$HOME/yoc_workspace":/yoc_workspace \
  --device=/dev/ttyUSB0 phy6220-yoc
```
工具链体积/授权原因不打进镜像，需挂载或 COPY 到 `/opt/csky_toolchain`（见 `docker/README.md`）。

## 新建工程

```bash
bash scripts/new_project.sh myapp
# 生成 ~/yoc_workspace/solutions/myapp，然后：
cd ~/yoc_workspace/solutions/myapp && scons --board=phy6220_evb -j1
```

## 烧录机制（简要）

`enter_download.py` 进入下载模式：
1. 软入口：`RTS=False(TM 高)` + APP 内 `AT+REBOOT` 软复位 → ROM 采样到 TM 高 → `cmd>>:`（可多轮重试，无需 DTR）。
2. 硬兜底：软入口全失败 → `RTS=False` + DTR 脉冲复位。
3. `--force soft` 只走软入口；`--force hard` 直接硬复位。

`return_to_app`：bootloader `reset ` 命令回 APP，失败再 DTR 兜底。

## 工程量产

见 [docs/production.md](docs/production.md)：FCDS 结构、MAC 字节序、写入/校验、bomtb、单板量产流程与自检清单。

## 环境体检与自愈

编译/烧录前跑一次，或换机器、升级 SDK 后跑：

```bash
bash scripts/doctor.sh              # 逐项检查：wrapper / 工具链可执行 / venv / yoctools patch / board 补丁 / Colima
bash scripts/doctor.sh --dry-run    # 只报告不修复
```

自动修复范围：重建 `~/csky_wrapper`、重打 yoctools macOS patch、重装 Python 依赖、重新覆盖 `overlay/` board 补丁。工具链缺失与 Colima 未启动只给修复命令，不擅自下载/启动。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/setup_guide.md](docs/setup_guide.md) | 环境、编译、烧录、建工程、已知问题 |
| [docs/architecture.md](docs/architecture.md) | 官方 vs 私有分离、升级影响 |
| [docs/flasher_tools.md](docs/flasher_tools.md) | 烧录脚本作用、软/硬入口、日志格式 |
| [docs/production.md](docs/production.md) | 量产准备（FCDS/MAC/bomtb） |

## License

主体代码 Apache License 2.0，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
`tools/flasher/phy6220_flash.py` 派生自 pvvx 的 `rdwr_phy62x2.py`；官方 SDK/工具链版权归各自所有者。

## 免责声明

固件烧录/擦写有变砖风险，FCDS 为出厂校准区请勿随意擦除。请自行备份并谨慎操作。