# 82 · 让 GetDTCs 可调用：绕开策略表的可行路径

> 时间：2026-12-03
> 最终目标：让 `GetDTCs`（以及 `DiagnosticMessage`/`ReadDID`/`GetVehicleData`）能被调用
> 前提：这四条 RPC **已实现**（`GetDTCsExecution` / `JsonCommandData_GetDTCs` 等，见 `77` §5），
>        只被策略表挡住。
> 证据：`sweep\bypass_leads.txt`、`sweep\cmdtable_flow.txt`、`sweep\sql_schema.txt`
> 红线：装车机不写；台架备件机可读可写。

---

## 0. 结论

策略判定点读的是**从策略表展开出来的 `CommandTable`**，而不是加密的 PTU 报文本身。
因此**绕开策略表 ≠ 必须破解 PTU 加密**。有三条路，按可行性排序：

| 路径 | 是否要密钥 | 是否要刷写 | 难度 |
|---|---|---|---|
| **A. 身份线**（换注册身份） | 否 | 否 | 低，先做 |
| **B. 数据补丁**（改持久化策略表） | 否 | 台架刷写 | 中，最可能成功 |
| **C. 代码补丁**（改判定函数） | 否 | 台架刷写 | 高，兜底 |
| D. 伪造 PTU | **要密钥** | 否 | 排除（服务器死 + 密钥未知） |

---

## 1. 判定链（证据钉死）

```
RPC 到达（蓝牙 SPP）
  → JsonCommandData_GetDTCs 解析
  → CommandTable::getCommandAllowed(appId, "GetDTCs")   ← 策略判定点
  → GetDTCsExecution::executionFlow                    ← 执行（已实现）
```

判定点日志串 `[证]`：

```
CommandTable::getCommandAllowed: cmdConsent=%s -> cmdPermission=%s
CommandTable::getCommandAllowed: cmdPermission=dataPermission=%s
CommandTable::getCommandAllowed: Error retrieving permission data from Command Table -- AppId: %d
CommandTable::getCommandAllowed PTMS: %s App is not registered -- AppId: %d
CommandTable::getParameterAllowed
CommandTable::getCommandConsent
```

**两条独立轴**：`policyPermission`（策略表给了没）和 `consent`（用户同意了没）。
最终 `cmdConsent -> cmdPermission`，即**二者都要过**。

### 1.1 CommandTable 是怎么来的

```
CommandTable::getCommandsFromPolicyTable
CommandTable::addCommandsToCommandMap
CommandTable::update
CommandTable::updateForApp
CommandTable::getAllCommandsInList
CommandTable>::getInstance      ← 单例
```

`[证]` 关键日志：

```
PTMS: Retrieving permissions from Policy Table -- AppClassId: %s
PTMS: %s Failed to read functional group -- Functional Group: %s
PTMS: %s Failed to get HMI levels -- GroupId: %s, RPC: %s
PTMS: Updating Command Table from Policy Table for app %d
```

→ **CommandTable 是"从策略表展开"的内存映射**：`(AppId → RPC → {policyPermission, consent})`。
`getCommandAllowed` 只查这张表，不碰加密报文。

### 1.2 策略表本身存在哪

`[证]`：

```
PolicyTableDeserializer::deserializePolicyTableUpdate %s readData failed for preloaded policy table file
PolicyTableWriter::initializePreloadedPolicyTable
PolicyTableMetaData::getPolicyTableRootKeyName
DataManager::RegistryDataPool
PolicyTableProxy_WriteLock   PolicyTableProxy_Semaphore
```

→ 策略表以**文件/数据池形式**存在 `DataManager` 的 registry data pool 里（"preloaded policy table file"）。
**这是车机自己反序列化后的内部形态，不是加密的 PTU 报文。**

---

## 2. 路径 A：身份线（免费，先做）

### 原理

`CommandTable` 按 `AppClassId` 查策略条目：

```
PTMS: Retrieving permissions from Policy Table -- AppClassId: %s
```

同一台车在两次实测里权限集不同（`61` 号文：11-17 有 `SystemRequest`/`GetSystemCapability`，12-02 换成 `SyncPData`/`OnTBTClientState`）。
**说明"身份 → 权限集"的映射会变**，值得穷举。

### 做法（工具已就绪）

我们已有 `identity.json` + `reinit` 的能力（`72` 号文 §11.2 计划、AppLinkPro 可重注册）。逐项改：

```
appID / fullAppID / appHMIType(NAVIGATION/MEDIA/COMMUNICATION/DEFAULT)
languageDesired / syncMsgVersion / appVersion / appName
```

每改一项 → 重注册 → 看 `OnPermissionsChange` 是否出现 `GetDTCs`。

### 判据

