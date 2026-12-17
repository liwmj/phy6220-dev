# 量产准备：FCDS、MAC、分区与烧录流程

## 1. Flash 分区（512KB，基地址 0x11000000）

| Flash 偏移 | 分区 | 大小 | 说明 |
|-----------|------|------|------|
| 0x0000 | - | 0x2000 | 保留 |
| 0x2000 | bomtb | 0x2000 | Boot 内存表（ROM 启动读取） |
| 0x4000 | FCDS | 0x1000 | **出厂校准数据（MAC/射频/时钟）** |
| 0x5000 | imtb | 0x2000 | 镜像表 |
| 0x9000 | boot | 0x8000 | Boot 固件 |
| 0x11000 | prim | 0x34000 | 应用固件 |
| 0x45000 | misc | 0x36000 | OTA/杂项 |
| 0x7B000 | kp | 0x1000 | 密钥 |
| 0x7C000 | kv | 0x4000 | 键值存储 |

> 权威定义见 `~/yoc_workspace/boards/phy6220_evb/configs/config.yaml`。

## 2. FCDS（出厂校准区，0x4000，4KB）

FCDS 是**每颗芯片/每块板必须唯一且不可随意擦除**的数据区，含 BLE MAC、射频频偏、时钟校准等。擦掉后 BLE 可能无法正常广播/连接。

结构（对应 SDK `dut_test.c` 的 `dut_factory_data_t`）：

| 偏移 | 内容 | 说明 |
|------|------|------|
| 0x00 | mac[6] | BLE MAC，**按 dut_hal_mac_store 字节序重排后存储** |
| 0x06 | reserved[2] | 对齐，0xFF |
| 0x08 | freqoff[4] | 频率偏移；0xFFFFFFFF = 用代码默认值 |
| 0x0C~ | 0xFF | 未使用 |

MAC 字节序（`write_fcds.py` 已封装）：
```
flash[0..5] = mac[2], mac[3], mac[4], mac[5], mac[0], mac[1]
```

### 2.1 写入 MAC / FCDS

```bash
cd phy6220-dev/tools/flasher
python3 write_fcds.py C8A001000001        # 建议 C8A001 前缀，后 6 位按板递增
python3 write_fcds.py C8:A0:01:00:00:01   # 支持冒号写法
```
脚本流程：连接 → 读当前 FCDS（提示是否已有数据）→ 确认 → 擦 0x4000 → 写 4KB → 读回逐字节比对 → 打印读回 MAC。

### 2.2 校验

```bash
python3 check_fcds.py          # rdreg 读前 512 字节，判断是否为空
python3 check_new_board.py     # 综合：进下载 + FCDS 非空字节数 + bomtb 校验
```

> `freqoff` 默认写 0xFFFFFFFF，用固件内置默认值。**高精度射频校准需按芯片实测频偏填值**，或使用原厂 PhyPlusKit（Windows）产线工装。

## 3. bomtb（Boot 内存表，0x2000）

ROM 启动时读取 bomtb 决定 boot 的 flash 地址/大小/运行地址。关键校验字：
- `bomtb[0] = 0x00000001`
- `bomtb[8] = 0x1FFF2000`（SRAM 加载地址）

损坏会导致无法启动。恢复：
```bash
python3 recover.py bomtb     # 从 ~/yoc_workspace/boards/phy6220_evb/bootimgs/bomtb 写入
python3 recover.py check     # 复查
```

## 4. 量产烧录流程（单板）

```bash
cd phy6220-dev/tools/flasher

# 1) 首检：能否进下载 + FCDS/bomtb 现状
python3 check_new_board.py

# 2) 烧固件（boot + prim），自动进/出下载，烧完确认 hello world
python3 flash_new_prim.py

# 3) 写本板唯一 MAC
python3 write_fcds.py C8A0010000XX

# 4) 复核 FCDS
python3 check_fcds.py
```

要点：
- **固件同一份**（boot + yoc_new.bin），**MAC 每板唯一**。
- 烧录顺序：先固件后 MAC，或先 MAC 后固件均可；但 **MAC 必须在最终出货前写入并校验**。
- `fcds_guard.py` 会在任何擦除前检查是否与 FCDS 重叠，防止脚本误擦校准区。
- **禁止整片擦除 `-e` / `--allerase`**，会擦掉 bomtb/FCDS 导致变砖。

## 5. 加密/签名/FOTA（可选，量产进阶）

原厂 `product` 工具支持镜像打包、AES-128-CCM 签名、FOTA 差分包（见 `setup_guide.md` 12.6）。注意：
- `product` 是 **x86_64 Linux 二进制**，macOS 上需在 Colima VM 内执行；本工程日常烧录**不依赖**它，直接烧 boot+prim。
- 若产品需要安全启动/加密镜像，再在产线引入 `product image` 生成签名镜像，并用其产出物烧录。

## 6. 量产自检清单

- [ ] 每块板 `check_new_board.py` 能进下载、bomtb 校验通过
- [ ] `flash_new_prim.py` 烧录成功，上电打印 `###Welcome to YoC###` + 业务日志
- [ ] `write_fcds.py` 已写入**本板唯一** MAC
- [ ] `check_fcds.py` / 读回 MAC 与贴标一致
- [ ] 未使用会擦 FCDS/bomtb 的整片擦除命令
- [ ] （如需）射频频偏已校准、镜像已签名