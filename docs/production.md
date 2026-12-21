# PHY6220 量产手册

> 本手册覆盖 Flash 分区布局、MAC 地址分配（自生成 / 购买 OUI）、量产烧录流程、批量产线操作、校验与排障。
> 所有操作在 macOS 上原生完成，不依赖 Windows PhyPlusKit。

## 1. Flash 分区布局（512KB，基地址 0x11000000）

```
0x00000 ┌──────────────┐ 0x2000
        │  保留          │
0x02000 ├──────────────┤ 0x2000
        │  bomtb        │  Boot 内存表（ROM 启动读取，含 boot 加载地址/大小）
0x04000 ├──────────────┤ 0x1000  ← 每设备唯一，禁止误擦
        │  FCDS         │  出厂校准数据（MAC / 频偏 / 时钟）
0x05000 ├──────────────┤ 0x2000
        │  imtb         │  镜像表
0x09000 ├──────────────┤ 0x8000
        │  boot         │  Boot 固件（所有设备相同）
0x11000 ├──────────────┤ 0x34000
        │  prim         │  应用固件（所有设备相同）
0x45000 ├──────────────┤ 0x36000
        │  misc         │  OTA / 杂项
0x7B000 ├──────────────┤ 0x1000
        │  kp           │  密钥分区
0x7C000 ├──────────────┤ 0x4000
        │  kv           │  键值存储（NVS）
0x80000 └──────────────┘
```

**固件 vs 校准数据分离**：

| 区域 | 内容 | 跨设备是否相同 |
|------|------|---------------|
| boot@0x9000 + prim@0x11000 | 固件代码 | **相同**（同一份合并固件） |
| FCDS@0x4000 | MAC + 频偏 | **每设备唯一** |
| bomtb@0x2000 | Boot 内存表 | 相同（板级配置） |

> 合并固件（`yoc_new.bin`）中 0x4000 区域全是 `0xFF`（空），**不含 FCDS**。
> `fcds_guard.py` 会在任何擦除前检查是否与 FCDS(0x4000-0x4FFF) 重叠，防止脚本误擦。

## 2. FCDS 结构（0x4000，4KB）

对应 SDK `dut_test.c` 的 `dut_factory_data_t`：

| 偏移 | 大小 | 内容 | 说明 |
|------|------|------|------|
| 0x00 | 6 | mac[6] | BLE MAC（字节序重排后存储） |
| 0x06 | 2 | reserved | 对齐填充，0xFF |
| 0x08 | 4 | freqoff | 频率偏移校准值；0xFFFFFFFF = 用代码默认值 |
| 0x0C | 2588 | 未使用 | 全 0xFF |

MAC 字节序重排（`dut_hal_mac_store` 逻辑）：
```
BLE MAC:     MAC[0] MAC[1] MAC[2] MAC[3] MAC[4] MAC[5]
Flash 存储:  MAC[2] MAC[3] MAC[4] MAC[5] MAC[0] MAC[1]
```

## 3. MAC 地址分配

### 方案自动切换逻辑

系统**自动判断**使用哪种 MAC 分配方案，无需手动切换：

```
存在 oui.txt？  ──否──→ 方案 A（自生成，C8:A0:01 前缀）
                ──是──→ 方案 B（购买 OUI，从文件读取前缀，递增分配）
```

| 方案 | 触发条件 | MAC 前缀 | 分配方式 | 已分配地址管理 |
|------|---------|---------|---------|-------------|
| A（自生成） | `oui.txt` 不存在 | `C8:A0:01`（SDK 默认） | SN → MD5 → 派生 | `mac_registry.csv` 记录 SN→MAC 对应 |
| B（购买 OUI） | `oui.txt` 存在 | 文件内容（如 `ACDE48`） | 从 `00:00:01` 递增 | `mac_registry.csv` 记录板号→MAC 对应 |

