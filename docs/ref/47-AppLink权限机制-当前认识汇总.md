# 47 - AppLink 权限机制：当前认识汇总

> 汇总自：`31`/`32`/`33`（早期从 AL 固件字符串侧提取）+ `44`（今天从 AN 固件 XPR 解出的策略表真值）
> 证据分级：★ = 今天从解压后的策略表**零错误**解出，★★ = 多语言文案实证，☆ = 早期字符串侧还原（可能有拼接噪声）

---

## 0. 一句话结论

**AppLink 的权限是「车机侧策略表 + 用户同意弹窗」两层，申请方不是 App 而是车机；
App 侧没有任何"申请权限"的 RPC，默认策略只授予一个功能组 `Base-4`，
而含车辆数据的那组 `Location-1` 定义了却**没有**默认授予。**

---

## 1. 授权流程：`MobileAppFullStartupStateMachine`

两版固件里都能提取到同一串状态名（`32` §1.3），顺序如下：

```
Executing
  → Authorization              ← 查策略表：这个 App 属于哪个 app_policy
  → Noted
  → GoToPermissions            ← 取该策略授予的 functional_groupings
  → Consent
  → EntryRequest
  → PolicyRejected             ← 策略不允许时的出口
  → GoToBluetoothConnection    ← AppLink 走 BT SPP，必须连上
  → RequestAppEntry
  → Failed
  → ActivateSource
  → CheckMobileUserConsentAppAuthorization   ★ 核心：查"用户是否已同意过"
  → WaitForPopup               ★ 需要同意时，弹窗等用户
  → Permission
  → Grant / Denied             ★ 用户按"同意 / 拒绝"
  → PersistenceScreenPush      ★ 把选择持久化（下次不再问）
  → Resume / DoesNotExist
  → Finish
  → Execute
  → FirstDeviceRegistration
```

**读法**：

1. `Authorization` 是**策略层**：按策略表决定这个 App 能用哪些功能组（不需要用户参与）。
2. `CheckMobileUserConsentAppAuthorization` 是**同意层**：在策略已允许的功能组里，
   再看是否需要用户点头。
3. `PersistenceScreenPush` 说明同意结果**落盘**，之后同一设备上的同一 App 不再重复弹窗。

---

## 2. 三层数据结构

### 2.1 `module_config`（★ 零错误解出）

```json
"module_config": {
  "preloaded_pt": true,
  "exchange_after_x_ignition_cycles": 100,
  "exchange_after_x_kilometers": 1800,
  "exchange_after_x_days": 23,
  "timeout_after_x_seconds": 60,
  "seconds_between_retries": [1, 5, 25, 125, 625],
  "endpoints": {
    "0x04": {"default": ["http://ivsu.software.ford.com/api/getsoftwareupdates"]}
  }
}
```

- `preloaded_pt: true` → 策略表是**预置**的，不从服务器下发。
- 唯一的 endpoint 是 **IVSU 软件更新**通道，不是策略下发通道。
- `exchange_after_x_*` 是策略表的「轮换周期」，在预置表模式下基本不触发。

### 2.2 `functional_groupings`（★ `Base-4` 部分零错误解出）

功能组 = 「一组 RPC + 每个 RPC 允许的 HMI 等级」。

```json
"functional_groupings": {
  "Base-4": {
    "rpcs": {
      "AddCommand":                 {"hmi_levels": ["BACKGROUND","FULL","LIMITED"]},
      "AddSubMenu":                 {"hmi_levels": ["BACKGROUND","FULL","LIMITED"]},
      "Alert":                      {"hmi_levels": ["FULL","LIMITED"]},
      "ChangeRegistration":         {"hmi_levels": ["BACKGROUND","FULL","LIMITED","NONE"]},
      "CreateInteractionChoiceSet": {"hmi_levels": ["FULL","LIMITED", …]},
      …
    }
  },
  "Location-1": {
    "user_consent_prompt": {
      "GetVehicleData": { "parameters": ["speed"] }
    }
  }
}
```

**`hmi_levels` 的语义**：同一个 RPC 在不同 HMI 等级下是否放行。

| 等级 | 含义（SDL 通用语义） |
|---|---|
| `FULL` | App 在前台、可交互 |
| `LIMITED` | App 在后台但仍可发通知类 RPC |
| `BACKGROUND` | App 在后台，只允许极少操作 |
| `NONE` | 不允许 |

