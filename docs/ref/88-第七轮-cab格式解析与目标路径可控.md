# 88 · 第七轮：cab 清单格式解到能复现，目标路径被证实可控

> 时间：2026-12-03 第七轮
> 目标：把 L6 变成"照着做就能执行"的东西 —— 需要能**自己造 cab**
> 结论：**CAB 结构完全解析**、**清单（`.000`）格式基本解出**、
> **目标目录是数据驱动的**（六个官方包用了 4 种不同路径）

---

## 1. 外层 CAB（MSCF）已完全解析

`unpacked\06-tools\cab_tool.py parse <cab>` 可逐字段打印。

以 `E1BT-14D546-AA.cab` 为例（实测）：

```
文件 17693 字节  cbCabinet=12133  coffFiles=0x4C  v1.3
cFolders=2  cFiles=3  flags=0x4  setID=2635
reserve: cbCFHeader=20 cbCFFolder=0 cbCFData=0
   hdr = 00 00 10 00 | 65 2F 00 00 | B8 15 00 00 | 00…
                      ↑ = cbCabinet(0x2F65=12133)
header_end = 0x3C
folder[0] coffCabStart=0xA3   cCFData=1  typeCompress=0   ← 不压缩！
folder[1] coffCabStart=0x2D12 cCFData=1  typeCompress=0
file[0] USB_OS~1.000  cbFile=159    uoff=0x0    folder=0
file[1] USB_OS~1.999  cbFile=11208  uoff=0x9F   folder=0
file[2] 000setup.001  cbFile=587    uoff=0x0    folder=1
CFDATA: csum=0x76468D50 cbData=11367 cbUncomp=11367 compressed=False
        csum=0x435B6E67 cbData=587   cbUncomp=587
```

两个好消息：

1. **`typeCompress = 0`（不压缩）** → 构造时按 32768 字节切片即可
2. **`cbCFHeader=20` 的 reserve 里没有签名**（`86` 号文已证），只有长度元数据

---

## 2. checksum：可以置 0

CAB 的 `csum` 用的是非标准 CRC 表（我按标准 CRC-32 表算了三种变体，全部不匹配）。
但按规范 **`csum = 0` 表示"未计算"**，实测：

```
把官方包两个 csum 抹成 0 → expand.exe 仍然完整解出 3 个文件 ✓
```

→ **我们自己造包时 `csum` 直接写 0 即可**（前提：车机的 cab installer 也不校验；
台架第一步就会验证这一点）。

---

## 3. 清单 `.000` 的格式（基本解出）★

`<NAME>.000` **不是普通 cab**（`cFolders=0 / cFiles=0`），而是一个**元数据清单**。

### 3.1 固定头 + 描述符

以 DA 包（184 字节）为例：

| 偏移 | 内容 | 说明 |
|---|---|---|
| 0x00 | `MSCE` | 签名 |
| 0x08 | u32 = 184 | 文件总长（与末尾重复） |
| 0x30 | `01 00 01 00 02 00 00 00 00 00 00 00` | 版本/标志区（各包略有差异） |
| 0x50 | u32 = 184 | 又一份总长 |
| 0x54 | u16 off, u16 len | **provider 字符串**（DA：0x64 / 11 = "UldrUpdate"） |
| 0x58 | u16 off, u16 len | **company 字符串**（DA：0x6F / 5 = "Ford"） |
| 0x5C | u32 | **目标路径描述符偏移**（DA：0x74） |
| 0x60 | u32 = 0 | 保留 |
| 0x64… | provider 串、company 串 | NUL 结尾 |
| path_off | `01 00 06 00` + `"\\ULDR\0"` | **路径描述符：(type=1, len) + 字符串** |
| 其后 | 文件条目序列 | 见 §3.2 |

### 3.2 文件条目

**type = 2（普通文件）**，12 字节头 + 名字：

```
u16 idx | u16 2 | u16 (idx+1) | u16 0 | u16 0 | u16 namelen | szName
```

JB 包里 17 条 wav 完美符合此规律（`ENG_99053.wav` → `ENU_99053.wav` …，
`idx` 递增、`namelen` 恒为 0x0E）。

**type = 4（setup.cfg）**，20 字节头 + 名字（多 8 字节字段）：

```
u16 2 | u16 4 | u16 1 | u16 0 | u16 1 | u16 2 | u16 1 | u16 0 | u16 0 | u16 len | szName
```

> type=4 的字段语义尚未完全确定（那 4 组 (1,0)/(1,2) 可能是 install 标志），
> 但**六个样本里完全一致**，照抄即可。

---

## 4. ★ 关键证据：目标目录是数据驱动的

六个官方包用的是**四种不同路径**：

| cab | provider | company | **目标目录** | 文件 |
|---|---|---|---|---|
| `8L2T-14D546-AF` | Interrogator | Microsoft | `\UserData\Interrogator` | setup.cfg |
| `E1BT-14D546-AA` | usb_osinstall | Ford | `\ULDR` | setup.cfg |
| `E1BT-14D546-DA` | UldrUpdate | Ford | `\ULDR` | setup.cfg, MavMinPopup.dll |
| `E1BT-14D546-EA` | VersionChecker | Microsoft | `\UserData\VersionChecker` | setup.cfg, MavMinPopup.dll, DisableDisplayService.exe |
| `E1BT-14D546-JB` | PreUpdatePrompt | Microsoft | `\UserData\PreUpdatePrompt` | setup.cfg + 17 个 wav |
| `E1BT-14D546-KB` | PostUpdatePrompt | Microsoft | `\UserData\PostUpdatePrompt` | setup.cfg + 34 个 wav |

**这条证据的分量**：
- 目标目录**写在数据里**，不是编译进安装器的
- Ford 自己的包就用了 4 种路径（含 `\UserData\*` 这种非 `\ULDR` 的）
- 所以 **"cab 只能落 `\ULDR`"这个担心可以排除**

配合 `87` 号文的 `autoinstall.lst` 可控，L6 的投放能力基本成立
（仍需台架验证 installer 是否接受"新包"）。

---

## 5. 还差什么才能生成 cab

| 项 | 状态 |
|---|---|
| 外层 MSCF 结构 | ✅ 完全掌握（不压缩、reserve 无签名、csum 可 0） |
| 清单 `.000` 结构 | ✅ 基本掌握（provider/company/path/文件条目） |
| `000setup.001` 脚本 | ✅ 就是 4 行文本（`OEMSTRING` 填件号） |
| 载荷 `.999` | ✅ 任意字节 |
| CFDATA 切块规则 | ✅ ≤32768 字节/块，最后一包余数 |
| `type=4` 条目字段语义 | ⚠️ 未定，但照抄六个样本即可 |

**下一轮就可以写生成器**：`make_sync_cab.py`
`(provider, company, target_path, [(filename, payload)]) → cab`

---

## 6. 本轮产物

| 文件 | 内容 |
|---|---|
| `unpacked\06-tools\cab_tool.py` | **CAB 解析器**（header/folder/file/CFDATA 逐字段） |
| `unpacked\06-tools\cab_csum_probe.py` | checksum 算法尝试（结论：用 0 即可） |
| `unpacked\06-tools\msce_dump.py` | 单个 `.000` 的带偏移十六进制 dump |
| `unpacked\06-tools\msce_desc.py` | 六个样本的字符串+前置字节对齐分析 |
| `样本\extracted\cab_all\` | 六个包全部解开（含各自 `.000`/`.999`/脚本） |
| `样本\extracted\_csum_zero*` | csum 置零的验证产物 |
| `sweep\msce_desc.txt` / `cab_csum.txt` | 分析结果 |