**切换方法**：
```bash
# 切换到方案 B（购买了 OUI 后执行一次）
python3 mac_manager.py set-oui ACDE48

# 查看当前方案和数据目录
python3 mac_manager.py show-oui

# 回到方案 A（删除 oui.txt）
rm <设备仓库>/firmware/oui.txt
```

### 注册表路径解析（开源通用，零硬编码）

`mac_registry.csv` 和 `oui.txt` 按**产品仓库隔离**，每类产品一份。
路径解析优先级（不硬编码任何项目路径）：

| 优先级 | 来源 | 说明 |
|--------|------|------|
| 1 | `MAC_REGISTRY_DIR` 环境变量 | 产线脚本可显式指定 |
| 2 | yoc_workspace 内 VERSION 软链解析 | `SOLUTION` → workspace → VERSION 软链 → 真实仓库 → `firmware/` |
| 3 | `PROJECTS_ROOT` 环境变量 + SOLUTION 名 | 如 `PROJECTS_ROOT=/src SOLUTION=device_gb_t7_70x00` → `/src/device-gb-T7-70X00/firmware/` |
| 4 | 脚本所在目录 | 兼容旧用法（无 SOLUTION 时回退） |

> **作为开源工具，phy6220-dev 不硬编码任何项目路径。**
> 用户通过 `SOLUTION` + `YOC_WORKSPACE`（或 `PROJECTS_ROOT`）环境变量配置。

### MAC 注册表（mac_registry.csv）

所有已分配的 MAC 地址记录在 `tools/flasher/mac_registry.csv`，防止重复分配：

```csv
mac,sn,board_no,scheme,date
C8:A0:01:D9:A5:96,BG03H6FY,,A,2026-12-21 12:21
AC:DE:48:00:00:01,,0001,B,2026-12-21 12:30
```

**注册表操作**：
```bash
cd phy6220-dev/tools/flasher

# 分配 MAC（方案 A：从 SN 派生并登记）
python3 mac_manager.py allocate --sn BG03H6FY

# 分配 MAC（方案 B：递增分配并登记）
python3 mac_manager.py allocate --board-no 0001
python3 mac_manager.py allocate --sn BG03H6FY --board-no 0001  # 同时记录 SN 和板号

# 查询已分配
python3 mac_manager.py lookup --sn BG03H6FY
python3 mac_manager.py lookup --board-no 0001

# 检查 MAC 是否已登记
python3 mac_manager.py check --mac C8A001D9A596

# 列出所有已分配
python3 mac_manager.py list
```

> `production_check.py` 自检时会自动把读回的 MAC 登记到注册表。

### 方案 A：自生成 MAC（默认，零成本）

`flash_new_prim.py` 烧录固件后自动检测 FCDS 是否为空，空则自动写入 MAC。
MAC 从 USB 转串口芯片的**序列号派生**：

```
SN (如 "BG03H6FY") → MD5 hash → 取前 3 字节 → 拼 C8:A0:01:xx:xx:xx
```

- **OUI 前缀**：`C8:A0:01`（PHY6220 SDK 默认前缀，属于 locally administered 范围）
- **唯一性保证**：不同 USB 串口芯片的 SN 不同 → MD5 不同 → MAC 不同
- **可重现**：同一块板（同一 SN）每次重新烧录都会派生出相同 MAC
- **无需人工干预**：插板 → `flash_new_prim.py` → 自动完成

适用场景：小批量、内部测试、无 IEEE OUI 授权的产品。

```bash
cd phy6220-dev/tools/flasher

# 默认从串口 SN 派生（零操作）
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py 20

# 手动指定 SN（换板不换线时，用 SN 区分不同板）
BOARD_SN=MY_BOARD_001 python3 flash_new_prim.py
```

### 方案 B：购买 IEEE OUI 后分配（正式量产）

购买了 IEEE OUI（Organizationally Unique Identifier）后，前 3 字节是你的公司前缀，
后 3 字节按产线序号递增分配。

