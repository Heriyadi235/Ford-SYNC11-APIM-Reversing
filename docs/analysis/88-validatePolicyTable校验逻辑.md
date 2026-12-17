# 88 — validatePolicyTable 校验逻辑逆向

> 目标：搞清 `PolicyTableValidator::validatePolicyTable` 校验策略表 JSON 时，哪些字段必需、哪些可选、类型如何校验，从而确定一个"最小可过校验"的策略表。
> 固件：`D:\DSH\SyncFirmware\analysis\applink_S000_win8192.bin`（2,996,220 字节，ARM 模式 LE，代码区 0xB0000~0x2B0000）。

---

## 1. 结论摘要

- **校验规则 = 固件里内置的三个策略表 JSON 模板**，其中 `OPTIONAL` 键标记的就是可选字段，非 `OPTIONAL` 的是必需字段。
- **车机当前（SYNC 1.1）实际用的校验模板是「模板1」**（@0x836B8，含 `preloaded_pt`），由 `validatePolicyTable` 本体的验证核心函数引用其字段名确认。
- 字段名的类型约束直接在模板里以大写枚举词标注（`"BOOLEAN"` `"INTEGER"` `"STRING"` `"HMI_LEVEL"` `"APP_SCHEME"` `"FUNCTIONAL_GROUP"` `"MESSAGE_ID"`）。
- `validatePolicyTable` 本体（0x1AA2FC）是**纯分发函数**，本身不引用字段名；真正的逐字段校验在它调用的子函数里。

---

## 2. 三个 schema 模板（均为 UTF-16 LE）

| 模板 | 偏移 | 长度 | 特征 |
|---|---|---|---|
| 模板1 | 0x836B8 | 3626 字符 | 详细带缩进，**含 `preloaded_pt`**，字段多为必需 |
| 模板2 | 0x85310 | 1876 字符 | 紧凑，**无 `preloaded_pt`**，多数字段变 OPTIONAL，新增 `vehicle_make/model/year`、`default_app` |
| 模板3 | 0x861B8 | 20 字符 | 极简空壳 `{"policy_table":{}` |

三个模板是**相邻存放**的（0x836B8 → 0x85310 → 0x861B8），对应三个不同版本的策略表格式。模板1=新版本（含 `preloaded_pt`，SDL 后加的预加载功能），模板2=老版本，模板3=最老的空壳。

---

## 3. validatePolicyTable 本体（0x1AA2FC）

完整反汇编（capstone ARM）：

```
0x1AA2FC: push  {r4,r5,r6,r7,r8,sb,lr}
0x1AA300: r7=r2 ; r8=r1 ; r5=r0        // r0=this, r1=文件名/输入, r2=输出标志
0x1AA310: bl 0x194e80                   // r6 = 取文件类型(返回 r6)
0x1AA324: bl 0x195d18(this+0x188, r8, r6) // 哈希查找字段名→描述符
0x1AA32C: bne 0x1aa3d4                  // 查找失败→返回 r4=0
0x1AA334: cmp r7,#0 ; beq 0x1aa3d4      // 输出标志为0→返回
0x1AA340: bl 0x1a083c(this, r6+0x3d)    // ★ 验证核心(引用模板1字段名)
0x1AA354: bl 0x267fc8 (条件)
0x1AA394: bl 0xb3304
0x1AA3B4: bl 0x1a0f68(this+0x188, r2, r6)
0x1AA3CC: bl 0x194c2c
0x1AA3D4: r0=r4 ; pop ; bx lr          // 返回 r4(结果指针或0)
```

调用链：**0x194e80(取类型) → 0x195d18(哈希查找) → 0x1a083c(验证核心) → 0x1a0f68/0x194c2c(收尾)**。

### 验证核心 0x1a083c 引用模板1 的证据

0x1a083c 的 literal pool（0x1AA8E0~0x1AB170 区）里的 u32 常量指向**模板1**的字段名（而非模板2/模板3）：

| 引用点 | 指向偏移 | 内容 |
|---|---|---|
| 0x1AAED4 | 0x836CC | 模板1 开头 `y_table": {` |
| 0x1AAED8 | 0x836F0 | 模板1 `"module_config"` |
| 0x1AB164 | 0x83708 | 模板1 module_config 内部 |
| 0x1AB16C | 0x83734 | 模板1 `"preloaded_pt"` |

而模板2（0x85310+）的字段名只被 0x1D9000~0x1E6000 区的代码引用（那是策略表**序列化/生成默认表**的函数，不是校验），模板3 无引用。

> 结论：**validatePolicyTable 用模板1 校验**。模板2/模板3 是旧格式兼容/生成用途，与入站校验无关。

---

## 4. 字段校验清单（模板1，必需/可选/类型）

### 4.1 顶层结构
- `policy_table` — 必需（根对象）
- 直接子键：`module_config`、`functional_groupings`、`consumer_friendly_messages`、`app_policies` — **全部必需**（模板1 里都在 OPTIONAL 之外）

### 4.2 module_config（8 个字段，全必需，无 OPTIONAL）

| 字段 | 类型 | 必需 |
|---|---|---|
| `preloaded_pt` | BOOLEAN | ✅ 必需 |
| `exchange_after_x_ignition_cycles` | INTEGER | ✅ 必需 |
| `exchange_after_x_kilometers` | INTEGER | ✅ 必需 |
| `exchange_after_x_days` | INTEGER | ✅ 必需 |
| `timeout_after_x_seconds` | INTEGER | ✅ 必需 |
| `seconds_between_retries` | [INTEGER]（数组） | ✅ 必需 |
| `endpoints` | 对象，含固定键 `"0x07"`（其下 `default`:[STRING]）+ 占位 `<service type>` | ✅ 必需 |
| `notifications_per_minute_by_priority` | 对象，5 个固定键 EMERGENCY/NAVIGATION/COMMUNICATION/NORMAL/NONE，各 INTEGER | ✅ 必需 |

