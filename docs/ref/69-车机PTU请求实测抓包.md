# 69 · 车机 PTU 请求实测抓包（台架机）

> 来源：2026-12-01 23:21 / 23:23 台架测试的 `adb logcat`（`D:\DSH\syncdev\artifacts\logcat_applinkpro.txt`）
> 原始数据：`66-EncodedSyncPData\car_ptu_capture\`（ptu_1 / ptu_2 的 base64、二进制、分析报告）

---

## 0. 一句话结论

**车机确实发出了 `OnEncodedSyncPData`，我们抓到了完整参数。而且它给的 URL 是明文 `http://`。**
更关键的是：收到 200 之后，**sdl_android 会自己把 `EncodedSyncPData` 发回车机**——
所以我们**不需要写回传代码**，只要让那个 URL 返回 `200` + `{"data":[...]}`。

---

## 1. 抓到的完整报文 ★

两次完全同构（23:21:37 和 23:23:45）：

```
name          = OnEncodedSyncPData
URL           = http://policies.telematics.ford.com/api/policies      ← 注意：http，不是 https
Timeout       = 60
correlationID = 0
data          = [ <base64，12729 字符 > ]
```

对上的固件侧证据：

| 抓包字段 | 固件对应 |
|---|---|
| `Timeout=60` | `preloaded_pt.timeout_after_x_seconds = 60`（我们早就解出来了）|
| `URL=…/api/policies` | `PolicyTableManagerService::getUrlForPolicyTableExchange` 取 `endpoints["0x07"]` |
| `data` | `PolicyTableWriter::serializeOutgoingPolicyTable` 生成的 snapshot |

⚠ **URL 是 `http://`** —— 我们之前记的 `endpoints["0x07"]` 是 `https://`。
说明车机侧做了降级，或者固件里配的就是 http。**这一条改变了整个可行性判断**（见 §4）。

---

## 2. `data` 里是什么：加密的 snapshot ★

| 项 | 值 |
|---|---|
| base64 长度 | **12,612 字符**（`len%4==0`，零非法字符）|
| 解码后 | **9,459 字节**（两次完全相同的大小）|
| 压缩 | 不是 zlib / raw-deflate / gzip |
| 熵 | 每个 1KB 块 H≈7.78–7.85 bit/byte（接近理论上限）|
| 两次差异 | **99.46% 字节不同**，0 个相同的 16 字节块 |
| 明文片段 | 头部有 `V420478` |

> ⚠ **更正**：第一版提取报的是 12,729 / 9,531，那是提取 bug——把 logcat 后续行的
> 时间戳前缀（`12-01 23:21:37.222 I/RpcConverter(26510): `）也拼进了 base64，
> 掺进了 `-` `:` `.` `(` `)` 等非法字符。剥掉前缀后是 12,612 / 9,459。
> 脚本 `unpacked/06-tools/extract_ptu2.py`，干净数据 `car_ptu_capture/ptu_clean_*.bin`。

### 2.1 头部结构（24 字节，明文）

```
off  ptu_1  ptu_2
0x00  1F     1F
0x01  07     07
0x02  18     19     ← 每次 +1（计数器）
0x03  00     00
0x04  00     00
0x05  24     24
0x06  BB     BB
0x07  37     37
0x08  "V420478"（7 字节 + 00）
0x0F  00 00 00
0x12  67     69     ← 每次 +2（另一个计数器/长度）
0x13..0x17  全 0
0x18  ↓ 之后全是密文
```

### 2.2 为什么判定是"加密"而不是"压缩"

- 同一份策略表连打两次，压缩结果会**高度相似**（压缩算法是确定的）；
  实测 **99.46% 不同、零个共同块** → 只可能是**带随机 IV / 随机 nonce 的加密**。
- 长度完全相同（9459）说明是流式/无填充或定长容器。
- 高熵 + 明文头 = 典型的"信封格式"：头部明文，载荷加密。

### 2.3 固件侧：没有解密代码 ★

对 `unpacked/03-imgfs` 全部 212 个模块段扫加密相关符号，结果：

```
CryptDecrypt / CryptEncrypt / CryptImportKey / BCryptDecrypt ... 全部 0 命中
```

只有蓝牙栈自己的 `BthSetEncryption` / `BthRefreshEncryptionKey`，
和配对服务用的 `CryptAcquireContext`（证书，不是策略表）。

**`AppLinkCoreApp.exe` 里没有任何 `Crypt*`。**

→ 强烈暗示：**车机在处理 PTU 回包时不走解密**。
   （不然它得有解密代码。也可能用自实现算法，但那样符号里也会有线索。）

---

## 3. 闭环其实是库自己完成的 ★★

这一节是整个发现的关键。`sdl_android 4.12.2` 的 `PoliciesFetcher.java`：

