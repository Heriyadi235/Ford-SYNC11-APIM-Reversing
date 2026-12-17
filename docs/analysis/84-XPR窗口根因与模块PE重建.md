# 84 - XPR 页链式窗口根因与模块 PE 重建

> 日期：2026-12-13
> 状态：完成（AppLinkCoreApp 已可被 Ghidra 加载）

## 1. 结论速览

1. **交叉补页两条路（SRPX 块级 + IMGFS 扇区级）都无效**：EV6T-AL 与 E1BT-AL 是跨平台同版本，连失败位置都确定性一致，无法互补。
2. **真正根因是 XPR 页链式滑动窗口**：IMGFS 里的 XPR 压缩是「跨页滑动窗口」压缩，旧脚本每页独立解压（窗口留空），导致所有跨页向前引用 `err=dist`，AppLinkCoreApp S000 出现 174 个坏页。
3. **修复后坏页 174 → 6**，其中 4 个是 IMGFS 真空洞（数据丢失）、2 个是 XPR 流损坏，跨平台完全一致，无法再补。
4. **重大认知修正**：AppLinkCoreApp（及所有模块）**不是标准 PE 文件**，而是 **Windows CE XIP 模块**（无 MZ/PE 头，按 section 存储）。已重建 PE 头，生成 Ghidra 可用的 `AppLinkCoreApp_pe.exe`。
5. **代码完整度 99.8%**：代码区（S000 的 0x0B0000 之后约 2.2MB）只缺 1 页（4096 字节）。关键策略字符串全部完整。

## 2. XPR 窗口根因

### 2.1 现象
AppLinkCoreApp S000 有 732 页，旧解码（每页独立）坏 174 页，全部 `err=dist`（`sp = op - dist < 0` 向前引用越界），坏页所在扇区 FF 占比 68~205（数据存在，非空洞）。

### 2.2 根因
`l2_xpr_file.py` 的 `xpr_decode(src, limit, window=b'')` 支持 `window` 预载字典（`out = bytearray(window)`）。XPR 的 dist 最大 8193（16 位 token `(t>>3)+1`），滑动窗口应 8192 字节（前 2 页）。旧 `extract_all.py` / `unpack_imgfs_any.py` 每页独立解压不传 window → 跨页引用越界。

### 2.3 修复三连
| 修复 | 效果 |
|---|---|
| 页链式窗口 8192 | 174 → 4 坏页 |
| 跨 section 窗口（模块内 section 是连续 XPR 流） | 修复 S001 页0 |
| 缓冲 c+64 → c+256 | 修复 3 个 eof-tok 页 |

最终坏页 6 个，全部 EV6T-AL == E1BT-AL 一致：

| 坏页 | 扇区 | FF | 性质 |
|---|---|---|---|
| S000 页1 | 70 | 3% | XPR 流损坏（dist 越界，数据在） |
| S000 页51 | 95 | 2% | XPR 流损坏（eof-lit） |
| S000 页536 | 585 | 100% | IMGFS 空洞（数据真丢失） |
| S001 页1 | 778 | 100% | IMGFS 空洞 |
| S002 页20/21 | 808/809 | 100% | IMGFS 空洞 |

> **关于「2 个坏页」与「6 个坏页」的说法**：`unpacked_final/README.md` 和 `manifest_final.json`
> 里出现的「174 → 2」只统计了「有数据但解码失败」的页（S000 页1、页51），
> 没有把 4 个 100% FF 的 IMGFS 空洞算进去。以**解包结果本身**为准的准确数字是 **6 个坏页**。
> 另外 `manifest_final.json` 里 AppLinkCoreApp 那条是 `"skipped": "already placed by user"`，
> 不能作为该模块完整度的证据。**坏页没有归零**——6 页未解出，完全有可能是我们的解码器
> 仍有细节没对上（例如 XPR 流损坏的那 2 页），而不是原始数据损坏；这个结论尚无定论。

## 3. 模块格式认知修正（重要）

### 3.1 之前误判
一直以为 IMGFS 里每个模块解压后是标准 PE 文件（MZ 开头）。**错误**。

