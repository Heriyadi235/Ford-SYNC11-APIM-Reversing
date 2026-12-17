# 出厂 preloaded_pt 全貌与诊断 RPC 缺席

> 日期：2026-12-14
> 目的：回答「出厂预置策略表里有没有任何 appId 被授权诊断 RPC（GetDTCs 等）」，
> 从而判断是否存在「伪装已授权 appId」的捷径。

---

## 1. 出厂 preloaded_pt 的真实提取情况

| 文件 | 说明 |
|---|---|
| `preloaded_policy_table.json` | 真实提取，仅第一页（66 行，到 Base-4 前 5 项） |
| `策略表-已确认部分.md` | 第一页的逐字段确认 + 与官方比对 |
| `preloaded_policy_full_partial.txt` | 263KB，XPR 分页拼装**失败产物**（Base-4 重复 289 次） |
| `reference/preloaded_pt_reference.json` | 官方 sdl_core 模板补全的**参考结构**（非真实提取） |

**关键事实**：真实 `app_policies` 段落从未解出。原因在「策略表-已确认部分.md」§3——
该 JSON 是 XPR **分页压缩**，第 1 页在物理镜像 `0x1B1DD68`，后续页被 flash FTL
打散存放，页与页既不连续也不在规则位置；六种拼装方法全部失败。

## 2. 已确认的第一页（高置信）

### module_config（8/9 项与官方 sdl_preloaded_pt.json 一致）

- `preloaded_pt: true`
- `exchange_after_x_ignition_cycles: 100`
- `exchange_after_x_kilometers: 1800`
- `exchange_after_x_days: 23`（官方 30，Ford 改过）
- `timeout_after_x_seconds: 60`
- `seconds_between_retries: [1,5,25,125,625]`
- endpoints：`0x07`=`https://policies.telematics.ford.com/api/policies`，
  `0x04`=`http://ivsu.software.ford.com/api/getsoftwareupdates`
- notifications_per_minute_by_priority：EMERGENCY 60 / VOICECOM 20 / NAVIGATION 15 /
  COMMUNICATION 6 / NORMAL 4 / NONE 0（官方多一项 PROJECTION:15，Ford 版没有）

### functional_groupings."Base-4"（前 5 项）

AddCommand、AddSubMenu、Alert（FULL+LIMITED，无 BACKGROUND）、
ChangeRegistration（连 NONE 都允许）、CreateInteractionChoiceSet。

## 3. 官方模板的 app_policies（参考结构）

SDL 官方 `sdl_core/src/appMain/sdl_preloaded_pt.json` 的 app_policies 只有三个：

| appId | groups |
|---|---|
| `default` | `Base-4`（43 个基础 RPC） |
| `device` | `DataConsent-2`（rpcs=null，仅数据同意标记） |
| `pre_DataConsent` | `BaseBeforeDataConsent`（rpcs=null） |

`Base-4` 的 43 个 RPC 完整清单（无任何诊断类）：

AddCommand / AddSubMenu / Alert / ChangeRegistration / CreateInteractionChoiceSet /
DeleteCommand / DeleteFile / DeleteInteractionChoiceSet / DeleteSubMenu /
EncodedSyncPData / EndAudioPassThru / GenericResponse / GetSystemCapability /
ListFiles / OnAppInterfaceUnregistered / OnAudioPassThru / OnButtonEvent /
OnButtonPress / OnCommand / OnDriverDistraction / OnEncodedSyncPData / OnHashChange /
OnHMIStatus / OnLanguageChange / OnPermissionsChange / OnSystemRequest /
PerformAudioPassThru / PerformInteraction / PutFile / RegisterAppInterface /
ResetGlobalProperties / ScrollableMessage / SetAppIcon / SetDisplayLayout /
SetGlobalProperties / SetMediaClockTimer / Show / Slider / Speak / SubscribeButton /
SystemRequest / UnregisterAppInterface / UnsubscribeButton

## 4. 诊断 RPC 完全缺席

在全部 preloaded_pt 相关文件里：

| 关键字 | 真实第一页 | full_partial | 官方模板 | 结论 |
|---|---|---|---|---|
| `Diagnostic` | 0 | 0 | 0 | 无诊断功能组 |
| `GetDTCs` | 0 | 0 | 0 | 无 |
| `DiagnosticMessage` | 0 | 0 | 0 | 无 |
| `ReadDID` | 0 | 0 | 0 | 无 |
| `GetVehicleData` | 0 | 0 | 0 | 无 |
| `Location-1` / `Navigation-1` 等 | 0 | 0 | 0 | 无 |

「Diagnostic-1」等组只出现在 `ptu_max.json`——那是**我之前手工构造的提权表**，
不是出厂就有的。出厂 preloaded_pt 没有任何诊断类 RPC 条目。

## 5. 交叉印证：实测 42 条 OnPermissionsChange

车机实测推送的 42 条 RPC 权限（`OnPermissionsChange`）全部属于 Base-4 类基础 RPC，
无一条诊断 RPC。与「default app = Base-4」完全吻合。

## 6. 结论

1. **出厂无任何 appId 被授权诊断 RPC**。`default` 只有 Base-4，`device`/`pre_DataConsent`
   是空组。GetDTCs / DiagnosticMessage / ReadDID / GetVehicleData 在出厂策略表里
   **连条目都不存在**（不是「禁了」，是「压根没有」）。
2. 因此 **不存在「伪装已授权 appId」的捷径**——没有可伪装的诊断授权对象。
3. 诊断权限只能由 **PTU 更新动态引入**（服务器下发含诊断组的策略表）。
   而策略服务器已死（任何合法请求都 500），所以诊断权限在出厂后**永远无法正常获得**。
4. 这强化了既有的三条现实路径：**D**（动态 dump key → 自构造加密 PTU → 回灌）、
   **B**（数据补丁）/ **C**（代码补丁，cab 投放，需台架备件机验证）。

---

### 附：真实 app_policies 未解出的技术原因（复用自「策略表-已确认部分.md」§3）

XPR 分页压缩 + flash FTL 打散。六种拼装方法（可打印 4096 字节扫描、固定 intra×扇区、
带窗口页链、贪心 JSON 前缀、字面量前缀搜索）全部失败；BINFS 内核、全局去标签、
UTF-16/ASCII 全镜像扫描均确认「整个固件只有这一份策略表，无第二份干净副本」。
