# 90-PTU入站链路与key结论

> 时间：2026-12-14（goal round 1）
> 目标：还原 OnEncodedSyncPData 收到 base64 数据后，到落库 CommandTable 的链路，定位回灌被静默丢弃的确切环节，找出 AES key 派生来源。
> 结论一句话：**解密入口和策略表解析入口已定位，中间的完整调用关系仍需验证；静默丢弃环节=AES解密（推断）；key 非硬编码、经 provider 虚函数从运行时资源动态获取，静态镜像不可得。**

> ⚠ **表述修正（2026-12-17）**：本文早期标题是「完整还原」，但后续
> [92-调用图修正与字符串引用机制](92-调用图修正与字符串引用机制.md) 指出部分调用图需要修正
> （例如 `0xEA84C` 是 VehicleData 解析而非入站 SyncP；字符串是 XPR PC 相对引用，旧的 RVA 引用
> 扫描有假阴性）。因此更准确的说法是：**解密入口和策略表解析入口已定位，
> 中间的完整调用关系仍需验证**。本文件保留原编号与主体结论，正文的「8 步」为当前最好模型。

---

## 一、入站链路（8 步，部分环节待验证）

车机侧 AppLinkCoreApp.exe 收到手机发来的 `OnEncodedSyncPData`（SDL RPC 98304/0x18000，BT SPP 承载）后：

| 步骤 | 环节 | 实现 | 地址/证据 |
|---|---|---|---|
| 1 | RPC 分发 | FunctionID→处理类映射 | switch-case @0x1FAE88（命令 ID 0x8C1E2~0x8E8F1），ID=7→`EncodedSyncPData` 字符串 @0x91394 |
| 2 | base64 解码 | libtomcrypt `base64_decode` | 模块 @0x81914；日志 `"Unable to decode base64 SyncP Packet"` @0x52170 |
| 3 | 报文解析 | 24 头+密文+32 尾 | 头 `1F07 <cnt> 00 0024BB37 "V420478"…`；密文 9403 字节；尾 32 字节(MAC) |
| 4 | AES-256 解密 | libtomcrypt `aes` | 解密入口 **0xE63D4**；T-table(Te 表) @0xAEA64~0xAEE60（熵 4.0 高熵区） |
| 5 | CMAC 认证 | libtomcrypt `omac_init/process/done` | omac 模块；`rijndael` descriptor @0xAF668 |
| 6 | JSON 解析 | 策略表 JSON | schema 模板 @0x836B8(3626字符)/@0x85310(1876字符) |
| 7 | 字段校验 | `validatePolicyTable` | **0x1AA2FC**（核心 0x1A083C，哈希查找 0x195D18） |
| 8 | 落库 | CommandTable 展开 | `CommandTable` RTTI @0x832C；`getCommandAllowed` 判定 |

libtomcrypt 仅链接 9 个模块：`base64_decode/encode, sha256, crypt_register_hash, aes, omac_done/process/init, zeromem`。**没有 ctr/cfb/ofb/ccm/gcm**，故加密模式是 AES 裸块 + 手工 CMAC（OMAC）而非 CCM。9403 非 16 倍数 → 流式处理（CTR 或 CFB 手工实现）。

---

## 二、解密调用链（精确地址，已反汇编验证）

```
0xE63D4  解密入口：解密 this[0xd0] 与 this[0xd4] 两段数据
           key 上下文 = *(this+0xc8)   (智能指针 getter 0xE4754)
   └─ 0x12D098  通用解密（6 处外部调用：0xE63E8/0xE63F8/0xE89B8/0x10EA54/0x13C280/0x166D0C）
        └─ 0x12C3E8  解密核心：参数 r1 = key provider 对象；r4 = 模式(0x5b/0x5c/0x5d)
             vtable = 0x52298（str 到 obj[0]）
             └─ 0x26DFC4  key provider 提取：调 vtable[1][2][4] 取句柄/数据，vtable[3] 取 key 长度
                  └─ 0x26EB1C  句柄检查：0xFFFF=有效，0/低16位0=无效，否则 lsr#16 查高16位
                  └─ 0x26D210  写 symmetric_key
```

