# 55 — IMGFS 完全破解 + AppLinkCoreApp 策略检查层定位

> 2026-11-17 第五轮。这一份是决定性的：**文件系统解开了、AppLinkCoreApp.exe 的 3 MB 字符串段完整恢复、策略检查所在的函数被直接点名。**

---

## 1. 之前为什么一直失败（一句话）

IMGFS 分区在镜像里**不是**连续的裸数据，而是按 **`[2048 字节数据][u32 扇区号][u32 0xFFFBFFFF]`** 的
原始 NAND 形态存放的（每 0x808 字节一个单元）。

镜像头部只有 `0x00000000..0x00253F10` 那 1187 页带 `0xFFFBFFFD` 标签，
而 IMGFS 区用的是**另一个标签值 `0xFFFBFFFF`**，所以之前的 de-tag 逻辑完全没碰它，
把 OOB 标签当成数据一起喂给 XPR 解码器 —— 每 2048 字节就被 8 字节垃圾打断，必然失败。

**这就是「所有偏移都解不出 4 KB」的真正原因。不是加密，不是别的压缩算法，是没有抽 OOB。**

---

## 2. IMGFS 完整结构（已验证）

### 2.1 定位

| 项 | 值 |
|---|---|
| MBR 位置 | 镜像 `0x1BE` |
| 分区 1（IMGFS）| `Part_FileSystem = 0x25`，起始扇区 `0x6C0`，扇区数 `0x6580`（25984）|
| 分区大小 | `0x6580 × 2048 = 53,215,232 B`（50.8 MB）|

### 2.2 OOB 标签格式

```
偏移 +0x000 : 2048 字节扇区数据
偏移 +0x800 : u32 扇区号（从 0x6C0 开始连续）
偏移 +0x804 : u32 0xFFFBFFFF   ← 标记
```

重建方法（`imgfs_detag2.py` / `imgfs_read2.py`）：
```python
tags = 扫描 b'\xff\xff\xfb\xff'
idx  = u32 at (tag_pos - 4)
data = raw[tag_pos-4-0x800 : tag_pos-4]
det[(idx - 0x6C0) * 0x800 : ...] = data
```

实测：从 `0x3A0000..0x500000` 扫到 **690 个标签**，扇区号 `0x6C0 → 0x6C7`、`0x6CA → 0x6E7`……
完全连续（中间 `0x6C8/0x6C9` 两个块数据损坏，标签被毁）。

**分区首扇区（det 偏移 0）= IMGFS 头**，GUID `F8AC2C9D-E3D42B4D-BD30916E-D84F31DC`。

### 2.3 头（det 偏移 0，0x800 字节）

```
+0x00  GUID (16)
+0x10  version       = 1
+0x14  platformId    = 1
+0x18  clusterSize   = 1
+0x1C  headerSize    = 0x34
+0x20  clusterCount  = 32
+0x24  sectorSize    = 0x800  (2048)
+0x28  pageSize      = 0x1000 (4096)   ← 关键：解压页大小
+0x2C  "XPR\0"
+0x30  0x00077198    (ChunkSize)
+0x34  0x00000040
```

`imgfs.dll` 的数据区自己表明了格式名：**`ShadowROM`**，压缩 **`XPR`**，
字段名 **`CompressionType` / `ReservedBufferSize` / `ChunkSize`**。

### 2.4 模块记录（0x38 字节）

```
+0x00  u32  0x40
+0x04  u32  0xFFFFFEFB        ← 模块标记
+0x08  wchar[24]  文件名（如 "aacdmo.dll"）
```

### 2.5 Section 记录（0x34 字节）

```
+0x00  u32  0xFFFFF6FD        ← section 标记
+0x04  u32  0
+0x08  u32  ?                 （无实际用途，自指 +0x2C）
+0x0C  u32  名称长度（字符数，=4）
+0x10  wchar[8]  "S000" ~ "S004"
+0x18  u32  **原始（解压后）长度**
+0x1C  u32  **页描述符表在 det 中的偏移**
+0x20  u32  标志（0x40 / 0x80 / 0x100 / 0x1700 / 0xC0）
```