```bash
cd phy6220-dev/tools/flasher

# 先烧固件（FCDS 留空）
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py

# 再写入指定 MAC（你的 OUI 前缀 + 递增序号）
python3 write_fcds.py ACDE48000001        # 无冒号
python3 write_fcds.py AC:DE:48:00:00:01   # 带冒号
python3 write_fcds.py AC:DE:48:00:00:01 --yes  # 跳过确认（产线自动化）
```

**产线递增 MAC 批量写入**：

```bash
#!/bin/bash
# batch_write_mac.sh — 产线批量写 MAC
# 用法: BOARD_PORT=/dev/cu.usbserial-xxxx START_MAC=ACDE48000001 COUNT=10 ./batch_write_mac.sh
PORT="${BOARD_PORT:?请指定 BOARD_PORT}"
MAC_HEX="${START_MAC:?请指定 START_MAC}"
COUNT="${COUNT:-1}"

for i in $(seq 0 $((COUNT - 1))); do
    # MAC 后 3 字节递增
    DEC=$((16#$MAC_HEX + i))
    MAC=$(printf "%012X" $DEC)
    MAC_FMT=$(echo "$MAC" | sed 's/../&:/g; s/:$//')

    echo "=== 设备 $((i + 1))/$COUNT: $MAC_FMT ==="
    SERIAL_PORT="$PORT" python3 write_fcds.py "$MAC_FMT" --yes
    SERIAL_PORT="$PORT" python3 check_fcds.py

    echo "=== 请换板后按 Enter 继续 ==="
    read
done
echo "批量写入完成"
```

### 方案对比

| | 方案 A（自生成） | 方案 B（购买 OUI） |
|---|---|---|
| MAC 前缀 | `C8:A0:01`（SDK 默认） | 你的 IEEE OUI（如 `AC:DE:48`） |
| 唯一性 | SN 派生，同一板可重现 | 人工分配，严格递增 |
| 成本 | 零 | 需购买 OUI（~$2,000/年） |
| 合规 | locally administered，不可商用为全球唯一 | 全球唯一，IEEE 授权 |
| 操作 | 零操作（自动） | 产线逐板写 MAC |
| 适用 | 开发/小批量/内部测试 | 正式量产/商用出货 |

> **量产出货必须用方案 B**。方案 A 的 `C8:A0:01` 前缀不属于正式 OUI，仅用于开发。

## 4. 量产烧录流程

### 4.1 单板烧录（日常开发 / 小批量）

```bash
cd phy6220-dev/tools/flasher

# 一步到位：进下载 → 烧 boot+prim → 写 FCDS（空时自动）→ 回 APP → 监听确认
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py 20
```

`flash_new_prim.py` 完整流程：
1. 进入下载模式（软入口 AT+REBOOT 优先，失败 DTR 兜底）
2. 握手（ReadRevision / FlashUnlock / SetBaud）
3. 烧 boot@0x9000 + prim@0x11000（fcds_guard 保护 FCDS 不被擦）
4. 检测 FCDS@0x4000：空 → 自动写 MAC；已有 → 跳过
5. 回 APP（reset 命令，失败 DTR 兜底）
6. 监听 APP 输出确认运行

### 4.2 批量产线流程（正式量产）

```
产线工位布局：
  工位 1：首检        → check_new_board.py
  工位 2：烧固件      → flash_new_prim.py（--force hard，产线接 DTR 线）
  工位 3：写 MAC      → write_fcds.py ACDE4800xxxx --yes（方案 B）
  工位 4：校验 + 测试  → check_fcds.py + quick_check.py + ble_selftest.py
  工位 5：贴标 + 入库  → 记录 MAC 与板号对应关系
```

```bash
# 工位 1：首检
python3 check_new_board.py

# 工位 2：烧固件（产线用 --force hard 确保 DTR 可靠）
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py --force hard 6

# 工位 3：写 MAC（产线指定 MAC，递增分配）
python3 write_fcds.py AC:DE:48:00:00:01 --yes

# 工位 4：校验
python3 check_fcds.py                          # MAC 读回比对
python3 quick_check.py                         # APP 运行确认
~/yoc_venv/bin/python ble_selftest.py --timeout 10  # BLE 冒烟
```

