# 93 · 提权闭环方案：cab 投放串起 B/C/D/A 四路

> 时间：2026-12-14（round 8 整合）
> 目标：把散落的四路（A 伪造 PTU / B 改落库 / C 改代码 / D 拿 key）串成一条可执行的闭环
> 结论：**cab 投放是主线**——格式已全部打通，只差台架验证；投放能力一旦到手，D 路（拿 key）和 A 路（伪造 PTU）都被自然解锁。

---

## 1. 核心洞察：四路不是并列，是"一主三从"

之前把 A/B/C/D 四条路当并列选项让用户选，是错的。重新梳理依赖关系后：

```
                    ┌── 投 RegSaveKey.exe ──► 导出 Software\EB\DataPool\ hive ──► 拿 AES key ──► A 路伪造 PTU
cab 投放（B/C 路）──┤
  （格式已打通）     └── 投 直接改注册表/SQLite 的 exe ──► 直接授权 GetDTCs（跳过 key+PTU）
```

**cab 投放是唯一的先决能力**。没有它，D 路（要在车机跑 RegSaveKey 代码）和 A 路（要伪造密文 PTU，也得先拿到 key）都无从谈起。

而 cab 投放的格式层面**已经全部打通**（见 §2），只差台架验证"installer 是否接受新包"。

---

## 2. cab 投放现状（格式已打通，证据齐全）

| 项 | 状态 | 证据 |
|---|---|---|
| CAB 外层 MSCF 结构 | ✅ 完全解析 | `88` §1：不压缩（typeCompress=0）、reserve 无签名 |
| 签名 | ✅ **无签名** | `86`：reserve 里 cbCFHeader=20，只有长度元数据 |
| checksum | ✅ 可置 0 | `88` §2：`expand` 实测接受 csum=0 |
| 清单 `.000` 格式 | ✅ 6/6 往返一致 | `89` §1：解析→重建逐字节相同 |
| 目标目录 | ✅ 数据驱动、可控 | `88` §4：官方 6 包用了 4 种路径，含 `\UserData\*` |
| 重打包器 | ✅ 可用 | `89` §2：`expand` 验证 + 改路径/文件名成功 |
| autoinstall.lst | ✅ 可控 | `87` §5.2 |
| **installer 是否接受新包** | ⚠️ **未验证** | 需台架（`89` §6） |
| **投的 exe 是否被执行** | ⚠️ **未验证** | 官方包投了 `DisableDisplayService.exe`，但执行机制未逆向 |

**关键事实**：官方包 `E1BT-14D546-EA`（provider=VersionChecker）投放了
`DisableDisplayService.exe` 到 `\UserData\VersionChecker`（`88` §4）。
这说明 **cab 能投 exe**；那个 exe 大概率被 VersionChecker 在更新流程里执行。

---

## 3. 闭环方案（两条支线）

### 支线 1（保守，先拿 key 再伪造 PTU）

1. 用 `cab_repack.py` 把官方 EA 包的 `DisableDisplayService.exe` 替换成一个
   **RegSaveKey 小程序**（文件名保持 `DISABL~1.002` 不变，让 installer 按原逻辑加载）
