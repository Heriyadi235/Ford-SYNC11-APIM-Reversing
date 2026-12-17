# 86 - SyncP 报文结构与解密流程（入站过程还原·阶段一）

> 时间：2026-12-13 深夜。目标：完整还原 PTU 策略表入站过程，定位回灌被静默丢弃的确切环节。本轮：从抓包数据 + decrypt 反汇编，精确还原 SyncP 包格式与解密调用链。

## 1. SyncP 包格式（出站抓包精确解析）

抓包文件 `D:\DSH\SyncFirmware\66-EncodedSyncPData\car_ptu_capture\ptu_clean_1.bin`（9459 字节），结构为 **24 字节明文头 + 9403 字节密文 + 32 字节尾**：

```
偏移  内容（ptu_clean_1 / ptu_clean_2 对比）
0x00  1F 07                      魔数（两包相同）
0x02  18 / 19                    ← 序号（递增 +1）
0x03  00                         保留
0x04  00 24 BB 37                长度/标志（24 BB = 0x24BB = 9403 = 密文长度）
0x08  56 34 32 30 34 37 38       "V420478"（7字节，版本号）
0x0F  00 00 00                   保留
0x12  67 / 69                    ← 变量（递增 +2，可能是 IV/nonce 的一部分或滚动计数）
0x13  00 00 00 00 00             保留（5字节）
0x18  [9403 字节密文]            高熵（H≈7.8），两包 99% 不同 → 随机化加密
尾部  [32 字节]                  高熵，两包不同 → 大概率 CMAC-256 认证 tag
```

关键结论：
- **9403 不是 16 的倍数**（9403 = 587×16 + 11）→ 加密是**流式模式**（密文长 = 明文长），不是 CBC/ECB + padding。
- 32 字节尾两包不同、高熵 → 是**认证 tag**（AES-256 的 CMAC tag 恰好 32 字节），不是固定常量。
- 头里的 24 BB 正是 9403（密文长度），说明这个字段自描述包体长度。

## 2. decrypt 完整调用链（入站 base64 → AES-256 解密）

```
OnEncodedSyncPData（手机发来 base64 字符串数组）
  └─ 0xE63D4  SyncP 数据处理（对 obj+0xd0 / obj+0xd4 两段分别解密）
       └─ bl 0x12D098  decrypt 封装（new(0xc) 分配上下文 + 传 key）
            └─ bl 0x12C3E8  解密核心（设置 vtable 0x52298 + AES-256 setup + 解密）
```

**0x12D098（decrypt 封装）关键反汇编**：
```
0x12d0a8  mov r0, #0xc
0x12d0ac  bl 0xb32e4          ; new(12) 分配 key 上下文对象
0x12d0bc  mov r3, #0x5d       ; r3 = ']'（操作类型）
0x12d0c0  mov r2, r4          ; r2 = 数据
0x12d0c4  add r1, r5, #0xc    ; r1 = 上下文对象 + 0xc  ← 这就是 KEY
0x12d0d0  bl 0x12c3e8         ; decrypt(新对象, key, 数据, ']')
```

**0x12C3E8（解密核心）关键反汇编**：
```
0x12c3fc  bl 0x26dcf4          ; 初始化
0x12c400  ldr lr, =0x52298
0x12c40c  str lr, [r5]         ; 设置 vtable 0x52298
0x12c408  cmp r4, #0x5d        ; 操作类型 ']'
0x12c414  cmp r4, #0x5b        ; '['
0x12c424  cmp r4, #0x5c        ; '\'（三种操作码）
0x12c468  mov r1, #0x30; bl 0x26de74   ; 某种 setup
0x12c478  bl 0x26d004          ; 获取 AES 上下文
0x12c4a4  mov r2, #0x100; bl 0x26dfc4  ; AES setup(key, keylen=0x100=256位) ← AES-256 铁证
```

