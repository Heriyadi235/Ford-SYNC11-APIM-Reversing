# 89 · 第八轮：cab 清单格式已证明、重打包器可用、目标路径改造成功

> 时间：2026-12-03 第八轮
> 目标：把 L6 变成"照着做就能执行"
> 结论：**清单格式用往返自检证明了**（6/6 逐字节一致）；
> **重打包器可用**（expand 验证）；**目标路径与文件名改造成功**

---

## 1. 清单格式：用往返自检证明（6/6 逐字节一致）★

判据不是"看起来对"，而是**解析→重建后与官方样本逐字节相同**。

第一版失败（0x38 偏移表错位），修正后的真实布局：

```
0x00  'MSCE'
0x04  u32 0
0x08  u32 文件总长
0x0C  u32 0
0x10  u32 1
0x14  u32 0
0x18..0x2F  全零
0x30  u16 1, u16 1, u32 2, u32 0
0x38  u32 × 6 = [ 0, path_off, hdr8_off, entries_off, end, end ]
0x50  u32 文件总长
0x54  u16 provider_off, u16 provider_len
0x58  u16 company_off,  u16 company_len
0x5C  u32 path_off
0x60  u32 0
0x64  provider 串 NUL + company 串 NUL
path_off   : u16 type=1, u16 len, szPath NUL
hdr8_off   : 02 00 04 00 01 00 00 00      （8 字节，六样本一致）
entries_off: u16 idx, u16 2, u16 idx+1, u16 0, u16 0, u16 namelen, szName NUL
```

**两个关键纠正**：
1. `hdr8_off` 处的 8 字节是**列表头**，不是条目的一部分（第一版把它当 type=4 条目，导致偏移全错）
2. **条目全是 type=2**，包括 `setup.cfg`；`idx` 从 1 开始，`val = idx+1`，`namelen = strlen+1`
3. **不做任何对齐**（`USB_OS~1.000` 原包是 159 字节，奇数）

工具：`unpacked\06-tools\cab_manifest2.py roundtrip <dir>`

```
往返: 一致 6 / 不一致 0
```

---

## 2. 重打包器：可用并已验证

`unpacked\06-tools\cab_repack.py <src.cab> <out.cab> <条目名> <新载荷>`

做的事：
- 解出原包的解压流（只支持 `typeCompress=0`，官方包全是这种）
- 就地替换目标文件内容（**长度任意**）
- 重算 `cbCabinet`、reserve 里的总长、`coffCabStart`、`uoffFolderStart`、CFDATA 切块
- `csum` 写 0（规范里表示"未计算"，`expand` 实测接受）

### 验证①：替换载荷

```
源 E1BT-14D546-AA.cab (17693 B)
替换 USB_OS~1.999 → 70 字节的探针
→ _repacked.cab (995 B)
expand 解出 3 个文件，USB_OS~1.999 = 70 字节，内容逐字节一致 ✓
结构: cbCabinet=995, setID=2635(保留), reserve 总长自动=0x3E3=995 ✓
```

### 验证②：改目标路径 + 改文件名 ★★

```
原清单: provider=usb_osinstall  company=Ford  path=\ULDR        条目=[setup.cfg]
新清单: provider=usb_osinstall  company=Ford  path=\UserData\DshProbe
                                             条目=[dsh_probe.txt]   （176 字节）
→ 塞回 cab → _probe_pkg.cab (12150 B)
expand 解包成功；解出的清单回读：
   path=b'\\UserData\\DshProbe'  条目=[b'dsh_probe.txt'] ✓
```

**这意味着"造一个把指定文件投放到指定目录的包"在格式层面已经成立。**

---

## 3. 还差一个未知点：条目名 ↔ 清单名的对应关系

官方包里 cab 条目名与清单里列的文件名有对应习惯：

| 包 | 清单列出的文件 | cab 条目 |
|---|---|---|
| DA | setup.cfg, `MavMinPopup.dll` | `ULDRUP~1.000`, `ULDRUP~1.999`, `MAVMIN~1.002`, `000setup.001` |
| EA | MavMinPopup.dll, `DisableDisplayService.exe`, setup.cfg | `VERSIO~1.000/.999`, `MAVMIN~1.001`, `DISABL~1.002`, `000setup.003` |

看起来是：**cab 条目名 = 8.3 名（如 `MAVMIN~1`）+ 三位序号**，
而 `~1.999` 属于 provider 自己的程序（如 `usb_osinstall`）。

我们现在造的包里，条目名仍是 `USB_OS~1.000/.999`，但清单里写的文件叫
`dsh_probe.txt`（8.3 = `DSH_PR~1`）——**两者不匹配**。
这个不匹配是否影响安装，只有台架能回答。

**下一轮要做**：给 `cab_repack.py` 加上"重命名条目"的能力，
使条目名与清单名一致（`DSH_PR~1.001` 之类），把不确定性降到最低。

---

## 4. 台架测试包已经能造出来了

按 `87` §5.2 的第一步（**只验证能否投放一个无害文件**），现在可以直接造：

```powershell
# 1) 造清单（path 改成你想要的目录，条目改成你要投放的文件名）
python _mkmf.py                      # 见本轮命令，参数化脚本下一轮固化
# 2) 造载荷（探针内容）
# 3) 塞进 cab
python cab_repack.py <官方包> <新包> USB_OS~1.000 <新清单>
python cab_repack.py <新包>    <新包> USB_OS~1.999 <探针载荷>
# 4) 放进 U 盘：SyncMyRide\ + autoinstall.lst 追加一项
```

---

## 5. 本轮产物

| 文件 | 内容 |
|---|---|
| `unpacked\06-tools\cab_manifest2.py` | **清单解析/重建（6/6 逐字节往返通过）** |
| `unpacked\06-tools\cab_repack.py` | **cab 重打包器**（替换任意条目内容，长度任意） |
| `unpacked\06-tools\cab_tool.py` | cab 解析器（上一轮） |
| `sweep\msce_table.txt` | 六个样本的偏移表与真实偏移对照（定位错误的证据） |
| `样本\extracted\_repacked.cab` / `_probe_pkg.cab` | 两个已验证的产物 |
| `样本\extracted\_probe_manifest.000` | 改过路径与文件名的清单 |

---

## 6. 诚实的边界

- 格式层面：**可造包、可改路径、可改文件名**（均有 `expand` 与往返自检为证）
- 语义层面：**cab 条目名与清单名的对应关系未验证**；installer 是否接受新包未验证
- 这些都必须在**台架备件机**上验证；车上那台一次都不试（`72` §13）
