# 102 · 不读片路径：调试串口与 JTAG 可行性（基于 4 张主板照片 + 固件证据）

> 问题：除了拆 NAND 芯片读 flash，还有没有别的路能拿到车机内部数据或调试能力？
> 结论：**固件明确带调试串口（UART1/COM1）与 KITL over serial，内核是 debug 构建**；板子上没有引出的调试排针/丝印，需要从 i.MX31 的 UART1 球脚飞线。JTAG/OnCE 理论上也在，但同样没测试点。

---

## 1. 照片确认的硬件（4 张 PCB 照片）

| 器件 | 丝印 | 位置 | 说明 |
|---|---|---|---|
| 主控 | **SCIMX31LCVMF4CR2** | 照片 B 左中 | Freescale **i.MX31L**，ARM11，BGA |
| NAND | **S34ML08G101TFA00** | 照片 B 右中 | Spansion 8Gbit = **1GB SLC NAND**，TSOP-48 |
| 车控 MCU | **MC9S12XEP100VAL** | 照片 B 右下 / D | S12XE（VMCU），1N35H QMZRE1607A |
| 音频 codec | CS42448-CQZ | 照片 C | Cirrus Logic |
| CAN 收发 | TJA1043T | 照片 C 右下 | — |
| 电源 | MAX16991 等 | — | — |
| USB | 两个 USB-A 母座 | 照片 D 左侧 | **Host 口**，不是调试口 |
| 主连接器 | TYCO 黑色大连接器 | 照片 D 左下 | 车机线束，走 CAN/电源/音频等 |
| 板号 | 1000250-001-09 | 照片 B 顶部 / D 右上 | — |

- 板面**没有** TX/RX/JTAG/BDM 丝印或排针。
- 背面（照片 A）只有焊盘阵列：左上 2 列多行焊盘、底部两排焊盘，是连接器/通孔焊盘，不像调试头（`z_backtoppads.png`、`z_backtr.png` 已确认无丝印）。

## 2. 固件证据：调试功能确实存在

### 2.1 内核是 debug 构建（101 号文档已记）

- `WinCE501bHostCapture`、`HALRebootHandler: break into the debugger`、`TLSKERN_NOFAULT`；
- 注册表：`"DebugConfig"=dword:1`、`"DebugLevel"=dword:0x0000FFFF`、`"DebugSystems"=dword:0xFFFFFFFF`；
- 内核含 `kd.dll`（内核调试器）、`console.dll`、`CeLog.dll`、`osaxst0/1.dll`、`kcover.dll`。

### 2.2 KITL over serial 全套字符串（OAL / NK）

OAL 字符串里（`oal_strings.txt`）：

- `KitlSerialRecvRaw:  receive error` @0x03601C、`KITL: Got RESET command` @0x0318F8、`kernkitl.pdb` @0x037FF4、`!Unable to establish KITL connection with desktop!` @0x0314F6、`KITLRegisterClient`/`KITLSend`/`KITLRecv` 等；
- `OEMInitDebugSerial` @0x010191、`OEMWriteDebugByte` @0x0101A4、`EdbgOutputDebugString` @0x0101C3、`SysClockConfigBaud` @0x010604；
- `ERROR: Internal error. Check COM1 debug output` @0x0877A8（BLCOMMON 通用提示，暗示 COM1）。

NK 里也有 `iMx31BaudRate`。

### 2.3 OAL 符号表 + 外设地址表

OAL 符号表（`oal.bin` offset 0x10000 起，32 个符号，基址 0x88050000）：`OEMInitDebugSerial` 0x8805B854、`OEMWriteDebugByte` 0x8805B8E4、`NKDbgPrintfW` 0x8805B9AC、`EdbgOutputDebugString` 0x8805BB44、`BootloaderMain` 0x8805B554、`CheckSignature` 0x8805B4E0 等。

> ⚠️ 实测这些符号地址**不是函数入口**（都落在函数中间/末尾），只能粗定位，不能当入口用。

外设地址表（`oal.bin` 0x39d2ac–0x39d300，22 条 PC-relative `ldr` 引用）含：

| 寄存器 | 地址 | 含义 |
|---|---|---|
| 0x43F90040 | 文件偏移 0x39d2cc | UART1 UTXD |
| 0x43F94040 | 0x39d2d4 | UART2 UTXD |
| 0x43FB0040 | 0x39d2d8 | UART4 UTXD |
| 0x43FB4040 | 0x39d2dc | UART5 UTXD |

- **IPCMP 用 UART4**：注册表 `[HKEY_LOCAL_MACHINE\Comm\IPCMP\Parms]` `IoBaseAddress=0x43FB0000`、`iMx31BaudRate=0x1C200`(115200)、`InterruptNumber=0x2E`(46)，这是 CIP↔VMCU 的内部链路，不是调试串口。
- 剩下的候选是 **UART1（COM1）**，与 `Check COM1 debug output` 吻合；但固件里没有直接证据把 UART1 钉死为调试口。