- 0xE63D4 反汇编关键：`add r0,r4,#0xc8; bl 0xE4754`（取 key 上下文智能指针）→ `ldr r1,[r4,#0xd0]; bl 0x12D098`（解密第一段）→ 同法解密 `[r4,#0xd4]`。
- 0x26DFC4 反汇编关键：`r8=key provider(参数1)`，`ldr lr,[r8]` 取 vtable，`bx` 调 `vtable[1]`（返回句柄存 r7+0xc）、`vtable[2]`（存 r7+0x10）、`vtable[4]`（存 r7+0x18），句柄检查通过后 `vtable[3]`（返回 key 长度）→写 symmetric_key。

---

## 三、静默丢弃环节（已定位）

回灌实验：手机发**明文**策略表 JSON（base64 后）→ 车机：

1. base64 解码：**成功**（明文 JSON 能解出）
2. AES-256 解密：**失败**（明文不是 AES 密文，解密得垃圾）
3. 解密失败 → 静默返回（`tst r0,r5; bne 错误路径`，无日志、无推送）

**根因：回灌的是明文，而车机期望 AES-256 加密后的密文。** 正确回灌必须先拿到 key，加密 JSON 再发。这正是 key 追查的动因。

---

## 四、AES key 派生来源（最终结论：静态不可得）

### 4.1 穷尽搜索证据（全部落空）

| 搜索项 | 结果 |
|---|---|
| 连续 32 字节高熵块（AES-256 key 直接硬编码） | **0 候选** |
| 64 字符 hex（ASCII 与 UTF-16 两种形态） | **0 候选**（search_hexkey.py） |
| `Crypt*` 字符串（CryptoAPI 调用名） | **0** |
| `Encrypt`/`Decrypt` 字符串（函数名残留） | **0** |
| SHA-256 常量 IV@0x2036F8 / K@0x202650 的引用 | **0**（死数据或内联实现） |
| 20+ 关键词（key/secret/iv/nonce/salt 等） | **0** |

### 4.2 key 的动态获取机制

key **不是常量**，而是运行时通过 **key provider 抽象层（虚函数）** 获取：

- key provider 对象存储在 PTU 入站对象（EncodedSyncPDataExecution）的 **+0xc8 字段**（智能指针，getter 0xE4754）。
- 该对象 vtable 的虚函数依次返回：句柄（vtable[1]）、数据1（vtable[2]）、数据2（vtable[4]）、key 长度（vtable[3]）。
- 句柄检查 0x26EB1C 的语义：`0xFFFF=有效`、`0 或低16位0=无效`、`否则 lsr#16 查高16位` —— **这是 16 位 key 句柄/ID 的查表模式，不是标准 CryptoAPI 的 32 位 HCRYPTKEY**。

### 4.3 结论

1. **key 不在镜像明文里**（穷尽搜索证明）。
2. **key 通过运行时 key provider 抽象层获取**，句柄模式指向**运行时系统资源**（最可能是车机 DataPool 里的 key 条目，或福特定制的 key store）。
3. **静态逆向拿不到 key 的具体值**。要拿到 key，必须**动态 dump**（车机运行时读 +0xc8 指向的对象，或读 DataPool），这是静态分析的天花板。

### 4.4 key material 四元组与句柄→DataPool 偏移（round 6 补强）

0x26DFC4（key provider 提取）实际调 **4 个虚函数**，返回 key material 四元组：

| 材料 | 来源虚函数 | 落点 | 语义 |
|---|---|---|---|
| ① | vtable[1] | r7[0xc] | 16 位句柄（0x26EB1C 检查，0xFFFF=有效哨兵） |
| ② | vtable[2] | r7[0x10] | 数据1 |
| ③ | vtable[3] | r4（直接传 0x26D210） | key 长度 |
| ④ | vtable[4] | r7[0x18] | 数据2 |

关键：**句柄高 16 位经 0x26DC78 转成 DataPool 偏移**：

```
0x26DC78: r4 = (r0 + 0x64) * 0x3e8     ; (句柄高16位 + 100) * 1000
          范围检查 [0x186A0=100000, 0x1FFB7=131063)
          → 条目 ID 0~30，每条 1000 字节，从偏移 100000 起
```

0x26D210（写 symmetric_key）把（偏移, key 长度）存进对象 [0]/[4]，再调 this 的 vtable[5] 取结果。→ **key 字节 = DataPool 里 (id+100)*1000 偏移处、长度由 vtable[3] 给的条目**，这是运行时数据，镜像里只有句柄→偏移的转换代码。

key provider 是两层结构：`Execution.this+0xc8`（shared_ptr getter 0xE4754）→ 外层对象 A → `A+0xc` → 内层对象 B（带 vtable，vtable[1]~[5] 就是上述虚函数）。

