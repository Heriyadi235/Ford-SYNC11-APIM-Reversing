# 87 — pyapplink 脚本逐个说明 + AppID 权限查询工具 + BlueOvalLabs 其他项目

> 对象：<https://github.com/BlueOvalLabs/pyapplink>（Python，73 KB）
> 以及该组织的另外三个仓库。

---

## 1. 这个仓库是什么

> "pyapplink is a **reverse-engineered implementation of Ford's SYNC AppLink
> protocol**, also known as Smart Device Link (SDL)."

作者**独立重写了整套 AppLink 协议栈**（Python），并写了 20 个左右的实验脚本
去逐项验证能力边界。README 说：

- SYNC 4 协商 **Protocol 5.1.0 + RPC 5.0.0**
- 协议**在 SYNC 1 到 SYNC 4 上基本都还能跑**
- AppLink 官方 2022 年停用，但不兼容新的 Android Automotive 版福特系统

**⇒ 这是目前唯一能和你车机（SDL 2.1 时代）对得上、且公开可读的完整实现。**

---

## 2. 库代码（`pyapplink/`）——协议栈分层

| 文件 | 大小 | 作用 |
|---|---|---|
| `protocol.py` | 3.0 KB | **协议帧层**：每个传输上都要套的二进制头 |
| `connection.py` | 6.4 KB | 传输连接管理 |
| `client.py` | 23 KB | 客户端主逻辑（RPC 收发、状态机）|
| `rpc_types.py` | 5.1 KB | RPC 数据结构定义 |
| `security_query.py` | 2.2 KB | Control 服务的"安全查询"解析（TLS 握手封装）|
| `utilities/bson.py` | 10.8 KB | **BSON 编解码**（RPC 载荷很可能就用它）|

### 2.1 `protocol.py` —— 我们之前缺的"信封"

原文 docstring：

> SDL protocol-layer framing: the binary header that rides on every transport.
> Reference: SDL protocol spec as implemented by sdl_core's `protocol_handler`
> and sdl_ios's `SDLProtocolHeader`/`SDLV1ProtocolHeader`/`SDLV2ProtocolHeader`.

**帧头结构（8 字节 v1 / 12 字节 v2+）：**

```python
byte0 = (version << 4) | (protection ? 0x08 : 0) | frame_type
byte1 = service_type
byte2 = frame_info
byte3 = session_id
bytes4..7  = data_size   (>I, 大端)
bytes8..11 = message_id  (>I, 大端)   ← 仅 v2+ 有
```

**枚举值：**

```
FrameType   : CONTROL 0x00 | SINGLE 0x01 | FIRST 0x02 | CONSECUTIVE 0x03
ServiceType : CONTROL 0x00 | RPC 0x07 | AUDIO 0x0A | VIDEO 0x0B | BULK 0x0F
ControlFrameInfo: HEARTBEAT 0x00 | START_SERVICE 0x01 | START_SERVICE_ACK 0x02 |
                  START_SERVICE_NAK 0x03 | END_SERVICE 0x04 | ... |
                  REGISTER_SECONDARY_TRANSPORT 0x07..0x09 |
                  TRANSPORT_EVENT_UPDATE 0xFD | HEARTBEAT_ACK 0xFF
```

**多帧拆分**：首帧前 8 字节是 `>II`（总长度 + 帧数），
之后是 `CONSECUTIVE` 帧；`DEFAULT_MTU = 1024`，直到 `StartServiceACK` 协商出真值。

**★ 一个有意思的巧合**：`ServiceType.RPC = 0x07`。
而策略表 `endpoints` 的键正是 `"0x04"` / `"0x07"`。
两者不一定是同一个命名空间，但 `0x07` 作为"策略服务"的类型号这个对应关系
值得留意（`CSyncPPacket::GetServiceTypeFromPacket` 读的就是这个级别的东西）。

### 2.2 `security_query.py` —— TLS 怎么塞进 Control 服务

> Per protocol spec Section 7 ("Secured Communication"): when a service is
> started with the header's **protection bit** set, Core (acting as the TLS
> **client**) initiates a TLS handshake with the app (acting as the TLS
> **server**) by sending these over the Control service as Single frames --
> a **12-byte binary query header, followed by JSON, followed by raw TLS
> handshake bytes**.

**12 字节查询头：**

```
byte0      = query_type        REQUEST 0x00 | RESPONSE 0x10 | NOTIFICATION 0x20
bytes1..3  = query_id          (24-bit, 大端) SEND_HANDSHAKE_DATA 0x000001
                                               SEND_INTERNAL_ERROR 0x000002
bytes4..7  = sequential_number (>I)
bytes8..11 = json_size         (>I)
```