### 2.6 页描述符表（每项 8 字节）—— 最后一块拼图

```
+0x00  u16  **压缩后长度**
+0x02  u16  **原始长度**（除最后一页外恒为 0x1000 = 4096）
+0x04  u32  **压缩数据在 det 中的偏移**
```

**验证（三项独立吻合，不可能巧合）**

| 模块/section | 页表 sum(原始长度) | 记录里的长度 | 结果 |
|---|---|---|---|
| aacdmo.dll S000 | 4×4096 + 2636 = **0x4A4C** | 0x4A4C | ✔ 完全相等 |
| afd.dll S000 | **0x16F18** | 0x16F18 | ✔ 完全相等 |
| AppLinkCoreApp.exe S000 | **0x2DDFDC** | 0x2DDFDC | ✔ 完全相等 |

并且解码 `aacdmo` 第 2 页时消耗的源字节数 **2252** 恰好等于描述符里的压缩长度 `0x08CC`。

### 2.7 解码规则

- 每个描述符 = **一页 4096 字节的 XPR 流**，`limit = 原始长度`
- **按顺序解**，每页的窗口接续上一页的输出（`window=` 参数）
- 页与页之间源数据有少量对齐填充，所以**必须用描述符给的偏移，不能靠 `used` 累加**

`l2_xpr_file.xpr_decode(src, limit, window=b'')` 已支持预置窗口。

---

## 3. 提取结果

脚本：`imgfs_detag2.py` → `imgfs_read2.py` → `imgfs_all.py` / `imgfs_strings.py`

产物目录 `analysis\imgfs_out\`

| 文件 | 大小 | 内容 |
|---|---|---|
| `AppLinkCoreApp_exe_S000.bin` | **2,996,746 B** | 731/734 页精确解出，UTF-16 字符串表 |
| `AppLinkCoreApp_exe_S001.bin` | 53,168 B | 14/17 页 |
| `afd_dll_S000.bin` | 91,058 B | 22/23 页，ARM 密度 0.76~0.87 = 真代码 |
| `aacdmo_dll_S000.bin` | 82,756 B | 3/5 页 |
| `aacdmo_dll_S001.bin` | 272 B | 1/1 页 |
| `aacfilter_dll_S001/S002` | 1536 / 2136 B | 全部精确 |
| `adsws2inst_dll_S000` | 1388 B | 全部精确 |
| `afd_dll_S001/S002` | 1024 / 2992 B | 全部精确 |
| `AppLinkCoreApp_S000_utf16.txt` | 8,517 条 | 全部 UTF-16 字符串 |
| `AppLinkCoreApp_S000_ascii.txt` | 3,370 条 | 全部 ASCII 字符串 |
| `AppLinkCoreApp_S000_long.txt` | 86 条 | ≥200 字符长串 |
| `AppLinkCoreApp_S000_policy.txt` | — | 策略/权限/同意相关字符串 |

> 只重建了 689/25984 个扇区（2.7%），所以还有大量页因数据空洞解失败。
> 但**已有的部分足以定位全部关键逻辑**。

`afd.dll` 解出的符号证明代码解码是真的：
`Comm\AFD`、`Comm\Parms\Tcpip`、`GetAdaptersAddresses`、`iphlpapi`、
`EnableLLMNR`、`EnableMDNS`、`NameResolutionOrdering` —— 完全是 AFD 网络驱动的真内容。

---

## 4. ★ 策略检查在哪一层（用户最关心的问题）

### 4.1 点名到函数

全部位于 **`AppLinkCoreApp.exe`**，源码路径也带出来了：

```
c:\msauto20.pdk\public\applink_core_impl_zork\oak\src\policytablemanagerservice\commandtable.cpp
c:\msauto20.pdk\public\applink_core_impl_zork\oak\src\policytablemanagerservice\policytablemanagerservicemessageaccessorscreator.cpp
```

**强制检查点在 `CommandTable` 类**：

```
CommandTable::getCommandsFromPolicyTable
CommandTable::getCommandConsent
CommandTable::getCommandAllowed                      ← ★ 最终判定
    "CommandTable::getCommandAllowed: cmdPermission=dataPermission=%s"
    "CommandTable::getCommandAllowed: cmdConsent=%s -> cmdPermission=%s"
    "CommandTable::getCommandAllowed: dataPermission=%s"
    "CommandTable::getCommandAllowed: Error retrieving permission data from Command Table -- AppId: %d"
    "CommandTable::getCommandAllowed: Error reading data consent in Command Table -- AppId: %d"
