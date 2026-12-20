# 95 - NAND 读片：物理页/逻辑布局、EKIM 与 VBR 实证

日期：2026-12-20。数据源：`D:\Focus\模块逆向\APIM\windows侧\读片\apim_nand_logical.bin`
（1 GiB = 524,288 页 × 2048 B，由两份 TSOP48 原始读片按 4×(512+16) 交错抽 512 段去 ECC 元数据得到）。

## 1. 物理页布局（已定案）

- 芯片 S34ML08G101：每页 2048+64，64 页/块。
- 实测 HBM 元数据每 512 B 出现 16 B：即页内布局 4×(512 数据 + 16 元数据)，元数据含 3 字节 ECC + 1 字节状态（0x03）。
- 因此 `apim_nand_logical.bin` = 去交错后的纯 2048 B/页逻辑数据流（页序连续）。
- 两读片差异 109,048 页（多为 1 bit 差异），已用多数表决合并。

## 2. VBR / FAT 签名分布（新）

全镜像 mmap 统计（`r280c.py`）：

| 签名 | 数量 | 说明 |
|---|---|---|
| `EB FE 90 "MSWIN4.1"` VBR | 4,445 | 前缀 `EB FE 90` = 自跳转，非引导卷 |
| FAT32 首项 `F8 FF FF FF FF FF FF 0F` | 4,001 | 高度重合 |

所有 VBR 几何一致：**bps=2048、spc=1、rsv=32、nFAT=0 或 2、total=368,320 扇区、fatsz=720、root=2、fsinfo=1、类型 "TFAT32"**，OEM "MSWIN4.1"。

VBR 聚集区：`0x4491000` 起 6 个（0x4491000/0x4493000/0x4496800/0x4498800/0x449d000/0x449e800）；`0xf4aa800`；`0x18fdd000` 起密集（0x18fdd000、0x18fde000、0x18fe2000…，每 0x1000–0x4000 一个）；`0x1900xxxx` 一带密集。

**关键矛盾**：按 VBR 的 BPB（rsv=32 扇区）计算，FAT 应在 VBR+0x10000；但实测该位置是随机数据，而 FAT 签名出现在 VBR+0x800/0x1000/0x2800 等不规则位置（r280c 配对：VBR 0x4493000→FAT 0x449b000/0x4493800；VBR 0x18ffe000→FAT 0x19000000；VBR 0x18fff800→FAT 0x19000000；VBR 0x19002000→FAT 0x19003000）。说明**物理偏移 ≠ 逻辑扇区**，或这些 VBR/FAT 是分散/重复副本，不能直接按连续卷解析。另：0x4490000 位于已识别的 IMGFS 分区范围（0x1420000 起 0x3400000）内。

## 3. EKIM / 类注册表结构

- 全镜像 `B'EKIM'` 121 处；真正结构块前 8 字节均为 `00 04 00 00 00 00 00 00`（u64=0x400），出现于：
  `0x4480000, 0x4480800, 0x18f8e000, 0x18fc0000, 0x19049800, 0x19091000, 0x190b3800, 0x190d5000, 0x190f4000, 0x1912b800, 0x19153000, 0x191ed000, 0x193a5800, 0x193dd000, 0x1946a800` 等。
