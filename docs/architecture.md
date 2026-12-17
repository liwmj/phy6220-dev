# PHY6220 开发环境：官方 vs 私有 分离说明

## 设计原则

1. **官方内容不修改**：YoC SDK、CSKY 工具链等官方文件保持原样
2. **私有内容自包含**：所有自定义工具、脚本、固件都在 `phy6220-dev/` 内
3. **patch 不改源码**：需要修改官方行为时，用 patch 脚本处理（可重放）
4. **一键搭建**：`scripts/setup_env.sh` 自动完成所有环境配置
5. **唯一配置源**：路径/串口只从 `scripts/env.sh` 解析，脚本内不写死任何用户路径

## 配置体系：一个入口，三层优先级

所有脚本（build / make_prim / setup / patches / new_project）与 flasher 都从同一处取配置：

```
优先级：已导出的环境变量  >  仓库根 .env  >  env.sh 内置默认值
```

| 变量 | 默认值 | 作用 |
|------|--------|------|
| `YOC_SDK_HOME` | `~/yoc_sdk` | 官方资产根目录 |
| `CSKY_TOOLCHAIN_DIR` | `$YOC_SDK_HOME/csky_toolchain` | 工具链位置（Linux 直接用，macOS 由 wrapper 转发） |
| `YOC_WORKSPACE` | `~/yoc_workspace` | YoC SDK / board / solutions |
| `YOC_VENV` | `~/yoc_venv` | Python + yoctools + SCons |
| `SERIAL_PORT` | `/dev/cu.usbserial-BG03H6FY` | flasher 串口（`tools/flasher/config.py` 读取） |
| `SERIAL_BAUD` | `115200` | 串口波特率 |
| `JOBS` | `1` | scons 并发数（-j1 防止 Colima SSH 崩溃） |

落地方式：

- `cp .env.example .env` 做本机个性化（`.env` 已 gitignore）；团队/CI 用环境变量覆盖，不改文件。
- `bash scripts/check_env.sh` 打印最终生效值并逐项检查依赖，排障先跑它。
- 临时换板/换工具链：`SERIAL_PORT=... bash ...` 或 `CSKY_TOOLCHAIN_DIR=... bash ...`，即用即弃。
- Docker：镜像内 `/opt/csky_toolchain/bin` 已在 PATH，变量名不变，只是由容器环境提供值（`-e SERIAL_PORT=... -e YOC_WORKSPACE=...`）。同一套脚本在 macOS / Linux / Docker 下通用。

## 目录布局

### 官方环境（不修改，标准安装）

```
~/yoc_sdk/                     # 官方资产根目录（YOC_SDK_HOME）
└── csky_toolchain/            # C-SKY 工具链（x86_64 Linux 二进制）

~/csky_wrapper/                # macOS 专用：工具链 wrapper（setup 生成，无硬编码路径）

~/yoc_workspace/               # YoC SDK 工作空间（yoc install 安装）
├── components/                # 公共组件（aos, rhino, ble_host 等）
├── boards/phy6220_evb/        # 板级支持包
│   ├── bootimgs/              # 预编译 boot 固件 + bomtb
│   ├── configs/               # 链接脚本、分区表、product 工具、密钥
│   ├── include/               # board.h, pin.h
│   └── src/                   # 板级驱动源码
└── solutions/helloworld/      # YoC helloworld 示例工程

~/yoc_venv/                    # Python 虚拟环境
└── lib/python3.11/site-packages/yoctools/  # YoC 构建工具（pip install）

~/.colima/                     # Colima VM 配置
└── colima_ssh_config          # SSH 配置（自动生成）
```

### 私有环境（phy6220-dev/，我们维护）

```
phy6220-dev/
├── scripts/
│   ├── env.sh                 # ★唯一配置源（环境变量 > .env > 默认值）
│   ├── setup_env.sh           # 一键搭建官方环境 + 私有工具
│   ├── check_env.sh           # 自检：打印配置 + 依赖检查
│   ├── doctor.sh              # 体检 + 自动修复（wrapper/patch/依赖）
│   ├── gen_csky_wrapper.sh    # 生成 macOS 工具链 wrapper（setup/doctor 共用）
│   ├── install_toolchain.sh   # 缺失时自动下载官方工具链（setup/doctor 共用）
│   ├── apply_yoc_patches.sh   # overlay/ 覆盖官方 board 补丁（幂等）
│   ├── new_project.sh         # 从 templates/ 生成新 solution
│   └── patch_yoctools.py      # yoctools macOS 兼容性 patch
├── overlay/                   # 官方 board 的最小补丁（uart 注册 + CliRegion KEEP）
├── templates/solution/        # 新工程脚手架（SConstruct/package.yaml/app/...）
├── docker/                    # Linux x86_64 可复现构建（Dockerfile + build/run）
├── .env.example               # 配置模板（复制为 .env 生效）
├── tools/
│   └── flasher/
│       ├── phy6220_flash.py   # Flash 烧录底层库（基于 pvvx 开源，适配 PHY6220）
│       ├── config.py          # 串口配置（SERIAL_PORT / SERIAL_BAUD）
│       ├── enter_download.py  # 进下载：软入口(AT+REBOOT)/硬入口(DTR)，含重试与兜底
│       ├── flash_new_prim.py  # ★主烧录脚本：boot+prim 烧录、回 APP、全程日志
│       ├── write_boot.py      # 只烧 boot 扇区（0x9000）
│       ├── recover.py         # 断电恢复与分区修复（check/bomtb/boot/all/erase）
│       ├── check_flash.py     # flash 关键分区检查
│       ├── write_fcds.py      # 量产：写 MAC + FCDS 校准
│       ├── check_fcds.py      # 读/校验 FCDS
│       ├── fcds_guard.py      # 擦除前 FCDS 保护（被各烧录脚本 import）
│       ├── fcds_transfer.py   # FCDS 跨板备份/恢复（调试用）
│       ├── reset_and_listen.py# DTR 脉冲复位 + 监听
│       ├── uart_listen.py     # 交互式串口终端
│       ├── check_new_board.py # 新板 FCDS/bomtb 状态检查
│       ├── bin2hex.py         # bin→hex 转换
│       ├── quick_check.py     # 快速验证串口输出
│       └── archive/           # 一次性诊断脚本（bring-up 期留档，不参与日常流程）
├── firmware/
│   ├── hello_world.S          # Hello World 裸机固件（已验证）
│   ├── hello_world.ld         # 链接脚本
│   └── boot_trace.S           # boot 初始化追踪固件
├── board/                     # 板级支持包副本（只读参考，权威源在 ~/yoc_workspace）
├── sdk/                       # 芯片 SDK 副本（只读参考，权威源在 ~/yoc_workspace）
├── docs/
│   ├── setup_guide.md         # 完整搭建指南（15 章节）
│   ├── architecture.md        # 本文件：官方 vs 私有分离说明
│   └── PHY6220_BLE_SoC_Datasheet.pdf
└── README.md
```

