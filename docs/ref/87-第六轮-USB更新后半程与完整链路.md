# 87 · 第六轮：USB 更新的后半程 —— 一条不需要密钥的完整链路

> 时间：2026-12-03 第六轮
> 目标：补上"谁处理 `install.lst`"这一环，判定 L6 是否可执行
> 结论：**找到了后半程**——`autoinstall.lst` 由 shell 在"USB 更新后首次重启"时触发，
> 走 WinCE cab installer，**全程没有验签字符串**；形成一条可执行的完整链路

---

## 1. USB 更新其实是两段

### 1.1 前段：`.sec` → ULDR（引导阶段，强校验）

`64` 号文已分析：VersionChecker 预检 + `ULDR_SBOOT::CheckSignature` + Ford PKI 链。
这一段的签名是硬的，绕不过。

### 1.2 后段：`autoinstall.lst` → shell → cab installer（**没有验签**）★

`extmavshell.exe` 里 `CDesktopWindow::handleFirstRebootAfterUsbUpdate`
的完整字符串集合（0x3900–0x4200，全部实取）：

```
CDesktopWindow::handleFirstRebootAfterUsbUpdate: auto-install successfully triggered
CDesktopWindow::handleFirstRebootAfterUsbUpdate: triggering auto-install failed!
CDesktopWindow::handleFirstRebootAfterUsbUpdate: file [%s] does not exists!
CDesktopWindow::handleFirstRebootAfterUsbUpdate: OEM update info in DPS set to [%u]
CDesktopWindow::handleFirstRebootAfterUsbUpdate: setting OEM update information in DPS failed!!
CDesktopWindow::handleFirstRebootAfterUsbUpdate: reading OEM update information from DPS failed!
\hard disk\autoinstall.lst
CDesktopWindow::isFirstRebootAfterUsbUpdate: OEM update info = [%u]
```

**这段里没有任何 `signature` / `verify` / `version check` / `invalid package` 字符串。**
它只做三件事：

```
1. 判断 \hard disk\autoinstall.lst 是否存在
2. 读写 DPS 里的 "OEM update info"（判断是不是"USB 更新的首次重启"）
3. 触发 cab 自动安装（成功/失败各一条日志）
```

配套消息：`CABInstallationFinished`、`CAB Execution Finished`
（shell 监听安装完成事件）。

### 1.3 DPS 是什么

```
AppLinkCoreApp.exe :  DPS.dll   DPS_GetPSN   DPS_GetDeviceIDs
DataManager.dll    :  DPSetValue / DPSetValueDWORD / DPSetValueString /
                      DPSetValueFloat / DPSetValueDouble  （及对应 Get）
```

→ **DPS 是带类型的持久化设置库**（与 DataPool 同级的存储），
"是否处于 USB 更新后首次重启"这个状态就存在它的 `OEM update info` 里。

---

## 2. 由此得到一条完整链路 ★

```
① 官方 .sec（原封不动，签名有效）
       ↓ ULDR 在引导阶段验签并刷入
② 列出要装的 cab 的 autoinstall.lst  ← 纯文本，可改
       ↓ 重启后 shell 读取并触发
③ cab 安装（WinCE cab installer）
       ↓ 每个 cab = 脚本 + MSCE 头（含目标目录）+ 载荷
④ 文件落到 MSCE 头指定的目录，载荷可以是任意文件（PE/DLL/文本）
```

**关键点**：第 ② 步的 `autoinstall.lst` 是**纯文本**，第 ③ 步的 cab 里
**没有签名**（`86` 号文实测 reserve 区只有长度元数据）。

所以：**保留官方 .sec 不动，把额外的 cab 加进 `autoinstall.lst`** ——
这就是一条不需要密钥、不需要破解、不需要拆机的投放通道。

---

## 3. 与 DSM 验签的关系（为什么能绕开）

| 校验点 | 位置 | 覆盖范围 |
|---|---|---|
| Ford PKI / VersionChecker | ULDR（引导） | **只覆盖 `.sec`** |
| DSM 图验签（`85` 号文） | `UpdateApp` + `UpdateValidator` | **只覆盖 `\*.pku` / `\*.pkg`** |
| cab 安装 | WinCE cab installer | **无签名字段可校验** |

