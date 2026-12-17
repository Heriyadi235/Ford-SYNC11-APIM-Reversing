# 86 · 第五轮：预置策略表结构修正 + cab 无签名（L6 证据链）

> 时间：2026-12-03 第五轮
> 目标：推进 L6（USB 投放）的证据链；同时把策略表结构对齐车机真实 schema
> 结论：**cab 里没有签名，只有元数据**；DSM 验签只覆盖 `.pkg/.pku`；
> 策略表结构有两处需要修正（已产出 v3）

---

## 1. 找到了车机真正的预置策略表（部分）

`analysis\policy_table_clean.utf8.txt`（7,285 字符）与
`policy_table_decoded.json.txt`（1,703 字节输出）是早年从 XPR 流解出的**预置策略表**：

```json
{
  "policy_table": {                       ← ★ 外层包装
    "module_config": {
      "preloaded_pt": true,               ← ★ 标记为预置表
      "exchange_after_x_ignition_cycles": 100,
      "exchange_after_x_kilometers": 1800,
      "exchange_after_x_days": 23,
      "timeout_after_x_seconds": 60,
      "seconds_between_retries": [1, 5, 25, 125, 625],
      "endpoints": {
        "0x04": { "default": ["http://ivsu.software.ford.com/api/getsoftwareupdates"] },
        "0x07": { "default": ["https://policies.telematics.ford.com/api/policies"] }
      },
      "notifications_per_minute_by_priority": { "EMERGENCY":60, "VOICECOM":20,
        "NAVIGATION":15, "COMMUNICATION":6, "NORMAL":4, "NONE":0 }
    },
    "functional_groupings": { "Base-4": { "rpcs": { ... } } },
    "app_policies": { ... }
  }
}
```

**完整度**：`module_config` 完整；`functional_groupings.Base-4` 解到
`CreateInteractionChoiceSet` 就断了（XPR 段被其它数据插开，`41` 号文已记录）。
`app_policies` 未解到。

---

## 2. 由此修正我们的策略表：v3

此前 `ptu_reproduce_v2.json` 有两处**结构性错误**：

| 项 | v2（错） | 真实预置表 | v3（已修） |
|---|---|---|---|
| 外层包装 | 无 | `{"policy_table": {...}}` | ✅ 已加 |
| `endpoints` | `"0x07": "https://…"` | `{"0x07": {"default": ["url"]}}` | ✅ 已改 |

产物：`66-EncodedSyncPData\car_ptu_capture\ptu_reproduce_v3.json`（8,088 字节）

```
顶层键: ['policy_table']
子键: ['module_config', 'functional_groupings', 'app_policies']
module_config 键数: 24
endpoints: {"0x04":{"default":[...]},"0x07":{"default":[...]}}
功能组: Base-4=42, Elevate-1=7
app_policies: default/device → [Base-4, Elevate-1]
```

> 顺带确认：解码尾部接的是**另一段本地化文本**，含
> `%functionalGroupLabels%` 与葡萄牙语/西语的授权提示文案 ——
> 说明车机里确实有**按功能组名填充的授权提示模板**（`81` 号文那套 consent 机制的用户可见面）。

---

## 3. 一条推论：车机现在跑的就是预置表

服务器从没成功下发过策略表（`75` 号文：任何合法请求都 500），
所以车机当前的权限集 **= 预置表展开**。

实测 42 条 RPC 与预置表 `Base-4` 一致 → **L5（工厂重置）是个空操作**，不会带来任何权限变化。
这条要在方案里标注，避免以后白试。

---

## 4. L6 证据链：cab 里**没有签名** ★

### 4.1 解析方法

MSCF 头 `flags=0x0004` 表示存在 reserve 区，其布局为：

```
+0x24 u16 cbCFHeader
+0x26 u8  cbCFFolder
+0x27 u8  cbCFData
+0x28 ... abReserve[cbCFHeader]
```

### 4.2 实测（六个 cab 全部一致）

