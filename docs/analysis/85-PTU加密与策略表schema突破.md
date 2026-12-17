# 85 - PTU 加密库与策略表 Schema 突破

> 时间：2026-12-13 深夜。本轮是 AppLinkCoreApp 逆向的**里程碑**：纠正了"字符串定位法失效"的错误结论，定位到 libtomcrypt 加密库、SyncP 架构、以及**策略表完整 JSON Schema 和验证器**。

## 1. 重大纠正：字符串引用是 RVA 形式，不是 VA

之前几十轮扫描字符串"无引用"，结论是"日志字符串是死代码、字符串定位法失效"——**这个结论是错的**。根因：我只扫了 `u32 == 0x40000000 + RVA`（VA 形式），漏掉了 `u32 == RVA`（RVA 形式）。

实测证据：
- RPC 名 `EncodedSyncPData` @0x91394，**RVA 形式引用 3 处**：0x1FB008（RPC 注册表）、0x266D98、0x266EF4（getter thunk 的 literal pool）。
- `core::Singleton<CommandTable>::create` @0x8300，RVA 引用 1 处 @0xAD36C。

结论：**功能性字符串（RPC 名、JSON 字段名、策略表 key）用 RVA 引用，是活跃的；日志/断言字符串（`getCommandAllowed: cmdConsent=...`、`__FUNCTION__` 名）无论 VA/RVA 都无引用，是死代码**（release 构建编译掉了日志语句，但字符串字面量残留）。

## 2. libtomcrypt 加密库确认（AES-CCM）

AppLinkCoreApp 内嵌 **libtomcrypt**，源文件路径字符串（UTF-8，`__FILE__` 宏残留）在数据区：

```
c:\msauto20.pdk\public\system_ebpdk_if_zork\oak\src\syncpapi\libtomcrypt\aes.c       @0xAF6BC (后跟 "keysize != NULL" 断言)
...\omac_init.c   @0xAF7DC
...\omac_process.c @0xAF784
...\omac_done.c   @0xAF71C
...\base64_dec.c  @0x81914
...\base64_enc.c  @0x819C4
...\sha256.c      @0x8648C
...\crypt_register_hash/cipher  @0x864EC
...\zeromem.c     @0xAF834
```

- **AES + OMAC(CMAC) + base64 + SHA256**（注意：完整列出编译进的 .c 后确认**没有 ccm.c / cbc.c / ctr.c / gcm.c**，故**不是 CCM**；实际是 AES 单块 + OMAC/CMAC 认证，模式由 syncpapi 层自实现或直接 ECB，详见 §7）。
- AES T-table 在 0xAEFFA 附近（S-box 值 0x43/0x4d/0x33… 每字节重复 4 次 = `CCCCMMMM3333…`，是 T-table 32 位展开，故之前搜"原始 S-box 16 字节"落空）。
- 封装库名 **`syncpapi`**（福特同步策略 API）。这印证了"外请和尚"文档的 AES-CCM 结论，且**纠正了旧结论"AppLinkCoreApp 零 Crypt 字符串"**（旧扫描用了 UTF-16，而 libtomcrypt 路径是 UTF-8）。

## 3. SyncP 架构（类名 + 消息结构）

UTF-16 符号串（`__FUNCTION__` 残留）拼出完整架构：

- `CSyncPPacket`（SyncP 包）、`SyncPRouter`（路由）、`PolicyTableManagerService`、`PolicyTableWriter`、`QLiteService`（通信层）、`EncodedSyncPDataExecution`（RPC 执行器）。
- 消息结构（日志格式串 `SyncPRequest: Service=%X-%X, FriendlyIdentifier=%d, File=%s` / `SyncPResponse: File=%s`）：
  - **SyncPRequest = Service(两个 hex) + FriendlyIdentifier(int) + File(名)**
  - **SyncPResponse = File(名)**
