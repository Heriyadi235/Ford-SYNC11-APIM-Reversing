# Ford SYNC 1.1 / APIM 逆向研究

> 对 **2012 款福特福克斯（中国市场）SYNC 1.1（MFD4）车机**（APIM 模块）固件的公开逆向研究。
> 目标：搞清 AppLink 的权限模型，找到让策略表绕过限制的办法（例如让 `GetDTCs` 等诊断 RPC 可用），
> 最终**直接从车机读取故障码**、把 MFD4 中控变成一块 **OBD 仪表**。

这是一个仍在进行中的研究项目。**所有结论都标注了证据等级**（已证 / 推断 / 推测），
欢迎任何人拿样本复现、补充或推翻。

---

## 1. 为什么这件事值得做（收益）

- **直接从车机读故障码 / 车辆数据**：SYNC 1.1 的 AppLink 里有 `GetDTCs`、`ReadDID`、
  `GetVehicleData`、`DiagnosticMessage` 等诊断类 RPC，但出厂策略表没有授予任何 App。
  只要打通策略表，就能在中控屏上直接看车况，不需要另买 OBD 适配器。
- **把 MFD4 变成 OBD 仪表**：拿到这些数据后可以做成常驻的仪表盘（水温、油量、故障码、里程等）。
- **打开未公开的能力**：同固件里还有一批 SDL 规范内但未对第三方开放的 RPC / 参数。
- **在车机上运行自己开发的软件**：拿下权限与写入能力后，还可以在这台 WinCE 车机上部署
  自己的程序，实现比 AppLink 协议更多的高级功能（如常驻自绘界面、深度车辆数据记录、
  媒体/通话联动等）。
- **可迁移**：同代 SYNC 1.x / APIM 模块（同 WinCE 平台 + S12XE VMCU）大量共用同一套代码路径，
  方法可复用。

> ⚠ 本项目**不提供**给实车刷机的成品包。涉及写入车机固件的路径只在台架备件机上验证。

---

## 2. 项目进度

| 阶段 | 状态 | 说明 |
|---|---|---|
| 固件包解包 | ✅ 完成 | `.sec` PKCS#7 签名容器 → SRPX 4KB 页压缩 → 991 MB NAND 逻辑镜像 |
| 文件系统还原 | ✅ 完成 | NAND 页 tag（2048+8）→ MSFLSH50 → XIP + IMGFS 分区 → 87 模块 + 53 资源 |
| AppLinkCoreApp 提取 | ⚠ 基本完成 | 3 section 拼接 + PE 重建，771/778 页可解，**仍有 6 个坏页**（2 个 XPR 流损坏 + 4 个 100% FF 空洞），Ghidra 可加载 |
| AppLink 权限模型 | ✅ 完成 | 判定点在 `CommandTable::getCommandAllowed`，策略表落库、三轴授权 |
| 策略表结构/校验 | ✅ 完成 | 出厂 `preloaded_pt`、三套 schema 模板、`validatePolicyTable` 校验规则 |
| PTU 协议流程 | ✅ 基本完成 | 车机请求/手机回传的报文结构、触发条件、AES-256+CMAC 加密流全部还原 |
| AES key 来源 | ⚠ 未拿到 | 已定位 key provider 对象与注册表 DataPool，静态镜像里推导不出来（运行时资源） |
| PTU 回灌实验 | ⚠ 复现失败 | 明文回灌被车机静默丢弃——车机期望的是 AES 密文 |
| VMCU（S12XE）侧 | ⚠ 静态完成（AB 位语义未解） | 341 轮 / 398 篇卷宗，18 任务调度器 + CAN 诊断栈 + 105 DID + 整套权限子系统（本 build 入口即死）；As-Built 三段存储机制已定位，但每一位编码的含义未解 |
| **让 `GetDTCs` 可调用** | ❌ 未完成 | 路线清晰，卡在「拿 key / cab 投放 / 读片」三条硬件路径上 |

