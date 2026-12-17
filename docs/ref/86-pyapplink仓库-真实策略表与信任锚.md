# 86 — BlueOvalLabs/pyapplink：真实车机策略表 + AppID + 信任锚

> 来源：<https://github.com/BlueOvalLabs/pyapplink>
> **第三方对福特 SYNC AppLink 协议的逆向实现**（Python，73 KB）。
> 本文只做资料整理与对照，所有内容属外部资料。

---

## 0. 这个仓库解决了我们几个卡住的问题

| 我们的问题 | 这个仓库给了什么 |
|---|---|
| `app_policies` 真实结构 | ✅ 逐字段，含福特特有的 `RequestType` |
| 福特真实 `module_config` | ✅ 从真实车机 `/etc/AppLink/sdl_preloaded_pt.json` 抄的 |
| 真实 AppID 从哪来 | ✅ **已知 AppID 表**（6 个真实应用） |
| **信任问题（文档 84 的 Q1）** | ✅ **信任锚是"按 appID 签发的福特证书"** |
| PTU 怎么向服务器要 | ✅ `app_policies[appId] = {}` 的查询技巧 |

---

## 1. ★★ 真实车机的 `module_config`（逐字）

作者从某台福特车机 dump 出来的：

```json
{
  "exchange_after_x_ignition_cycles": 100,
  "exchange_after_x_kilometers": 1800,
  "exchange_after_x_days": 23,
  "timeout_after_x_seconds": 120,
  "lock_screen_dismissal_enabled": false,
  "seconds_between_retries": [1, 5, 25, 125, 625],
  "endpoints": {
    "0x04": { "default": ["https://ivsu.software.ford.com/api/getsoftwareupdates"] },
    "0x07": { "default": ["https://policies.telematics.ford.com/api/policies"] }
  },
  "notifications_per_minute_by_priority": {
    "EMERGENCY": 60, "VOICECOM": 20, "NAVIGATION": 15,
    "COMMUNICATION": 6, "NORMAL": 4, "NONE": 0
  },
  "preloaded_pt": true,
  "preloaded_date": "2024-07-08"
}
```

### 1.1 与我们结果的对照

| 项 | 我们解出的 | 这份真实值 | 结论 |
|---|---|---|---|
| `exchange_after_x_ignition_cycles` | 100 | **100** | ✅ |
| `exchange_after_x_kilometers` | 1800 | **1800** | ✅ |
| `exchange_after_x_days` | **23** | **23** | ✅ **23 是福特标准值**，不是偶然 |
| `timeout_after_x_seconds` | 60（我们记录）| **120** | ⚠️ **可能我们读错了，或两版本不同** |
| `seconds_between_retries` | [1,5,25,125,625] | 同 | ✅ |
| `notifications_per_minute_by_priority` | 无 PROJECTION | 无 PROJECTION | ✅ |
| `endpoints["0x07"]` | `policies.telematics.ford.com/api/policies` | 同（https）| ✅ |
| `endpoints["0x04"]` | `ivsu.software.ford.com/api/getsoftwareupdates` | 同（https）| ✅ |

### 1.2 两个新东西

**① `preloaded_date: "2024-07-08"`** —— 我们之前没见过这个字段。
说明预置表带**生成日期**，服务端可据此判断新鲜度。

**② `lock_screen_dismissal_enabled: false`** —— SDL 参考里有，
福特这里是 `false`（锁屏不自动消失）。

**③ `timeout_after_x_seconds: 120`**（我们记的 60）
—— 这条**需要复核**。可能是我们当时读错，也可能福特不同车型/版本不同。

---

## 2. ★★ 真实 `app_policies`（含福特特有字段）

```json
"app_policies": {
  "default": {
    "keep_context": false,
    "steal_focus": false,
    "priority": "NONE",
    "default_hmi": "NONE",
    "groups": ["Base-4"],
    "RequestType": ["LAUNCH_APP", "QUERY_APPS", "PROPRIETARY"]
  },
  "device": { ... "groups": ["DataConsent-2"] },
  "pre_DataConsent": { ... "groups": ["BaseBeforeDataConsent"] }
}
```

### 2.1 ★ `RequestType` 是福特独有字段

SDL 官方的 `app_policies`（文档 85）里**没有 `RequestType`**。
福特加了它，取值：

```
LAUNCH_APP     允许启动应用
QUERY_APPS     允许查询应用列表
PROPRIETARY    允许"专有"数据通道
```

**★ `PROPRIETARY` 正是 PTU 用的 `fileType`！**
（SDL Core wiki 里 PTU 的步骤就是 "Select PROPRIETARY from dropdown"）

**⇒ 所以策略更新能不能走，取决于该 App 的 `RequestType` 里有没有 `PROPRIETARY`。**
而我们之前看到的 `default` 是含的——意味着**普通 App 理论上可以走 PTU 通道**。

