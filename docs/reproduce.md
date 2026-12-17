# 复现流程

从原始固件到可分析的产物。工具都在 `tools/` 下；脚本里写死的路径
（`IMG` / `OUT` / `sys.path`）请先按你的环境改掉。

## 0. 你需要的东西

- 一份同代 SYNC 1.1 更新包（`.sec` 文件，例如 `EV6T-14D544-AL.sec`，约 675 MB）。
  大样本不入库，校验值见 [samples/README.md](../samples/README.md)。
- Python 3.8+（标准库即可；反汇编脚本可选装 `capstone`）。
- Ghidra（可选，用于分析重建后的 PE）。

## 1. 解出 NAND 逻辑镜像

```bash
python tools/firmware/srpx_any.py <path>\EV6T-14D544-AL.sec <out>\srpx_ev6t_al.bin
```

输出约 991 MB（253,659 页 × 4096）。脚本会自动定位 SRPX 容器并自检。

## 2. 去标签 → 逻辑扇区镜像

```bash
python tools/firmware/detag_clean.py
```

按 0x808 单元（0x800 数据 + 4 字节索引 + 4 字节魔数）对齐扫描，
去掉页 tag，重建逻辑扇区镜像。注意脚本里的 `IMG` / `OUT` 常量。

## 3. 重建 IMGFS 分区

```bash
python tools/firmware/imgfs_build_any.py
```

从去标签镜像中扫描模块/节记录，重建 IMGFS 分区（约 53 MB）。

## 4. 解出模块与资源

```bash
python tools/firmware/unpack_imgfs_any.py
python tools/firmware/extract_all_win.py    # 带 8192 字节滑动窗口修复
```

- `unpack_imgfs_any.py` 按模块结构导出目录树（`<模块>/S000.bin ...`）。
- `extract_all_win.py` 用页链式窗口（每页带前 2 页解压结果）解码：
  页链式 8192 字节窗口把坏页从 174 降到 4，再补上跨 section 窗口与大缓冲（`c+256`）后
  **仍有 6 个坏页**（S000 页1/页51/页536、S001 页1、S002 页20/21）——
  其中 2 个是 XPR 流损坏（数据存在、解码失败），4 个是 100% FF 的 IMGFS 空洞。
  **这个结果说明解码器还没有达到完美**：6 页是否全部是原始数据损坏，尚无定论。

## 5. 重建 AppLinkCoreApp 为 PE

```bash
python tools/firmware/final_extract.py      # 拼接 3 个 section，标记坏页
python tools/firmware/rebuild_pe.py         # 重建 PE32 (ARM) 头
python tools/firmware/verify_pe.py          # 验证 PE 结构
```

得到的 `AppLinkCoreApp_pe.exe` 可以直接拖进 Ghidra。**Ghidra 关键参数**：

| 参数 | 值 |
|---|---|
| 语言（Processor） | `ARM:LE:32:v8` + Compiler Spec `windows`（合起来即 `ARM:LE:32:v8:windows`） |
| Image Base | `0x3FFFF000`（`rebuild_pe.py` 的 IMAGE_BASE；PE 头在此） |
| 代码真实 VA | `.text` 从 `0x40000000` 开始（模块真实基址 / RVA 零点） |
| machine | `0x01C4`（ARMv7 / Thumb-2） |
| entry | RVA `0x0B1001`（bit0=1 → Thumb 状态）；Ghidra 显示入口 `0x400B0000` |
| 代码模式 | **ARM/Thumb 混合**，`.pdata` 的 RUNTIME_FUNCTION 可辅助区分；反汇编全局搜索可能有假阴性 |
| section 映射 | `.text` RVA 0x1000 / raw 0x2DB7FC；`.bss` RVA 0x2DD000 / 0xF200；`.pdata` RVA 0x2ED000 / 0x1CE18 |
| FileAlign / SectionAlign | 0x200 / 0x1000 |

**现成的 Ghidra 项目**：仓库 `ghidra/AppLinkCoreApp/` 里已经是一个建好分析的 Ghidra 项目
（Ghidra 12.2 创建，直接 File → Open Project → 选 `AppLinkCoreApp.gpr`）。项目里加载的程序名是
`AppLinkCoreApp_pe.exe`，详见 `ghidra/README.md`。**注意**：这个项目是从 `AppLinkCoreApp_pe.exe`
建的，不是从旧的 `AppLinkCoreApp_final.exe` 拼接体。

## 6. 策略表与 PTU 相关

- 策略表样本（模板/preloaded/app_policies 样例）在 `samples/policy/`。
- 车机抓包（base64、bin、构造包、回灌记录）在 `samples/ptu/`。
- 本地 PTU 替代服务：`python tools/policy/ptu_backend.py`；
  抓包 mock：`python tools/policy/mock_ivsu_server.py`。
- cab 造包：`cab_manifest2.py` → `cab_repack.py` → `make_usb_package.py`。

## 关键中间值（便于核对）

| 项 | 值 |
|---|---|
| SRPX 页大小 | 0x1000（4096） |
| NAND 页单元 | 0x808（2048 数据 + 8 tag） |
| 页 tag 魔数 | `0xFFFBFFFD`（字节 `fd ff fb ff`） |
| IMGFS 模块记录魔数 | `0xFFFFFEFB` |
| IMGFS 节记录魔数 | `0xFFFFF6FD` |
| AppLinkCoreApp 基址 | `0x40000000`（RVA = 文件偏移，base=0） |
| XPR 滑动窗口 | 8192 字节（前 2 页 4096×2） |
| PTU 请求规模 | 9459 字节 = 24 头 + 9403 密文 + 32 尾 |
| PTU 请求端点 | `https://policies.telematics.ford.com/api/policies` |
| 策略表 AES | AES-256 + CMAC(OMAC) 认证 |

> 完整证据与推导过程见 `docs/analysis/` 与 `docs/ref/` 的对应文档。