**之后 = JSON + 原始 TLS 握手字节。**

**⇒ 这解释了"加密层"到底怎么嵌进协议**：不是另一个通道，
而是在 Control 服务里用保护位置位 + 这个 12 字节头包住 TLS。

### 2.3 `utilities/bson.py`

10.8 KB 的 BSON 实现。**⇒ RPC 载荷很可能用 BSON 而不是 JSON 传输**
（`EncodedSyncPData` 的 `data` 数组元素是 base64，解出来可能就是 BSON）。

---

## 3. 实验脚本逐个说明（`experiments/`）

这些是作者用来**逐项试探车机能力边界**的脚本，每个针对一个 RPC 或机制。

### 3.1 连接与基础

| 脚本 | 作用 |
|---|---|
| `connect_and_show.py` | 最小可用：连上 → 注册 → 发 `Show` |
| `try_listen_events.py` | 挂各种通知监听，长时间打印 |
| `try_change_registration.py` | 测 `ChangeRegistration`（改语言/短名）|
| `try_permissions_change.py` | **测 `OnPermissionsChange`**，看车机下发哪些权限 |

### 3.2 策略表（我们的主战场）

| 脚本 | 作用 |
|---|---|
| **`try_ptu_fetch.py`** | **向福特真实策略服务器 POST 快照，拉取策略段**（文档 86 详述）|
| `try_proprietary_upload.py` | 走 `PROPRIETARY` 通道上传（PTU 的 fileType）|
| `try_systemrequest.py` | 测 `SystemRequest`（现代 SDL 的策略通道）|

### 3.3 加密/投影（已死的那条路）

| 脚本 | 作用 |
|---|---|
| `try_dtls_handshake.py` | **DTLS 1.0 握手**（投影隧道）|
| `try_dtls_handshake_mbedtls.py` | 同上，换 mbedTLS 实现 |
| `try_tls.py` | TLS 版尝试 |
| `try_projection.py` | 投影（video streaming）|

> README 结论：投影需要**福特签发的证书**，而证书接口
> `/api/Certificates` 已因 AppLink 停用而一律拒绝 —— **这条路实际已死。**

### 3.4 车辆数据与诊断

| 脚本 | 作用 |
|---|---|
| `try_vehicle_data.py` | `GetVehicleData` / 订阅车辆数据 |
| `try_read_did.py` | `ReadDID`（读 ECU 数据标识）|
| `try_diagnostic_message.py` | `DiagnosticMessage`（UDS 透传）|
| `try_remote_control.py` | `RemoteControl`（远程控制车控功能）|
| `try_files.py` | `PutFile` / `ListFiles` / `DeleteFile` |

**⇒ 注意：你的车机 `OnPermissionsChange` 里根本没有
`GetVehicleData` / `ReadDID` / `DiagnosticMessage`**，
所以这几条在你车上跑不通（文档 58 已验证）。

---

## 4. ★ 能不能做一个"查询某 appId 权限"的工具

**能，而且我已经写好了：`D:\DSH\SyncFirmware\tools\pt_query.py`**

### 4.1 原理

```python
app_policies[app_id] = {}      # ← 空对象 = "我不知道我该有什么权限，请回填"
POST https://policies.telematics.ford.com/api/policies
```

服务器收到一份"本机策略快照"，看到某个 appId 对应空对象，
就把它知道的那个 App 的策略段填进去返回。

### 4.2 用法

```bash
python D:\DSH\SyncFirmware\tools\pt_query.py <你的appId>
python D:\DSH\SyncFirmware\tools\pt_query.py <你的appId> --raw      # 看原始响应
python D:\DSH\SyncFirmware\tools\pt_query.py <你的appId> --base64   # 试加密形状
```

输出正常时会直接打印：

```
=== app_policies[<appId>] ===
{ "keep_context": ..., "steal_groups": ..., "groups": [...], "RequestType": [...] }
=== 该 app 可用的组详情 ===
[Base-4] { "rpcs": { ... } }
```

### 4.3 我做了哪些取舍

| 决定 | 原因 |
|---|---|
| **只查你自己的 appId** | 查别人的 appId 属于冒用身份；而且服务器按 appId 校验，查也查不到 |
| `vin` 用全零占位 | **绝不填真 VIN**，避免把车辆标识发给第三方服务器 |
| 只发 `consumer_friendly_messages.version` | 这是 `CacheManager::GenerateSnapshot()` 的真实行为 |
| 保留 `--base64` 开关 | 用来试探"加密层是否存在"这个未解问题 |

