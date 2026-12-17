# 84 · 第三条替代通道：USB 更新包（格式已完全解开）

> 时间：2026-12-03 第三轮
> 目标：找不依赖"已停用的 HTTP 服务"、也不依赖 SyncP 密钥的替代通道
> 结论：**USB 更新包格式已完全掌握**，且它能在车机上**投放文件并执行 PE**
> 唯一未知：**更新流程是否校验 cab 签名**（台架可测）

---

## 1. 为什么盯上 USB 通道

`install.lst` + `SyncMyRide\*.cab` 是**本地**处理流程，完全不依赖服务器。
若这条链路不做签名校验，它就是一个现成的"文件投放 / 代码执行"接口 ——
可以用来直接写 DataPool、改策略库，或取密钥。

---

## 2. 包结构（已完全解开）★

### 2.1 顶层

```
install.lst / autoinstall.lst        ← 纯文本，列要装的包
SyncMyRide\
  EV6T-14D544-AL.sec   (707 MB)      ← 系统镜像（已有 Ford 签名门禁，64 号文）
  <part>-14D546-XX.cab (6 个)        ← 功能包，标准 Microsoft CAB（MSCF）
```

`install.lst` 内容（Windows Mobile for Automotive 5.8）：

```
[Windows Mobile for Automotive 5.8]
Item1 = 8L2T-14D546-AF
Open1 = SyncMyRide\8L2T-14D546-AF.cab
Item2 = E1BT-14D546-EA
...
```

### 2.2 cab 内部（用 `expand -D` 直接可列）

每个 cab 固定是 **3~5 个文件**，命名有规律：

```
000setup.001          ← 安装脚本（纯文本）
<NAME>.000            ← WinCE CAB 头（MSCE 签名）
<NAME>.999            ← 载荷（MZ = PE 文件）
```

### 2.3 `000setup.001`（安装脚本）全文

```
;
; Copyright (c) Microsoft Corporation.  All rights reserved.
;
AllowStorageCard = 1
TRANSIENT = 1
FORCE = 1
OEMSTRING = E1BT-14D546-AA         ← 这里就是件号
```

### 2.4 `<NAME>.000` 是 WinCE `MSCE` 头 —— **它指定了安装目标**

E1BT-14D546-AA.cab 的头（159 字节）里的可打印内容：

```
MSCE ...  "usb_osinstall"  "Ford"  "\ULDR"  ...  "setup.cfg"
```

E1BT-14D546-DA.cab 的头（184 字节）：

```
MSCE ...  "UldrUpdate"  "Ford"  "\ULDR"  ...  "setup.cfg"  "MavMinPopup.dll"
```

→ **每个 cab 声明：厂商名 / 目标目录 `\ULDR` / 要落地的文件名**。
`<NAME>.999` 就是那个文件的真实内容（DA 包里是 105,928 字节的 PE DLL）。

### 2.5 六个人的包各装什么

| cab | 内部条目 | 猜测用途 |
|---|---|---|
| `E1BT-14D546-AA` | `USB_OS~1` → 11 KB PE | USB 安装引导 |
| `E1BT-14D546-DA` | `ULDRUP~1`(105 KB PE) + `MAVMIN~1`(25 KB) | ULDR 更新 + MavMinPopup.dll |
| `E1BT-14D546-EA` | `VERSIO~1` + `DISABL~1` + `MAVMIN~1` | 版本/禁用开关 |
| `E1BT-14D546-JB` | `PREUPD~1` + 一堆 `XX_99~1.0NN` | 升级前(pre-update)资源 |
| `E1BT-14D546-KB` | `POSTUP~1` + 一堆 `XX_99~2.0NN` | 升级后(post-update)资源 |
| `8L2T-14D546-AF` | `INSTAL~1` | 安装器 |

---

## 3. 更新框架（XIP 里的官方配置）★

```
[HKLM\...\ShadowROM\ImageUpdate]
  UpdateApp:
      InputFileName      = UAInput.000
      OutputFileName     = UAOutput.000
      RAMTempDir         = \UATemp
      PersistentTempName = UATemp
      UpdateSettingsDir  = IUSettingsBackup
      ValidatorLogPath   = \Release\UpdateValidator.log     ← 存在"校验器"
      UpdateAppLogPath   = \OSRoot\UpdateApp.log
      DisplayDLL         = "uldrui.dll"
分区表: 01FATFS / 04FATFS / 06FATFS / 07NTFS
```

**这告诉我们**：
- 升级由 `UpdateApp` 执行，输入 `UAInput.000`、输出 `UAOutput.000`
- **有一个 `UpdateValidator`**，日志写在 `\Release\UpdateValidator.log`
- 界面是 `uldrui.dll`