2. 小程序干一件事：`RegSaveKey(HKEY_LOCAL_MACHINE\Software\EB\DataPool, ...)`
   把 key 子树导出到一个文件，写进 `\UserData\` 或 U 盘
3. 拿回文件，离线解析 hive，提取 AES key（16/32 字节高熵二进制值）
4. 用 key + 已知的 PTU 报文格式（`90` 号文），伪造一段合法密文 PTU
5. 通过 AppLinkPro 的 `injectPolicyTable`（已实现，correlationID=65535）回灌
6. 车机解密成功 → validatePolicyTable 通过 → 落库 → GetDTCs 授权

### 支线 2（激进，直接提权，跳过 key+PTU）

1. 同样替换 exe，但小程序直接做：
   - 写注册表 `Software\EB\DataPool\` 下的策略数据（需先逆出策略表的注册表键结构）
   - 或写 SQLite 策略库（策略表/consent 用 SQLite，`90` §4.5）
2. 直接给 `app_policies.<app>.groups` 加上含 GetDTCs 的功能组
3. 重启 AppLink 会话，GetDTCs 即授权

> 支线 2 更快，但需要先逆出"策略表/consent 在 SQLite/注册表里的确切落库结构"——
> 这正是 `90` 号文 §4.5 三层存储架构的下一步（落库结构尚未完全逆向）。

---

## 4. 台架验证清单（照着做）

第一阶段（只验证"能否投一个无害文件"）：

1. 造包：`cab_repack.py <官方EA包> <新包> USB_OS~1.999 <探针载荷>`
2. 放 U 盘：`SyncMyRide\` + `autoinstall.lst` 追加一项
3. 插台架 APIM，走 USB 更新流程
4. 验证：`\UserData\VersionChecker\` 下出现探针文件 = 投放能力成立

第二阶段（验证 exe 执行）：

5. 替换 `DisableDisplayService.exe` 为探针 exe（写一个标志文件）
6. 重复更新流程，看标志文件是否出现 = exe 执行能力成立

第三阶段（真提权）：

7. 支线 1：投 RegSaveKey 小程序 → 导出 hive → 拿 key → 伪造 PTU 回灌
8. 支线 2：逆出落库结构后，投直接改注册表/SQLite 的 exe → 直接授权

---

## 5. 诚实的边界

- cab 格式层（造包/改路径/改文件名/重打包）**全部有 `expand` + 往返自检为证**
- 但"installer 接受新包"和"投的 exe 被执行"这两个语义问题，**只有台架能回答**，静态逆向到此为止
- 车上那台**一次都不试**（`72` §13 的砖车红线）；所有验证都在台架备件机

## 6. 本轮产物

| 文件 | 内容 |
|---|---|
| 本文档 | 四路闭环整合 + 台架验证清单 |
| `06-tools\search_key_utf16.py` | key/encrypt/cipher 等 UTF-16 字符串搜索（结论：全 0，非 CryptoAPI） |
| `06-tools\dump_key_ctx.py` | key 字符串上下文 dump（发现 CRegistryHelper/SQLite/ConsentTable） |

## 8. 支线 2 前置：落库结构逆向（round 9 进展）

### 8.1 SQLite 3.6.21 静态链接（已确认）

AppLinkCoreApp.exe **静态链接了完整的 SQLite 3.6.21**，证据：

- 版本/commit 字符串 @0x72154：`2009-12-07 16:39:13 1ed88e9d01e9eda5cbc622e7614277f29bcc551c`（SQLite 3.6.21 的构建时间戳 + commit hash）
- `SQLite format 3` @0x6E24C（数据库文件头魔数）
- `CREATE TABLE sqlite_master(...)` @0x6E670（系统表 schema）
- 完整 SQL 关键字表 @0x6EE48（词法分析器）
- 完整错误消息 @0x71478~0x717A0（"file is encrypted or is not a database" 等）

SQLite 引擎占据 0x6E000~0x75000（约 28KB 字符串 + 更多代码）。

### 8.2 业务 ORM 框架（已确认）

业务层用自定义 ORM（非裸 SQL），日志 @0x36000~0x3C000：

- `record contains required primary key record item, but set as being...` @0x36A72/0x384D8/0x39C96/0x3BC96
- `No primary key provided!` @0x36D9E
- `prepareUpdateStatement: No primary key fields provided to the filter` @0x3827A
- `table '%s' -> different primary key column position!` @0x38DCE
- `VARCHAR` @0x37244、`BEGIN/END/ROLLBACK TRANSACTION` @0x372B4~0x3731C

### 8.3 表结构不在字符串里（结论）

- `CREATE TABLE` 全镜像仅 2 处，都是 SQLite 系统表（sqlite_master/sqlite_temp_master），**无业务表**（app_policies/consent 等）
- `.db` 0 处、数据库文件路径 0 处、`.sqlite` 8 处全是引擎内部系统表名
- 结论：业务表结构**运行时动态拼接 SQL** 或 **C++ 类 + ORM 反射定义**（类成员名被 strip），静态字符串里查不到，需反汇编 ConsentTable 等方法逆出

### 8.4 ★ PDB 符号线索（重大钩子）

@0xB1EF0 发现 RSDS 调试记录（CodeView 格式）：

```
RSDS
GUID = 4007B938-683E-EAAC-07CD-D095F722FE31
Age  = 1
PDB  = AppLinkCoreApp.pdb
```

含义：**原始构建生成了完整符号文件 `AppLinkCoreApp.pdb`**，里面含全部函数名（getCommandAllowed/validatePolicyTable）、类名、成员名、表名、字段名。

已尝试从 Microsoft Symbol Server（404）和 NuGet（403）下载，**均不可得**（Ford 私有符号，不公开）。

**但 GUID `4007B938-683E-EAAC-07CD-D095F722FE31` 是唯一标识**：若未来从任何渠道（Ford 工具包、第三方固件 SDK、逆向社区）拿到这个 PDB，整个逆向直接降维——所有符号一次到位，支线 2 的落库结构、key 派生、getCommandAllowed 判定链全部解开。

### 8.5 ★★ ConsentTable 数据结构与方法（支线 2 关键突破）

@0x7B800~0x7D000 挖出 ConsentTable 类的完整 RTTI 类型与 6 个方法：

**数据结构**（@0x7BDE0，RTTI 完整类型名）：

```
core::map< CStringT<unsigned short>,                        // policyId 字符串
  smartptr< core::map< CStringT<unsigned short>,            // groupName 字符串
    enum ConsentStatus >>>                                  // 同意状态枚举