### 2.4 USB 侧：没有设备模式调试栈

内核字符串 `ActiveSync` / `repllog` / `RNDIS` / `VCOM` / `USBFN` 全部 0 命中 → 没有编入 USB device 调试栈。主板 USB-A 是 Host 口，不能当串口用。

## 3. 不读片能走的路

| 路径 | 载体 | 可行性 |
|---|---|---|
| **① 调试串口 UART1/COM1** | i.MX31 UART1 TXD（BGA 球） | 需要找球脚飞线；接 3.3V USB-TTL，能看 boot log / 内核 DbgPrint。**最现实** |
| ② KITL over serial | 同 UART，需要 PC 端 Platform Builder/KDNET 匹配 | 能看到更多（KITL 可读内存），但要会话建立成功，且先确认 KITL 编进去了（字符串有，但未证明启用） |
| ③ JTAG/OnCE | i.MX31 ARM11 的 TCK/TMS/TDI/TDO/nTRST | 需要找球脚；有测试点就能读内存，但板子上没丝印 |
| ④ VMCU BDM | S12XE 的 BDM | 只能调 VMCU，对 CIP 无用 |
| ⑤ USB Host 口 | — | 不行（不是 device 调试口） |

## 4. i.MX31 引脚参考（web 资料，供飞线前核实）

- i.MX31 UART1_TXD 复用球：DEV-i.MX31 手册记 **C50**（14×14 封装），CM-i.MX31 载板连接器 K13；19×19 BGA 需查 datasheet 表 64/68 的 `TXD1/RXD1`。
- UART2_TXD：J14（UART2_0，NVCC8）。
- UART5_TXD：K8（USBH2_1 复用）。
- 板子上的 `SCIMX31LCVMF4CR2` 是 19×19 BGA（CVMF 封装），飞线前要按 19×19 表核对 TXD1/RXD1/CTS1 的球位。

## 5. 下一步

1. 在板上找 i.MX31 的 **UART1 TXD**（以及 RXD、GND）球脚或测试点——需要 19×19 BGA 球表 + 放大镜/万用表。
2. 接 3.3V USB-TTL，上电看有没有 boot log（115200 或 38400/57600 试）。
3. 如果能抓到日志，再看是否进 KITL 会话；KITL 需要 PC 端工具。
4. 若 UART1 无输出，再核对是不是 UART2 或别的（可以用 OAL 里 `SysClockConfigBaud` 的连接进一步确认波特率/UART）。

---

## 附：本轮存档

- 工具/中间产物：`D:\DSH\syncdev\artifacts\`（oal.bin、nk.bin、oal_strings.txt、nk_strings.txt、u1.py、g1–g16.py）
- 主板照片：`D:\Focus\模块逆向\APIM\windows侧\` 下（由用户提供）
- 相关文档：`101-Windows Automotive串口调试功能.md`、`91-读片计划-方案与成本.md`、`96-读片硬件清单与采购方案.md`

---

## 6. S12XE 能否飞线（2026-12-15 补充）

- `MC9S12XEP100VAL` = **LQFP-112，0.65 mm 脚距，20×20 mm**（NXP 封装页），四边引脚外露，**可以飞线**，比 BGA 容易得多。
- S12XE 自己的调试口是 **BDM 单线**：`BKGD/MODC` 引脚 + GND（RESET 可选），pseudo-open-drain、片内弱上拉，USB BDM pod（USBDM 等）可读写其 flash/RAM。
- 但 BDM 能拿到的只有 VMCU 自己的东西：其固件已从 VBF 解出（`apim_vmcu.bin` 309,610 B），做不出新东西；且若 Flash 安全位已置，BDM 读出全 FF，解除需全片擦除。
- PTU 的 AES-CCM 实现与密钥在 **i.MX31（WinCE）** 一侧（`AppLinkCoreApp.exe` / 注册表 `HKLM\Software\EB\DataPool`），不经过 VMCU → **飞 S12XE 对拿 PTU key / 让 GetDTCs 可调用没有直接帮助**。
- S12XE 周边可考虑的两个点：① S12XE 的 SCI 引脚连到 i.MX31 的 UART4（IPCMP 内部链路，115200，CIP 侧 0x43FB0000/IRQ46）——确认引脚后可监听 CIP↔VMCU 通信，但 IPCMP 主要是车辆数据/状态，不是 AppLink 策略；② 旁边的 TJA1043T 收发器引脚可引 CANH/CANL，读 DTC 直接插车 OBD 口发 UDS 0x19 更省事，不需要动 APIM 主板。
- 要碰 i.MX31 侧，仍是两条：拆 NAND（TSOP-48，比 BGA 好拆）或在板上找 i.MX31 UART1/OnCE 的测试点。