更细的路线评估见 [`ROADMAP.md`](ROADMAP.md)。

---

## 3. 工作大事记（从头到尾）

1. **确定目标机**：拆机确认双 CPU —— i.MX31L（应用）+ Freescale S12XEP100/S12XE（车控 VMCU），
   板号 `1000250-001-09`，NAND 为 Spansion `S34ML08G101TFA00`（1 GB SLC，TSOP-48）。
2. **解开更新包**：`.sec` 是一个 PKCS#7 签名容器，里面是 728 MB 的 **SRPX** 流（逐 4KB 页 LZ 压缩），
   解出后得到 1,038,987,264 字节（253,659 × 4096）的 **NAND 逻辑镜像**。
3. **还原文件系统**：镜像里的页格式是 2048 数据 + 8 字节 tag（魔数 `0xFFFBFFFD`）；
   WinCE XIP/IMGFS 的模块与资源被逐页 XPR 压缩，最初只能解出 558/732 页，
   后来定位到 **XPR 页链式 8192 字节滑动窗口**才补齐到 771/778 页。
   最终仍有 **6 个坏页**没有解出：2 个是 XPR 流损坏（数据存在但解码失败），
   4 个是 100% FF 的 IMGFS 空洞（数据本身缺失）。也就是说**解码器还不能算完美**，
   这 6 页是否全部是原始数据损坏，尚无定论；详见
   [`docs/analysis/84-XPR窗口根因与模块PE重建.md`](docs/analysis/84-XPR窗口根因与模块PE重建.md)。
4. **找到权限判定链**：在 `AppLinkCoreApp.exe`（WinCE XIP 模块，基址 `0x40000000`）里定位到
   `CommandTable::getCommandAllowed(appId, rpc)`、策略表 JSON schema、`validatePolicyTable` 校验逻辑，
   以及 `EncodedSyncPData` / `OnEncodedSyncPData` 的处理链。
5. **抓包与实测**：用 Android App（SDL 4.12.2）抓车机 PTU 请求：9459 字节，
   24 字节头 + 9403 字节密文 + 32 字节尾；确认加密是 **AES-256 + CMAC(OMAC)**，
   以及车机把请求发给手机的 HTTP 端点 `https://policies.telematics.ford.com/api/policies`。
   实测该服务端对一切合法请求返回 **500**，已死。
6. **验证回灌**：把一份构造好的明文策略表经 `EncodedSyncPData` 塞回车机，
   车机静默丢弃（链路上没有第二次 `OnPermissionsChange`）。
   结合反汇编结论：入站路径要经过 base64 → **解密/认证** → JSON → 校验 → 落库，明文过不去。
