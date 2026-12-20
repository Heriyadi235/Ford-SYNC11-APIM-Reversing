# 94 — NAND 读片新镜像分析：布局、IMGFS、策略 JSON 与注册表/DataPool 序列化线索

日期：2026-12-20
输入：用户读片结果 `D:\Focus\模块逆向\APIM\windows侧\读片\`
- `S34ML08G101TFI20@TSOP48_5157.BIN`（1,107,296,256 B，SHA256 `648AFE409A812D81D0CD997E76DDEEAFF07DDD1DEFA39E2CB073BA3188C060F0`）
- `S34ML08G101Txx00@TSOP48.BIN`（1,107,296,256 B，SHA256 `2AC9BE99DD4A77D85EB6367AA20E781AB982B0C2015B2CDB30F0401FC3675700`）

工具：`D:\DSH\syncdev\r266a.py` … `r275e.py`

---

## 1. 物理布局与逻辑镜像

- 两份 dump 大小相同 = 524,288 页 × 2112 B（2048 数据 + 64 备用区），与 S34ML08G101 数据手册（2048+64 页、64 页/块、8Gb SLC）一致。
- 实际元数据排布不是"整页 2048 + 64"，而是 **每 528 字节 = 512 数据 + 16 元数据**，一页 4 组（4×512=2048 数据 + 4×16=64 备用）。
  - 元数据 16 字节内可见：`ff ff ff ff ff ff <3 字节 ECC> ff <状态 0x03> ff ff ff ff ff`（page 0、327、8449 检查一致）。
  - page 327 的 512 字节边界处，数据继续是 ARM 指令，说明数据跨过 2048 边界；确认是扇区级交错而非整页拆分。
- `r266a.py` 按 4×512 取数拼成 2048 页：输出
  - `D:\Focus\模块逆向\APIM\windows侧\读片\apim_nand_logical.bin`（1,073,741,824 B = 524,288 × 2048）
  - `...\apim_nand_meta.bin`（33,554,432 B = 每页 64 字节元数据）
- 两份 dump 在少数页上有 1 字节级差异（约 109,048 页/109,048 不同处，多为 1 字节）——读位错误/ECC 修正，后续可按元数据 ECC 或多数表决修复。
- 逻辑镜像内容从偏移 0 开始；page 8448（0x1080000）处是 XIP/OS 镜像的 `e9 fd ff 00` 头（与旧 VBF 逻辑镜像头一致），page 8449（0x1080800）处是 `MSFLSH50` 头。
  - 旧逻辑镜像（旧 VBF `E1BT-14D544-AN.sec` 解出的 505,344×2048 clean）与新镜像从 page 8448 起的 505,344 页比较：仅 637 页相同（504,707 页不同），前几页头部相同、内容不同——**新读片是另一套 build，不是旧 VBF 镜像的复制**。
  - 旧逻辑镜像自带每页 8 字节 tag（`[u32 idx][u32 0xFFFBFFFD]`），新镜像没有这种每页 tag（0xFFFBFFFD 命中都是数据里的巧合/指针值）。

## 2. IMGFS 分区

- 真正 IMGFS 头在逻辑镜像 **0x1420000**：`version 1, platform 1, cluster 1, headerSize 0x34, clusterCount 0x20, sectorSize 0x800, pageSize 0x1000, XPR\0, chunkSize 0x77698, 0x40 ...`；另一个 `IMGFS\0+GUID` 串（0x284028）是卷名/模块名而非头。
- 分区切出：`0x1420000` 起 `0x3400000` 字节 → `apim_imgfs_part.bin`（54,525,952 B）。
- `r268a.py` 扫描 210 个模块记录（第一个在 0x1420838 `aacdmo.dll`，`AppLinkCoreApp.exe` 记录在 0x1420eb8），覆盖到约 44MB。
- `r268b.py` 用 `tools/unpack_imgfs_any.py`：210 模块 / 795 sections，declared 35,873,572 B，decoded 25,737,586（71.7%），pages ok 5869 / bad 1723。
  - 解出比例高的模块：`AppLinkCoreApp.exe` 2,866,420/3,153,688（90.9%）、`DataManager.dll` 377,722/416,208、`EAGlobalApp.exe` 928,698/1,001,436。
  - 低比例/异常：`VCA_APP.exe` 1,170,882/6,897,748（17%）、`btd.dll` 3.5% 等——可能是 XPR 跨页 window 接续未处理，不要据此说模块损坏。
  - 模块清单含 `extmavshell.exe`、`extmplayer.exe`、`extphoneapp.exe`、`exttextmsgapp.exe`、`regenum.dll`、`ramdisk.dll`、`fatfsd.dll` 等。
- 非 FF 密度：0x0–0x1c800000 的大部分 16MB 段为高密度（多为 98–99%），0x1d000000 起至 0x40000000 基本全 FF；0x03000000 段仅 3.4% 非 FF（空洞）。有效数据主要到约 0x1c800000（456MB）。

## 3. 运行时策略表快照（明文 JSON）

- 在逻辑镜像中搜索 `{"policy_table"`：16 处命中（含 0x18faf800、0x18fb3000 等 0x800 对齐地址；其它 0x19213000、0x19a46800、0x1a9fc800、0x1c620800 等）。
  - 13 处可 UTF-8 解析；其中 12 份是完整有效 JSON，1 份（5312 B）跨页污染（字段值被破坏）。
  - 12 份有效 JSON 的差异只有 `ignition_cycles_since_last_exchange`（13120→13134）与 app `1397139053` 的 usage 计数（163→186、75→90）——说明同一策略表被多次原样落盘（写时复制/快照复本）。
  - 有效 JSON 写出到 `policy_json_00..15.json`（`r271b.py`）。
- JSON 结构摘要（来自那次 dump 的内容）：
  - `app_policies`: `"123"`→`"default"`、`"1397139053"`→`"default"`、`"311187480"`→`"default"`；`"default"` = {`default_hmi`:"NONE", `groups`:["Base-4"], `keep_context`:false, `priority`:"NONE", `steal_focus`:false}；`"device"` = {`groups`:["DataConsent-2"]...}
  - `consumer_friendly_messages` version `001.001.015`
  - `device_data`: `SHA256`-like key `3E895283C73CCFA43FC3D0E8BFF7D36B98711664BC52D9672A0F1B34F4C4CEF4`；`connection_type` "BTMAC"；`user_consent_records`（123/1397139053/311187480 的 `consent_groups` 空）; `device` consent_groups `DataConsent-2`: true, input "GUI"
  - `functional_groupings` 9 个：`Base-4`（42 rpcs）、`DataConsent-2`（user_consent_prompt DataConsent）、`DrivingCharacteristics-3`（4, prompt）、`Emergency-1`（4）、`Location-1`（4, prompt）、`Navigation-1`（3）、`Notifications`（1, prompt）、`PropriataryData-1`（3）、`VehicleInfo-3`（4, prompt）
  - `Base-4` 的 42 RPC：AddCommand…UnsubscribeButton（完整列表在 JSON 文件里）；`PropriataryData-1` 含 `EncodedSyncPData`？
  - `module_config`: endpoints `{"0x07":{"default":["http://policies.telematics.ford.com/api/policies"]}}`；`exchange_after_x_days`:30；`exchange_after_x_ignition_cycles`:100；`exchange_after_x_kilometers`:1800；`preloaded_pt`:true；`seconds_between_retries`:[1,5,25,125,625]；`timeout_after_x_seconds`:60；`vehicle_make/model/year` ""
  - `module_meta`: `ccpu_version` "EF083cZ5.8.15068_sp0.0_Product"，`language` "zh-cn"，`pt_exchanged_at_odometer_x`:0，`pt_exchanged_x_days_after_epoch`:0，`vin` ""，`wers_country_code` "CH"
  - `usage_and_error_counts`: app 123 {rejected 13, rpcs_sent_in_hmi_none 51, user_selections 11, minutes_in_hmi_full 1}; app 1397139053 {rejected 0, none 163→186, selections 75→90}; app 311187480 {rejected 2, none 17, selections 12, minutes BG 0/FULL 14/LIMITED 15/NONE 3}; `count_of_sync_reboots`:155; `count_of_iap_buffer_full`:0; `count_sync_out_of_memory`:0；语言 123=ZH-CN, 1397139053=ZH-CN, 311187480=EN-US
- 相关日志字符串（ASCII）：
  - 注册日志：`{"fullAppID":"1397139053","hmiDisplayLanguageDesired":"ZH-C...`（0x18de0e00）、`AppTableChangeHandler::handleAppTableChangedMessage ... appId[2]`、`CachedAppTable::getPreviouslyRegisteredAppRecord found full app record, isAppAlreadyRegistered = 0`
  - 注册请求：`"AppLinkPro","appID":"123","isMediaApplication":true,"vrSynonyms":["AppLinkPro"],"appName":"AppLinkPro","deviceInfo":{"hardware":"XT2427-4","os":"Android","osVersion":...`（0x18dda0ec）
  - 正则统计：`appName` AppLinkPro 1、SyncPlay 12；`appID` 123 1、1397139053 12；`fullAppID` 123 2、1397139053 24；`appName` 唯一 AppLinkPro（1）、SyncPlay（12）→ **app 123 = AppLinkPro，1397139053 = SyncPlay**；311187480 未找到 appName。
  - PTU 日志：`PolicyTableManagerService::onRetryTimerTimedOut`、`sendPolicyTableSnapShot`、`PT XCHANGE ... preQLiteMessageSend`（0x18dbc17f）。

## 4. 序列化注册表 / DataPool 结构线索（关键）

- 在 0x18f80000–0x18fc.... 内有大量 **UTF-16 键名 + 长度前缀 + 类型标签** 的记录；`DataPool`（UTF-16）68 处，`RegPersisted` 8 处（0x18f8f052、0x18fc3ffa、0x1904d7fa、0x19094ffa、0x190b87fa、0x190d97fa、0x1912e7fa、0x191f0ffa），`DataPool4`（UTF-16）8 处（0x18fc4160、0x1904d960、0x19095160、0x190b8960、0x190d9960、0x1912e960、0x191f1160、0x193a9960），`ImageFSNEV6T-14D544-AK` 8 处 —— 同一数据结构的多份快照/副本。
- 0x18fc0000 区头 16 字节：`00 04 00 00 00 00 00 00 45 4b 49 4d ...`（"EKIM"，即 0x4D494B45 "MIKE"；未解其意）。
- 键树示例（UTF-16，0x18fc2d00 起）：
  `Software` → `Microsoft` → `ClockPrefs` → `Comm`；`Security`→`CertMod`→`AllowUntrustedApps`；`Drivers\Active`、`Drivers\BuiltIn\MSFlash`、`StorageManager`、BlockDevice、RAMDisk、`Services\...`、`PersistentOIDs`（后跟 30+ `0x000000A0` 类 OID 字符串）、`ActiveAppsEA,AppLinkCore,MediaPlayer,Phone,TextMessage,MavShell,VCA,`…
  - 0x18fc2500–0x18fc4200 的字符串还含：`ImageFSNEV6T-14D544-AK`、`AutomotiveVersionEF083cZ5.8.15068_sp0.0_Product`、`RegPersisted`、`ERROR`/`INFO`/`VERBOSE`、`SerialLog`、`isDisabled`、`ImageFS...`、`PlatformServices` 等。
- DataPool 序列化树：`DataPool` → `SystemStateChanged`、`Capacity`、`ApplicationLanguageSwitching`、`…`、`DataPool` 记录区（0x18fc4100 起）出现 `INFO`/`VERBOSE`/`ERROR` 名字与数值字段；`AppLinkRegistryDataStore`（0x18fd06c0 起）下有 `count_of_sync_reboots`、`ActiveMediaDatabase`、`PolicyTableVersion`、`IsSMSupported` 等；`policy_table_data`（0x18fc714c 起）下有 `update_required`、`notification_time_stamps`、`PolicyTableVersion` 等 —— **策略表 JSON 被序列化成 UTF-16 的键/值树**。
- 搜索 `Software\EB`（UTF-16）、`\EB\`、`EB\DataPool` 全部 0 命中；`Software\` 101 命中（含 `Software\Microsoft\ClockPrefs` 等路径，但无 EB）；`EB` 单独 UTF-16 仅 0x18f8c410 的 `EBPDK`（不是注册表键）。说明该镜像快照里**没有直接可读的 `Software\EB\DataPool` 键路径字符串**——与静态 AppLinkCoreApp.exe 里 0xC58C 的路径字符串不同（可能是注册表 API 动态拼接/或路径在另一个 offset 表示）。
- 记录格式观察（尚未成型）：
  - 字符串前有长度/类型前缀，如 `04 00 04 00 04 00 "INFO"`、`04 00 04 00 08 00 "Capacity"`、`08 00 02 00 "Software"`、`09 00 02 00 "Microsoft"`；
  - 名字后跟 `u32` 值/指针与 `0xC00000xx` / `0xD00000xx` 类字段（例如 `Software` 后 `24 00 00 c0 …`、`INFO` 后 `01 00 00 00 … 20 00 00 d0`）；`0x200013e3`/`0x2000141b` 一类值单调递增，像 ID/序号。
  - 这些结构与 NT `regf` hive 不同（全镜像 `regf`/`REGF` 0 命中，`REGH` 仅 1 处在 0x2bccc8f）；更像 **WinCE RAM-based registry 的对象序列化/内存快照**，或某种带类型标签的持久化存储格式。
- SQLite 线索：UTF-16 字符串里出现大量建表语句（`create table vrgrammartable(...)`、`t_device`、`persistedapptable`、`tbt_turnlist_table`、`appdisplaytable`、`softbuttontable` 等）与数据库文件名（`activephonebookdatabasephoneb0c2c761b053_0804.sqlite`、`dyn.db\nuance\vca\applink_vca.sqlite`）；但解码后的 1GiB 里 "SQLite format 3" 头发现 6 处，5 处 ps=1024 但 page_count=0（空模板/缓存片段），1 处（0x1a9045c）ps=20590 非法——**没有找到可用的 SQLite 数据库文件**；数据库可能以非标准/加密形式存在或位于被擦除区/未读区域。
- TFAT/卷信息：逻辑镜像里出现 4,445 个 `MSWIN4.1` VBR（bps 2048、spc 1、rsv 32、FAT 720、root 2、fsinfo 1、TFAT32），集中在 16MB 段 0x18000000–0x1d000000（段 25–28 各 ~1200+）以及 0x04000000 段少量；`r268d.py` 在 0x4491000 等位置见前 2 个引导扇区 + FAT 链 + 目录项（UTF-16 文件名）——这些 VBR 看起来是**重复扇区/备份卷头**，卷结构尚未还原。

## 5. 与静态分析的衔接（doc 90/93）

- 与既有结论一致：程序镜像里没有 key 字节；`OnEncodedSyncPData` 的 AES-256/CMAC 密钥由 key provider 从 `Software\EB\DataPool`（注册表/hive）读取；升级镜像不携带注册表 hive，所以 key 必须从运行时/持久化存储里取——**新 NAND 读片正是拿到这些运行时持久化数据的入口**。
- 新发现的价值：
  1. 拿到最新策略表 JSON 明文（12 份一致快照）→ 可核对 app 分组、RPC 列表、module_config、endpoints、usage 计数；
  2. 找到序列化注册表/DataPool 对象树（含 `policy_table_data`、`AppLinkRegistryDataStore`、`count_of_sync_reboots` 等）→ 是提取 DataPool 中密钥材料的直接候选；
  3. 确认 app 123=AppLinkPro、1397139053=SyncPlay 的身份（对应旧文档里的 app 记录）；
  4. 确认新镜像为另一 build（`EF083cZ5.8.15068_sp0.0_Product`、`EV6T-14D544-AK` 标签），与旧 VBF `E1BT-14D544-AN` 镜像内容不同。

## 6. 待办 / 下一步

1. **解序列化记录格式**：把 0x18fc0000 区的记录按 `(len16, flags16, name UTF-16, tag u32, value...)` 解析，目标是拿到 `DataPool` 下全部条目名/值（尤其二进制/高熵值）。
2. **交叉引用**：用 `Software\EB\DataPool` 相关的 68 处 `DataPool` 命中定位 key provider 读取的条目（对照 doc 90 的 `0x26DC78` 等地址的 handle/偏移规则）。
3. **SQLite 数据库**：确认数据库是否存在于 0x19000000+ 的 TFAT 卷内（当前 SQLite 头扫描没有可用库），或为其它封装的 SQLite 文件格式。
4. **修复双 dump 差异**：用两份 dump 逐字节/ECC 多数表决生成更可靠的逻辑镜像。
5. **IMGFS 解码完善**：为 XPR 跨页 window 接续（doc 55/84 的窗口接续）补全，重解低比例模块（VCA_APP.exe、btd.dll）。
6. 把以上结论回写系列总索引 `D:\DSH\SyncFirmware\00-总索引-APIM-VMCU逆向系列.md`（旧索引当时只剩 338 一份，需重建/合并）以及本仓库 docs/analysis。

## 7. 脚本与产物

- 脚本（`D:\DSH\syncdev\`）：`r266a.py`（4×512 提取）、`r266b.py`（签名扫描）、`r266d.py`、`r267a.py`（SQLite 头）、`r267b.py`/`r267c.py`（IMGFS/卷头）、`r268a.py`（模块记录）、`r268b.py`（IMGFS 切分）、`r268c.py`（密度图）、`r268d.py`、`r269a.py`/`r269b.py`（VBR）、`r270a.py`（关键词）、`r271a.py`/`r271b.py`（策略 JSON）、`r272a.py`/`r272b.py`/`r272c.py`、`r273a.py`–`r273d.py`（app/注册日志）、`r274a.py`–`r274h.py`（hive/序列化结构 dump）、`r275a.py`–`r275e.py`（UTF-16 字符串/子树/EB 搜索）。
- 产物：`apim_nand_logical.bin`、`apim_nand_meta.bin`、`apim_imgfs_part.bin`。
