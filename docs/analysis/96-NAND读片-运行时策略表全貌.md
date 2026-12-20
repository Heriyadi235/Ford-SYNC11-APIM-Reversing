# 96 - NAND 读片中的运行时 AppLink 策略表全貌

日期：2026-12-20。数据源：`D:\Focus\模块逆向\APIM\windows侧\读片\apim_nand_logical.bin`
中 0x18faf800 等 16 处 `{"policy_table"` 命中；12 份可解析，已提取为
`policy_json_00..15.json`（11 份各 9408 B，1 份 5312 B 语义损坏）。00/01/03/05/06/07/09/10/11/12/13 各份除 7 个计数字段外一致。

## 1. 顶层结构

`policy_table` 下 7 个键：`app_policies`、`consumer_friendly_messages`（version 001.001.015）、
`device_data`、`functional_groupings`、`module_config`、`module_meta`、`usage_and_error_counts`。

## 2. functional_groupings（9 组，含诊断组！）

| 组 | RPC 数 | 内容 / consent prompt |
|---|---|---|
| Base-4 | 42 | 基础 RPC 全表：AddCommand, AddSubMenu, Alert, ChangeRegistration, CreateInteractionChoiceSet, DeleteCommand, DeleteFile, DeleteInteractionChoiceSet, DeleteSubMenu, EncodedSyncPData, EndAudioPassThru, GenericResponse, ListFiles, OnAppInterfaceUnregistered, OnAudioPassThru, OnButtonEvent, OnButtonPress, OnCommand, OnDriverDistraction, OnEncodedSyncPData, OnHMIStatus, OnLanguageChange, OnPermissionsChange, OnSyncPData, OnTBTClientState, PerformAudioPassThru, PerformInteraction, PutFile, RegisterAppInterface, ResetGlobalProperties, ScrollableMessage, SetAppIcon, SetDisplayLayout, SetGlobalProperties, SetMediaClockTimer, Show, Slider, Speak, SubscribeButton, SyncPData, UnregisterAppInterface, UnsubscribeButton |
| DataConsent-2 | 0 | user_consent_prompt=DataConsent |
| DrivingCharacteristics-3 | 4 | GetVehicleData, OnVehicleData, SubscribeVehicleData, UnsubscribeVehicleData；prompt=DrivingCharacteristics |
| Emergency-1 | 4 | 同上 4 个 RPC；无 prompt |
| Location-1 | 4 | 同上 4 个 RPC；prompt=Location |
| Navigation-1 | 3 | AlertManeuver, ShowConstantTBT, UpdateTurnList |
| Notifications | 1 | Alert；prompt=Notifications |
| **PropriataryData-1** | 3 | **DiagnosticMessage, GetDTCs, ReadDID**（福特拼写 Propriatary） |
| VehicleInfo-3 | 4 | GetVehicleData, OnVehicleData, SubscribeVehicleData, UnsubscribeVehicleData；prompt=VehicleInfo |

> 与出厂 preloaded_pt（文档 91）对比：运行时表里 **出现** `PropriataryData-1` 诊断组（三个诊断 RPC），
> 说明它来自服务器 PTU 更新；但 app_policies 里没有任何 app 指向含该组的策略。

## 3. app_policies

| appId | 策略名 |
|---|---|
| 123 | default |
| 1397139053 | default |
| 311187480 | default |
| 策略 `default` | groups=[Base-4], default_hmi=NONE, priority=NONE, keep_context=false, steal_focus=false |
| 策略 `device` | groups=[DataConsent-2], default_hmi=NONE, priority=NONE, keep_context=false, steal_focus=false |

app 来源：日志显示 123 = AppLinkPro（deviceInfo hardware "XT2427-4"、os Android），1397139053 = SyncPlay；311187480 来源未明。

## 4. module_config

```json
{
 "endpoints": {"0x07": {"default": ["http://policies.telematics.ford.com/api/policies"]}},
 "exchange_after_x_days": 30,
 "exchange_after_x_ignition_cycles": 100,
 "exchange_after_x_kilometers": 1800,
 "notifications_per_minute_by_priority": {"COMMUNICATION": 6, "EMERGENCY": 60, "NAVIGATION": 15, "NONE": 0, "NORMAL": 4},
 "preloaded_pt": true,
 "seconds_between_retries": [1, 5, 25, 125, 625],
 "timeout_after_x_seconds": 60,
 "vehicle_make": "", "vehicle_model": "", "vehicle_year": ""
}
```

对比出厂 preloaded_pt（文档 91）：`exchange_after_x_days` 23→30；endpoints 只有 0x07（http），无 0x04 软件更新端点；notifications 无 PROJECTION（与出厂一致）。

## 5. module_meta

`ccpu_version` = "EF083cZ5.8.15068_sp0.0_Product"；`ignition_cycles_since_last_exchange` = 13120（副本中最多 13134）；
`language` = "zh-cn"；`pt_exchanged_at_odometer_x` = 0；`pt_exchanged_x_days_after_epoch` = 0；`vin` = ""；`wers_country_code` = "CH"。

## 6. usage_and_error_counts（多副本间递增）

- app 123：count_of_rejected_rpc_calls=13、count_of_rpcs_sent_in_hmi_none=51、count_of_user_selections=11、minutes_in_hmi_full=1。
- app 1397139053：0 / 163→186 / 75→90 / 0。
- app 311187480：2 / 17 / 12；minutes FULL=14、LIMITED=15、NONE=3；语言 EN-US。
- 全局：count_of_sync_reboots=155、count_of_iap_buffer_full=0、count_sync_out_of_memory=0。

## 7. device_data / consent

```json
{
 "3E895283C73CCFA43FC3D0E8BFF7D36B98711664BC52D9672A0F1B34F4C4CEF4": {
  "connection_type": "BTMAC",
  "user_consent_records": {
   "123": {"consent_groups": {}},
   "1397139053": {"consent_groups": {}},
   "311187480": {"consent_groups": {}},
   "device": {"consent_groups": {"DataConsent-2": true}, "input": "GUI"}
  }
 }
}
```

## 8. 语义解读

1. **权限判定 = 策略组交集**：某 app 发某 RPC，需该 RPC 属于该 app 被授予的某个 functional group 的 rpcs 列表（加上 HMI 状态/同意条件）。AppLinkCoreApp 侧的真权限检查。
2. 3 个已注册 app 目前都只拿到 `default`→Base-4；诊断三 RPC 虽存在于组表中，但无策略授予，故实际不可用。
3. **最大权限方案（存储层）**：将目标 app 的 policy 指向一个 groups 包含全部 9 组的策略，或在 `default` 的 groups 里加入 `PropriataryData-1` 等；并在 `device_data`/`user_consent_records` 中为对应组置 true（consent）。需要评估策略表完整性校验（文档 88 `validatePolicyTable`）以及 PTU 链路（文档 90）。
4. 与 MCU 侧 0x7B45FF 权限链（入口即死）无关：AppLink 实际权限在 WinCE/AppLinkCoreApp 层用本策略表判定。

（脚本：`D:\DSH\syncdev\r282a.py`、`r282b.py`；原始 JSON 在 `D:\Focus\模块逆向\APIM\windows侧\读片\policy_json_*.json`）
