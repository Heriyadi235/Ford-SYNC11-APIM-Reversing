# 路线图 / 未解问题

当前状态：**逆向部分基本完成，卡在「拿到写入能力或密钥」的三条硬件路径上。**

核心目标始终是同一个：**让 `GetDTCs` 等诊断 RPC 可调用**（最终实现从车机读故障码 / 当 OBD 仪表）。

## 已解决

- [x] `.sec` 更新包 → SRPX → 991 MB NAND 逻辑镜像
- [x] NAND 页 tag 去标签 → IMGFS 分区 → 87 模块 + 53 资源
- [x] AppLinkCoreApp 3 section 拼接 + PE 重建（Ghidra 可加载）
- [x] 权限判定点：`CommandTable::getCommandAllowed(appId, rpc)`
- [x] 策略表 JSON schema、`validatePolicyTable` 校验逻辑、三套模板
- [x] 出厂 `preloaded_pt` 全貌（无任何 appId 被授权诊断 RPC）
- [x] PTU 协议流程：请求报文（24 头 + 9403 密文 + 32 尾）、触发条件
- [x] 加密算法：AES-256 + CMAC(OMAC) + base64（libtomcrypt）
- [x] 入站 8 步链路 + 静默丢弃点 = AES 解密环节
- [x] 官方策略服务已死（任何合法请求 500）
- [x] USB 更新包 / cab 格式、清单往返自检、端到端造包工具链
- [x] 内核是 debug 构建；调试串口候选 UART1 / KITL over serial

## 未解问题

### 1. AES-256 key 的来源（最关键）

- 已定位：key 通过 **key provider 对象虚函数** 动态获取
  （`0x26DFC4`，vtable[1]/[2]/[4]；keylen=32 字节），不是镜像里的硬编码常量。
- 已定位：存储路径指向注册表 `Software\EB\DataPool\`（`RegistryDataPool` / `CRegistryHelper`）。
- **缺**：key 的实际字节。它在运行时从设备注册表/系统资源读取，
  静态镜像里没有（多个 32 字节高熵块扫描、SHA-256 常量引用扫描均为空）。
- 拿法：读片后从 NAND 的注册表 hive 里取；或动态 dump。

相关文档：`docs/analysis/87-key派生追查报告.md`、`docs/analysis/90-PTU入站链路与key结论.md`

### 2. PTU 回灌为什么被静默丢弃

- 已定位：明文回灌（真正的 JSON 策略表）被车机静默丢弃——
  入站要 base64 → AES-256+CMAC 解密 → JSON → 校验 → 落库；明文过不去。
- **缺**：能通过解密与 CMAC 认证的密文包——需要 key，或绕过解密。

相关文档：`docs/analysis/90-PTU入站链路与key结论.md`

### 3. cab 投放能否被车机安装器接受

- 已解：cab 无签名（只有元数据）；`autoinstall.lst` 由 shell 在
  「USB 更新后首次重启」触发，走 WinCE cab installer，全程没有验签字符串。
- 已做：造包工具链（`cab_manifest2` → `cab_repack` → `make_usb_package`）。
- **缺**：台架实机验证——把自制 cab 放 U 盘插备件机，看 installer 是否接受。

相关文档：`docs/ref/94-台架验证SOP-USB包与代码执行.md`、`docs/ref/90-第九轮-端到端造包工具链.md`

### 4. NAND 读片

- 台架备件机 `E1BT-PA V2.02B`（v5.8 / AK 包）已准备，待拆 NAND 读取
  （Spansion `S34ML08G101TFA00`，1 GB SLC，TSOP-48，2048+64 OOB 页）。
- 读片后可拿到注册表 hive → key（问题 1）→ 解锁 PTU 伪造（问题 2）。

相关文档：`docs/ref/91-读片计划-方案与成本.md`、`docs/ref/96-读片硬件清单与采购方案.md`

### 5. 不读片的调试路径

- 内核是 debug 构建，有 `OEMInitDebugSerial` / `OEMWriteDebugByte` / KITL over serial，
  候选 UART1 / COM1；但板子上没有调试排针/丝印，需要从 i.MX31 球脚飞线。
- 另：S12XE（VMCU）是 LQFP-112，BDM 可飞线，但只能动 VMCU 自己，对 i.MX31 侧的 key 无帮助。

相关文档：`docs/ref/101-Windows Automotive串口调试功能.md`、`docs/ref/102-不读片路径-调试串口与JTAG可行性.md`

### 6. VMCU（S12XE）侧的空缺

- 238 轮逆向得到 18 任务调度器 + CAN 诊断协议栈 + 105 个 DID + 权限子系统。
- 尚有：VBF 上传、DID 语义、As-Built 配置等。
- ⚠ 该侧镜像来自 Transit V363（零件号 `EE8T-14D205-AB`），非本车 C346 Focus。

相关文档：`docs/vmcu/`

## 路线评估（主观，非统计）

| 路线 | 确定度 | 说明 |
|---|---|---|
| A 伪造 PTU | 中 | 需要 key；或找到绕过解密的方法 |
| B 改落库 / 改代码 | 中 | 需要先获得文件写入能力（cab 或读片） |
| C 读片 | 高（最确定） | 成本高、需拆芯片，但能拿到 key 与全部策略数据 |
| D cab 投放 | 中高 | 格式已打通，只差台架验证 |
| E 官方通道 | 已死 | 策略服务对任何请求都 500 |

详细分析见 `docs/ref/95-路线概率排序与决策.md`。

## 如何参与

- **有同版本固件/更新包**：提供 `.sec` 样本或哈希（见 `samples/README.md`）。
- **有 i.MX31 / WinCE 经验**：帮忙追 key 来源，或验证 `Software\EB\DataPool\` 的读取路径。
- **有 S12XE / CAN / UDS 经验**：补 VMCU 侧空缺（DID、VBF 上传、As-Built）。
- **有台架机**：验证 cab 投放（项目已备好造包工具链）。
- **能读片**：NAND dump 到手可直接定位注册表 hive 里的 key。
- **会 Ghidra**：`tools/firmware/rebuild_pe.py` 产出的 PE 直接可加载。

欢迎 Issue / PR。请先确认问题不在上面「未解问题」里已被覆盖。

也可以通过邮件联系维护者：`yuxi917@foxmail.com`