- 多份完全同字节：`0x4480000 == 0x18fc0000`、`0x4480800 == 0x18f8e000`（同一数据块多副本）。
- A 型块头：`00 04 00 00 00 00 00 00` + `EKIM` + 16B `00 48 c8 09 f2 fa 54 e0 cd c3 4c 81 46 d4 1f 09` + 16B 常量 `1f 73 27 19 06 42 7f 0c 90 fa 79 86 54 d1 d6 50`，之后是数据。
- B 型块头：同前 8B + `EKIM` + 16B `00 86 4f 93 ab 7f dd 36 ad 5e 02 35 20 1a 6b aa` + 同样 16B 常量。
- 0x18fc0040 起出现标准 FAT 长文件名条目（LFN）：`01` + "89100" + `0F 00 66` + "_Nav_g" + `00 00 00` + "ui"，即 "89100_Nav_gui"；后接 8.3 短项 "89100_~1PCM"。0x18f8e040 起为 "A1.0.1.0.2.4.adpc" / "101024~1ADP" 等。
- 0x18fc2d30 起是键树序列化：`<u16 len><u16 flags><UTF-16 name>` + 24 字节字段（首 u32 形如 0xC0000024/0xC0000018/0xD0000050，疑为 0xC000 = REGISTER_KEY 类型），样例：Software → Microsoft → ClockPrefs → Comm → AFD；更早扫描还见 `system.hv`/`user.hv`/`default.hv`/`boot.hv` 字符串（位于 0x2b22f2 等 IMGFS 模块区，非实际文件）和 `PolicyTable.json`（ASCII 0x144bed3 / UTF-16 0x27e1cec）。
- 格式外部线索：StackOverflow 答称注册表格式 `regf`(NT)/`CREG`(Win9x)/`SHCC`(Win3.1)/`EKIM`(WinCE)；NTNU Windows CE 对象存储论文给 blob 类型 `REGISTER_KEY=0xC000`、`REGISTER.UNKNOWN.A=0xA000`、BlobHeader 首字 16 位 size、末字段为 blob id。未找到现成 EKIM 解析器。

## 4. 已知可用的数据（前几轮汇总，供继续）

- 明文 policy JSON 在 `0x18faf800` 等 16 处（12 份可解析；5312 B 级），结构含 `policy_table`：app_policies（123→default、1397139053→default、311187480→default，其余 default）、functional_groupings（Base-4 42 个 RPC、VehicleInfo-3、Location-1、Notifications、DataConsent-2、ProprietaryData-1、DrivingCharacteristics-3、Emergency-1、Navigation-1）、module_config（endpoints 0x07 policies.telematics.ford.com、exchange 30 天/100 点火/1800 km、preloaded_pt true、timeout 60、retries [1,5,25,125,625]）、module_meta（ccpu_version "EF083cZ5.8.15068_sp0.0_Product"、language zh-cn、wers_country_code CH、ignition_cycles_since_last_exchange 13120→13134）、usage_and_error_counts（app 123: rejected 13、none 51、selections 11、full 1；1397139053: 163→186 none、75→90 selections；311187480: rejected 2、17 none、selections 12、minutes LIMITED 15/NONE 3/FULL 14；count_of_sync_reboots 155）；device_data 中 consent_groups 为空、DataConsent-2 true/GUI、SHA256 样 key `3E895283...4CEF4`。
- 日志里注册过的 app：`AppLinkPro`（appID 123，deviceInfo hardware "XT2427-4"、os Android）与 `SyncPlay`（appID 1397139053）；`311187480` 来源未明。日志片段：`CachedAppTable::getPreviouslyRegisteredAppRecord found full app record`、`PolicyTableManagerService::onRetryTimerTimedOut`、`sendPolicyTableSnapShot`。
- 字符串统计（r270a/r275a/r279d）：`app_policies`/`preloaded_pt`/`policy_table`/`DataPool`/`Consent` 大量存在；未找到组合串 `Software\EB\DataPool`（注册表树中无 "EB" 键，仅 0x18f8c410 的 "EBPDK" 一处）。

## 5. 下一步

1. 解析 EKIM 记录格式（键/值/子键指针），提取完整的注册表树（尤其 DataPool 相关键）。
2. 判定物理页与逻辑扇区映射（FAL/FTL），从而正确解析 FAT 卷并列出文件（含 PolicyTable/SQLite/registry hive 文件）。
3. 继续定位 SQLite 数据库（`SQLite format 3` 6 处候选此前判为模板/空壳，需复核）与 `\Windows\PolicyTable.json` 实际文件位置。

（脚本：`D:\DSH\syncdev\r278a.py`–`r281a.py`）