### 4.3 固件升级（已出货设备返厂）

```bash
# 软入口升级（不接 DTR 线，靠 AT+REBOOT）
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py --force soft 20

# flash_new_prim.py 会检测 FCDS 已有数据 → 跳过，保留原有 MAC
```

## 5. FCDS 备份与恢复

### 5.1 备份（换板前导出旧板 FCDS）

```bash
python3 fcds_transfer.py backup    # 导出到 fcds_backup.bin
```

### 5.2 恢复（写入到新板）

```bash
python3 fcds_transfer.py restore fcds_backup.bin
```

> 仅用于换芯片/换板时迁移校准数据。量产正常流程用 `write_fcds.py` 写新 MAC。

## 6. 射频频偏校准（可选）

FCDS 偏移 0x08 的 `freqoff` 默认写 `0xFFFFFFFF`（用代码默认值）。
如果产品需要高精度射频校准（BLE 通信距离/灵敏度优化），需用原厂 PhyPlusKit（Windows）
或产线工装逐板实测频偏后写入：

```bash
# 写 MAC + 频偏（freqoff 为 4 字节小端 int32）
# write_fcds.py 目前只写 MAC，freqoff 保持默认
# 如需写 freqoff，用 fcds_transfer.py restore 导入完整 FCDS 镜像
```

> 日常开发不需要频偏校准。频偏对 BLE 广播/连接影响在可接受范围内。

## 7. OTA 能力

### Flash 分区已支持 OTA

board 的 `config.yaml` 已定义 OTA 相关分区和差分升级配置：

| 分区 | 地址 | 大小 | OTA 角色 |
|------|------|------|---------|
| prim | 0x11011000 | 0x34000 (208KB) | 主应用分区，标记 `update: FULL`（支持整包升级） |
| misc | 0x11045000 | 0x036000 (216KB) | OTA 临时下载区（固件下载到此分区，重启时 bootloader 写入 prim） |

FOTA 差分配置（config.yaml `diff` 段）：
- 摘要算法：SHA1
- 签名算法：AES_128_CCM
- 缓冲：RAM 18KB + Flash 4KB
- 扇区大小：4096 字节

### OTA 升级流程（国强标 IF-12）

```
手机 BLE                    设备 APP                    Bootloader
  │                           │                           │
  │── 0x6E QUERY ───────────→│ 上报当前版本               │
  │← 0x6F QUERY_RSP ─────────│                           │
  │                           │                           │
  │── 0x70 READY ───────────→│ partition_open("misc")    │
  │                           │ partition_erase(misc)     │
  │← 0x71 READY_RSP ─────────│ UpgradeReady=1            │
  │                           │                           │
  │── 0x72 START ───────────→│                           │
  │← 0x73 START_RSP ─────────│ UpgradeStatus=2(下载中)   │
  │                           │                           │
  │── 0x74 CHUNK ───────────→│ partition_write(misc)     │
  │                           │ 回读校验                   │
  │← 0x75 CHUNK_RSP ─────────│ RetCode=OK                │
  │   （重复分片）             │                           │
  │                           │                           │
  │── 0x77 PROGRESS_REQ ────→│                           │
  │← 0x78 PROGRESS_RSP ──────│ Progress=N%               │
  │                           │                           │
  │                           │ aos_reboot()              │
  │                           │──────────────────────────→│ 从 misc 读取升级包
  │                           │                           │ 写入 prim
  │                           │                           │ 跳转 prim 运行
  │                           │ 新固件启动                 │
  │                           │←──────────────────────────│
```

### OTA 模块实现（gb_ota.c / gb_ota.h）

每个设备项目的 `app/src/gb_ota.c` 实现了 OTA 分区写入逻辑：