## phy6220_flash.py 的来源与修改

原版 `rdwr_phy62x2.py` 由开源社区开发者 **pvvx** 创建，针对 PHY6222（ARM 架构）。
我们基于此文件做了 5 处修改以适配 PHY6220（C-SKY 架构），并重命名为 `phy6220_flash.py`。

| 修改 | 原因 | 位置 |
|------|------|------|
| 复位序列改为 DTR/RTS 属性 | macOS pyserial 兼容 | `Connect()` |
| ParseHexFile Type 05 不终止 | 支持 start linear address | `ParseHexFile()` |
| ExpFlashSize 用 flash_size | patch_addr_flash=0 时 size=0 | `ExpFlashSize()` |
| 新增 `--raw` 参数 | 跳过 HexfHeader（YoC 格式） | 命令行 + `wh` |
| flash offset 计算 | 支持 0x11000000 基地址 | `wh` |

## patch_yoctools.py 的作用

yoctools 的 `builder.py` 默认用 `ARFLAGS='-rc'`，在 macOS 上会导致 CSKY 的 .a 归档文件损坏。
patch 脚本自动修复：
- `ARFLAGS` 从 `-rc` 改为 `-rcs`（让 CSKY ar 自己创建符号表）
- `RANLIB` 设为空（禁用 macOS ranlib）

**不修改 yoctools 源码仓库**，只 patch 已安装的 pip 包。每次重装 yoctools 后重新运行：
```bash
python3 scripts/patch_yoctools.py
```

## 环境搭建流程

### 一键搭建

```bash
cd phy6220-dev
bash scripts/setup_env.sh
```

脚本自动完成：
1. 启动 Colima VM（x86_64 + Rosetta 2）
2. 创建 Python 虚拟环境 + 安装 yoctools
3. Patch yoctools（macOS 兼容性）
4. 初始化 YoC SDK 工作空间（`~/yoc_workspace`）
5. 验证 CSKY 工具链
6. 检查串口设备

### 手动搭建（分步）

详见 [setup_guide.md](setup_guide.md) 第 2-4 节。

## 日常使用

### 编译业务固件（YoC / helloworld）

```bash
bash phy6220-dev/scripts/build.sh                   # 内部：source venv + scons --board=phy6220_evb -j1
bash phy6220-dev/scripts/make_prim_from_elf.sh      # 内部：objcopy yoc.elf -> yoc_new.bin
```

### 烧录（boot + prim，自动进/出下载）

```bash
cd phy6220-dev/tools/flasher
python3 flash_new_prim.py            # 默认先软入口(AT+REBOOT)后硬兜底(DTR)
python3 flash_new_prim.py --force hard   # 强制 DTR 硬复位进下载
```

### 裸机最小固件（可选，直接烧 0x9000）

```bash
python3 phy6220-dev/tools/flasher/write_boot.py phy6220-dev/firmware/hello_world.bin
```

### 查看输出

```bash
python3 phy6220-dev/tools/flasher/uart_listen.py
```

### 断电恢复

```bash
python3 phy6220-dev/tools/flasher/recover.py check   # 检查状态
python3 phy6220-dev/tools/flasher/recover.py all     # 一键恢复
```

## 升级官方 SDK 时的影响

当平头哥发布新版 YoC SDK 时：

| 操作 | 影响 | 需要做什么 |
|------|------|-----------|
| `yoc install` 更新组件 | 官方组件更新 | 无需修改私有工具 |
| yoctools 版本更新 | patch 可能失效 | 重新运行 `patch_yoctools.py` |
| boot 固件更新 | 可能修复 spif_config bug | 测试是否还需要 patch |
| CSKY 工具链更新 | wrapper 可能需要调整 | 检查 SSH 配置 |

私有工具（flasher、firmware、scripts）不受官方升级影响，除非芯片硬件寄存器地址变化。