出现含 `GetDTCs` 的 `permissionItem` → **当场成功**，收工。

### 失败含义

如果穷举完都没有 → 说明当前策略表里**没有任何条目**给 GetDTCs（大概率），转入路径 B。

---

## 3. 路径 B：数据补丁（改持久化策略表）

### 原理

绕开加密的办法不是"伪造 PTU"，而是**直接改车机已经落库的那份策略表**。
因为判定点读的是展开后的数据，不是加密报文。

### 步骤

```
B1. 台架备件机上电，跑一段时间（让策略表稳定落地）
B2. 直读存储 / dump flash（接入方式见 72 §17；或用 81 §3 的串口）
B3. 定位持久化策略表：
    - 找 registry data pool（DataManager）里的 "preloaded policy table" 条目
    - 或直接搜 functional_groupings / app_policies / "GetDTCs" 的序列化痕迹
    （find_synclog.py 可复用其扫描逻辑；另写 find_policy.py 扫 JSON 键 + 序列化结构）
B4. 理解其内部序列化格式（很可能就是 serializeOutgoingPolicyTable 的产物形态）
B5. 把 GetDTCs / DiagnosticMessage / ReadDID / GetVehicleData 加进
    我们 app 对应策略条目的 functional groupings，并把 consent 设为允许
B6. 写回 → 刷回备件机（或直接改镜像再刷）
B7. 验证：重注册 → OnPermissionsChange 应出现 GetDTCs → 发一次 GetDTCs → 看 SUCCESS
```

### 为什么这条路"最可能成功"

- **不需要密钥**：改的是明文内部数据
- **不动代码**：判定逻辑照旧，只是它读到的新数据里含 GetDTCs
- **风险可控**：台架备件机，改坏了重新刷

### 关键未知（决定 B 的进度）

1. 持久化策略表在 data pool 里的**确切 key / 文件名**（`getPolicyTableRootKeyName` 的返回值）
2. 内部序列化格式（JSON？还是自定义二进制？）
   - `PolicyTablePathBuilder`（JSON 路径引擎）的存在暗示**内部很可能就是 JSON**
3. `CommandTable` 是启动时从策略表**重建**，还是 PTU 时重建？
   - 若启动时重建 → 改数据后重启即生效，最理想
   - 若只在 PTU 时重建 → 需要触发一次"从策略表刷新"（`update` 的调用点）

---

## 4. 路径 C：代码补丁（兜底）

改 `CommandTable::getCommandAllowed` 的返回，让 `GetDTCs` 恒为允许。

```
C1. 修解包 → 合法 PE（见 74 §3，仍是纯软件前置）
C2. 反汇编定位 getCommandAllowed 的判定分支
C3. 打一个最小补丁（例如对特定 RPC 名短路返回允许）
C4. 写回 flash（台架）
```

风险：若启动镜像有签名校验（`ULDR_SBOOT::CheckSignature` 见于 `64` 号文，但那是**更新时**校验，
**启动时是否校验尚未确认**），代码补丁可能被拒 → 这条路可能直接堵死，所以排在 B 之后。

---

## 5. 一个被排除、但容易误入的坑

`onAllowAllGroupsForAppRequest` / `onAllowGroupForAllRegisteredAppsRequest` 这类"允许组"消息
**只改 consent，不改 policy**。因为 GetDTCs 压根不在任何已挂载的组里，consent 给满也没用。

> 除非持久化表里定义了"含 GetDTCs 但未挂载"的隐藏组，且"allow all groups"会把它也挂上。
> 这一点**无法离线确认**（表在设备里），只能在路径 B 拿到表之后顺带看一眼。

---

## 6. 建议的执行顺序

```
第 1 步（现在，免费）：路径 A 身份线穷举
    └─ 成功 → 结束
第 2 步（台架）：路径 B 数据补丁
    └─ 先定位持久化策略表 + 搞清楚序列化格式
第 3 步（台架，仅当 B 卡在签名/格式）：路径 C 代码补丁
```

---

## 7. 本轮新增证据文件

- `sweep\bypass_leads.txt` —— 允许组/consent/判定点/DB 线索
- `sweep\cmdtable_flow.txt` —— CommandTable 构建与策略表存储
- `sweep\sql_schema.txt` —— CommandTable 方法清单

---

## 8. 待办

- [ ] 路径 A：写死一个 `identity.json` 变体列表，逐个 reinit 并记录权限集
- [ ] 路径 B：写 `find_policy.py`（在 dump 出的镜像里定位持久化策略表 + 序列化格式）
- [ ] 路径 B：确认 `CommandTable` 重建时机（启动 vs PTU）
- [ ] 路径 C 前置：修 IMGFS 解包出合法 PE
