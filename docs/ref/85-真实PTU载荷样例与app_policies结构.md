# 85 — 真实 PTU 载荷样例：`app_policies` 终于解开了

> 来源：`sdl_hmi` 仓库 hotfix 分支的
> [`IVSU/POLICY_UPDATE_TEST`](https://github.com/smartdevicelink/sdl_hmi/blob/hotfix/policy_table_update/IVSU/POLICY_UPDATE_TEST)
> 这是一份**真实形态的策略表更新载荷**（明文 JSON）。
> **它解决了纠缠很久的那个问题：`app_policies` 到底怎么组织。**

---

## 0. 头号结论

**预置策略表的 `app_policies` 里只有三个条目，没有任何 per-app 定义：**

```json
"app_policies": {
  "default": {
    "keep_context": false,
    "steal_focus": false,
    "priority": "NONE",
    "default_hmi": "NONE",
    "groups": ["Base-4"]
  },
  "device": {
    "keep_context": false,
    "steal_focus": false,
    "priority": "NONE",
    "default_hmi": "NONE",
    "groups": ["DataConsent-2"]
  },
  "pre_DataConsent": {
    "keep_context": false,
    "steal_focus": false,
    "priority": "NONE",
    "default_hmi": "NONE",
    "groups": ["BaseBeforeDataConsent"]
  }
}
```

**⇒ 我之前（文档 80）的推断被证实了：预置表里根本没有按 App 的条目。
App 专属策略只能靠 PTU 下发。**

**⇒ 也解释了文档 57 的困境**：我们在镜像里怎么找都找不到 `app_policies` 的
per-app 内容 —— **因为它本来就不存在**。不是解码失败，是数据形态如此。

---

## 1. `app_policies` 的完整结构

### 1.1 三个固定键

| 键 | 含义 | `groups` |
|---|---|---|
| `default` | 普通 App 的兜底策略 | `["Base-4"]` |
| `device` | 设备自身 | `["DataConsent-2"]` |
| `pre_DataConsent` | 用户还没同意数据授权时 | `["BaseBeforeDataConsent"]` |

三者字段完全相同，都是五个：

```
keep_context     bool    是否保持 HMI 上下文
steal_focus      bool    是否抢占焦点
priority         enum    NONE / NORMAL / COMMUNICATION / NAVIGATION / VOICECOM / EMERGENCY
default_hmi      enum    NONE / BACKGROUND / LIMITED / FULL
groups           [string] 引用的 functional_groupings 组名
```

**注意：这份样例里没有 `nicknames`，也没有 `preconsented_groups`。**
说明这两个字段是**更晚版本才加的**（或只在特定场景出现）。
—— 这正好修正了我之前"`app_policies` 一定含这五个子字段"的过度概括。

### 1.2 这个结构说明了什么

```
App 注册
  → 车机拿到 appID
  → 在 app_policies 里找：先找 appID 专属段，找不到 → 落 "default"
  → default 的 groups = ["Base-4"]
  → 去 functional_groupings["Base-4"].rpcs 拿 RPC + hmi_levels
  → 生成 OnPermissionsChange
```

**⇒ 这就是"你车上只拿到 Base-4 那 43 个 RPC"的完整解释链。**

---

## 2. ★ 这份样例几乎就是你车机的策略表

比对三个版本：

| 项 | SDL develop 分支 | **本样例（sdl_hmi）** | **你的车机** |
|---|---|---|---|
| `exchange_after_x_ignition_cycles` | 100 | **100** | **100** ✅ |
| `exchange_after_x_kilometers` | 1800 | **1800** | **1800** ✅ |
| `exchange_after_x_days` | 30 | **20** | **23**（福特改）|
| `timeout_after_x_seconds` | 60 | **60** | **60** ✅ |
| `seconds_between_retries` | [1,5,25,125,625] | **同** | **同** ✅ |
| `notifications_per_minute_by_priority` | 有 PROJECTION | **无 PROJECTION** | **无 PROJECTION** ✅ |
| `endpoints["0x07"]` | `x.x.x.x` 占位 | **`http://policies.telematics.ford.com/api/policies`** | **同** ✅ |
| `endpoints["0x04"]` | `x.x.x.x` 占位 | **`http://ivsu.software.ford.com/api/getsoftwareupdates`** | **同** ✅ |

### 2.1 ★★ 端点 URL 逐字符吻合

样例里：

```json
"endpoints": {
  "0x07": { "default": ["http://policies.telematics.ford.com/api/policies"] },
  "0x04": { "default": ["http://ivsu.software.ford.com/api/getsoftwareupdates"] },
  "queryAppsUrl": { "default": ["http://sdl.shaid.server"] },
  "lock_screen_icon_url": { "default": ["http://i.imgur.com/QwZ9uKG.png"] }
}
```

**这两个 URL 和我们从你固件里解出来的完全一致**
（见文档 57）。**⇒ 这份样例就是福特版的策略表**，
只是 `exchange_after_x_days` 是 20 而不是你车上的 23。

### 2.2 还多一个关键端点

```
"queryAppsUrl": { "default": ["http://sdl.shaid.server"] }
```

**`shaid` = 分配 AppID 的服务。** 这坐实了文档 80 里"AppID 来自 SHAID"的推断。

---

## 3. `functional_groupings` 的完整组清单（18 组）

这份样例比 develop 分支完整得多，列出了全部组：

| 组名 | 内容要点 |
|---|---|
| **`Base-4`** | 43 个基础 RPC（你车机用的就是这个）|
| `Location-1` | `GetVehicleData`/`OnVehicleData`/`Subscribe`/`Unsubscribe`，参数 `gps`、`speed` |
| `Notifications` | `Alert` 仅 BACKGROUND |
| `DrivingCharacteristics-3` | 车辆数据：`accPedalPosition`/`beltStatus`/`driverBraking`/`myKey`/`prndl`/`rpm`/`steeringWheelAngle` |
| `VehicleInfo-3` | `bodyInformation`/`deviceStatus`/`engineTorque`/`externalTemperature`/`fuelLevel`/`fuelLevel_State`/`headLampStatus`/`instantFuelConsumption`/`odometer`/`tirePressure`/`vin`/`wiperStatus` |
| `Emergency-1` | `airbagStatus`/`clusterModeStatus`/`eCallInfo`/`emergencyEvent` |
| **`Navigation-1`** | **`AlertManeuver` / `ShowConstantTBT` / `UpdateTurnList`** |
| `PropriataryData-1` / `PropriataryData-2` | `DiagnosticMessage`/`GetDTCs`/`ReadDID`（原文拼写 "Propriatary"）|
| `ProprietaryData-3` | `GetDTCs`/`ReadDID`（拼写修好了）|
| `DataConsent-2` | `user_consent_prompt: "DataConsent"`，`rpcs: null` |
| `DiagnosticMessageOnly` | 只有 `DiagnosticMessage` |
| `OnKeyboardInputOnlyGroup` | `OnKeyboardInput` 仅 FULL |
| `OnTouchEventOnlyGroup` | `OnTouchEvent` 仅 FULL |
| **`BaseBeforeDataConsent`** | 数据授权前的极简集合（17 个 RPC，含 `EncodedSyncPData`）|
| `SendLocation` / `SendLocationOnly` | 发送位置 |
| `BackgroundAPT` | 后台音频采集（仅 BACKGROUND）|
| `DialNumberOnly` | 只有 `DialNumber` |

### 3.1 ★ `Navigation-1` 解释了 `ShowConstantTBT` 为什么不可用

`Navigation-1` 组里明明有 `ShowConstantTBT`、`AlertManeuver`、`UpdateTurnList`。

但你车机的 `OnPermissionsChange` **没有把它们下发** →
说明**你车机的策略表里没有启用 `Navigation-1` 组**（或者 `default` 的 groups 里没有它）。

**⇒ `ShowConstantTBT` 返 `Unsupported Request: 27` 的根因链现在完整了：**
```
没有 Navigation-1 组
  → 没有 ShowConstantTBT 权限
  → 车机直接拒
```
不是能力缺失，**是策略里没给这个组**。

（不过要说明：即使给了权限，4 寸 MyFord 屏上大概也没有 TBT 的画面模板——
两层限制都在。见文档 67。）

---

## 4. 关于"包格式"这件事的修正

我之前（文档 83）说 `CSyncPPacket` 的二进制格式没解出来，所以构造不出有效载荷。

**这份样例修正了一半认知：**

- **PTU 的内容本身是明文 JSON**（就是这个样例的形态）
- 但**传输时它被包在 SyncP 包里**，可能还经过福特特有加密
- SDL Core wiki 提到编译开关 `ENABLE_HMI_PTU_DECRYPTION`，
  说明"HMI 解码/解密 → 交回 Core"是福特流程的一环

**⇒ 结论**：**载荷的"内容格式"我们有了**（就是这份 JSON），
**缺的是"信封格式"**（SyncP 包 + 可能的加密层）。

这比以前乐观得多——内容层已经完全清楚了。

---

## 5. 这次补上了什么、还缺什么

### ✅ 补上了（长期空白）

1. **`app_policies` 的完整结构** —— 只有 3 个固定条目 + 5 个字段
2. **确认预置表没有 per-app 条目** —— 之前所有搜索失败的真正原因
3. **`functional_groupings` 的全部 18 个组**及其 RPC/参数清单
4. **福特真实端点 URL** 逐字符确认
5. **`Navigation-1` 组的存在** —— 解释了 TBT 缺失
6. **`DataConsent-2` / `BaseBeforeDataConsent`** 这套授权前/后机制

### ❌ 还缺

| 项 | 说明 |
|---|---|
| SyncP 信封格式 | `CSyncPPacket` 二进制结构 |
| 福特加密算法 | 可能对称加密，未解 |
| 你车机自己的 PTU 响应 | 需触发一次真实交换（文档 82）|
| per-app 策略实际长什么样 | 只能从真实 PTU 响应看 |
| `nicknames` / `preconsented_groups` | 本样例没有，是更晚版本字段 |

---

## 6. 一件事值得注意：`priority` 和 `default_hmi` 都是 `NONE`

```json
"default": { "priority": "NONE", "default_hmi": "NONE", ... }
```

`default_hmi: "NONE"` 意味着**新 App 注册后默认落在 NONE 级别**，
必须等用户/车机把它提升到 BACKGROUND/LIMITED/FULL。

这和你日志里的现象一致：

```
18:35:50.735 OnHMIStatus hmiLevel: NONE
18:35:50.742 OnHMIStatus hmiLevel: BACKGROUND
18:35:51.113 OnHMIStatus hmiLevel: LIMITED
18:35:51.648 OnHMIStatus hmiLevel: FULL
```

**⇒ 那 0.9 秒的四级跳不是策略定的，是车机 UI 层的提升逻辑。**

---

## 7. 复现

```
https://raw.githubusercontent.com/smartdevicelink/sdl_hmi/hotfix/policy_table_update/IVSU/POLICY_UPDATE_TEST
```

浏览器里直接打开可看全文（约 150 KB，含大量多语言文案）。
搜 `"app_policies"` 直达 §0 那段。

---

## 8. 相关文档

| 文档 | 内容 |
|---|---|
| `57-全局去标签与预置策略表定位.md` | 固件里解出的策略值（现在全部被验证）|
| `83-策略表数据库为什么搜不到schema.md` | schema 由 C++ 工厂生成 |
| `84-OnEncodedSyncPData信任模型与参考资源.md` | 参考预置策略表 + 信任模型 |
| `82-OnEncodedSyncPData触发条件.md` | 如何触发一次真实 PTU |
| `67-Media_PlayScreen有没有软键逻辑.md` | TBT/软键能力缺失的另一半解释 |