顺带纠正 agent-1 两处误判：0x1A7EC8 不是 key 工厂（是 40 字节小对象分配）；0xB6D74 不是 key 相关（是结果解析函数，`cmp r2,#0xc0000005` 为 STATUS_ACCESS_VIOLATION 分支）。find_key_vtable.py 在 6285 个 vtable 候选中未找到 crypto 虚函数，说明 key provider 的 vtable 是运行时构造/注册的，非镜像静态表。

### 4.5 DataPool = 注册表 Software\EB\DataPool\（round 7 决定性突破）

**DataPool 不是文件/连续字节区，而是 Windows 注册表**。字符串字面量证据：

| 字符串 | 偏移 | 含义 |
|---|---|---|
| `Software\EB\DataPool\` | 0xC58C | RegistryDataPool 默认注册表路径（`dataPoolRegistryPath` 默认值） |
| `DataManager::RegistryDataPool::setValueDWORD/getEnum/flush/setValueString/closeEnum/enumInit/getValueDouble/getValueFloat/setValueDouble/setValueFloat/createGenericNamespace/convertNameToRegistryStyle` | 0xBE6A~0xC90E | RegistryDataPool 完整方法集（键值对 CRUD） |
| `core::CRegistryHelper::readStringRegistryValue/readBinaryRegistryValue` | 0x4218/0x44F0/0x480E | 注册表读取辅助类（含 keyname/keyType 日志） |
| `AppLinkRegistryDataStore::setDataPool/clearAll/setShortAppName/setCustomizedAppName/setHelpItem` | 0x19BC0~0x19F40 | AppLink 专用注册表存储（app 名/帮助项，源 applinkregistrydatastore.cpp） |
| `create initial policy consent key` / `ConsentTable::setInitialGroup` | 0x7C39C | consent 表（策略 consent 键，非 AES key） |
| `primary key record item/fields/column position` | 0x36A72~0x3BC96 | **SQLite 数据库**日志（策略表/consent 用 SQLite，非注册表） |

**结论修正**：key 经 key provider（两层结构）从 **RegistryDataPool（注册表 `Software\EB\DataPool\`）** 读取，不是"DataPool 连续字节条目"。上一节 0x26DC78 的 `(句柄高16位+100)*1000` 换算结果是超时/枚举索引，不是字节偏移。WinCE 注册表为 HIVE-based，持久化在车机 flash 的某分区（在升级镜像之外），故镜像里既搜不到 key 字节、也搜不到 .hv 文件。

**存储架构三层**：① RegistryDataPool（注册表，DataPool 抽象）② SQLite（策略表/consent 数据库）③ ConsentTable（consent 键）。AES key 在 ①，策略表/consent 在 ②/③。静态逆向到此为止：镜像里只有"读注册表"代码（CRegistryHelper + RegistryDataPool），无 key 字节本身。

---

## 五、GetDTCs 可调用的 bypass 路径评估

提权目标组名已确定：`ProprietaryData-3`（含 GetDTCs/ReadDID/DiagnosticMessage，见 86-pyapplink 文档）。三条路：

| 路径 | 做法 | 卡点 |
|---|---|---|
| **D 动态 dump key** | 拿到 key → 正确加密提权 JSON → 回灌 → 车机解密校验落库 | 需车机运行时访问（WinCE 调试口/DataPool 读取），静态不可得 |
| **B 数据补丁** | 改 CommandTable 落库数据（策略表）→ cab 投放 | cab 无签名字段（89号），但"是否经 DSM 验签"未定，只能台架备件机验证 |
| **C 代码补丁** | 改 getCommandAllowed 返回恒真 → cab 投放 | 同上，且需精确定位补丁点 |

**D 路径的前置**（key 静态不可得）已在本轮确认，属于硬结论。下一步的现实选择是 B/C（依赖 cab 投放的 DSM 验签结论，需台架机验证）或 D（动态访问车机）。

---

## 六、本轮新增工具

`D:\Focus\模块逆向\APIM\windows侧\unpacked\06-tools\`：
- `search_hexkey.py` — 64 字符 hex（ASCII/UTF-16）搜索
- `dump_vtable.py` — vtable 函数指针 dump
- `scan_entropy.py` — 16 字节粒度熵扫描（定位 T-table 边界）
- `search_caller.py` / `search_caller2.py` — ARM bl 调用点搜索
- `dis_keyflow.py` / `dis_decrypt_chain.py` / `dis_e63d4.py` — 各关键函数反汇编