- 错误路径加载日志 `%s decoding base64 packet failed!` + 源文件 `encodedsyncpdataexecution.cpp`。
- 操作类型 r4 有三种：`]`(0x5d)、`[`(0x5b)、`\`(0x5c)，是 SyncP 的三种消息操作（非 base64 变体字符）。

## 3. key 位置与来源（追查中）

- **key = 上下文对象 +0xc**，32 字节（AES-256）。
- key 上下文对象 vtable = **0x52298**（仅 2 处引用，都在 0x12C54C/0x12C5D8 的 literal pool）。
- 构造函数 0x12C5A8（设置 vtable 0x52298 + bl 0x26dd18）**不初始化 +0xc**，说明 key 由别处写入。
- 之前结论：**32 字节高熵常量被代码引用 = 0 处** → key 非硬编码。

## 4. 入站链上游（已定位，待串联）

- 0xE63D4 的调用者 = 0xEA84C（唯一）；0xEA84C 的调用者 = 0xEAE84。
- 0xE63D4 参数：`add r0, r4, #0xc8; bl 0xe4754` 取 `*(obj+0xc8)` 作为 key 上下文，`ldr r1, [r4, #0xd0]` 取数据。
- 0x12D098 被 bl 调用 6 处：0xE63E8/0xE63F8/0xE89B8/0x10EA54/0x13C280/0x166D0C。

## 5. 回灌失败的根因判断（阶段一结论）

之前回灌「裸 JSON 的 base64」被静默丢弃，根因**至少**有两层：
1. **缺加密层**：车机 decrypt 期望的是 AES-256 密文（9403 字节流式密文），而回灌发的是明文 JSON，AES 解密必然失败。
2. **缺认证层**：32 字节 CMAC tag 缺失，认证校验不过。

要构造能被接受的入站包，需要：AES-256 密钥 + IV 生成规则 + CMAC 覆盖范围 + 24 字节头的正确字段（序号、变量、长度）。

## 6. 下一步

1. **追 key 最终来源**（谁写入 key 上下文对象 +0xc，或 key 如何从 VIN/ESN 派生）。
2. **反汇编 validatePolicyTable**（0x1AA000 区），搞清字段校验逻辑。
3. 理解 IV 生成（24 头里的 0x67/0x69 变量）+ CMAC 覆盖范围。
4. 组合「合法 JSON + AES-256 加密 + CMAC + 24 头」构造入站包，回灌验证。

## 8. 阶段三：key 架构进一步厘清（2026-12-14 凌晨追加）

### 8.1 入站主函数 0xEA84C 确认

0xEAE84（thunk）→ 0xEA84C（主函数）：`r4=this; bl 0xE63D4(解密两段 obj+0xd0/d4); bl 0xEA1C0(处理解密结果)`。失败走错误日志路径（literal pool 引用 JsonCommandData_XXX::serialize/deserialize 模板名 @0x31768~0x31A00，是 VehicleData 序列化框架，说明此函数在泛化 JSON 处理框架内）。

### 8.2 0x12D098 是「通用 AES 解密封装」，key 上下文全局共享

0x12D098 被 6 处 bl 调用，4 个外部调用点模式完全一致：

| 调用点 | key 上下文来源 | 数据来源 |
|---|---|---|
| 0xE63E8/0xE63F8 | *(this+0xc8) | this+0xd0 / this+0xd4 |
| 0xE89B8 | *(r5+0xc8) | r5+0xd0 |
| 0x10EA54 | *(sp+8 智能指针) | r4+0x20 |
| 0x13C280 | *(r5+0x34) | r5+0x3c |
| 0x166D0C | *(r6+0x40) | r6+0x48 |

统一模式：`r0=&obj.off(智能指针地址); bl 0xE4754(get=*智能指针→key上下文); r1=obj.data; bl 0x12D098(解密)`。→ **key 上下文对象是跨对象共享的「密钥容器」**（多处智能指针引用同一/同型 key 容器），key 加载点在更上游（容器构造点，仍未定位）。

### 8.3 关键新事实：手机是「透明中继」，key 是 Ford 服务器↔车机密钥

sdl_android 的 PoliciesFetcher 从 Ford 服务器拿 base64 直接透传给车机，**手机不做加解密**。→ key 是 **Ford 服务器 ↔ 车机** 的长期密钥（非手机↔车机蓝牙配对密钥）。要么全局硬编码（所有车共用），要么从 VIN 派生（每车不同）。若全局硬编码，找到值即可解密所有车；若 VIN 派生，需找派生算法（sha256/HMAC，车机 VIN=LVSHCAMC6FE000000）。

### 8.4 CSyncPPacket 类名定位