7. **追 key**：确认 key 不是镜像里的硬编码常量，而是运行时由 key provider 对象提供
   （注册表 `Software\EB\DataPool\` 路径）；静态推导到此为止。
8. **硬件侧**：确认内核算 debug 构建（OEMInitDebugSerial / KITL / 调试串口候选 UART1），
   无现成调试排针；读片（拆 NAND）与 USB 更新包投放作为下一步主路线。
9. **VMCU 侧**：对 `EE8T-14D205-AB`（VBF 头部自述程序代号 `MGM`）VMCU 应用做了 341 轮逆向，
   得到一个 18 任务协作调度器 + CAN 诊断协议栈 + 105 个 DID 处理器 + 一套「完整但走不通」的权限子系统。
10. **身份与 As-Built**：VBF 头部元数据 + 整车 As-Built 对照确认，这份 VMCU 固件对应
    **2015 款美版全顺（Transit）节点 `7D0`**（`F188 = EE8T-14D205-AB`）；
    As-Built 在固件里是 `DE00/DE01/DE02` 三段 RAM 镜像 + 状态魔数 8/3/2 + 完整性判定 `0x7A565F` + 缺省回退 `0x7D51D0`，不在应用镜像里。
    以上只是**存储/校验机制**——每一位编码对应的配置含义尚未解出（`341` §9）。

详细时间线与每一份结论文档见 [`docs/README.md`](docs/README.md)。

---

## 4. 仓库结构

```
Ford-SYNC11-APIM-Reversing/
├─ README.md                 本文件
├─ ROADMAP.md                未解问题、下一步路线、如何参与
├─ LICENSE
├─ CONTRIBUTING.md
├─ docs/
│  ├─ README.md             文档索引与阅读顺序
│  ├─ analysis/             9 篇核心分析（XPR / PTU / 加密 / key / 校验 / 提权）
│  ├─ ref/                  精选的关键阶段结论（按主题编号）
│  ├─ vmcu/                 VMCU（S12XE）侧：交付说明、总纲、三档清算、子系统整合卷、身份与 As-Built
│  ├─ next-steps.md         下一步行动建议与文档一致性修正清单
│  └─ reproduce.md          从原始固件到分析产物的复现流程
├─ ghidra/
│  ├─ README.md             Ghidra 项目参数说明
│  └─ AppLinkCoreApp/       现成的 Ghidra 项目（Ghidra 12.2 创建，可直接打开分析）
├─ tools/
│  ├─ README.md             工具说明
│  ├─ firmware/             SRPX / IMGFS / XPR / PE 重建等解包脚本
│  └─ policy/               策略表查询、PTU 后端、cab 重打包工具
└─ samples/
   ├─ README.md             样本清单（含 SHA256）与获取方式
   ├─ policy/               策略表模板、出厂 preloaded 表、提权样例等小样本
   └─ ptu/                  车机 PTU 抓包（base64/bin）、构造包与回灌记录
```

> 大样本（.sec / .zip / 大 .cab / .VBF）**不入库**，只在 `samples/README.md` 里给出
> 说明、大小与 SHA256，便于你自己去找同版本固件比对。

---

## 5. 如何参与

不需要你有车，下面任意一条都能推进：

- **有同版本固件/更新包**：`.sec` 样本（EV6T/E1BT 的 AL/AN/AK）或 VBF，欢迎提供哈希/切页样本。
- **有 i.MX31 / WinCE 经验**：帮忙追 AES key 的来源（`0xE63D4`、`0x12D098`、`0x26DFC4` 等）。
- **有 S12XE / 汽车 CAN / UDS 经验**：VMCU 侧还有 VBF 上传、DID 语义、As-Built 配置等空缺。
- **有台架机**：帮验证 USB 更新 `cab` 投放是否被 installer 接受（项目已做出完整造包工具链）。
- **能读片**：NAND dump 到手后可以直接验证注册表 hive 里的 key（`Software\EB\DataPool\`）。
- **会 Ghidra**：`tools/firmware/rebuild_pe.py` 生成的 PE 可直接加载，函数/字符串引用数据都不缺。

发 Issue 或 PR 都行。**请先看 [`ROADMAP.md`](ROADMAP.md) 里的「未解问题」清单**，避免重复劳动。
下一步的具体行动建议见 [`docs/next-steps.md`](docs/next-steps.md)。

也可以直接用邮件联系维护者：**yuxi917@foxmail.com**（来信请注明来意、相关文档或固件版本）。

---

## 6. 关于脱敏与样本

- 文档中出现的 VIN / ESN 已替换为占位值（`LVSHCAMC6FE000000` / `7U4D0000`），
  原始值仅用于证明「同一台车」的前后一致性，不影响任何结论。
- 所有样本均为公开流传的官方更新包或本人抓取的报文；
  固件版权归福特公司所有，仅作研究/教学用途，请勿再分发牟利。
- 大样本（`.sec` / `.zip` / 大 `.cab` / `.VBF`）**不入库**，只给出大小与 SHA256（见 [`samples/README.md`](samples/README.md)）。
- 本地路径（如 `D:\DSH\...`）是研究时的原始工作目录，仅为与证据对齐保留。

---

*written for humans, with care about evidence.*