```java
int iResponseCode = urlConnection.getResponseCode();

if (iResponseCode != HttpURLConnection.HTTP_OK) {          // ← 我们这次就卡在这里
    DebugTool.logInfo(TAG, "Response code not HTTP_OK, returning from sendOnSystemRequestToUrl.");
    return null;
}
...
JSONObject jsonResponse = new JSONObject(response.toString());
if (jsonResponse.get(dataKey) instanceof JSONArray) { ... } // 取出 data 数组
else if (jsonResponse.get(dataKey) instanceof String) { ... }
...
if (bLegacy) {
    mySystemRequest = new SystemRequest(true);              // ← 关键
    mySystemRequest.setCorrelationID(POLICIES_CORRELATION_ID);  // 65535
    mySystemRequest.setLegacyData(cloudDataReceived);
}
return mySystemRequest;
```

而 `SystemRequest.java` 第 99–101 行：

```java
public SystemRequest(boolean bLegacy) {
    super(FunctionID.ENCODED_SYNC_P_DATA.toString());   // ← functionName 直接就是 EncodedSyncPData
}
```

**所以只要 HTTP 返回 200，库就会自动用 `EncodedSyncPData` + correlationID 65535 把
`{"data":[...]}` 里的内容发回车机。**

我们不需要：改库、写回传代码、伪造 RPC、处理 correlationID。**什么都不用做。**

而这次失败的日志正是：

```
I/PoliciesFetcher: 5.8.0: Response code not HTTP_OK, returning from sendOnSystemRequestToUrl.
```

（两次都是：23:21:39.090、23:23:47.496，请求发出后约 1.9 秒返回。）

---

## 4. 于是攻击面变成了一句话

> **让 `http://policies.telematics.ford.com/api/policies` 返回 `200` + `{"data":["<我们想要的策略表>"]}`。**

而它是**明文 HTTP**，所以不需要证书、不需要私钥、不需要 root。

三种实现途径（按可行性排序）：

| 方式 | 做法 | 门槛 |
|---|---|---|
| **A. App 内建本地 VPN** | `VpnService` 劫持发往 `policies.telematics.ford.com:80` 的连接，本地 socket 直接回 200 + JSON | 无需 root；只需用户授权 VPN；全在自己 App 内 |
| B. 手机改 hosts | 把域名指到 127.0.0.1，本地起 HTTP 服务 | Android 改 hosts 需要 root |
| C. 网络侧 DNS | 连到自己控制的 AP / 路由器，劫持该域名 | 要额外设备 |

方式 A 最干净，而且**和现有 AppLinkPro 是同一个 App**，用户体验上就是"开个开关"。

---

## 5. 顺带两个重要发现

### 5.1 首次实测到"权限被整体吊销"状态 ★

`23:21:20.906` 那次 `OnPermissionsChange`：

```
hmiPermissions={userDisallowed=[BACKGROUND, LIMITED, FULL], allowed=[]}
```

**所有 RPC 的 allowed 全空、userDisallowed 是全层级** —— 这就是固件里
`PolicyTableAppPermissionsRevoked` / `sendPermissionsRevokedNotifications` 的实测形态。
16 秒后（23:21:36）恢复成正常集合。

→ 说明"吊销 / 恢复"这条链路在真车上是活的，且会主动推 `OnPermissionsChange`。

### 5.2 这台台架机的策略表与我们 11-17 那次抓的不同

| 项 | 11-17 车内实测（61 号文档） | 本次台架机 |
|---|---|---|
| RPC 条数 | 43 | 45（多了 `OnSyncPData`、`SyncPData`）|
| `OnButtonEvent` / `OnButtonPress` / `OnCommand` | BACKGROUND+LIMITED+FULL | **LIMITED+FULL** |
| `SetMediaClockTimer` | BACKGROUND+LIMITED+FULL | **LIMITED+FULL** |
| `PerformInteraction` | LIMITED+FULL | **FULL only** |
| `ResetGlobalProperties` / `SetGlobalProperties` | 全四级 | BACKGROUND+LIMITED+FULL |

→ 两台/两版策略表确实不同。**不能拿 11-17 那份当唯一标准答案**，
   61 号文档 §3 的"标准答案"需要限定为"那台车当时的表"。

---

## 6. 下一步（按顺序）

1. **先确认我们的 `onOnSystemRequest` 日志确实没触发** —— 日志里搜不到
   `★ OnSystemRequest 通知`，符合"URL 非空 → 库截胡"的预期。✔ 已验证
2. **实现方式 A**：App 内加 `VpnService`，劫持
   `policies.telematics.ford.com:80`，返回 `200` + `{"data":["<base64(JSON)>"]}`。
3. **第一版回包用最小合法策略表**：原样抄回当前 45 条权限 + 追加我们想要的分组
   （`DiagnosticMessage` 等），否则整块替换会掉权限（见 61 号文档 §11）。