| 函数 | 对应 IF-12 OpCode | 说明 |
|------|------------------|------|
| `gb_ota_init()` | — | 初始化 OTA 模块（app_main 启动时调用） |
| `gb_ota_ready()` | 0x70 READY | 打开 misc 分区，全量擦除 |
| `gb_ota_chunk(offset, data, len)` | 0x74 CHUNK | 分片写入 misc（偏移+8KB 头部跳过，回读校验） |
| `gb_ota_finish()` | — | 重启，bootloader 从 misc 写入 prim |
| `gb_ota_progress()` | 0x77 PROGRESS | 返回写入进度百分比 |

misc 分区写入策略（与 ble_host/ota_server.c 一致）：
- 前 2 个 sector（8KB）保留给 OTA 元数据
- 实际数据从 `offset + 8192` 开始写
- 可用空间 = misc 大小 - 8KB = 216KB - 8KB = 208KB（与 prim 大小一致）

### OTA 关键日志

```
[ota] init state=IDLE
[ota] ready: opening misc partition...
[ota] ready: misc partition addr=0x11045000 size=221184(216KB) sector=4096
[ota] ready: erasing misc partition...
[ota] ready: misc erased OK, state=READY
[ota] chunk: OK offset=0 len=512 written=512(0%)
[ota] chunk: OK offset=4096 len=512 written=4608(2%)
...
[ota] chunk: OK offset=147456 len=512 written=152064(68%)
[ota] finish: total_written=152432 state=DONE, rebooting...
[ota] finish: reboot -> bootloader will copy misc -> prim
[gb] >> OTA op=0x74 state=2 progress=68% written=152432
```

> 日志可用 `grep '\[ota\]'` 或 `grep '>> OTA'` 过滤。

### 新项目开启 OTA 能力

`new_project.sh` 创建的新项目默认继承 board 的 OTA 分区配置（misc + prim update:FULL）。
模板 package.yaml 已加 `partition` 依赖，确保 `partition_open/write/erase` API 可用。

新项目需要自行实现 OTA 传输逻辑（参考 T7-70X00 的 `gb_ota.c`）：

1. 在 `package.yaml` 的 `depends` 中确保有 `partition: v8.1.0`
2. 创建 `app/src/gb_ota.c` 和 `app/include/gb_ota.h`（可从 T7-70X00 复制）
3. 在 `app_main.c` 中调用 `gb_ota_init()`
4. 在协议分发中处理 IF-12 OpCode（0x6E~0x78），调用 `gb_ota_ready/chunk/finish`

### 端到端 OTA 真机验证

bootloader 从 misc 拷贝到 prim 的逻辑在预编译二进制中，无法看源码。
以下是通过串口日志验证端到端 OTA 是否成功的方法：

**步骤 1：烧录旧固件（基线）**

```bash
cd phy6220-dev/tools/flasher
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY SOLUTION=device_gb_t7_70x00 \
    python3 flash_new_prim.py 20
```

串口确认旧版本号：`### T7-70X00 T7-70400 ... fw=1.0.0 ###`

**步骤 2：修改版本号，编译新固件**

```bash
# 修改 VERSION 文件为 1.0.1
echo "1.0.1" > device-gb-T7-70X00/VERSION
cd device-gb-T7-70X00 && bash tools/build_model.sh 70400
```

**步骤 3：通过 BLE 发起 OTA（手机/脚本）**

用 `ble_selftest.py` 或手机 App 发送 IF-12 OTA 命令：
1. 0x6E QUERY → 设备应返回旧版本 `1.0.0`
2. 0x70 READY → 设备应返回 `UpgradeReady=1`
3. 0x72 START → 设备应返回 `UpgradeStatus=2`
4. 0x74 CHUNK × N → 分片发送 `prim.bin`（从 firmware/latest/split/ 读取）
5. 0x77 PROGRESS → 查询进度

**步骤 4：串口监听验证 OTA 写入**

