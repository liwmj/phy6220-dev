# 量产工具链 README

> PHY6220 量产烧录工具链配置指南
> 本工具链作为开源工具，不硬编码任何项目路径，全部通过环境变量配置。

## 1. 环境变量

### 核心变量（必设）

| 变量 | 说明 | 示例 | 默认值 |
|------|------|------|--------|
| `SERIAL_PORT` | USB 串口设备路径 | `/dev/cu.usbserial-BG03H6FY` | 自动检测（仅一个串口时） |
| `SOLUTION` | YoC solution 名（= package.yaml 的 name） | `device_gb_t7_70x00` | `helloworld` |

### 路径变量（按需设置）

| 变量 | 说明 | 默认值 | 用途 |
|------|------|--------|------|
| `YOC_WORKSPACE` | YoC 工作区路径 | `~/yoc_workspace` | 定位 solution 的 boot/prim 产物 |
| `PROJECTS_ROOT` | 设备仓库根目录 | 无 | MAC 注册表路径解析（备用方案） |
| `MAC_REGISTRY_DIR` | MAC 注册表目录 | 自动解析 | 直接指定注册表位置（最高优先级） |

### 烧录变量（按需设置）

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `BOARD_SN` | 设备序列号（方案 A 派生 MAC） | 从串口设备名提取 |
| `BOOT_BIN` | boot 镜像路径 | `<workspace>/solutions/<solution>/generated/data/boot` |
| `PRIM_BIN` | prim 镜像路径 | `<workspace>/solutions/<solution>/yoc_new.bin` |

### 串口配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `SERIAL_BAUD` | 串口波特率 | `115200` |

> 也可在仓库根 `.env` 文件中配置（gitignore，不入库）。

## 2. 目录结构

### 工具链目录（phy6220-dev/tools/flasher/）

```
phy6220-dev/tools/flasher/
├── flash_new_prim.py      # 主烧录脚本（7 阶段产线日志）
├── production_check.py     # 量产自检（5 项自动校验）
├── mac_manager.py          # MAC 地址管理（分配/查询/查重）
├── write_fcds.py           # 写指定 MAC 到 FCDS
├── check_fcds.py           # 读 FCDS 确认校准状态
├── check_new_board.py      # 新板首检
├── check_flash.py          # 分区完整性检查
├── quick_check.py          # APP 运行快速确认
├── recover.py              # bomtb/boot 恢复
├── fcds_transfer.py        # FCDS 跨板备份/恢复
├── enter_download.py       # 进入下载模式（软/硬入口）
├── reset_and_listen.py     # DTR 复位+监听
├── uart_listen.py          # 交互式串口终端
├── fcds_guard.py           # FCDS 擦除保护（被各脚本 import）
├── config.py               # 共享配置（串口解析）
├── phy6220_flash.py        # 底层协议库
└── README.md               # 本文件
```

### 设备仓库目录（每类产品一个）

```
device-gb-T7-70X00/
├── firmware/                    # 固件 + MAC 注册表（按仓库隔离）
│   ├── latest/                  # 最新版本（编译后自动覆盖）
│   │   ├── merged/              # 合并固件
│   │   │   └── T7-70X00-merged.bin
│   │   └── split/               # 分包固件
│   │       ├── T7-70X00-boot.img
│   │       └── T7-70X00-prim.bin
│   ├── production/              # 量产版本（打 tag 时拷入）
│   │   ├── merged/
│   │   │   └── T7-70X00-merged-v1.0.0.bin
│   │   └── split/
│   │       ├── T7-70X00-boot-v1.0.0.img
│   │       └── T7-70X00-prim-v1.0.0.bin
│   ├── mac_registry.csv         # MAC 注册表（每仓库独立）
│   ├── oui.txt                  # OUI 配置（购买后创建，切换方案 B）
│   └── README.md
├── tools/
│   ├── build_model.sh           # 编译（自动拷贝固件到 latest）
│   ├── copy_firmware.sh         # 固件拷贝脚本
│   └── release.sh               # 量产发布（拷 production + 打 tag）
└── VERSION                      # 版本号
```

