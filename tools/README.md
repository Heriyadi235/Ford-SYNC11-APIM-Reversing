# 工具说明

所有工具都是**纯 Python 3 标准库**（`capstone` 仅用于反汇编类脚本，可选）。
它们是研究过程中的实用脚本，**路径大多写死为作者的本地环境**，
使用前请按注释改 `IMG` / `OUT` / `sys.path` 等常量。

> 入口约定：`python xxx.py --help` 不一定有，参数用法看脚本头部 docstring。

## tools/firmware/ — 固件解包与分析

| 脚本 | 作用 |
|---|---|
| `srpx_any.py` | 通用 SRPX 解码器：`srpx_any.py <sec> <out.img> [起始页 结束页]`。自动定位 SRPX 容器（magic `SRPX`、version=5、page=0x1000），逐页 LZ 解码到 4096 字节 |
| `srpx_container.py` | SRPX（XPRS）容器解码器，给定镜像与十六进制基址，解出内嵌容器 |
| `imgfs_build_any.py` | 通用 IMGFS 分区重建（去标签 + 空洞补齐 + 自检探针） |
| `unpack_imgfs_any.py` | 把 IMGFS 分区按真实模块结构导出成目录树（`<模块>/S000.bin ...`） |
| `l2_xpr_file.py` | XPR 解码核心 `xpr_decode(src, limit, window=b'')`；也可单独解一段流 |
| `extract_all_win.py` | 带 8192 字节滑动窗口修复的完整资源提取器 |
| `detag_clean.py` | 正确去标签：按 0x808 单元对齐扫描，排除 FF 魔数在数据里的假阳性 |
| `final_extract.py` | 最终提取 AppLinkCoreApp（窗口修复 + 跨 section + 大缓冲，标记坏页） |
| `cross_fill.py` | SRPX 块级交叉补页（用 E1BT-AL 补 EV6T-AL 的解码失败块） |
| `rebuild_pe.py` | 把 Windows CE XIP 模块重建为 PE32（ARM）文件，供 Ghidra 加载 |
| `verify_pe.py` | 验证重建 PE 的结构完整性，定位坏页影响 |

**典型流程**（参见 [docs/reproduce.md](../docs/reproduce.md)）：

```
.py .sec → srpx_any.py → 991MB NAND 镜像 → detag_clean.py / imgfs_build_any.py
→ IMGFS 分区 → unpack_imgfs_any.py → 模块目录 → final_extract.py + rebuild_pe.py → Ghidra
```

## tools/policy/ — 策略表 / PTU / cab

| 脚本 | 作用 |
|---|---|
| `pt_query.py` | 查询某 appId 在福特策略服务器的策略段（只读；仅查自己的 appId） |
| `ptu_backend.py` | 本地 PTU 策略服务（福特已停用端点的替身），实现 `POST /api/policies` 契约 |
| `mock_ivsu_server.py` | 本地 mock 服务，捕获车机经 `OnEncodedSyncPData` 交给手机的报文 |
| `cab_tool.py` | Microsoft Cabinet（MSCF/MSCE）解析器 |
| `cab_manifest2.py` | WinCE cab 清单（`.000`）解析/重建，带逐字节往返自检 |
| `cab_repack.py` | 以官方 cab 为骨架替换载荷并重打包 |
| `make_usb_package.py` | 生成完整 USB 更新包目录（cab + `autoinstall.lst`） |

**造包三步**：`cab_manifest2`（清单）→ `cab_repack`（换载荷）→ `make_usb_package`（拼目录）。
每一步都经过 `expand` / 往返自检验证。

---

## 这些脚本里最值得看的几处

1. **`l2_xpr_file.py` 的 `xpr_decode`** —— XPR（WinCE 页链式 LZ77）的解码逻辑，
   带滑窗参数；这是解出所有模块和资源的基础。
2. **`srpx_any.py` 的容器自检** —— `0x44 + nblocks*2 == f1`、`page == 0x1000`、`ver == 5`，
   三项对不上就不是合法 SRPX。
3. **`cab_manifest2.py` 的往返自检** —— 6 个官方样本逐字节重建一致，
   这是「清单格式已证明」的判据。
4. **`rebuild_pe.py`** —— Windows CE XIP 模块没有 MZ/PE 头，重建头之后 Ghidra
   能正确识别节结构（`.text` / `.bss` / `.pdata`）。

## 未包含在公开仓库的脚本

研究过程中还有约 300 个一次性探索脚本（反汇编片段、交叉引用扫描、字符串搜索等），
它们高度依赖当时的中间产物和路径，不具备通用性，未收录。
关键结论都写进了 `docs/` 的对应文档，并附有偏移/证据。