- 处理链日志：`QLiteService::handleSyncPRequestReceived` → `Creating and Decoding SyncP Packet` → base64 解码（`Unable to decode base64 SyncP Packet`）→ AES-CCM 解密。
- 关键日志：`EncodedSyncPDataExecution::executionFlow` / `::onMessage` / `[EncodedSyncPDataExecution] %s: SyncPResponse received!`、`SyncP sent succesfully`。

## 4. 策略表完整 JSON Schema（0x836B8，5502 字符）

0x836B8 处是**两个策略表模板**（带缩进的 schema + 紧凑的默认值模板），完整结构如下：

```
policy_table
├─ module_config
│   ├─ preloaded_pt: BOOLEAN
│   ├─ exchange_after_x_ignition_cycles / _kilometers / _days: INTEGER
│   ├─ timeout_after_x_seconds: INTEGER
│   ├─ seconds_between_retries: [INTEGER]
│   ├─ endpoints: { "0x07": {default:[STRING]}, "<service type>": {default:[STRING], "<app id>":[STRING]} }
│   ├─ notifications_per_minute_by_priority: {EMERGENCY/NAVIGATION/COMMUNICATION/NORMAL/NONE: INTEGER}
│   └─ OPTIONAL: {vehicle_make/vehicle_model/vehicle_year: STRING}
├─ functional_groupings
│   └─ "<functional grouping>"
│       ├─ OPTIONAL: {user_consent_prompt: MESSAGE_ID}
│       └─ rpcs: { "<rpc name>": { OPTIONAL:{parameters:[STRING]}, hmi_levels:[HMI_LEVEL] } }
├─ consumer_friendly_messages: {version, messages:{<code>:{languages:{<lang>:{tts,label,line1,line2}}}}}
└─ app_policies
    ├─ default / device / <app>
    │   ├─ keep_context: BOOLEAN
    │   ├─ steal_focus: BOOLEAN
    │   ├─ priority: APP_SCHEME
    │   ├─ default_hmi: HMI_LEVEL
    │   ├─ groups: [FUNCTIONAL_GROUP]        ← app 被授权的功能组
    │   └─ OPTIONAL: {preconsented_groups:[FUNCTIONAL_GROUP]}  ← 预同意组(免用户确认)
    ├─ <app> 额外有 nicknames:[STRING]
    ├─ <revoked_app>: null
    └─ <default_app>: STRING
```

**bypass 语义**：`app_policies["<app>"].groups` 决定 app 能调用的 RPC 功能组；`preconsented_groups` 免用户确认；`default_hmi` 决定初始 HMI。让目标 app 拿到含 GetDTCs 的 group，即完成提权。

## 5. PolicyTableValidator::validatePolicyTable 定位

- 函数名字符串 @0x83600，格式串 `%s - Unsupported validation file type %s` @0x83658。
- 实现代码在 **0x1AA000~0x1B0000 区域**（大量引用 0x83600~0x83A00 的字段名子串），如 0x1AA2FC 函数（push {r4-r8,sb,lr}）调用 0x194E80（取文件类型）、0x195D18、0x1A083C（验证字段）。
- 这是**回灌成败的关键**：之前 base64 单段策略表 JSON 被车机静默丢弃，极可能是**没通过 validatePolicyTable 的字段/结构校验**（或没做 AES-CCM 加密）。

## 6. 下一步

1. 反汇编 validatePolicyTable（0x1AA000 区），搞清**哪些字段必需/可选、类型如何校验**，构造能过验证的策略表 JSON。
2. 定位 **AES key**（libtomcrypt aes_setup 的调用点，key 可能是硬编码 16/32 字节或从 VIN/ESN 派生）。
3. 组合「合法 JSON + AES-CCM 加密 + SyncP 头」构造入站 PTU 响应，回灌成功 → GetDTCs 可调用。

## 7. 加密算法 AES-256 确认 + decrypt 链 + key 追查（追加）

### 7.1 libtomcrypt 完整模块清单（决定性证据：非 CCM）

完整列出编译进固件的 libtomcrypt 源文件（UTF-8 `__FILE__` 残留，正则扫 `.c` 结尾）：