"CSyncPPacket" 仅 1 处 @0x1D6FA，且是模板名 `core::smartptr<class CSyncPPacket>::operator`->'` 的子串（非独立 RTTI 类名）。CSyncPPacket 独立 RTTI 可能被剥离。无 Encrypt/Decrypt/CryptoKey 字符串（加密函数名全剥离）。



| 偏移 | 内容 |
|---|---|
| 0xE63D4 | SyncP 数据处理（解密 obj+0xd0/d4） |
| 0x12D098 | decrypt 封装（new + 传 key） |
| 0x12C3E8 | 解密核心（vtable 0x52298 + AES-256 setup） |
| 0x12C5A8 | key 上下文构造函数（设置 vtable 0x52298） |
| 0x52298 | key 上下文对象 vtable |
| 0x26DFC4 | AES setup（keylen 参数） |
| 0x26D004 | 获取 AES 上下文 |
| 0xEA84C / 0xEAE84 | 入站链上游（待串联） |
| 0x52170 | "Unable to decode base64 SyncP Packet" |
| 0x52098 | encodedsyncpdataexecution.cpp 路径 |

## 7. 阶段二纠正 + 加密模式深挖（2026-12-13 深夜追加）

### 7.1 重要纠正：0x52298 不是 vtable

上文 §2/§3/速查表把 0x52298 标注为「key 上下文对象 vtable」是**错的**。重新验证：
- **0x52298 = UTF-16 字符串 "SyncPRouter is not initialized" 的中部**（完整串开头在 0x5228C）。0x12C3E8 里 `ldr lr,=0x52298; str lr,[r5]` 存的是**字符串指针**，不是 vptr。
- 真正的 crypto 对象 vtable（0x26DCF4 基类构造里 `str 0xAED7C,[r4]`）= **0xAED7C**，但 0xAED7C 落在 T-table 区 0xAE6A8~0xAF660 内（值 0x2a3f2331 等高熵），所以它更可能是 **T-table 指针**而非 vptr。
- key 的核心线索不变：**key = *(obj+0xc8) 这个对象的 +0xc 偏移（32字节）**，obj 是 0xE63D4 的 r4。

### 7.2 字符串池 0x520C0~0x52340（EncodedSyncPDataExecution 类日志）

UTF-16 字符串池，全是 `__FILE__`/`__FUNCTION__` 宏 + 日志：
- 0x520C0 起：源文件路径 `...\oak\src\executionmanagerservice\encodedsyncpdataexecution.cpp`（0x52148 是 "cpdataexecution.cpp" 尾部）
- 0x52170 "Unable to decode base64 SyncP Packet"
- 0x521C0 "%s decoding base64 packet failed!"
- 0x52208 "EncodedSyncPDataExecution::executionFlow"
- 0x5225C "SyncP sent succesfully"
- 0x5228C "SyncPRouter is not initialized"
- 0x522D0 "ExecutionManagerServiceContext is not initialized"
- 0x52338 "EncodedSyncPDataExecution::onMessage"

### 7.3 libtomcrypt 模块清单（最终确认 9 个）

`base64_decode.c / base64_encode.c / sha256.c / crypt_register_hash.c / aes.c / omac_done.c / omac_process.c / omac_init.c / zeromem.c`。**无 ctr_/cfb_/ofb_/ccm_/gcm_/cmac（omac 即 CMAC）**。

→ 密文 9403 非 16 倍数（流式）但无流式模式模块，说明**加密模式是手工实现的**（用 aes.c 的块加密原语 + 应用层 XOR 链，最可能是手工 CTR）。这也解释了 24 头 0x12 字节（0x67/0x69 递增 2）很可能是**手工 CTR 计数器的低字节**。

### 7.4 T-table 引用点（AES 块加密分散定位）

T-table（展开 S-box，0xAE6A8~0xAF660）被引用的代码区：0x26DB44 / 0x26DBC8 / 0x26DCE4 / 0x26DD94 / 0x26DDF8 / 0x26DE64 / 0x26DF5C / 0x26E0F4 / 0x26E230 / 0x26E37C / 0x26E43C / 0x26E4D0 / 0x26E700 / 0x26E894 / 0x26E978 / 0x26F9DC / 0x2720AC。真正的 AES 块加密轮函数待从中定位（引用 T-table 最密集者）。