### 3.2 实际格式：Windows CE XIP 模块
IMGFS 分区里模块的存储结构（已验证）：

```
模块记录 0x38 : { u32 0x40, u32 0xFFFFFEFB(魔数), wchar[24] 文件名 }
section 描述符 0x34 : {
  +0x00 u32 0xFFFFF6FD (SEC_MARK)
  +0x04 u32 0
  +0x08 u32 下一个 section 描述符偏移 (最后一个为 0)
  +0x0C u32 4 (固定)
  +0x10 wchar[8] section 名 "S000"
  +0x18 u32 原始总长度
  +0x1C u32 页描述符表偏移
  +0x20 u32 flags
  +0x24-0x33 全 0
}
页描述符 8 : { u16 压缩长度 c, u16 原始长度 u, u32 数据偏移 s }
```

section 解压后是**纯节内容，无 PE 头**。PE 头在 XIP 时被剥离成 ROM 头（o32/e32），运行时由内核重建。

### 3.3 AppLinkCoreApp 三 section 实测
| section | 大小 | flags | 内容性质（arm 密度） |
|---|---|---|---|
| S000 | 0x2DB7FC (2.86MB) | 0x1700 | 前 0x0B0000 数据(RTTI/字符串, arm≈0) + 后 0x22C000 代码(arm 0.65~0.91) |
| S001 | 0xF200 (64KB) | 0x80 | .bss（92.8% 全 0） |
| S002 | 0x1CE18 (118KB) | 0x100 | .pdata/指针表（开头是 Thumb 函数指针对） |

基址 **0x40000000**（S000 开头地址 0x4007B938、S002 指针 0x40001901 均证实）。

## 4. PE 重建

脚本：`unpacked\06-tools\rebuild_pe.py`

产物：`analysis\AppLinkCoreApp_pe.exe`（3,177,472 字节）

```
machine = 0x01C4 (ARMv7/Thumb-2)
ImageBase = 0x40000000
节表：
  .text   RVA=0x1000   VSize=0x2DB7FC  特征 0x60000020 (CODE|EXEC|READ)
  .bss    RVA=0x2DD000 VSize=0xF200   特征 0xC0000080 (UNINIT|READ|WRITE)
  .pdata  RVA=0x2ED000 VSize=0x1CE18  特征 0x40000040 (INIT_DATA|READ)
SizeOfImage = 0x30A000
Entry = 0xB1000（代码区起始，待精确定位 DllMain）
```

## 5. 验证

关键策略字符串在 S000 数据区全部命中，且不在 6 个坏页里：

| 字符串 | 偏移 |
|---|---|
| CommandTable | 0x832C |
| getCommandAllowed | 0x10A6C |
| cmdConsent | 0x10B1A |
| EncodedSyncPData | 0x51E06 |
| OnPermissionsChange | 0x64E46 |

坏页偏移（0x1000 / 0x33000 / 0x218000 / …）均不覆盖以上字符串。

## 6. 下一步

1. Ghidra 加载 `AppLinkCoreApp_pe.exe`，从 "getCommandAllowed" 字符串交叉引用定位 `CommandTable::getCommandAllowed` 函数。
2. 定位策略表加载（SQLite/DataPool）与判定逻辑。
3. 找 bypass 点（让 GetDTCs/DiagnosticMessage/ReadDID/GetVehicleData 可调用）。

## 7. 相关脚本（均在 unpacked\06-tools\）

- `cross_fill.py` / `cross_imgfs.py` / `cmp_imgfs_holes.py` — 交叉补（无效）
- `diag_srpx_fails.py` — SRPX 失败块诊断
- `test_xpr_window.py` — 窗口大小验证
- `extract_all_win.py` — 带窗口修复的完整提取
- `diag_bad_pages.py` / `test_fix_badpages.py` / `verify_s001.py` — 坏页诊断/修复
- `final_extract.py` — 最终提取 + 跨平台对比
- `dump_secdesc.py` — section 描述符 dump
- `sec_nature.py` — 三 section 性质判断
- `rebuild_pe.py` — PE 重建
- `verify_pe.py` — PE 验证
