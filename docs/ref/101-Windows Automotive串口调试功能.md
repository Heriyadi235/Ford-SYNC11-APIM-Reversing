# 101 · Windows Automotive 的串口/调试功能：内核是 debug 构建

> 问题：系统有没有串口/调试功能？能不能把主板的 USB 连到电脑？
> 结论：**有调试功能，而且是 debug 构建；但传输走串口 UART，不走 USB。**

---

## 1. 更正之前的一个错误结论

doc 93 §7.3 曾断言"镜像里没有任何调试入口（KITL/OEMDebug/cmd.exe 全 0 命中）"。
那是**只扫了 IMGFS 那 50 MB**。上一轮解出 XIP 内核后（`binfs_xip.bin` + `kernel_strings.txt`），
证据完全不同了。

## 2. 内核是 debug 构建的证据

| 证据 | 出处 | 含义 |
|---|---|---|
| `WinCE501bHostCapture` | kernel_strings 0x04D0EC | **Host Capture** 调试串，说明内核带宿主捕获/调试 |
| `HALRebootHandler: break into the debugger for CPM errors` | 0x004061 | 出错时**断进调试器** |
| `HALRebootHandler: not to reboot now since debugger is loaded` | 0x0040D9 | 调试器已加载的判定 |
| `TLSKERN_NOFAULT set... bypassing kernel debugger` | 0x001D20 | TLS 内核调试开关 |
| `"DebugConfig"=dword:1` | 0x30BF5E | **调试开启**（.reg 片段） |
| `"DebugLevel"=dword:0000FFFF` | 0x3124FA | 全级别调试 |
| `"DebugSystems"=dword:FFFFFFFF` | 0x31253C | 全系统调试 |
| `"DebugBreakPoint"=dword:00000000` | 0x312582 | — |

### 内核模块里的调试组件（`module_names.txt` 已列）

```
kd.dll        ← 内核调试器（Kernel Debugger）
console.dll   ← 控制台驱动（Drivers\Console 注册表项也在）
CeLog.dll     ← CE 事件日志
osaxst0.dll / osaxst1.dll  ← OS Access（调试接口）
kcover.dll    ← 内核覆盖统计
```

---

## 3. 传输方式：串口 UART，不是 USB

关键证据在**引导链/OAL**里（doc 99 README 已记）：

> `.sec` 0x00040000..0x004E0000 = Bootloader/OAL，含 `OEMInitDebugSerial`、`g_oalAddressTable`、
> `SETUP_ISR_FIQ_HANDLERS`、`mmuSetup`。

`OEMInitDebugSerial` 就是 WinCE 经典的**调试串口初始化**——内核的 DbgPrint/DEBUGMSG 输出、
KITL 的 kdp 协议，默认都挂在这个 UART 上。

而 USB 侧：内核字符串里 **`ActiveSync` / `repllog` / `RNDIS` / `VCOM` / `USBFN` 全部 0 命中**，
说明这个镜像**没有编入 USB 设备模式调试栈**。

---

## 4. 关于"把 USB 连电脑"

| 问题 | 答案 |
|---|---|
| 主板上那个 USB 口是什么 | **USB Host 口**（接手机/媒体/U盘用的），不是 device/调试口 |
| 把它连电脑能出调试吗 | **不能**。PC 得扮演"被 host 的设备"才行，而 PC 不是 USB 外设 |
| 有没有 USB 设备模式 | 镜像里没有 ActiveSync/RNDIS/VCOM → 没编进去 |

所以"USB 连电脑当串口"这条路，在这台机器上**不通**。

---

## 5. 真正能碰到的调试入口（按可行性）

| 路径 | 载体 | 状态 |
|---|---|---|
| **调试串口 UART** | i.MX31 的 UART1（OEMInitDebugSerial 配的那根），板上应有 TXD/RXD 测试点 | 需要找到物理测试点（没原理图就得拿万用表/示波器点） |
| **OnCE / JTAG** | ARM11 调试口（TDI/TDO/TMS/TCK/nTRST） | doc 91 R2，同样要找测试点 |
| VIP 的 BDM | S12XE 后台调试口 | 对 CIP 无意义 |

---

## 6. 局限（别期望过高）

1. WinCE 调试串口默认是**内核日志输出**（DbgPrint 那些 boot log），**不是交互式 shell**——
   镜像里没有 `cmd.exe`，`console.dll` 只是控制台驱动，不是 shell。
2. 真正能"读内存/改内存"的是 **KITL**（需要 PC 端 Platform Builder + 匹配的 transport），
   内核有没有把 KITL 编进去、走的什么 transport，需要进一步在 `kd.dll`/OAL 里确认。
3. 即便只有单向日志，对"看启动过程、看 OAL 打印、看异常"也有价值，但别指望能敲命令。

---

## 7. 一句话

这台机器的内核是 **debug 构建**（DebugConfig=1 + DebugLevel=0xFFFF + kd.dll + console.dll），
调试通道是**串口 UART**（OEMInitDebugSerial 在 OAL 里），不是 USB。
想要用上它，下一步是**在 E1BT-PA V2.02B 板上找到 i.MX31 的调试 UART 测试点**。