---

## 4. 唯一未决：cab 到底验不验签？

### 4.1 支持"不验签"的迹象

- 包根目录**没有任何签名文件**（只有 `install.lst` + `.sec` + `.cab`）
- 六个 cab 都是**标准 MSCF**，用系统 `expand` 就能完整解出，无自定义包装
- `000setup.001` 是**纯文本**脚本，无摘要/签名字段
- cab 内只有 `脚本 + MSCE 头 + PE 载荷`，**没有 detached signature 条目**

### 4.2 支持"验签"的迹象

- XIP 里确有一个 `UpdateValidator`（尽管本体不在我们解出的镜像里）
- `.sec` 有完整 Ford PKI 签名门禁（`64` 号文），说明福特是有能力做校验的
- 整个升级流程由 ULDR 引导，天然适合在入口统一校验

### 4.3 结论：静态分析到此为止，必须台架实测

我找不到校验器本体（不在 `binfs_xip.bin`、不在 61 个 imgfs 模块、不在 991 MB 主镜像）。
**在没有它的情况下断言"cab 不验签"是不负责任的。**

---

## 5. 台架验证方案（备件机，可牺牲）

### 5.1 目标
回答两个问题：
1. 未签名的 cab 会不会被应用？
2. `MSCE` 头里的目标路径能不能被我们改（`\ULDR` → 其它目录）？

### 5.2 最小实验（按风险递增）

| 步 | 做什么 | 期望信息 |
|---|---|---|
| **A** | 直接把**官方原包**放到 U 盘，走一次正常升级 | 确认台架机的升级流程能跑通（基线） |
| **B** | 把**一个 cab 改坏一个字节**（不动签名以外的东西），再升级 | 若有完整性校验 → 报错；若没有 → 说明至少无 CRC 级校验 |
| **C** | 用官方 cab 的原样内容**重新打包**成新 cab（同名同内容） | 若被拒 → 有签名/哈希绑定；若通过 → **cab 可被我们重新生成** |
| **D** | 在 C 通过的前提下，把 `<NAME>.999` 换成自己的 PE，目标仍 `\ULDR` | 若被执行 → **拿到车机上的代码执行** |
| **E** | 把 `MSCE` 头里的目标目录改成别的（如 `\Windows\`） | 确认路径可控性 |

### 5.3 安全边界

- **只对台架备件机做**（`E1BT-PA V2.02B`）
- 车上那台（`EV6T`）**一次都不试**（`72` §13 红线）
- 每步之前先完整备份该单元当前可读的一切（若有串口/JTAG）
- 预期风险：台架机变砖 —— **这正是台架存在的意义**

### 5.4 如果 D 成功，方案会怎么变

那就不需要：
- ❌ 等密钥（L1）
- ❌ 拆机读 NAND 找编程器（L2 原方案）

而是变成：**用 U 盘投放一个 DLL/工具 → 在车机上直接读写 DataPool/策略库**。
这会是"给老旧车机更新权限表"的**最短路径**。

---

## 6. 对总体方案的增补

`82` 号文的路线表新增一条：

| 层 | 路线 | 需要密钥 | 需要台架 | 现状 |
|---|---|---|---|---|
| **L6** | **USB 更新包投放文件/执行代码** | 否 | **是（仅验证）** | **格式已完全解开**；签名校验未知 |

优先级建议：**L6 的验证成本低于 L2**（U 盘 vs 拆机读片），且若成功则覆盖 L2。
所以台架第一步应该是 **§5.2 的 A→C**，而不是先买 TSOP 编程器。

---

## 7. 一个必须记住的假线索

XIP 注册表里有 `"ValidateSaTa"=dword:0`，看着像"关闭校验"的开关。
它的上下文是：

```
[HKEY_LOCAL_MACHINE\Drivers\BuiltIn\ISO15765R]
    "ForceExclusiveTA"=dword:0
    "ValidateSaTa"=dword:0
```

**这是 CAN 诊断驱动（ISO 15765）的目标地址校验，与固件签名无关。** 别被它误导。

---

## 8. 本轮产物

| 文件 | 内容 |
|---|---|
| `样本\extracted\cabs\*.cab` | 6 个官方功能包 |
| `样本\extracted\cab_aa\` / `cab_da\` | 两个包解出的内部结构 |
| `unpacked\06-tools\updater_map.py` / `updater_strings.py` / `upd_comp.py` | 更新器组件定位 |
| `unpacked\06-tools\validator_ctx.py` / `sata_ctx.py` | 校验器与假线索的取证 |
| `sweep\updater_map.txt` / `updater_strings.txt` / `update_components.txt` / `validator_ctx.txt` | 扫描结果 |