### 2.2 依然只有三个条目

`default` / `device` / `pre_DataConsent` —— 和文档 85 的 SDL 参考一致，
**没有 per-app 条目**。

---

## 3. ★★ 信任锚：按 appID 签发的福特证书（回答了文档 84 的 Q1）

README 原文：

> Activating the projection video stream requires setting up a **DTLS 1.0** tunnel.
> Unfortunately, you must present a **Ford-signed certificate** to be accepted.
>
> In theory, such a certificate is obtained with a request like the following:
> ```sh
> curl -X POST 'https://policies.telematics.ford.com/api/Certificates' \
>      --json '{"appId":"1333136227"}'
> ```
> However, the server appears to always respond with
> `No valid certificate found for given appID` following the official deprecation.

### 3.1 这直接回答了"信任问题"

之前我判断"这份固件没有 `signature`/`public_key`，所以弱于现代 SDL"。
**现在更完整了：**

- **信任锚不是 PTU 签名，而是「按 appID 签发的福特证书」**
- 该证书用于建立 **DTLS 1.0** 隧道
- **`appId` 就是身份** —— 所以它既能查策略，又能换证书
- 证书服务端按 appID 校验，伪造的 appID 换不到证书

**⇒ 这才是完整的信任链：appID → 福特签发证书 → DTLS 隧道。
而策略表更新走的是另一条（HTTP + 可能的加密）。**

### 3.2 现状：证书服务已废

官方 2022 年停用 AppLink 后，`/api/Certificates` 一律返回
`No valid certificate found for given appID`。

**⇒ 投影（video streaming）这条路现在实际上已经死了。**
但**策略/普通 RPC 通道据 README 说"仍基本可用"**。

---

## 4. ★ 已知 AppID 表（官方文档都没有）

README 里列的**真实 AppID**：

| App 名 | AppID | 来源 |
|---|---|---|
| **FordPass** | `2857375093` | iOS FordPass v3.19.0 |
| **App Catalog** | `3837988165` | iOS FordPass v3.19.0 |
| Ford+Alexa | `3417710497` | iOS Ford+Alexa v1.1.2 |
| Lincoln Way | `2548287872` | iOS FordPass v3.19.0 |
| Sygic | `3310199539` | Android Sygic Car Connected Navigation v18.6.2 |
| **Waze** | `1333136227` | iOS Waze v4.72.0 |

### 4.1 回到文档 80 那个问题

之前问"模拟器截图里那些 AppID 里有没有高权限应用"。现在有了**福特自家应用的 ID**：

- **`FordPass`（2857375093）** 和 **`App Catalog`（3837988165）** 是福特自己的
- 它们**极可能**在服务端有专属策略段

**但**（重要）：
- 这些 ID 是**身份标识**，不是凭证
- 用它注册会因 appID↔appName 不匹配而被拒（更别说还要证书）
- 而且 `RequestType`/策略段仍由服务端决定

**⇒ 依然不能"借 ID 提权"，但它解释了为什么 FordPass 有特殊能力。**

---

## 5. PTU 查询技巧：`app_policies[你的appId] = {}`

这是这份脚本最关键的技术点：

```python
def build_body(app_id: str) -> dict:
    app_policies = dict(APP_POLICIES)
    app_policies[app_id] = {}      # ← 空对象 = "请告诉我该给这个 App 什么权限"
    return {"policy_table": { ... "app_policies": app_policies ... }}
```

**含义**：向 `https://policies.telematics.ford.com/api/policies` POST 一份
"策略快照"，其中**自己的 appID 对应一个空对象** ——
等于告诉服务器"我不知道自己该有什么权限，请回填"。

**这就是 PTU 的双向设计**：App 上传本机现状 → 服务器返回**你自己的**策略段。

### 5.1 结果：500/400，且错误被吞

作者的实测结论（脚注）：

