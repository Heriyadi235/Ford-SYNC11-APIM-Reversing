# 下一步行动建议

> 来源：项目维护者在 2026-12-17 整理的下一轮行动建议（原文附在下面）。
> 状态：**待执行**。当前工作区已把可用材料整理为 `unpacked_final`（XIP 布局 +
> 重建好的可加载 PE）与 `ghidra/` 下的现成 Ghidra 项目。

## 当前已确认的进展（基线）

- XPR 解码已改成跨页 8192 字节滑动窗口，AppLinkCoreApp 的坏页从 174 个降到极少数
  （最终仍有 6 个坏页：2 个 XPR 流损坏 + 4 个 100% FF 空洞，详见
  [84-XPR窗口根因与模块PE重建](analysis/84-XPR窗口根因与模块PE重建.md)）。
- 已确认模块是 **Windows CE XIP 布局**，而不是普通磁盘 PE。
- 已重建出可供 Ghidra 加载的 `AppLinkCoreApp_pe.exe`。
- 已确定运行基址约 **0x40000000**。
- 已找到 AES、Base64、OMAC、策略表 schema 和策略表验证器。
- 已把车机读取 `EncodedSyncPData` 后的 AES 解密入口追到 **0x12C3E8**，
  其上游数据处理函数包含 **0xE63D4**。
- 策略表验证函数位于 **0x1AA2FC**，JSON 解析并生成 CommandTable 条目的函数位于 **0x1BB604**。
- key 的静态来源没有出现在镜像中，当前证据指向运行时 `RegistryDataPool`，
  默认注册表路径是 `Software\EB\DataPool\`。
- 策略表、SQLite、ConsentTable 三层存储结构已经区分开来。

## 最值得继续做的事：把「解密成功之后如何进入策略存储」坐实

建议按以下顺序：

1. **用 `AppLinkCoreApp_pe.exe` 建立新的 Ghidra 项目**，确认三个 section 的映射、
   `0x40000000` 基址和 ARM/Thumb 状态。**不要继续以简单拼接的
   `AppLinkCoreApp_final.exe` 作为唯一分析对象。**
   （仓库 `ghidra/AppLinkCoreApp/` 已提供可直接打开的项目，见
   [`../ghidra/README.md`](../ghidra/README.md)。）
2. **重点反汇编并建立调用关系**：
   - `0xE63D4`：确认解密结果缓冲区和返回状态；
   - `0x12D098`：确认它如何准备 AES 上下文；
   - `0x12C3E8`：区分 Base64 解码、AES 初始化、认证检查和失败返回；
   - `0xEA84C`：确认它是否是入站 SyncP 数据处理，而不是 VehicleData 相关路径；
   - `0x1AA2FC`：验证 schema 字段检查和失败分支；
   - `0x1BB604`：确认 JSON 字段如何写入策略对象；
   - `setInitialGroupStatusMap` 的真实调用者：确认 ConsentTable 什么时候被更新。
3. **对 `0x12C3E8` 做一次完整的寄存器级数据流记录**，至少记录：
   - 输入 Base64 字符串来源；
   - 解码缓冲区地址和长度；
   - AES key 上下文指针；
   - 解密输出地址和长度；
   - OMAC 或认证检查的输入；
   - 每个失败分支返回值。
4. **对 RegistryDataPool 只做静态接口确认**，重点找 key provider 的调用者、
   注册表键名和数据类型。现有文档已经证明 key 不在固件镜像中，
   所以继续全镜像搜索字节串的收益很低。
5. **对 `0x1BB604` 和 ConsentTable 做交叉验证**。当前文档中存在一个需要修正的表述：
   `setInitialGroupStatusMap` 被推断为最终授权入口，但同时又记录了它的函数名字符串
   没有可靠代码引用，落库函数也没有直接调用它。因此这部分应标记为
   **「数据结构线索」**，还不能写成已确认调用链。
6. **在台架设备上优先做只读验证**：可以记录解密函数的成功/失败状态、
   策略数据库是否变化、APIM 重启后的权限状态。这样能验证静态调用图，
   而不需要先修改固件或写入未知数据。

## 文档内部不一致的整理（已完成）

- [84-XPR窗口根因与模块PE重建](analysis/84-XPR窗口根因与模块PE重建.md) 说最终有 6 个坏页；
  `unpacked_final/README.md` 写成「AppLinkCoreApp 从 174 个坏页降到 2 个」。
  两者的口径差异已在该文档中说明：**2 = 只有数据却解码失败的页，6 = 再加 4 个 100% FF 空洞页**；
  以解包结果为准的准确数字是 6。
- `manifest_final.json` 把 AppLinkCoreApp 标记为 `skipped: already placed by user`，
  因此它不能证明该模块的最终完整度。
- [90-PTU入站链路与key结论](analysis/90-PTU入站链路与key结论.md) 原先把入站链路写成
  「完整还原」，而 [92-调用图修正与字符串引用机制](analysis/92-调用图修正与字符串引用机制.md)
  又指出部分调用图需要修正。更准确的说法应是
  **「解密入口和策略表解析入口已定位，中间的完整调用关系仍需验证」**；
  该文档已改标题并在开头加了表述修正。

## 原文（2026-12-17，维护者提供的下一步建议）

> 最值得继续做的事情，是把"解密成功之后如何进入策略存储"这段链条彻底坐实。
> 建议按这个顺序：
>
> 1. 用 AppLinkCoreApp_pe.exe 建立新的 Ghidra 项目，确认三个 section 的映射、
>    0x40000000 基址和 ARM/Thumb 状态。不要继续以简单拼接的 AppLinkCoreApp_final.exe
>    作为唯一分析对象。
> 2. 重点反汇编并建立调用关系：
>    - 0xE63D4，确认解密结果缓冲区和返回状态。
>    - 0x12D098，确认它如何准备 AES 上下文。
>    - 0x12C3E8，区分 Base64 解码、AES 初始化、认证检查和失败返回。
>    - 0xEA84C，确认它是否是入站 SyncP 数据处理，而不是 VehicleData 相关路径。
>    - 0x1AA2FC，验证 schema 字段检查和失败分支。
>    - 0x1BB604，确认 JSON 字段如何写入策略对象。
>    - setInitialGroupStatusMap 的真实调用者，确认 ConsentTable 什么时候被更新。
> 3. 对 0x12C3E8 做一次完整的寄存器级数据流记录，至少记录：
>    - 输入 Base64 字符串来源。
>    - 解码缓冲区地址和长度。
>    - AES key 上下文指针。
>    - 解密输出地址和长度。
>    - OMAC 或认证检查的输入。
>    - 每个失败分支返回值。
> 4. 对 RegistryDataPool 只做静态接口确认，重点找 key provider 的调用者、
>    注册表键名和数据类型。现有文档已经证明 key 不在固件镜像中，
>    所以继续全镜像搜索字节串的收益很低。
> 5. 对 1BB604 和 ConsentTable 做交叉验证。当前文档中存在一个需要修正的表述：
>    setInitialGroupStatusMap 被推断为最终授权入口，但同时又记录了它的函数名字符串
>    没有可靠代码引用，落库函数也没有直接调用它。因此这部分应标记为"数据结构线索"，
>    还不能写成已确认调用链。
> 6. 在台架设备上优先做只读验证。可以记录解密函数的成功或失败状态、策略数据库是否变化、
>    APIM 重启后的权限状态。这样能验证静态调用图，而不需要先修改固件或写入未知数据。