注意 `ChangeRegistration` 四个等级全有（因为它要随时能改注册信息），
而 `Alert` / `CreateInteractionChoiceSet` 只有 `FULL`+`LIMITED`
（**后台不允许弹东西给用户**，符合安全设计）。

### 2.3 `app_policies`（☆ 字符串侧还原，新版 AN）

```json
"app_policies": {
  "default": {
    "keep_context": false,
    "priority": "NONE",
    "groups": ["Base-4"],
    "RequestType": ["LAUNCH_APP", "QUERY", "PROPRIETARY"]
  }
}
```

**这是整个权限机制最关键的一条：`groups` 只有 `Base-4`。**

- 没有具名 App 条目 → **没有白名单可言，没有 appID 可以冒充**
- `Location-1`（含 `GetVehicleData`/`speed`，且需要用户同意）**定义了但没有授予**
- `RequestType` 三种值来自 SDL 标准枚举

---

## 3. 同意弹窗的具体形态（★★ 多语言实证）

`consumer_friendly_messages` 里每条消息**恰好四个字段**：

| 字段 | 用途 |
|---|---|
| `tts` | 语音朗读版本（完整长句） |
| `textBody` | 弹窗正文（可滚动，含 `%appName%` / `%functionalGroupLabels%`） |
| `line1` | **软键第一行** |
| `line2` | **软键第二行** |

### 3.1 `line1`/`line2` 证明这是 4 寸 MFD 上的两行软键

| 语言 | line1 | line2 | 合起来 |
|---|---|---|---|
| cs-cz | `Udělit požad.` | `oprávnění?` | 授予所请求的权限？ |
| pt-br | `Conceder permissão` | `solicitada?` | 授予所请求的权限？ |
| pt-pt | `Conceder permiss.` | `solicitada(s)?` | 同上 |
| ru-ru | `Предост. заправш.` | `разрешения?` | 同上 |

合起来是一句「**授予所请求的权限？**」，配 Yes/No 两个软键。
**这直接排除了"App 侧对话框"的可能——同意动作只发生在车机上。**

### 3.2 正文全文（捷克语版，完整）

```
Aplikace %appName% žádá o oprávnění k použití následujících funkcí:
%functionalGroupLabels%.

Chcete-li tato nastavení zakázat nebo změnit, můžete kdykoli přejít do
nabídky nastavení mobilních aplikací jednotky SYNC. Přečtěte si všeobecné
smluvní podmínky a zásady ochany osobních údajů k dané aplikaci. Společnost
Ford neodpovídá za fungování aplikace. Při řízení spíše používejte hlasové
příkazy, pokud jsou k dispozici. Souhlasím a uděluji oprávnění.
```

译：

> 应用 `%appName%` 请求使用以下功能的权限：`%functionalGroupLabels%`。
> 要随时禁用或更改这些设置，请进入 **SYNC 的移动应用设置菜单**。
> 请阅读该应用的通用条款与隐私政策。Ford 不对应用的功能负责。
> 驾驶时请尽量使用语音命令。**我同意并授予权限。**

**信息量最大的两句**：
- 「请进入 **SYNC 的移动应用设置菜单**」→ 这就是**用户侧唯一入口**
- 「我同意并授予权限」→ 这是按 Yes 时的确认语

### 3.3 已有完整文案的语言

`cs-cz`（捷克）、`da-dk`（丹麦）、`pt-br`、`pt-pt`、`ru-ru`（俄）
→ 完整 JSON 见 `image_files/policy/messages/*.json`

### 3.4 镜像里能确认存在的其他语言

`es-es`、`es-mx`、`de-de`、`fr-fr`、`fr-ca`、`ar-sa`、`tr-tr`、`pl-pl`、`zh-cn`
（中文原文片段：`正在请求以下功能和数据的使用权限：…`）

---

## 4. 通知限流（★ 零错误解出）

```json
"notifications_per_minute_by_priority": {
  "EMERGENCY": 60,
  "VOICECOM": 20,
  "NAVIGATION": 15,
  "COMMUNICATION": 6,
  "NORMAL": 4,
  "NONE": 0
}
```