OTA 过程中串口应输出：
```
[ota] ready: misc erased OK elapsed=XXXms state=READY
[ota] chunk: OK offset=0 len=512 written=512(0%) write_ms=X verify_ms=X
[ota] chunk: OK offset=4096 len=512 written=4608(2%) write_ms=X verify_ms=X
...
[ota] finish: total_written=152688 chunks=298 write_ms=XXX verify_ms=XXX
[ota] finish: reboot -> bootloader will copy misc -> prim
```

**步骤 5：验证新固件启动**

重启后串口应输出新版本号：
```
### T7-70X00 T7-70400 ... fw=1.0.1 ###
```

**验证检查清单**：
- [ ] OTA 前串口显示 `fw=1.0.0`
- [ ] `[ota] ready` 日志出现，misc 擦除成功
- [ ] `[ota] chunk` 日志持续出现，进度递增
- [ ] 无 `[ota] chunk: VERIFY MISMATCH` 错误
- [ ] `[ota] finish` 日志出现，显示总写入量和耗时
- [ ] 重启后串口显示 `fw=1.0.1`（新版本）
- [ ] BLE 广播正常，设备功能正常

**如果 OTA 失败**：
- 检查 `write_ms` 是否异常大（Flash 写入慢 → 可能是擦除未完成）
- 检查 `verify_ms` 是否异常大（回读慢 → 可能是串口波特率问题）
- 检查 `VERIFY MISMATCH` 日志的 offset 和 verified 字段定位坏块
- 重启后如果版本号没变，说明 bootloader 未从 misc 升级 → 检查 misc 分区数据完整性
- 重启后如果设备无输出，说明 prim 被写坏 → 用 `flash_new_prim.py` 重新烧录

### 本地逻辑测试（无需设备）

```bash
cd device-gb-T7-70X00
python3 tools/test_ota_logic.py
```

验证 offset+8KB 写入、边界检查、乱序分片、回读校验、进度追踪等逻辑（7 项测试）。

### 加密 / 签名 / FOTA 差分包

原厂 `product` 工具支持镜像打包、AES-128-CCM 签名、FOTA 差分包：

- `product` 是 **x86_64 Linux 二进制**，macOS 上需在 Colima VM 内执行
- 日常烧录**不依赖**它，直接烧 boot+prim
- 若产品需要安全启动/加密镜像，在产线引入 `product image` 生成签名镜像

## 8. 排障

### 8.1 无法进入下载模式

| 现象 | 排查 |
|------|------|
| `check_new_board.py` 无响应 | 检查 TX/RX 是否交叉、GND 是否接好 |
| 软入口超时 | APP 未运行或 CLI 未注册（确认 `gb_cli_init()` 已调用） |
| DTR 复位无反应 | DTR 线未接或接错（DTR→RST，不是 DTR→TM） |
| 串口读 0 字节 | 串口损坏（换线/换 USB 口），或设备未上电 |

### 8.2 FCDS 相关

| 现象 | 排查 |
|------|------|
| BLE 无法广播/连接 | FCDS 被擦空 → `check_fcds.py` 确认 → `write_fcds.py` 重新写入 MAC |
| MAC 冲突（多板同 MAC） | 方案 A 下同一 USB 线换板未清 SN → 用方案 B 手动分配 |
| `fcds_guard` 拒绝擦除 | 正常保护机制，确认擦除范围不涉及 0x4000-0x4FFF |

### 8.3 bomtb 损坏（无法启动）

```bash
python3 recover.py bomtb    # 从 board 镜像恢复 bomtb
python3 recover.py check    # 复查分区完整性
python3 recover.py all      # 恢复 bomtb + boot（全量恢复，不碰 FCDS）
```

### 8.4 禁止操作

- **禁止整片擦除**（`-e` / `--allerase`）：会擦掉 bomtb + FCDS 导致变砖
- **禁止擦除 0x0000-0x9000**：含 bomtb + FCDS + imtb，擦除后需 `recover.py all` 恢复
- **禁止用非本工具写 FCDS**：字节序重排逻辑不匹配会导致 MAC 错误