> Supersedes `try_ptu_fetch.sh`, which used a hand-built minimal stub and got
> a **400 with no detail** (Ford's server wraps errors in their own
> `ford-standard-error` problem+json format and **swallows the actual reason**
> -- `apiguide.ford.com`, which the error points at, is Ford-internal-only
> and doesn't resolve from outside).

**⇒ 服务器活着，但错误信息被吞，且指向一个外部打不开的内部域名。**

### 5.2 真实快照的形状（来自 `CacheManager::GenerateSnapshot()`）

作者读 SDL Core 源码得出的正确形状：

| 段 | 真实做法 |
|---|---|
| `module_config` | 从本机策略表**整体拷贝** |
| `functional_groupings` | 整体拷贝 |
| `app_policies` | 整体拷贝（+ 自己的空对象）|
| `consumer_friendly_messages` | **只发 `version`**，别的不发 |
| `module_meta` | 包含（开源 sdl_server 不校验，但真 Core 总会发）|
| `usage_and_error_counts` / `device_data` | 运行时才有，**静态表里没有** → 最小占位 |

**⇒ 这是"信封内容"的权威答案，比我们之前任何推断都准。**

### 5.3 加密层的实验

脚本有 `--base64` 模式，用来测试服务器是否期待
**"OEM 加密后的策略表以 base64 字符串形式"**（而非嵌套 JSON 对象）：

```
policy_table: <base64(plaintext JSON)>    ← 没有真正的密钥，只是试"形状"
```

**⇒ 说明加密层的存在仍未定论，但他们已经在试。**

---

## 6. 仓库里还有哪些实验（都值得看）

| 文件 | 内容 |
|---|---|
| `experiments/try_dtls_handshake.py` | **DTLS 握手**（投影隧道的必经之路）|
| `experiments/try_dtls_handshake_mbedtls.py` | 同上，用 mbedTLS |
| `experiments/try_tls.py` | TLS 尝试 |
| `experiments/try_ptu_fetch.py` | **★ PTU 拉取（本文重点）** |
| `experiments/try_proprietary_upload.py` | `PROPRIETARY` 上传通道 |
| `experiments/try_systemrequest.py` | `SystemRequest`（现代策略通道）|
| `experiments/try_permissions_change.py` | `OnPermissionsChange` 处理 |
| `experiments/try_projection.py` | 投影 |
| `experiments/try_vehicle_data.py` / `try_read_did.py` / `try_diagnostic_message.py` | 车辆数据 / DID / 诊断 |
| `experiments/try_remote_control.py` | 远程控制 |
| `experiments/try_files.py` / `try_listen_events.py` / `try_change_registration.py` / `connect_and_show.py` | 文件 / 事件 / 改注册 / 连接显示 |
| `pyapplink/protocol.py` | **协议帧层** |
| `pyapplink/utilities/bson.py` | **BSON 编解码**（帧可能基于 BSON）|
| `pyapplink/security_query.py` | 安全查询 |
| `pyapplink/client.py` | 客户端主逻辑（23 KB）|

---

## 7. 版本信息（README）

> Current versions of SYNC 4 appear to negotiate **Protocol 5.1.0** and **RPC 5.0.0**.
> AppLink was officially phased out in 2022... the protocol is still (mostly)
> usable on all vehicles equipped with **SYNC 1 through SYNC 4**.

**⇒ 这个实现覆盖 SYNC 1–4**，包括你这种 SYNC 1.1 时代的 MFD4。

但注意：**你的车机报的是 `sdlVersion: "2.1"`**，属于更老的 RPC 版本，
部分字段（如 `RequestType`）可能不存在于你的固件里 —— **这仍需上车验证**。

---

## 8. 对我们的直接价值

### 8.1 补上了什么

1. ✅ **真实 `module_config`**（含 `preloaded_date`、`timeout_after_x_seconds: 120`）
2. ✅ **真实 `app_policies`**（含福特独有 `RequestType`）
3. ✅ **2024 年福特仍在用的 `exchange_after_x_days = 23`** —— 和我们解出的一致
4. ✅ **信任锚**：appID → 福特证书 → DTLS
5. ✅ **PTU 快照的正确形状**（各段该发什么、不该发什么）
6. ✅ **PTU 查询技巧**（自己的 appID 给空对象）

### 8.2 还没解决的

| 项 | 状态 |
|---|---|
| SyncP / `EncodedSyncPData` 的**帧格式** | 待看 `protocol.py` + `bson.py` |
| 策略表是否加密、什么算法 | 仍未定论（作者在试 base64 形状）|
| 你车机（SDL 2.1）是否支持 `RequestType` | 需实测 |
| 服务器为何 400 | 错误被吞，`apiguide.ford.com` 外网不通 |

---

## 9. 建议下一步

| 优先级 | 动作 |
|---|---|
| **1** | 读 `pyapplink/protocol.py` + `utilities/bson.py` —— **这很可能就是我们缺的"信封格式"** |
| 2 | 读 `client.py`，看它怎么构造 RPC、怎么处理 `EncodedSyncPData` |
| 3 | 读 `try_proprietary_upload.py`，对比我们的 PTU 载荷思路 |
| 4 | 自己跑一次 `try_ptu_fetch.py`，看现在的服务器返回什么 |

---

## 10. 相关文档

| 文档 | 内容 |
|---|---|
| `85-真实PTU载荷样例与app_policies结构.md` | SDL 官方 PTU 样例 + `app_policies` 结构 |
| `84-OnEncodedSyncPData信任模型与参考资源.md` | 信任模型（本文 §3 补全了）|
| `83-策略表数据库为什么搜不到schema.md` | schema 由 C++ 工厂生成 |
| `82-OnEncodedSyncPData触发条件.md` | 触发阈值（100/1800/23 —— 现在 23 被证实）|
| `80-模拟器截图里的AppID分析.md` | AppID 的性质（本文 §4 补全了真实 ID 表）|