```

支撑层：

```
PTMS: Retrieving permissions from Policy Table -- AppClassId: %s
PTMS: %s  Failed to read consent groups in app policy -- AppClassId: %s
PTMS: No data consent found in Command
PTMS: Updating Command Table from Policy Table for app %d
PTMS: Illegal appId  %d
```

### 4.2 数据模型

```
enum ConsentStatus              ← 三种以上取值
struct ConsentRecord
map<CString, enum ConsentStatus>                    ← 每组一个同意状态
map<int, map<CString, ConsentStatus>>               ← AppId → 组 → 状态
vector<enum ConsentStatus>
```

判定逻辑：**`cmdConsent` 与 `dataPermission` 两个来源合成 `cmdPermission`**，
任何一个为否就拒绝。

拒绝时的消息：`authorization denied` / `access permission denied` / `RequestDenied`。

### 4.3 ★★ 没有签名验证

在整个 3 MB 字符串段（8517 条 UTF-16）里：

| 关键字 | 命中 |
|---|---|
| `signature` | **0** |
| `public_key` | **0** |
| `SHA256` | 0 |

→ **策略表更新没有签名校验环节。** 只要能喂进一份 PT，内容就是权威。

### 4.4 ★★ 固件自带的策略表 JSON schema（原文，0x844F6，1874 字节）

这就是它解析策略表用的结构，**里面直接写着绕过抓手**：

```json
{"policy_table":{
  "module_config":{
    "exchange_after_x_ignition_cycles":"INTEGER",
    "exchange_after_x_kilometers":"INTEGER",
    "exchange_after_x_days":"INTEGER",
    "timeout_after_x_seconds":"INTEGER",
    "seconds_between_retries":["INTEGER"],
    "OPTIONAL":{"vehicle_make":"STRING","vehicle_model":"STRING","vehicle_year":"STRING"},
    "endpoints":{"0x07":{"default":["STRING"]},
                 "<service type>":{"default":["STRING"],"<app id>":["STRING"]}},
    "notifications_per_minute_by_priority":{
      "EMERGENCY":"INTEGER","NAVIGATION":"INTEGER","COMMUNICATION":"INTEGER",
      "NORMAL":"INTEGER","NONE":"INTEGER"}},
  "functional_groupings":{
    "<functional grouping>":{
      "OPTIONAL":{
        "user_consent_prompt":"MESSAGE_ID",
        "rpcs":{"<rpc name>":{
          "OPTIONAL":{"parameters":["STRING"]},
          "hmi_levels":["HMI_LEVEL"]}}}}},
  "OPTIONAL":{"consumer_friendly_messages":{
    "version":"STRING",
    "messages":{"<message code>":{"languages":{"<language identifier>":{
      "OPTIONAL":{"tts":"STRING","label":"STRING","line1":"STRING","line2":"STRING"}}}}}}},
  "app_policies":{
    "device":{"keep_context":"BOOLEAN","steal_focus":"BOOLEAN","priority":"APP_SCHEME",
              "default_hmi":"HMI_LEVEL","groups":["FUNCTIONAL_GROUP"],
              "OPTIONAL":{"preconsented_groups":["FUNCTIONAL_GROUP"]}},
    "default":{"keep_context":"BOOLEAN","steal_focus":"BOOLEAN","priority":"APP_SCHEME",
               "default_hmi":"HMI_LEVEL","groups":["FUNCTIONAL_GROUP"],
               "OPTIONAL":{"preconsented_groups":["FUNCTIONAL_GROUP"]}},
    "<app>":{"keep_context":"BOOLEAN","steal_focus":"BOOLEAN","priority":"APP_SCHEME",
             "default_hmi":"HMI_LEVEL","groups":["FUNCTIONAL_GROUP"],
             "nicknames":["STRING"],
             "OPTIONAL":{"preconsented_groups":["FUNCTIONAL_GROUP"]}},
    "<revoked_app>":null,
    "<default_app>":"STRING"}}}