```

即 `{ policyId → { groupName → ConsentStatus } }`——**consent 按 policyId（default/device）分组，每组按功能组名存同意状态**。

**6 个方法**（源文件 `...\Accessors\PolicyTable\ConsentTable.cpp`，从日志字符串路径片段 `ors\pol` 推断）：

| 方法 | 偏移 | 作用 |
|---|---|---|
| `getInitialPolicyGroupStatus` | 0x7B958 | 读某 policyId 的初始组状态 |
| `createInitialPolicyGroupStatusMap` | 0x7C080 | 建初始组状态 map |
| `getInitialPolicyGroupStatusMap` | 0x7C1A8 | 读整个初始组状态 map |
| `updateDeviceData` | 0x7C264 | 更新 device 数据 |
| `setInitialGroupStatusMap` | 0x7C3A8 | **数据结构线索**：写入初始组状态 map（*未证实*它就是授权入口） |
| `resetUserConsents` | 0x7C490 | 重置用户同意 |

**关键日志**：`create initial policy consent key` @0x7C338、`Failed to get functional group map for policy id[%s]` @0x7C128、`Failed to set group status` @0x7C2F0、`Expected groups as array` @0x7C038。

**支线 2 落点**：`setInitialGroupStatusMap` 是**数据结构线索**——它写入初始组状态 map，但**尚未证实**它就是 PTU 落库的最终写入点/授权入口（见 §8.6：它的函数名字符串是死字符串，落库函数 0x1BB604 也没有直接调用它）。若后续验证成立，把含 GetDTCs 的功能组（如 Diagnostic-1）的 ConsentStatus 写成 GRANTED 即可授权，绕过 PTU 解密/校验全链；ConsentStatus 枚举值（GRANTED/DENIED/ASK_USER）同样属于**未确认**内容。**在拿到执行能力前，不应把这条当成已确认的调用链。**

### 8.6 数据结构修正：consent 粒度是「每 RPC」，不是「每组」（round 10）

@0x8D00~0x9C00 挖出 **ConsentStatus 相关 map 的模板实例化符号残留**（`DeallocateSkipNode`/`setSize` 等 map 内部方法），揭示了比 §8.5 更完整的嵌套结构：

```
core::map< int,                                            // appId（数字）
  core::smartptr< core::map< CStringT<unsigned short>,     // 功能组名/子键（字符串）
    core::smartptr< core::pair<
      core::smartptr< core::cvector< enum ConsentStatus > >,   // ★ 每个 RPC 一个 ConsentStatus 的向量
      core::smartptr< core::map< CStringT<unsigned short>, enum ConsentStatus > >  // 子组名 → 状态
    >>
  >>
>
```

**修正 §8.5 的简化理解**：consent 不是"每组一个状态"，而是**每个 RPC 一个 ConsentStatus**（`cvector<ConsentStatus>`），外加一层 `map<string, ConsentStatus>`（子组映射）。外层还有 int 键（appId）。

**同时确认（负面结论）**：ConsentTable 方法名（setInitialGroupStatusMap 等）、ConsentStatus 类型名、落库函数 0x1BB604 的 bl 调用目标——**全部是死字符串/纯 JSON 解析辅助**（RVA 引用均 0 处）。落库函数 0x1BB604 只调 0x1A6AB4/0x1A35B4/0x19BE68/0x1AECF4/0x1BB53C/0x1A8714（字段匹配+JSON 解析），**不直接调 ConsentTable 方法**。ConsentTable 的调用者需从 PTU 处理更上层追溯，静态投入产出比低（枚举值即使确定，调用它仍需 cab 投放）。

**结论**：支线 2 静态逆向到此为止。ConsentStatus 枚举值 + setInitialGroupStatusMap 调用方式，应在 cab 投放拿到执行能力后**动态确定**（现场 dump ConsentTable 对象）。

## 7. 待办（按优先级）

1. 【最高】等用户确认台架，跑 §4 第一阶段验证 cab 投放
2. 逆出策略表/consent 的落库结构（SQLite 表结构 + 注册表键名），支撑支线 2
3. `cab_repack.py` 补"重命名条目"能力（`89` §3 待办：条目名 ↔ 清单名对齐）