```
8L2T-14D546-AF.cab   cbCFHeader=20  00 00 10 00 | E9 98 01 00 | C8 15 00 00 | 00…
E1BT-14D546-AA.cab   cbCFHeader=20  00 00 10 00 | 65 2F 00 00 | B8 15 00 00 | 00…
E1BT-14D546-DA.cab   cbCFHeader=20  00 00 10 00 | 7B 03 02 00 | B8 15 00 00 | 00…
E1BT-14D546-EA.cab   cbCFHeader=20  00 00 10 00 | 19 4D 04 00 | B8 15 00 00 | 00…
E1BT-14D546-JB.cab   cbCFHeader=20  00 00 10 00 | 6B 37 9C 00 | C0 15 00 00 | 00…
E1BT-14D546-KB.CAB   cbCFHeader=20  00 00 10 00 | B1 29 57 00 | C0 15 00 00 | 00…
```

第二个字段**正好等于 `cbCabinet`（文件总长）**：
`0x2F65=12133`（AA 的 cbCabinet 也是 12133）✓，`0x02037B=131963`（DA）✓。

→ reserve 里是**长度/元数据**，**没有任何 PKCS#7 / 证书 / 摘要**。

### 4.3 与 `85` 号文的校验器对照

| 事实 | 含义 |
|---|---|
| DSM 校验器只处理 `\*.pku` / `\*.pkg` | 我们的包里是 **`.cab`**，不在其管辖范围 |
| cab 内无签名字段（本轮实测） | cab 层没有可校验的签名 |
| 包根目录无清单/哈希文件 | 没有包级完整性文件 |
| `000setup.001` 是纯文本，无摘要 | 脚本层也没有 |

**因此推断**：Ford 的 USB 更新包走的是 **WinCE cab installer 路线**，
不经过 DSM 图验签。**这是目前最有力的"L6 可行"证据。**

### 4.4 仍然存在的风险（不能忽略）

1. **ULDR 可能在施加整个包之前做整体校验**（例如校验 `.sec`，
   然后认为整个 U 盘可信）——这一点字符串层看不出来
2. `UpdateApp` 可能把 cab 先包成 `UAInput.000` 再喂给 DSM 校验器
3. 即使能投放文件，**cab installer 的目标路径是否可任意指定**仍需实测
   （官方包都指向 `\ULDR`）

---

## 5. 台架实验（修订版，仍是零风险优先）

```
A' 官方原包升级一次 → 读 \Release\UpdateValidator.log
      · 有 "Total number of Good Packages: N"（N≈6） → cab 进了 DSM 图 → 验签生效
      · 完全没有 DSM 记录                          → cab 走 installer → L6 可行
B  若 A' 显示无 DSM 记录：按 84 号文 §5.2 的 C→D→E 逐步推进
C  若 A' 显示验签生效：L6 需要伪造签名（需要 Ford 私钥）→ 放弃 L6
```

---

## 6. 本轮对方案的净变化

| 项 | 变化 |
|---|---|
| 策略表模板 | **v2 → v3**（外层 `policy_table` 包装 + endpoints 结构修正） |
| L5 工厂重置 | **确认为空操作**（车机当前就在用预置表） |
| L6 USB 投放 | **证据链加强**：cab 无签名 + DSM 只管 `.pkg/.pku`；待台架日志确认 |
| L1/L2/L3 | 无变化（L3 已在 `85` 排除） |

---

## 7. 产物

| 文件 | 内容 |
|---|---|
| `66-EncodedSyncPData\car_ptu_capture\ptu_reproduce_v3.json` | **结构修正后的策略表**（8,088 字节） |
| `unpacked\06-tools\build_ptu_v3.py` | v3 生成脚本（含与真实预置表的结构比对） |
| `unpacked\06-tools\check_preloaded.py` | 预置表完整度检查 |
| `unpacked\06-tools\cab_reserve.py` | **cab reserve 区解析**（证明无签名） |