### 4.4 现实预期：大概率失败

作者实测结论（我照抄）：

> got a **400 with no detail**（福特服务器把错误包成自己的
> `ford-standard-error` problem+json 格式，**真实原因被吞掉**；
> 它指向的 `apiguide.ford.com` 是福特内部域名，外网**解析不了**）

**⇒ 服务器可能还活着，但返回什么基本靠运气，且看不到原因。**

### 4.5 更可靠的替代方案

如果只是想**知道你的 App 在车上到底拿到哪些权限**，不要去问服务器，**问车机**：

```java
// 车机在注册后主动下发 OnPermissionsChange，里面就是权威答案
sdlManager.addRpcListener(FunctionID.ON_PERMISSIONS_CHANGE,
    (rpc, corr) -> Log.i(TAG, rpc.serializeJSON()));
```

**这条路：① 一定成功 ② 不涉及任何第三方服务器 ③ 数据最准（是车机实际授予的）。**

你之前那份日志里已经完整抓到过一次（43 个 RPC 的那份）。

---

## 5. BlueOvalLabs 的其他项目（共 4 个仓库）

| 仓库 | 语言/大小 | 描述 |
|---|---|---|
| **pyapplink** | Python / 73 KB | Ford SYNC AppLink 协议（本文重点）|
| **ford-pscm-re** | MDX / **185 MB** | "Ford PSCM firmware reverse engineering: **LKA lockout removal, APA high-speed, LCA enable** for 2025 Transit" |
| **ford-qemu-toolkit** | Python / 51 KB | 无描述 |

### 5.1 ★ `ford-pscm-re` —— 对你有方法论价值

**PSCM = Power Steering Control Module（转向控制模块）**。
描述里三个功能点：

```
LKA lockout removal          解除车道保持锁定
APA high-speed               自动泊车高速化
LCA enable                   车道居中启用
```

**⇒ 这是一个完整的"福特 ECU 固件逆向 + 功能解锁"案例**，
和你做的事高度同类（只是对象是转向模块而非 APIM）。

**它可能有：**
- 固件提取与解包的完整流程
- 校验和/签名绕过的方法
- 功能位（feature bit）定位技巧
- 刷写风险控制

**⚠️ 但注意：这是「改 ECU 固件并解锁功能」，正是你一开始明确说要避开的事
（"我不想折腾固件，万一把车机干成砖就废了"）。**
所以建议只读它的**方法论**，不要照做。

仓库 185 MB（MDX 为主）= 大量文档和二进制。

### 5.2 `ford-qemu-toolkit` —— 可能是最有潜力的

Python / 51 KB，名字看是**用 QEMU 模拟福特 ECU 固件**的工具。

**如果它能跑起来，理论上可以在这上面跑 APIM 的固件**，
也就不受"O32 fixup 墙"限制——可以直接动态调试。

**但我没读过它的内容，仅凭名字推测，不确定能否用于 APIM。**

### 5.3 该组织没有的东西

只有 4 个公开仓库，**没有**：
- SYNC 固件解包工具
- QNX/WinCE 镜像分析工具
- 策略表相关工具

---

## 6. 建议的顺序

| 优先级 | 动作 | 理由 |
|---|---|---|
| **1** | 读 `pyapplink/utilities/bson.py` + `client.py` | 补齐"RPC 载荷怎么编码"这最后一块 |
| 2 | 读 `try_proprietary_upload.py` | 对照我们的 PTU 思路 |
| 3 | 看 `ford-qemu-toolkit` 的 README 和代码 | 若能模拟 APIM，等于绕过 fixup 墙 |
| 4 | 只用它的**方法论**看 `ford-pscm-re` | **别照做**，那是改固件 |
| 5 | 跑一次 `tools/pt_query.py`（用你自己的 appId）| 试服务器还活着没 |

---

## 7. 相关文档

| 文档 | 内容 |
|---|---|
| `86-pyapplink仓库-真实策略表与信任锚.md` | 真实车机策略表、AppID 表、信任锚 |
| `85-真实PTU载荷样例与app_policies结构.md` | SDL 官方 PTU 样例 |
| `84-OnEncodedSyncPData信任模型与参考资源.md` | 信任模型 |
| `58-车机可用接口速查表.md` | 你车机实际权限（43 个 RPC）|