```
...\syncpapi\libtomcrypt\base64_decode.c
...\syncpapi\libtomcrypt\base64_encode.c
...\syncpapi\libtomcrypt\sha256.c
...\syncpapi\libtomcrypt\crypt_register_hash.c
...\syncpapi\libtomcrypt\aes.c
...\syncpapi\libtomcrypt\omac_done.c
...\syncpapi\libtomcrypt\omac_process.c
...\syncpapi\libtomcrypt\omac_init.c
...\syncpapi\libtomcrypt\zeromem.c
```

**只有这 9 个**。没有 ccm.c / cbc.c / ctr.c / gcm.c → **不是 AES-CCM**。实际是 **AES 单块 + OMAC(CMAC) 认证 + base64**，分组模式由 syncpapi 层自实现（大概率 ECB，因为无现成模式代码）。SHA256 的 K 表（0x428a2f98 等）搜 0 处 → SHA256 是死代码，实际未用。

### 7.2 AES 是 256 位 key（32 字节）

- 核心 decrypt 函数 **0x12C3E8**（`push {r4-r8,lr}`，源文件 **cpdataexecution.cpp**，日志 `decoding base64 packet`）内部，在 0x12C4A4 `bl 0x26DFC4`（AES setup，经 descriptor 函数指针间接调用）时传 **r2=0x100=256** = AES-256 的 keylen（位）。
- AES S-box 两种表示：**逆 S-box 字节重复展开** @0xAE668 起（`52 52 52 52 / 09 09 09 09 / 6a 6a 6a 6a / d5 d5 d5 d5 ...`，用于 key schedule SubWord 的字节并行）+ **标准 Te0 表** @0xAF268（`c66363a5 f87c7c84 ee777799 f67b7b8d`）。原始 S-box 16 字节 / 逆 S-box 16 字节均搜 0 处（被展开表取代）。

### 7.3 decrypt 调用链（入站 base64→AES 解密）

```
0xE63D4 (SyncP 数据处理，对 obj+0xd0 / obj+0xd4 两段解密)
   └─ bl 0x12D098 (decrypt 封装, r3=0x5d=']')
        └─ bl 0x12C3E8 (核心: base64 解码 + AES-256 setup + 解密)
             0x12C4A4  bl 0x26DFC4  ← AES setup(key=r8, keylen=0x100)
```

- 0x12D098 被 bl 调用 6 处：0xE63E8/0xE63F8/0xE89B8/0x10EA54/0x13C280/0x166D0C。
- 0x12C3E8 内部先做 base64 字符校验（cmp 0x5d=']' / 0x5b='[' / 0x5c='\' 三种操作类型），失败路径加载日志 `decoding base64 packet` + 源文件 `cpdataexecution.cpp`。

### 7.4 key 位置 + 结论：非硬编码，可能运行时派生

- **key 指针 = 上下文对象 +0xc**（decrypt 里 `r1 = obj+0xc` 传给 AES setup）。
- **32 字节高熵块（熵≥6.5）且被代码 RVA 引用 = 0 处** → key **不是硬编码的 32 字节常量**。
- 结合 SHA256 死代码、OMAC 存在，**key 极可能是运行时从 VIN/ESN 或固定种子派生的**（或分段/低熵存储）。这是最后一块拼图：追「谁往 key 上下文对象 +0xc 写入」即可定位 key 来源。

## 附：关键偏移速查（applink_S000_win8192.bin，2,996,220B）

| 偏移 | 内容 |
|---|---|
| 0x8300 | `core::Singleton<class CommandTable>::create` |
| 0x83600 | `PolicyTableValidator::validatePolicyTable` |
| 0x836B8 | 策略表 JSON schema ×2（5502 字符） |
| 0x91394 | RPC 名 `EncodedSyncPData`（RVA 引用 3 处） |
| 0xAEFFA | AES T-table |
| 0xAF6BC | `...\libtomcrypt\aes.c` |
| 0x81914 | `...\libtomcrypt\base64_dec.c` |
| 0x1AA000~0x1B0000 | PolicyTableValidator 实现 |
| 0x266D8C | getter thunk → "EncodedSyncPData" |