```

### 4.5 由此得到的具体绕过路径（按可行性排序）

1. **`app_policies.default.groups`** —— 我们只能以 `default` 身份注册。
   把 `default.groups` 从 `["Base-4"]` 扩到包含 `"Location-1"` 等组，
   则**所有** RPC 立即可用，无需任何弹窗。
2. **`preconsented_groups`** —— 把目标组写进 `default.preconsented_groups`，
   直接跳过 `user_consent_prompt` 的弹窗环节（这正是当前 `WaitForPopup` 永不进入的原因反过来的利用）。
3. **`functional_groupings.<组>.rpcs` 里加 RPC + `hmi_levels`** —— 把
   `GetVehicleData` / `DiagnosticMessage` / `EncodedSyncPData` 塞进 `Base-4`，
   并给出 `["BACKGROUND","FULL","LIMITED","NONE"]` 全档位。
4. **`"<default_app>":"<appid>"`** —— 让 `default` 继承某个高权限 app 的策略。
5. **`<revoked_app>: null`** —— 反向操作，可探测策略表是否被真正加载。

### 4.6 投递通道

- `OnEncodedSyncPDataNotificationExecution`（`onencodedsyncpdatanotificationexecution.cpp`）
  确实存在 → HU 会处理服务端下发的 policy 数据。
- `PolicyTableManagerService::getUrlForPolicyTableExchange` /
  `onPolicyTableExchangeRequest` / `PolicyTableWriter::requestPolicyTableExchange`
  → 主动请求交换的路径也在。
- `PolicyTableWriter::clearUserConsents` / `updateUserConsentsForAllGroups`
  → 清零/批量改写用户同意状态的两个函数，是本地态覆盖的入口。
- **`SystemRequest` / `OnSystemRequest` 命中 0 次** → 这个 build 用的是
  AppLink 1.x 的 `EncodedSyncPData` 那一代，**没有 SDL 5.0 的 SystemRequest**。
  （之前以为两者都有，是误判 —— 那是明文 `.sec` 里别的模块的串。）

---

## 5. 顺手挖到的其他硬货

- **CAN 信号 ID**（模板参数形式）：
  `OdometerData,156016,327755`、`BodyInformationData,156004,327740`、
  `BodyInfo_HS3Data,156005,327741`、`ClusterModeStatusData,156003,327747`
- `VehicleDataServices::Odometer::OdometerData` 等 `CanSignalChangedMessageAccessor` 实例
- `MobileAppsEOLEnabled` 注册表项 + `MobileApps enabled/disabled via EOL` 日志
  → **AppLink 有一个 EOL（feature flag）总开关**，这是最省事的潜在开关。
- `RegisterAppInterfaceExecution` 的完整流程函数：
  `firstTimeRegistrationFlow` / `attemptReregistration` /
  `extractAppTableValuesFromDeviceInfo` / `sendRapiDataInternal` / `createCommonTableEntries`
- `AppLink_UI` / `AppLink_Core` 两个构建标签
- 完整源码树根：`c:\msauto20.pdk\public\{applink_core_if_zork, applink_core_impl_zork, system_framework_if_zork, ...}`

---

## 6. 复现命令

```powershell
$env:PYTHONPATH='D:\DSH\SyncFirmware\analysis\pylibs'
cd D:\DSH\SyncFirmware\analysis
python imgfs_detag2.py     # 抽 OOB，重建 imgfs_part.bin（52 MB）
python imgfs_mods.py       # 列出 7 个模块 + 全部 section 及覆盖情况
python imgfs_strings.py    # 按页表解码 AppLinkCoreApp 并抽 UTF-16 字符串
python imgfs_grep.py       # 关键字命中
```

## 7. 还差什么

- 只重建了 2.7% 的扇区。**把 `srpx_image.bin` 里 IMGFS 段（`0x3A4208` 起约 53 MB）全部按
  `0xFFFBFFFF` 标签重建，就能拿到 100% 的分区**，然后 `AppLinkCoreApp` 全部 734 页
  和代码段 S001/S002 都能完整解出 —— 到那时就可以直接反汇编 `CommandTable::getCommandAllowed`。
- 还需要 `.text` 段（S001 的 0xF400 页表里有很多页落在空洞里）。

---

## 8. 第六轮补完：每页是独立的流 + 代码段拿到了

### 8.1 一个关键修正

**每一页的 XPR 流是完全独立的**，用空窗口就能解出来。
之前我让窗口在页之间累积，结果只要有一页解码失败（数据空洞），
它的垃圾输出就成为后续所有页的字典 —— 后面的页虽然照样"解出 4096 字节"，
内容却全是错的。

所以最终规则非常简单：

> 每个页描述符 = 一个自包含的 XPR 流。
> xpr_decode(det[src:], uncompSize) —— 窗口永远留空。

### 8.2 全分区重建

imgfs_rebuild_full.py：全镜像扫 FF FB FF FF 标签，按扇区号回填。
得到 **13,967 / 25,984 扇区（53.8%）**，比先前的 689 扇区（2.7%）大幅提升。

注意：镜像里同一个扇区号会出现多次（约 530 个重复），
盲目"取第一个"会把部分区域带偏。最终用的是
imgfs_part_merged.bin = 以已验证的 689 扇区版为底、空洞用全量版补。

### 8.3 最终产物

| 文件 | 大小 | 说明 |
|---|---|---|
| **imgfs_out\AppLinkCoreApp_code.bin** | **1,896,448 B（1.81 MB）** | ★ **463 个 ARM 代码页，密度 0.82** |
| imgfs_out\AppLinkCoreApp_exe_S000.bin | 2,660,049 B | 571/734 页精确，含字符串段 |
| imgfs_out\AppLinkCoreApp_exe_S002.bin | 102,873 B | 24/29 页，数据段 |
| imgfs_out\AppLinkCoreApp_S000_utf16.txt | 4,473 条 | UTF-16 字符串 |

首段代码反汇编（页 #181 起）：

`
10000000  mov      r0, r5
10000004  bl       #0xffffce4
10000008  bl       #0x10003968
1000000C  cmp      r4, #0
10000010  beq      #0x10000024
10000014  mov      r0, #0
10000018  pop      {r4, r5, lr}
1000001C  bx       lr
`

标准 WinCE C++ 函数，pop {r4,r5,lr} / bx lr 收尾完全正常。

### 8.4 S000 是混合段

| 页范围 | 内容 |
|---|---|
| 0 ~ 180 | UTF-16 字符串 / 调试信息 / RTTI 名字 |
| **181 ~ 734** | **ARM 代码**（463 页密度 > 0.55） |

WinCE 的模块把 .text、.rdata、.reloc 揉在一个 section 里，
所以"字符串段后面才是代码"。

### 8.5 现在可以做什么

有了 AppLinkCoreApp_code.bin（1.81 MB ARM），
就可以用 dasm_at.py / capstone 全量反汇编，
然后通过字符串表中的**日志文本**（如
"CommandTable::getCommandAllowed: cmdConsent=%s -> cmdPermission=%s"）
去反查引用它的代码 —— WinCE 的日志调用会把格式串地址作为 ldr rX,[pc,#imm] 加载，
所以**格式串和代码在同一镜像里，xref 是可行的**。

这一步就能定位到 CommandTable::getCommandAllowed 的机器码，
看清楚它到底是有条件跳转还是返回码判定 ——
**这就是"绕开策略检查"的最后一段路。**