这是**防止 App 刷屏车机**的硬限流：每分钟允许的通知条数按优先级分档。
`NONE` 为 0 → 优先级 `NONE` 的 App 一条通知都不许发。

> 对做 App 有直接实际意义：`SubscribeButton` / `OnButtonEvent` 这类高频通知，
> 如果 `priority` 被判成 `NORMAL`，**每分钟超过 4 条会被丢**。

---

## 5. App 侧能做什么、不能做什么

| | |
|---|---|
| **能做** | `RegisterAppInterface` 注册；用策略授予的 RPC；通过 `OnPermissionsChange` **被动获知**权限变化 |
| **不能做** | 主动请求某个权限；查询自己的完整策略；指定自己属于哪个功能组；触发同意弹窗 |
| **没有的东西** | 任何 `RequestPermission` / `Consent` / `Grant` 类 RPC（RPC 全集里不存在） |

`EncodedSyncPData` 看起来像"给车机塞数据"，但它的用途是**把 App 的云数据中继到车机侧**，
和权限无关。

---

## 6. 已知的未知（要彻底确认还缺什么）

| 问题 | 缺什么 | 难度 |
|---|---|---|
| 策略检查在代码里具体在哪一层、怎么写的 | 需要 AppLink 实现的**可执行代码**（在镜像的 XPR 流里，当前解不出完整流） | 高 |
| 是否存在未公开的、能改策略的 RPC | 同上；目前只能确认**文档化的 RPC 全集里没有** | 中 |
| `RequestType` 三种值在代码里怎么用 | 同上 | 中 |
| 同意结果持久化在哪（注册表/文件） | 需要文件系统解出来 | 高 |
| `Location-1` 有没有办法被授予 | 需要策略写入路径 | 高 |

---

## 7. 对「能不能绕开」的工程判断

**协议层绕开：不成立。** 理由三条：

1. `app_policies.default.groups` 只有 `Base-4`，**没有具名 App → 没有可冒充的对象**；
   也没有 appID 机制可以被 exploit。
2. 同意动作只发生在车机侧（两行软键弹窗），App 没有触发或应答的通道。
3. 策略表是 `preloaded_pt: true`（预置），没有运行时下发通道可劫持。

**真正可动的杠杆（都在车机侧）：**

1. **车机 `SYNC mobile apps` 设置菜单** —— 官方设计的用户入口，逐 App 开关权限。
2. **同意弹窗本身** —— 首次连接时的 Yes/No，选 Yes 后由 `PersistenceScreenPush` 落盘。
3. **APIM 的 Direct Configuration**（UCDS / FORScan）—— 改 APIM 配置项
   （`GPSM Available`、`USB2 Available`、屏型等），属于另一条线，见 `35` 号文档。

**唯一可能"技术性绕开"的方向**：在车机上直接改策略表（把它改成
`app_policies.default.groups = ["Base-4","Location-1"]`）。
但要写它需要：解出文件系统 + 找到策略表在闪存里的位置 + 绕过签名/校验。
以目前进度，这属于高难度且高风险（改坏了 APIM 要刷回）。

---

## 8. 证据来源对照

| 结论 | 来源 | 强度 |
|---|---|---|
| 13 步授权状态机全序列 | `32`（从 AL 固件 VMS@ 的符号串提取） | ☆ |
| `module_config` 全部数值 | `44` / `analysis/policy_table_decoded.json.txt`（1703 字节零错误） | ★ |
| `notifications_per_minute_by_priority` | 同上 | ★ |
| `Base-4` 的 RPC 与 hmi_levels | 同上 + 多段拼接 | ★ |
| `app_policies.default.groups = ["Base-4"]` | `33`（`0x2A5282A` 处字符串还原） | ☆ |
| `Location-1` + `user_consent_prompt` | `33`（`0x2A42000` 区段） | ☆ |
| 弹窗四个字段结构 | `44` / `image_files/policy/messages/*.json` | ★★ |
| `line1`/`line2` = 两行软键 | 同上（多语言对照） | ★★ |
| 同意文案全文 | 同上（5 种语言完整） | ★★ |
| App 侧无申请 RPC | `32`（RPC 名全集）+ `33`（逐个排查） | ☆☆ |
| 策略表预置、无下发通道 | `44`（`module_config` 零错误） | ★ |