### 各平台固件命名对照表

固件文件名统一格式：`<项目前缀>-<类型>[-v<版本>].<扩展名>`

| 平台 | 合并固件 | 分包：启动引导 | 分包：业务固件 | 分包：分区表 | 术语说明 |
|------|---------|--------------|--------------|------------|---------|
| PHY6220 (YoC) | `T7-70X00-merged.bin` | `T7-70X00-boot.img` | `T7-70X00-prim.bin` | — | prim = primary image（YoC 术语），即业务固件 |
| ESP32-C2 (ESP-IDF) | `T7-21X00-factory.bin` | `T7-21X00-bootloader.bin` | `T7-21X00-ota_0.bin` | `T7-21X00-partition-table.bin` | ota_0 = OTA 分区 0（ESP-IDF 术语），即业务固件 |

> `prim` 和 `ota_0` 分别是 YoC 和 ESP-IDF 构建系统的原生产物名，保持一致不易混淆。
> 量产版本文件名追加版本号后缀：`T7-70X00-prim-v1.0.0.bin`

## 3. MAC 注册表路径解析

`mac_manager.py` 和 `production_check.py` 自动定位各设备仓库的 `firmware/` 目录，**零硬编码路径**：

| 优先级 | 来源 | 说明 |
|--------|------|------|
| 1 | `MAC_REGISTRY_DIR` | 显式指定目录 |
| 2 | yoc_workspace VERSION 软链 | `SOLUTION` → workspace → VERSION 软链 → 真实仓库 → `firmware/` |
| 3 | `PROJECTS_ROOT` + SOLUTION 名 | 拼接出仓库路径（如 `/src/device-gb-T7-70X00/firmware/`） |
| 4 | 脚本所在目录 | 回退（无 SOLUTION 时） |

### SOLUTION 名 → 仓库名转换规则

```
device_gb_t7_70x00  →  device-gb-T7-70X00
device-gb-T7-71X00  →  device-gb-T7-71X00（已正确格式，不变）
```

## 4. MAC 地址分配方案

### 方案自动切换

```
存在 oui.txt？  ──否──→ 方案 A（自生成，C8:A0:01 前缀）
                ──是──→ 方案 B（购买 OUI，递增分配）
```

| 方案 | 触发条件 | MAC 前缀 | 分配方式 |
|------|---------|---------|---------|
| A | `oui.txt` 不存在 | `C8:A0:01` | SN → MD5 → 取前 3 字节 |
| B | `oui.txt` 存在 | 文件内容（如 `ACDE48`） | 从 `00:00:01` 递增 |

### 切换到方案 B（购买 OUI 后）

```bash
# 在对应设备仓库的 firmware/ 下创建 oui.txt
SOLUTION=device_gb_t7_70x00 python3 mac_manager.py set-oui ACDE48
```

## 5. 快速上手

### 首次配置

```bash
# 1. 配置串口和 solution（可写入 .env 或命令行指定）
export SERIAL_PORT=/dev/cu.usbserial-BG03H6FY
export SOLUTION=device_gb_t7_70x00

# 2. 确认路径解析正确
python3 mac_manager.py show-oui
# 应显示：数据目录: <仓库>/firmware/

# 3. 确认固件文件就绪
ls ~/yoc_workspace/solutions/$SOLUTION/yoc_new.bin
```

### 日常开发烧录

```bash
cd phy6220-dev/tools/flasher

# 一键烧录（编译→prim→烧录→FCDS→回APP，全程日志）
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py 20
```

### 量产烧录（单板）