4. **判据**：看有��有第二次 `OnPermissionsChange`（且内容是我们给的那份）。
5. 若车机报"Invalid/Validate failed"，说明它还要别的格式（例如要求加密回包）——
   那就把固件里 `PolicyTableValidator` / `deserializePolicyTableUpdate` 反汇编，
   看它到底校验什么。

---

## 7. 原始数据位置

```
66-EncodedSyncPData/car_ptu_capture/
    ptu_clean_1.b64.txt / .bin     ★干净版（12,612 → 9,459 B），用这个
    ptu_1.b64.txt / .bin           早期版本，含 logcat 前缀污染，仅留档
    ptu_2.b64.txt / .bin
    REPORT.txt                     结构分析（头、熵、压缩探测、ASCII 串）
    DIFF.txt                       两次逐字节比对、熵分布
    SERVER_RESPONSE.txt            重放原始请求得到的服务器回包
    SERVER_RESPONSE_CLEAN.txt      ★干净数据重放的服务器回包
    SERVER_PROBES.txt              多种畸形载荷的探测结果
D:\DSH\syncdev\artifacts\logcat_applinkpro.txt    完整 logcat
```

---

## 8. 服务器回包实测（重放法，不改 App）★

用户问"能不能加日志看服务器回包"。最快的办法不是改代码，而是**重放**：
我们手上已有车机发出的完整 body，直接在电脑上 POST 回同一个地址即可。

### 8.1 端点真相

```
POST https://policies.telematics.ford.com/api/policies
x-application-info: name=apca-service-applinkpolicies; version=unspecified;
via: 1.1 google          X-GLB-Version: 1.7      X-From: vert05-prod
x-cloud-trace-context / x-request-id / x-request-info: timestamp=…; execution=37;
```

→ 福特自家的 **APCA（AppLink Policies）服务**，跑在 Google Cloud 上，前面是 Apigee 网关
   （GET 会被网关挡成 `502 Received 405 Response without Allow Header`）。

### 8.2 校验规则（由报错反推，实测）

| 发送的载荷 | HTTP | 服务器返回 |
|---|---|---|
| `{}`（无 data） | 400 | `Validation failed … dataErrors:[{name:"data", message:"must not be null"}]` |
| `{"data":[]}` | 400 | `dataErrors:[{name:"data", message:"Min one list of data required"}]` |
| `{"data":[a,b]}`（两个元素） | 400 | **同样是** `Min one list of data required` → 实际约束是**恰好一个元素** |
| `{"data":["<含非法字符>"]}` | 400 | `name:"data[0]", message:"must match \"[A-Za-z0-9+/=?,.;:]+\""` |
| `{"data":["e30="]}`（合法 base64，内容垃圾） | **500** | `AppLinkPoliciesBaseException occurred` |
| `{"data":["<本车干净 snapshot>"]}` × 2 次 | **500** | `AppLinkPoliciesBaseException occurred` |
| 任何 GET | 502 | Apigee: `Received 405 Response without Allow Header` |

**结论：**
1. 信封格式确认：`{"data":["<base64>"]}`，**数组里只能有一个元素**。
2. `data[0]` 允许的字符集是 `[A-Za-z0-9+/=?,.;:]+`（比标准 base64 宽，还允许 `, . ; :`）。
3. **校验通过之后就进业务逻辑，处理不了就抛 500（不透露原因）。**
4. **本车真实的 snapshot 也被 500 拒了** —— 说明 Ford 那边不认识这台模块
   （文档里写过"If the module is not found an error will be returned"），
   或者区域/密钥不匹配。**想靠官方服务器下发策略表，这条路是死的。**

### 8.3 但这不影响我们的方案

我们要的不是 Ford 的策略表，而是**让车机接受我们造的那份**。
所以服务器回包的价值在于：确认了信封格式、确认了官方那边走不通（省得再试）。

### 8.4 关于"给 App 加日志"

库在非 200 时只打一句 `Response code not HTTP_OK`，body 完全不记。要真正拿到
**完整、不被 logcat 截断**的请求/响应，只有两条路：

| 方案 | 做法 | 评价 |
|---|---|---|
| **A. App 内 VPNService 拦截** | 劫持 `policies.telematics.ford.com:80`，记录请求/响应全文，可透传可伪造 | **推荐**。而且这正是最后一步"返回我们自己的 200"所需的同一个组件，不是白做 |
| B. 打补丁改 sdl_android | 把 `PoliciesFetcher` / `sendOnSystemRequestToUrl` 里加上写文件的日志 | 要 fork 老库、维护成本高；只解决"看"，不解决"改" |

→ **方案 A 一份代码同时解决"看回包"和"给车机喂回包"两件事。**