## 9. 量产自检清单

### 自动自检（推荐）

逐板自动校验 FCDS、bomtb、APP 运行、MAC 登记和固件版本：

```bash
cd phy6220-dev/tools/flasher

# 方案 A：自生成模式，指定 SN
SERIAL_PORT=/dev/cu.usbserial-BG03H6FY SOLUTION=device_gb_t7_70x00 \
    python3 production_check.py --sn BG03H6FY

# 方案 B：购买 OUI 模式，指定板号
SERIAL_PORT=/dev/cu.usbserial-xxxx SOLUTION=device_gb_t7_70x00 \
    python3 production_check.py --board-no 0001

# 跳过 APP 监听（只检 FCDS + bomtb + MAC）
python3 production_check.py --skip-app
```

输出示例：
```
[CHECK 1/5] FCDS 校验 ...... [PASS] mac=C8:A0:01:D9:A5:96 fcds_word0=0x01D9A5C8
[CHECK 2/5] MAC 唯一性 ...... [PASS] 新登记: mac=C8:A0:01:D9:A5:96 sn=BG03H6FY scheme=A
[CHECK 3/5] bomtb 完整性 ...... [PASS] bomtb[0]=0x00000001 bomtb[8]=0x1FFF2000
[CHECK 4/5] APP 运行 ...... [PASS] bytes=287 first_line=### T7-70X00 T7-70400 (Dec 21 2026) ###
[CHECK 5/5] 固件版本 ...... [PASS] expected=1.0.0 in_output=True solution=device_gb_t7_70x00

  通过: 5/5  失败: 0/5
  MAC: C8:A0:01:D9:A5:96
  方案: A (auto SN)
```

自检通过后 MAC 自动登记到 `mac_registry.csv`，换板继续下一块。

### 手动自检清单（人工核对）

- [ ] `check_new_board.py` 能进下载、bomtb 校验通过
- [ ] `flash_new_prim.py` 烧录成功，上电打印业务日志（如 `### T7-70X00 ###`）
- [ ] `write_fcds.py` 已写入**本板唯一** MAC（方案 B）
- [ ] `check_fcds.py` 读回 MAC 与贴标/记录一致
- [ ] `quick_check.py` APP 运行正常
- [ ] BLE 冒烟测试通过（广播名、CategoryID 正确）
- [ ] 未使用会擦 FCDS/bomtb 的整片擦除命令

### 批量出货确认

- [ ] 固件版本号与 `firmware/production/` 中的版本一致
- [ ] MAC 地址范围已登记（`mac_manager.py list` 查看全部）
- [ ] 射频频偏已校准（如产品要求）
- [ ] 每板贴标含 MAC 地址或板号

## 10. 工具速查

| 工具 | 用途 |
|------|------|
| `flash_new_prim.py` | 主烧录脚本（boot+prim+FCDS 自动写入，7 阶段产线日志） |
| `write_fcds.py` | 写指定 MAC 到 FCDS |
| `check_fcds.py` | 读 FCDS，判断是否已校准 |
| `check_new_board.py` | 新板首检（下载模式+bomtb+FCDS） |
| `check_flash.py` | 分区完整性检查 |
| `quick_check.py` | 复位到 APP 并监听确认运行 |
| `production_check.py` | **量产自检**：FCDS+bomtb+APP+MAC 登记+固件版本（5 项自动校验） |
| `mac_manager.py` | **MAC 地址管理**：分配/查询/查重/注册表 |
| `recover.py` | bomtb/boot 恢复（`check`/`bomtb`/`boot`/`all`） |
| `fcds_transfer.py` | FCDS 跨板备份/恢复 |
| `enter_download.py` | 单独测试软/硬入口 |
| `reset_and_listen.py` | DTR 复位+监听 |
| `uart_listen.py` | 交互式串口终端 |
| `fcds_guard.py` | FCDS 擦除保护（被各脚本 import） |