### 4.3 functional_groupings

| 字段 | 类型 | 必需 |
|---|---|---|
| `<functional grouping>`（占位，任意组名） | 对象 | ✅（至少一个组） |
| └ `rpcs` | 对象 | ✅ 必需 |
| └ └ `<rpc name>`（占位） | 对象 | ✅ |
| └ └ └ `hmi_levels` | [HMI_LEVEL]（枚举数组） | ✅ 必需 |
| └ `user_consent_prompt` | MESSAGE_ID | ⬜ OPTIONAL |
| └ `<rpc name>.parameters` | [STRING] | ⬜ OPTIONAL |

### 4.4 consumer_friendly_messages

| 字段 | 类型 | 必需 |
|---|---|---|
| `version` | STRING | ✅ 必需 |
| `messages`（整个子树） | 对象 | ⬜ OPTIONAL |

### 4.5 app_policies

固定键 `default`、`device`、占位 `<app>`（任意 app id）、占位 `<revoked_app>`（值 null）。

每个 app（default/device/`<app>`）的字段：

| 字段 | 类型 | 必需 |
|---|---|---|
| `keep_context` | BOOLEAN | ✅ 必需 |
| `steal_focus` | BOOLEAN | ✅ 必需 |
| `priority` | APP_SCHEME（枚举） | ✅ 必需 |
| `default_hmi` | HMI_LEVEL（枚举） | ✅ 必需 |
| `groups` | [FUNCTIONAL_GROUP] | ✅ 必需 |
| `preconsented_groups` | [FUNCTIONAL_GROUP] | ⬜ OPTIONAL |
| `nicknames`（仅 `<app>`） | [STRING] | ⬜ OPTIONAL |

---

## 5. 最小可过校验的策略表

基于模板1，把所有必需字段填上（值取合法枚举），可得到最小可过校验的策略表：

```json
{
  "policy_table": {
    "module_config": {
      "preloaded_pt": false,
      "exchange_after_x_ignition_cycles": 100,
      "exchange_after_x_kilometers": 5000,
      "exchange_after_x_days": 30,
      "timeout_after_x_seconds": 60,
      "seconds_between_retries": [5],
      "endpoints": { "0x07": { "default": [""] } },
      "notifications_per_minute_by_priority": {
        "EMERGENCY": 1, "NAVIGATION": 1, "COMMUNICATION": 1, "NORMAL": 1, "NONE": 1
      }
    },
    "functional_groupings": {
      "MyGroup": {
        "rpcs": {
          "GetDTCs": { "hmi_levels": ["FULL"] }
        }
      }
    },
    "consumer_friendly_messages": { "version": "1.0" },
    "app_policies": {
      "default": {
        "keep_context": false, "steal_focus": false,
        "priority": "NONE", "default_hmi": "NONE", "groups": ["MyGroup"]
      },
      "device": {
        "keep_context": false, "steal_focus": false,
        "priority": "NONE", "default_hmi": "NONE", "groups": ["MyGroup"]
      }
    }
  }
}
```

**注意（提权要点）**：`app_policies` 里 `<app>` 是占位符，可写入任意 app id（app 的 policyId），其 `groups` 数组决定该 app 被授予哪些功能组。把目标 app 挂到包含 `GetDTCs`/`DiagnosticMessage`/`ReadDID` 的功能组上，即可让 `getCommandAllowed` 放行这些 RPC。

---

## 6. 关键偏移速查

| 项 | 偏移 |
|---|---|
| `PolicyTableValidator::validatePolicyTable` 函数名字符串 | 0x83600（UTF-16） |
| 格式串 `%s - Unsupported validation file type %s` | 0x83658 |
| 模板1（校验用，含 preloaded_pt） | 0x836B8（3626 字符） |
| 模板2（旧格式） | 0x85310（1876 字符） |
| 模板3（空壳） | 0x861B8（20 字符） |
| validatePolicyTable 本体 | 0x1AA2FC |
| 取文件类型 | 0x194E80 |
| 哈希查找字段名 | 0x195D18 |
| 验证核心（引用模板1字段名） | 0x1A083C |
| 收尾 | 0x1A0F68 / 0x194C2C |
| `rpcs` 字段名唯一精确 RVA 引用 | 0x1BB918（rpcs@0x83FF4） |
| `hmi_levels` 字段名唯一精确 RVA 引用 | 0x1BE870（hmi_levels@0x841CC） |
| app_policies 字段名字符串指针数组 | 0x1C8A00（10 个连续 u32） |

---

## 7. 已知局限 / 待确认

- 模板2（0x1D9000~0x1E6000 区）的具体用途（策略表生成 or 旧格式兼容）尚未确认函数名，但不影响入站校验结论。
- 类型校验的具体实现（如 `INTEGER` 是否拒绝负数、`HMI_LEVEL` 是否校验枚举合法值）需进一步反汇编验证核心 0x1A083C 才能逐条坐实；模板只给出"字段存在性 + 类型标注"这一层。
- `endpoints` 里 `"0x07"` 是硬编码的服务类型键（0x07 = SDL AppLink 服务），模板里以字面量而非占位符出现，推测为必需；实际是否强制存在 `0x07` 需验证。
