# 87-key 派生追查报告（AES-256 key 来源）

## 结论（TL;DR）

策略表 AES-256 key 的 32 字节 **无法静态推出**，它**不是硬编码常量**，而是运行时通过「key provider 对象」的虚函数接口动态获取。三种可能中：**硬编码已排除**；**VIN/ESN 派生证据不足**（未找到 sha256/HMAC 直接调用链）；**运行时系统资源（句柄模式）最可能**。

## 关键证据链

### 1. key 的真实形态：对象虚函数，不是字节数组

之前「key = *(obj+0xc8) 的 +0xc 处 32 字节」的理解需修正。精确反汇编确认：

- `0x12D098`：`12D0C4 add r1, r5, #0xc` → 传的是 **key上下文对象+0xc 的地址**（内嵌对象），不是 32 字节数组首地址。
- `0x26DFC4`（AES setup 封装）：`26DFDC ldr lr,[r8]; 26DFE8 ldr r4,[lr,#4]; 26DFF0 bx r4` → 这是**标准 C++ 对象虚函数调用**（r8=对象，*r8=vtable，*(vtable+4)=vtable[1]）。

所以 key 参数是「key provider 对象」，通过虚函数 vtable[1]/[2]/[4] 提供 key 数据：

| 虚函数 | vtable 偏移 | 返回值去向 | 语义 |
|---|---|---|---|
| vtable[1] | +4 | r7+0xc | 「句柄」（0/低16位0 无效，0xFFFF 有效，`0x26eb1c` 检查）|
| vtable[2] | +8 | r7+0x10 | 数据 |
| vtable[4] | +0x10 | r7+0x18 | 数据 |

- `26E034 str r6,[r7,#0x1c]`：keylen = r6 = r2 = **0x100 = 256 位 = 32 字节**（印证 AES-256）。
- `26E010 str r5,[r7,#0x14]`：rounds = r3 = 1。

### 2. key 上下文对象：40 字节 POD，懒加载

`0x1A7EC8` 工厂创建（`new(0x28)` + `memset(0x28)`），仅设置：
- `+0x1c`（半字）= 1、`+0x1e`（字节）= 5、`+0x10` = obj 指针。
- **`+0xc`（key provider 对象）与 `+4`（IV）在 memset 后为 0**，需后续初始化。

调用点 7 个：`0x1BEA40 / 0x1BF824 / 0x1BFAA8 / 0x1BFB00 / 0x1D1624 / 0x1D39A8 / 0x1D5B8C`。

### 3. 为什么「非硬编码」

- 全镜像扫描「32 字节高熵块被 u32 引用」= 0 处。
- key 是通过虚函数 vtable[1]/[2]/[4] **动态调用**返回的，不是 `ldr` 静态常量。

### 4. 为什么「非 VIN/ESN 静态派生」（证据不足）

- sha256 区域（0x85000~0x88000）的 ARM `bl` 调用点共 8 处，其中 4 处（`0x1F5DFC/0x1F5E84/0x1F5F00/0x1F5F84`）字节完全相同 = **0xEBFA40B0**，是数据区的重复模式（**误报**），非真实调用。
- 剩余候选 `0x145CE0→0x85CF4`、`0x245F90→0x865F8` 距 decrypt 链（0xE63D4）极远，且目标 `0x85CF4/0x865F8` 用 ARM 模式反汇编为垃圾（疑 Thumb）。
- 未发现指向 key 的 sha256/HMAC 连续调用序列。

### 5. 「运行时系统资源」的旁证

vtable[1] 返回「句柄」且 `0x26eb1c` 做 `0 / 低16位0 / 0xFFFF` 判断，是典型的**资源句柄检查模式**（Windows HANDLE / CryptoAPI HCRYPTKEY / 文件句柄）。结合 key 上下文对象懒加载（`if null 才创建`），key 更可能是**运行时从系统资源获取**（密钥容器、硬件、或运行时生成的随机 key），而非编译期常量。

## 阻碍（如实说明）

模块是 **ARM/Thumb 混合**，多个关键函数（`0x1a2694 / 0x19ec58 / 0x860c4` 等）ARM 模式反汇编为垃圾（条件指令噪声），Thumb 模式亦非干净入口，导致：
1. key provider 对象的 vtable 未能精确定位（+0xc 的 vtable 设置点未找到）。
2. key provider 虚函数（vtable[1]/[2]/[4] 的实现）未能反汇编，无法直接看到 key 数据的最终来源（常量/派生/随机）。

## 关键偏移速查

| 偏移 | 含义 |
|---|---|
| 0xE63D4 | decrypt 入口（读 *(obj+0xc8)）|
| 0x12D098 | 取 key 上下文+0xc 作 key、+4 作 IV，调 0x12C3E8 |
| 0x12C3E8 | AES setup 编排（new 12字节 sb，调 0x26dfc4）|
| 0x26DFC4 | key provider 虚函数调用（vtable[1][2][4]），keylen=0x100 |
| 0x26EB1C | 句柄检查（0/低16位0 无效，0xFFFF 有效）|
| 0x26D210 | key 数据写入 symmetric_key，调 vtable[5] |
| 0x1A7EC8 | key 上下文对象工厂（40字节 POD，+0xc 初始 0）|
| 0x1BF824 | 懒加载调用点（创建后调 0x1bde00/0x1bdd60 初始化）|
| 0x1BDD60 / 0x1BDE00 | key 上下文初始化方法 |

## 下一步建议（若需继续）

1. **Thumb 全量反汇编**：用 `.pdata` 的 RUNTIME_FUNCTION 区分 ARM/Thumb，对 Thumb 函数用 `CS_MODE_THUMB` 反汇编，才能看清 key provider 虚函数实现。
2. **定位 key provider vtable**：搜 `str <数据区地址>, [r?, #0xc]` 且该地址 [1]~[4] 为函数指针（代码区地址），反汇编 [1]~[4] 看是否返回句柄/常量/调用 rand。
3. **动态验证更快**：直接 hook 车机/模拟器上 `0x26DFC4` 的 vtable[1]/[2]/[4] 返回值，dump 出 32 字节 key 本体，再比对 VIN=LVSHCAMC6FE000000 / ESN=7U4D0000 的各种哈希（sha256 单次/级联/HMAC），即可判定派生或随机。