```bash
# 方案 A：自生成 MAC（开发/小批量）
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py --force hard 6

# 方案 B：指定 MAC（正式量产）
python3 flash_new_prim.py --force hard 6          # 烧固件（FCDS 留空）
python3 write_fcds.py AC:DE:48:00:00:01 --yes     # 写 MAC
```

### 量产自检（逐板）

```bash
# 方案 A
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 production_check.py --sn BG03H6FY

# 方案 B
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 production_check.py --board-no 0001
```

### MAC 管理

```bash
# 分配
python3 mac_manager.py allocate --sn BG03H6FY          # 方案 A
python3 mac_manager.py allocate --board-no 0001         # 方案 B

# 查询
python3 mac_manager.py lookup --sn BG03H6FY
python3 mac_manager.py list

# 查重
python3 mac_manager.py check --mac C8A001D9A596
```

## 6. 日志格式

### flash_new_prim.py（7 阶段）

```
[STAGE 1/7] 文件检查 ...... [OK] boot_size=32052 prim_size=150528 elapsed=0.00s
[STAGE 2/7] 打开串口 ...... [OK] port=/dev/cu.usbserial-BG03H6FY elapsed=0.01s
[STAGE 3/7] 进入下载模式 ...... [OK] mode=soft elapsed=3.25s
[STAGE 4/7] 芯片握手 ...... [OK] flash_size=0x80000 elapsed=0.15s
[STAGE 5/7] 烧录 boot+prim ...... [OK] prim_verify=0x... fcds_state=0x... elapsed=2.1s
[STAGE 6/7] FCDS 处理 ...... [OK] action=auto_write mac=C8:A0:01:D9:A5:96 sn=BG03H6FY elapsed=1.2s
[STAGE 7/7] 回 APP ...... [OK] app_running=True first_line=### T7-70X00 ### elapsed=6.3s
```

### production_check.py（5 项校验）

```
[CHECK 1/5] FCDS 校验 ...... [PASS] mac=C8:A0:01:D9:A5:96
[CHECK 2/5] MAC 唯一性 ...... [PASS] 新登记: mac=... scheme=A
[CHECK 3/5] bomtb 完整性 ...... [PASS] bomtb[0]=0x00000001
[CHECK 4/5] APP 运行 ...... [PASS] bytes=287 first_line=### T7-70X00 ###
[CHECK 5/5] 固件版本 ...... [PASS] expected=1.0.0
```

### mac_manager.py（结构化日志）

```
[mac_manager][path] VERSION 软链解析 link=... real_repo=...
[mac_manager][path] 命中候选目录 dir=...
[mac_manager][oui] 使用默认 OUI oui=C8:A0:01 source=auto
[mac_manager][derive] SN → MAC sn=BG03H6FY md5=d9a5965f mac=C8:A0:01:D9:A5:96 method=MD5[:3]
[mac_manager][registry] 注册表已保存 file=... records=1
[mac_manager][allocate] 方案 A 分配完成 mac=C8:A0:01:D9:A5:96 sn=BG03H6FY
```

> 所有日志可用 `grep` 过滤：`grep '\[STAGE'`、`grep '\[CHECK'`、`grep '\[mac_manager\]'`

## 7. .env 配置示例

在 `phy6220-dev/` 根目录创建 `.env`（已 gitignore）：

```bash
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY
SOLUTION=device_gb_t7_70x00
# YOC_WORKSPACE=~/yoc_workspace
# PROJECTS_ROOT=/path/to/projects
# MAC_REGISTRY_DIR=/path/to/registry
```

设置后无需每次在命令行传环境变量。

## 8. 相关文档

| 文档 | 内容 |
|------|------|
| [docs/production.md](../../docs/production.md) | 量产手册（分区/FCDS/MAC/产线流程/排障） |
| [docs/flasher_tools.md](../../docs/flasher_tools.md) | 烧录脚本详解（软/硬入口/日志格式） |
| [docs/setup_guide.md](../../docs/setup_guide.md) | 环境搭建/编译/已知问题 |
