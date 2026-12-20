# 97 NAND 读片：TFAT 目录项与 PolicyTable 快照文件

日期：2026-12-20
数据源：`D:\Focus\模块逆向\APIM\windows侧\读片\apim_nand_logical.bin`（1GiB，逻辑页 4×(512+16) 拼接）
脚本：`D:\DSH\syncdev\r285a.py`~`r288a.py`

## 1 结论速览

1. 16 份 `{"policy_table"` JSON（各 2048 对齐）不是裸数据块，而是 **TFAT 卷上的 PolicyTable 快照文件内容**。
2. 目录项已找到：0x18fda840/0x1a3bd600/0x1a9fc600 等处有 `POLICY~xx` 8.3 项，属性 0x20（归档），大小 9405/9409/7450 字节，LFN 前缀 `PolicyTableSnapshot_...`，簇号如 0x7b10、0x5895、0x7a6e。
3. 同区还有 `syncp_trans_*.DAT` 文件（9465 字节，LFN 如 `syncp_trans_104145...`），与 EncodedSyncPData/PTU 传输相关。
4. 全盘 `MSWIN4.1` 命中 4446 处（0x4491003 起）；`OLIC`（去掉 0xE5 删除标记的 POLICY）目录项命中 862 处。
5. 但 **按 BPB 线性推算的 FAT/根目录区域是随机数据**（0x44a1000/0x4601000/0x4771000、0x44a3000/0x460b000/0x4773000 均非 FAT）；簇号→物理偏移不存在统一 base（把 PolicyTable 目录项簇号与 16 个 JSON 地址做差，top base 0x16d9b000 仅 88/862 命中，且不在 VBR 列表）。⇒ 存在 TFAT 双副本/日志/卷碎片，或读片本身包含跨卷历史块，不能当单一连续 FAT 卷直接挂载。
6. policy_json_15（0x1c762800，ign=13134）为“最新但损坏”快照：hmi_levels 被 vehicle 参数串污染、缺 21 个 Base-4 RPC 与 8 个功能组；不能当可靠策略表，此前“最新快照”判断需降级为“最近一次未完成写入”。

## 2 目录项证据（8.3 + LFN）

| 位置 | 8.3 名 | 属性 | 簇号 | 大小 | LFN 片段 |
|---|---|---|---|---|---|
| 0x18fda840 | POLICY~1 | 0x20 | 0x7b10 | 9409 | PolicyTableSnapshot_... |
| 0x18fda8a0 | POLICY~2 | 0x20 | 0x7b45 | 9409 | 同上族 |
| 0x18fdad20 | (0xE5)POLICY~5 | 0x20 | 0x42b6 | 9409 | 同上族 |
| 0x18fdada0 | (0xE5)POLICY~6 | 0x20 | 0x7775 | 9409 | 同上族 |
| 0x1a3bd620 | POLICY~31 | 0x20 | 0x5895 | 9405 | PolicyTableSnapshot_... |
| 0x1a3bd6a0 | POLICY~32 | 0x20 | 0x589b | 9405 | 同上 |
| 0x1a3bd720 | POLICY~33 | 0x20 | 0x5952 | 9405 | 同上 |
| 0x1a3bd7a0 | POLICY~34 | 0x20 | 0x59fb | 9405 | 同上 |
| 0x1a9fc620 | POLICY~6 | 0x20 | 0x7a6e | 9409 | PolicyTableSnapshot_... |
| 0x1a9fc720 | POLICY~9 | 0x20 | 0x7cc1 | 9409 | 同上 |
| 0x197a7640 | SYNCP_~7.DAT | 0x20 | 0x777b | 9465 | syncp_trans_1041454035 |
| 0x197a76a0 | SYNCP_~8.DAT | 0x20 | 0x18f7 | 9465 | syncp_trans_1041454220 |
| 0x197a7720 | SYNCP_~9.DAT | 0x20 | 0x1914 | 9465 | syncp_trans_1041484307 |
| 0x197a77a0 | SYNCP_~5.DAT | 0x20 | 0x1e04 | 7194 | syncp_trans_... |
| 0xf5a55c0 | POLICY~78..82 | 0x20 | 0x5093/0x50f9/0x51a6/0x5253/0x52fd | 7450 | PolicyTableSnapshot_... |
| 0x190376a0 | OLIC~62 | 0x20 | 0xd026 | 7455 | PolicyTableSnapshot_... |

目录项 0x18fda840 与 VBR 0x18fdd003 相邻分布 → 该卷目录/元数据区在这一带；0x1a3bd600、0x1a9fc600、0x197a7600 为零散目录片段（TFAT 日志式写入遗留）。

## 3 16 份 policy JSON 位置（均 2048 对齐）

0x18faf800, 0x18fb3000, 0x19213000, 0x197a7800, 0x19a46800, 0x19d4b000, 0x19fc9800, 0x1a3bd800, 0x1a9fc800, 0x1aaef800, 0x1ac50800, 0x1b7d5000, 0x1ba40000, 0x1bcde800, 0x1c620800, 0x1c762800。

- 0x1c762800 前 64 字节是 JSON 正文串（`...mperature","fuelLevel"...`），说明它不是干净文件头，像是覆盖写/拼接位置。
- 0x18fb3000 前 64 字节是 LFN/DIR 片段（`...SyncPlay...`），其余 14 个前面是零或 FAT 链/目录项残片（如 0x19213000 前是 `FF FF FF 0F` 型 FAT 链片段）。

## 4 未解问题

1. 卷基址/簇到物理偏移映射（TFAT 双副本、日志、或 FTL 映射）未定。
2. 16 份 PolicyTable 快照中哪份被 AppLinkCore 实际加载（哪个目录项是“当前”）。
3. syncp_trans_*.DAT 与 PTU 入站链路（doc 90）的文件级对应关系。