Ford 的 USB 包里是 **`.sec` + `.cab`**，**没有 `.pkg`/`.pku`** ——
所以 DSM 图验签根本不参与 Ford 的这条更新流程。

> 这也解释了为什么 `UpdateValidator.log` 在我们的方案里是个"先读一次就能判定"的关键点
> （`85` §7）：如果日志里压根没有 DSM 记录，就印证了本节结论。

---

## 4. 仍未知 / 需台架确认

| 项 | 说明 | 怎么确认 |
|---|---|---|
| ULDR 是否校验 `install.lst`/`autoinstall.lst` | 文本文件，若有哈希得另有清单（包里没有） | 台架改一行试 |
| ULDR 是否把 U 盘文件复制到 `\hard disk\` | shell 读的是 `\hard disk\autoinstall.lst` | 台架读 `\hard disk\` 看有没有这个文件 |
| cab installer 是否接受**改过的 MSCE 目标目录** | 官方包都是 `\ULDR` | 台架放一个指向别处的 cab |
| 版本门禁是否允许重复/降级更新 | `VersionChecker` 会比对版本 | 台架上用同版本包试 |
| 车上那台（EV6T）能不能卡版本 | 车上 5.11，手上包是 5.8/5.9 | **车上不要试**；只做台架 |

---

## 5. 台架实验（修订为"最小可判定"）

### 5.1 第一步：只读观察（零风险）

1. 用**官方原包**在台架机上做一次正常升级
2. 升级后读这两处（串口 / 事后 dump）：
   - `\Release\UpdateValidator.log` → 有没有 DSM 记录
   - `\hard disk\autoinstall.lst` → 是否存在、内容是否与 U 盘上一致

**判定**：
- 无 DSM 记录 + `\hard disk\autoinstall.lst` 存在 → **§2 的链路成立**
- 有 DSM 记录 → cab 走了 DSM 图，L6 需要伪造签名 → 放弃

### 5.2 第二步：证明"能投放文件"

在 `autoinstall.lst` 里**追加一项**指向我们自己的 cab，cab 里只放一个
**无害的标记文件**（例如 `\ULDR\probe.txt` 内容为 "hello"）。

判定：升级后该文件出现在目标路径 → **投放能力成立**。

### 5.3 第三步：证明"能执行代码"

cab 里放一个最小 PE（WinCE ARM），MSCE 头指向 `\ULDR`。
若 shell/更新器会执行 `\ULDR` 里的程序（官方包的载荷就是 PE），
则 **代码执行成立** → 可以直接读 DataPool、改策略库。

### 5.4 第四步：改目标路径

改 MSCE 头的目录字段到 `\Windows\` 或其它路径，确认路径可控性。

---

## 6. 若链路成立，对"更新权限表"意味着什么

| 原方案 | 若 L6 成立后 |
|---|---|
| L1 需要 AES-CCM 密钥 | **不需要** |
| L2 需要拆机读 NAND / 编程器 | **不需要** |
| 做法 | 用 U 盘投放一个工具或直接投放修改后的策略数据 |

具体投放目标（待定，取决于文件路径）：
- 若策略表有落盘文件 → 直接替换
- 否则投放一个可执行体，由它调用 `DPSetValue*` / 写 DataPool
  （DataManager.dll 的 `DPSetValue` 系列正是现成的写接口）

---

## 7. 本轮产物

| 文件 | 内容 |
|---|---|
| `unpacked\06-tools\install_lst_ctx.py` | `install.lst`/`autoinstall` 在 shell 中的上下文 |
| `unpacked\06-tools\usbupdate_ctx.py` | `handleFirstRebootAfterUsbUpdate` 区域全量字符串 |
| `unpacked\06-tools\dps_probe.py` | DPS 组件与 `DPSetValue*` 写接口定位 |
| `sweep\install_lst_ctx.txt` / `usbupdate_ctx.txt` | 上述扫描结果 |
