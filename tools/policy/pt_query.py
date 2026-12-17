#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pt_query.py — 查询某个 appId 在福特策略服务器上的策略段（只读）

原理（来自 BlueOvalLabs/pyapplink 的 try_ptu_fetch.py）：
  向 https://policies.telematics.ford.com/api/policies POST 一份"策略快照"，
  其中 app_policies[<appId>] 给一个**空对象**，
  服务器就会回填这个 App 的策略段（groups / RequestType / default_hmi 等）。

⚠️ 使用须知
  - **只查你自己的 appId。** 查别人的 appId 属于冒用身份，不做。
  - 这是对福特公开端点的只读查询，不改任何东西。
  - AppLink 已于 2022 年停用，服务器很可能直接返回 400/500，
    且错误信息被福特自家格式吞掉，看不到真实原因。
  - 输出仅作研究记录。

用法:
    python pt_query.py <appId>
    python pt_query.py <appId> --raw          # 打印原始响应
    python pt_query.py <appId> --base64       # 试 policy_table 为 base64 字符串的形状

依赖: 仅标准库。
"""

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request

URL = "https://policies.telematics.ford.com/api/policies"
TIMEOUT = 20

# ─────────────────────────────────────────────────────────────
# 下面三段抄自真实福特车机的 /etc/AppLink/sdl_preloaded_pt.json
# （来源：BlueOvalLabs/pyapplink 的 experiments/try_ptu_fetch.py）
# 服务器校验的是"快照形状"，所以这些必须贴近真实值。
# ─────────────────────────────────────────────────────────────

MODULE_CONFIG = {
    "exchange_after_x_ignition_cycles": 100,
    "exchange_after_x_kilometers": 1800,
    "exchange_after_x_days": 23,
    "timeout_after_x_seconds": 120,
    "lock_screen_dismissal_enabled": False,
    "seconds_between_retries": [1, 5, 25, 125, 625],
    "endpoints": {
        "0x04": {"default": ["https://ivsu.software.ford.com/api/getsoftwareupdates"]},
        "0x07": {"default": ["https://policies.telematics.ford.com/api/policies"]},
    },
    "notifications_per_minute_by_priority": {
        "EMERGENCY": 60,
        "VOICECOM": 20,
        "NAVIGATION": 15,
        "COMMUNICATION": 6,
        "NORMAL": 4,
        "NONE": 0,
    },
    "preloaded_pt": True,
    "preloaded_date": "2024-07-08",
}

BASE4_RPCS = {
    "AddCommand": ["BACKGROUND", "FULL", "LIMITED"],
    "AddSubMenu": ["BACKGROUND", "FULL", "LIMITED"],
    "Alert": ["FULL", "LIMITED"],
    "ChangeRegistration": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "CreateInteractionChoiceSet": ["BACKGROUND", "FULL", "LIMITED"],
    "DeleteCommand": ["BACKGROUND", "FULL", "LIMITED"],
    "DeleteFile": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "DeleteInteractionChoiceSet": ["BACKGROUND", "FULL", "LIMITED"],
    "DeleteSubMenu": ["BACKGROUND", "FULL", "LIMITED"],
    "EncodedSyncPData": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "EndAudioPassThru": ["BACKGROUND", "FULL", "LIMITED"],
    "GenericResponse": ["BACKGROUND", "FULL", "LIMITED"],
    "GetSystemCapability": ["BACKGROUND", "FULL", "LIMITED"],
    "ListFiles": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnAppInterfaceUnregistered": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnAudioPassThru": ["BACKGROUND", "FULL", "LIMITED"],
    "OnButtonEvent": ["BACKGROUND", "FULL", "LIMITED"],
    "OnButtonPress": ["BACKGROUND", "FULL", "LIMITED"],
    "OnCommand": ["BACKGROUND", "FULL", "LIMITED"],
    "OnDriverDistraction": ["BACKGROUND", "FULL", "LIMITED"],
    "OnEncodedSyncPData": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnHashChange": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnHMIStatus": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnLanguageChange": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnPermissionsChange": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "OnSystemRequest": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "PerformAudioPassThru": ["FULL", "LIMITED"],
    "PerformInteraction": ["FULL", "LIMITED"],
    "PutFile": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "RegisterAppInterface": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "ResetGlobalProperties": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "ScrollableMessage": ["FULL"],
    "SetAppIcon": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "SetDisplayLayout": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "SetGlobalProperties": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "SetMediaClockTimer": ["BACKGROUND", "FULL", "LIMITED"],
    "Show": ["BACKGROUND", "FULL", "LIMITED"],
    "Slider": ["FULL"],
    "Speak": ["FULL", "LIMITED"],
    "SubscribeButton": ["BACKGROUND", "FULL", "LIMITED"],
    "SystemRequest": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "UnregisterAppInterface": ["BACKGROUND", "FULL", "LIMITED", "NONE"],
    "UnsubscribeButton": ["BACKGROUND", "FULL", "LIMITED"],
}

FUNCTIONAL_GROUPINGS = {
    "Base-4": {"rpcs": {k: {"hmi_levels": v} for k, v in BASE4_RPCS.items()}},
    "DataConsent-2": {"user_consent_prompt": "DataConsent", "rpcs": None},
    "BaseBeforeDataConsent": {
        "rpcs": {
            k: {"hmi_levels": v}
            for k, v in BASE4_RPCS.items()
            if k
            in (
                "ChangeRegistration", "DeleteFile", "EncodedSyncPData", "ListFiles",
                "OnAppInterfaceUnregistered", "OnDriverDistraction", "OnEncodedSyncPData",
                "OnHashChange", "OnHMIStatus", "OnLanguageChange", "OnPermissionsChange",
                "OnSystemRequest", "PutFile", "RegisterAppInterface",
                "ResetGlobalProperties", "SetAppIcon", "SetDisplayLayout",
                "SetGlobalProperties", "SystemRequest", "UnregisterAppInterface",
            )
        }
    },
}

APP_POLICIES = {
    "default": {
        "keep_context": False,
        "steal_focus": False,
        "priority": "NONE",
        "default_hmi": "NONE",
        "groups": ["Base-4"],
        "RequestType": ["LAUNCH_APP", "QUERY_APPS", "PROPRIETARY"],
    },
    "device": {
        "keep_context": False,
        "steal_focus": False,
        "priority": "NONE",
        "default_hmi": "NONE",
        "groups": ["DataConsent-2"],
    },
    "pre_DataConsent": {
        "keep_context": False,
        "steal_focus": False,
        "priority": "NONE",
        "default_hmi": "NONE",
        "groups": ["BaseBeforeDataConsent"],
    },
}

# 只发 version（CacheManager::GenerateSnapshot 的真实行为）
CONSUMER_FRIENDLY_MESSAGES = {"version": "001.001.066"}

MODULE_META = {
    "ccpu_version": "003ba654",
    "language": "en-us",
    "pt_exchanged_at_odometer_x": 0,
    "pt_exchanged_x_days_after_epoch": 0,
    "ignition_cycles_since_last_exchange": 0,
    "vin": "00000000000000000",  # 故意用全零占位，别填真 VIN
}


def build_body(app_id: str) -> dict:
    policies = dict(APP_POLICIES)
    # ★ 关键：空对象 = "请告诉我这个 app 该有什么权限"
    policies[app_id] = {}
    return {
        "policy_table": {
            "module_config": MODULE_CONFIG,
            "functional_groupings": FUNCTIONAL_GROUPINGS,
            "consumer_friendly_messages": CONSUMER_FRIENDLY_MESSAGES,
            "module_meta": MODULE_META,
            "device_data": {},
            "app_policies": policies,
            "usage_and_error_counts": {"count_of_iap_buffer_full": 0, "app_level": {}},
        }
    }


def post(body: dict) -> tuple[int, dict, str]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "pt_query/1.0 (research)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")
    except Exception as e:  # 网络层
        return -1, {}, "EXCEPTION: %r" % (e,)


def main() -> int:
    ap = argparse.ArgumentParser(description="查询某个 appId 的策略段（只读）")
    ap.add_argument("app_id")
    ap.add_argument("--raw", action="store_true", help="打印原始响应体")
    ap.add_argument("--base64", action="store_true",
                    help="试 policy_table 为 base64(明文JSON) 的形状")
    a = ap.parse_args()

    body = build_body(a.app_id)

    if a.base64:
        pt = json.dumps(body["policy_table"]).encode("utf-8")
        body = {"policy_table": base64.b64encode(pt).decode("ascii")}

    print("POST %s" % URL, file=sys.stderr)
    print("app_id: %s" % a.app_id, file=sys.stderr)
    print("mode : %s" % ("base64-wrapped" if a.base64 else "plain JSON"), file=sys.stderr)
    print("", file=sys.stderr)

    status, headers, text = post(body)
    print("HTTP %s" % status)
    for k in ("Content-Type", "Content-Length", "Server", "Date"):
        if k in headers:
            print("%s: %s" % (k, headers[k]))
    print()

    if a.raw or status != 200:
        print(text)
        return 0 if status == 200 else 1

    # 正常返回时，尝试挑出我们关心的部分
    try:
        j = json.loads(text)
    except Exception:
        print(text)
        return 0

    pt = j.get("policy_table", j)
    pol = pt.get("app_policies", {})
    mine = pol.get(a.app_id)
    print("=== app_policies[%s] ===" % a.app_id)
    if mine is None:
        print("(响应里没有这个 appId 的条目)")
    else:
        print(json.dumps(mine, indent=2, ensure_ascii=False))

    groups = mine.get("groups", []) if isinstance(mine, dict) else []
    fg = pt.get("functional_groupings", {})
    if groups and fg:
        print()
        print("=== 该 app 可用的组详情 ===")
        for g in groups:
            if g in fg:
                print("\n[%s]" % g)
                print(json.dumps(fg[g], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
