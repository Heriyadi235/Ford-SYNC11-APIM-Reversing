# Ghidra 项目

本目录是可直接用 Ghidra 打开的工程，包含对 `AppLinkCoreApp_pe.exe`（从车上
`EV6T-14D544-AL` 固件解出的 AppLinkCoreApp 模块，重建 PE 后）的完整分析结果。

## 打开方式

- **Ghidra 版本**：12.2（`ghidra_12.2_PUBLIC`）。更新的 12.x 通常也能打开。
- 启动 Ghidra → `File → Open Project...` → 选择
  `ghidra/AppLinkCoreApp/AppLinkCoreApp.gpr`。
- 打开后，项目里只有一个程序：`AppLinkCoreApp_pe.exe`（**不是**旧的、简单拼接的
  `AppLinkCoreApp_final.exe`）。
- 项目 `project.prp` 的 `OWNER` 字段已被移除，用任何用户名都能正常打开。
  若你的 Ghidra 仍提示项目所有者问题，可以：① 用 `-Duser.name=<你的用户名>` 启动
  （headless 可设环境变量 `GHIDRA_HEADLESS_JAVA_OPTIONS=-Duser.name=<你>`）；
  ② 或把 `AppLinkCoreApp.rep/project.prp` 里的 `OWNER` 改成你的用户名。

## 关键参数（已从项目里实际读出，供重建时对照）

| 参数 | 值 |
|---|---|
| 程序名 | `AppLinkCoreApp_pe.exe` |
| 语言 Language ID | `ARM:LE:32:v8`（ARM，小端，32 位） |
| 编译器规范 Compiler Spec | `windows`（合起来即 `ARM:LE:32:v8:windows`） |
| Image Base | `0x3FFFF000`（`rebuild_pe.py` 的 IMAGE_BASE；PE 头在此） |
| **代码真实 VA** | `.text` 从 `0x40000000` 开始（即模块真实基址） |
| PE Entry | RVA `0x0B1001`（bit0=1 → Thumb 状态）；Ghidra 显示入口 `0x400B0000` |
| machine | `0x01C4`（ARMv7 / Thumb-2） |
| FileAlign / SectionAlign | `0x200` / `0x1000` |

### 内存块（Ghidra 里实际加载的四个 block）

| Block | 起始 VA | 结束 VA | 大小 | 执行 |
|---|---|---|---|---|
| Headers | 0x3FFFF000 | 0x3FFFF1FF | 512 | 否 |
| `.text` | 0x40000000 | 0x402DBFFF | 2,998,272（0x2DC000） | 是 |
| `.bss` | 0x402DC000 | 0x402EBFFF | 65,536（0x10000） | 否 |
| `.pdata` | 0x402EC000 | 0x40308FFF | 118,784（0x1D000） | 否 |

### 分析结果统计

- 函数：6,246 个
- 符号：18,177 个
- 代码是 **ARM / Thumb 混合**：`.pdata` 的 RUNTIME_FUNCTION 可辅助区分；
  全局字符串/调用链扫描可能有假阴性（字符串是 XPR 的 PC 相对引用，见
  `docs/analysis/92-调用图修正与字符串引用机制.md`）。

## 与文档/工具的对应

- 重建脚本：`tools/firmware/final_extract.py` + `tools/firmware/rebuild_pe.py`
  （参数见 `docs/reproduce.md` 第 5 节）。
- 坏页：最终仍有 6 个（S000 页1/页51/页536、S001 页1、S002 页20/21），
  代码区基本完整，详见 `docs/analysis/84-XPR窗口根因与模块PE重建.md`。
- 关键函数地址（VA = RVA + 0x40000000）：
  - 解密入口 `0xE63D4`（VA `0x400E63D4`）
  - 通用解密 `0x12D098`（VA `0x4012D098`）
  - 解密核心 `0x12C3E8`（VA `0x4012C3E8`）
  - 策略表验证 `0x1AA2FC`（VA `0x401AA2FC`）
  - JSON→CommandTable `0x1BB604`（VA `0x401BB604`）
  - key provider 提取 `0x26DFC4`（VA `0x4026DFC4`）
