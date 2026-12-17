# 73 · 给 sdl_android 打补丁：不用装证书的抓包方案

> 时间：2026-12-02 00:2x ~ 00:4x
> 起因：用户明确表示**不想折腾证书**，提议 fork sdl 库来抓通讯。
> 结论：这个方向比 TLS MITM 干净得多，而且**它把「抓包」这件事从"解密"降级成了"自己发给自己看"**。
> 关联：`69`（PTU 抓包实测）、`70`（拦截器）、`71`（注入修正）、`72`（终局实验方案）

---

## 0. 一句话

官方 sdl_android 4.12.2 在车机请求带 URL 时，**自己把请求发出去、不告诉 app**。
打一行补丁把请求先交给我们，于是：

- 车机的请求 → app 直接拿到（不用从 logcat 里抠 base64）
- 服务端响应 → **我们自己去 POST，明文就在手里**（TLS 由系统 CA 完成，不需要装任何证书、不需要 MITM）
- 回给车机的内容 → 完全由 app 决定

---

## 1. 为什么必须 fork（而不是自己想办法钩）

官方 4.12.2 的分发逻辑（`SdlProxyBase.sendOnSystemRequestToUrl`）：

| `OnEncodedSyncPData.URL` | 库的行为 | 是否通知 app |
|---|---|---|
| 非空 | 自己走 `HttpURLConnection` 去 POST | **否** |
| 空 | 交给 app | 是 |

实测三次车机请求（`00:16:40` / `00:17:42` / `00:18:44`），`onOnSystemRequest` 一次都没被调用。
`PoliciesFetcher` 这个类虽然存在于源码里，但 **4.12.2 的 `SdlProxyBase` 根本没使用它**——
抓取逻辑是内联在 `sendOnSystemRequestToUrl()` 里的，没有任何可替换的钩子。

所以要么改库，要么改 app 的字节码，没有第三条路。

---

## 2. 补丁本体（就一行）

**文件**：`com/smartdevicelink/proxy/SdlProxyBase.java`
**方法**：`private void sendOnSystemRequestToUrl(OnSystemRequest msg)`
**位置**：在 `sURLString = sURLString.replaceFirst("http://", "https://");` **之前**

```java
		// ===== FORK PATCH (AppLinkPro) =====
		// 原版从这一刻起会自己 POST 出去，而且全库没有任何回调把请求交给 app。
		// 这里插一行：交给 app 判断要不要接管（返回 true 就不做内置下载）。
		// 放在 replaceFirst 之前，这样 app 拿到的是车机给的原始 http URL。
		if (com.ford.syncpro.sdl.SdlHook.dispatch(sURLString, msg)) {
			DebugTool.logInfo(TAG, "PTU: app 已接管策略请求，跳过内置下载");
			return;
		}
		// ===== /FORK PATCH =====
```

**为什么放在 `replaceFirst` 之前**：这样 app 拿到的是车机原话的 `http://` URL，
"SDK 把 http 改写成 https" 这件事就变成一个可观察的事实，而不是黑箱。

**桥接类**：`E:\AndroidStudioProjects\AppLinkPro\app\src\main\java\com\ford\syncpro\sdl\SdlHook.java`
（库代码引用它，所以从库那边编译时必须在 classpath 上）

```java
public static boolean dispatch(String url, OnSystemRequest msg) {
    Handler h = handler;
    if (h == null) return false;
    try { return h.onPolicyRequest(url, msg); }
    catch (Throwable t) { return false; }   // 钩子绝不能把库搞崩
}
```

返回 `true` = app 接管（库直接 return，不再联网）
返回 `false` = 库照旧自己发（用于"完全不干预地观察真实交换"）

---

## 3. 为什么这比 MITM 好

| | TLS MITM | 打补丁 |
|---|---|---|
| 装证书 | 要（用户 CA + `network_security_config`） | **不要** |
| 看得见明文 | 能 | 能（自己发自己收） |
| 能改响应 | 能（addon 脚本） | 能（一行 if） |
| 需要外网 | 要 | 要 |
| 手机代理设置 | 要设 Wi-Fi 代理 | **不要** |
| 受 ProxySelector 干扰 | 会被我们的拦截器绕过（要改代码） | 无关 |
| 能否离线工作 | 不能 | **能**（`table`/`echo`/`empty` 模式完全不联网） |

关键差别：MITM 是"偷看 TLS"，打补丁是"**我们自己就是那个 HTTP 客户端**"。后者不需要任何解密。

---

## 4. 构建流水线

**脚本**：`D:\DSH\syncdev\sdlfork\build_fork.ps1`
**产物**：`E:\AndroidStudioProjects\AppLinkPro\app\libs\sdl_android-4.12.2-fork.aar`
**依赖改动**：`app/build.gradle.kts`

```kotlin
// 换成本地打补丁版
implementation(files("libs/sdl_android-4.12.2-fork.aar"))
```

流程：

```
1. 解包官方 AAR（D:\DSH\syncdev\artifacts\sdl_aar，已经是解包状态）
2. javac 只重编 SdlProxyBase.java + SdlHook.java（classpath = android.jar + 原 classes.jar + TaskMaster-0.3.jar）
3. 解包原 classes.jar，删掉所有 SdlProxyBase*.class
4. 放入新编译的 118 个 SdlProxyBase*.class
5. 重新打 classes.jar + AAR
6. 自检：118 个类都在、SdlHook 在、没有 com\com 嵌套
```

**源码可信度校验（做过了）**：重编产出的内部类名字集合与官方 jar **逐个一致**
（118 vs 118，两个方向的差集都为空）→ 说明手头的源码与 jar 是同一版本，
整类替换不会引入"引用了不存在的内部类"这种运行时炸弹。

---

## 5. 验证证据

```
$ javap -p -c -classpath classes.jar com.smartdevicelink.proxy.SdlProxyBase
 46: invokestatic  #735  // Method com/ford/syncpro/sdl/SdlHook.dispatch:
                          //   (Ljava/lang/String;Lcom/smartdevicelink/proxy/rpc/OnSystemRequest;)Z
```

产物：`SHA256 = 1AE1D284BF370B01490792D8A581E4F5877478959563895AF351853194FFBCF5`（3,011,833 字节）

AGP 侧：`BUILD SUCCESSFUL`，无 duplicate class。
APK 的 `classes.dex` 里 `com/ford/syncpro/sdl/SdlHook` 存在。

> **未完成**：运行时冒烟测试（装上后建 proxy 是否 `NoClassDefFoundError`）。
> 手机当时被拔掉了（`adb devices` 为空）。插回去第一件事就是跑这个。

---

## 6. 这一趟踩的三个坑（都会静默产出坏包）

### 坑 1：`Copy-Item -Recurse` 在目标存在时会建子目录

```powershell
Copy-Item -Recurse -Force "$OUT\com" "$CK\com"    # ✗ 实际得到 $CK\com\com\...
```

后果：新类被放进 `com\com\...`，**原位置一个 `SdlProxyBase.class` 都不剩**。
这种包能打出来、能"构建成功"，但装上必崩。

正确写法：

```powershell
Copy-Item -Recurse -Force "$OUT\com\*" "$CK\com"
```

并加自检：`if (Test-Path "$CK\com\com") { throw ... }`

### 坑 2：`System.IO.Compression` 在 .NET Framework 下写出的条目名是反斜杠

```
com\ford\syncpro\sdl\SdlHook.class     ← 违规
com/ford/syncpro/sdl/SdlHook.class     ← 正确
```

zip 规范要求 `/`。用 `CreateFromDirectory` 打出来的 jar/AAR，
`javap` 和 AGP 都找不到类。**必须改用 JDK 自带的 `jar` 工具**：

```powershell
& "$JBR\bin\jar.exe" cfM $jar -C $dir .
```

### 坑 3：PowerShell 5.1 把原生 stderr 当致命错误 + 中文脚本被按 GBK 解码

- `javac` 往 stderr 打一句 deprecation 提示，在 `$ErrorActionPreference='Stop'` 下直接终止脚本
  → 用 `$ErrorActionPreference='Continue'` 局部包住，`2>&1` 收编后再判 `$LASTEXITCODE`
- `.ps1` 里的中文注释被按 GBK 解码，会把引号吃掉导致 parser error
  → **脚本一律纯 ASCII**（这条以前就踩过，这次又踩了一次）

---

## 7. 运行时行为：`ptu_mode.txt` 决定一切

位置：`/sdcard/Android/data/com.ford.syncpro/files/ptu_mode.txt`
**改文件即生效，不用重装**（每次请求时重新读）。

| 模式 | 接管 | 联网 | 回给车机的内容 | 用途 |
|---|---|---|---|---|
| `off`（缺省） | 否 | 库自己发 | 库的行为 | **完全不干预**，观察真实交换 |
| `capture` | 是 | 是 | **什么都不回** | 只拿车机的请求 + 服务端的明文响应，存盘观察 |
| `forward` | 是 | 是 | 服务端响应原样 | 行为等价于库，但响应对我们可见 |
| `table` | 是 | 否 | 本地 `ptu_reply.json` | 伪造尝试（F4） |
| `echo` | 是 | 否 | 车机自己的字节 | 对照组（F2） |
| `empty` | 是 | 否 | `e30=`（base64 of `{}`） | 最小信封探针（F1） |

缺省值从 `table` 改成了 **`off`**：
以前这个值只影响"手动长按"，现在它决定"车机每次请求时自动做什么"，
缺省成 `off` 才不会一装上就往车机里乱塞。

### 每次请求产生的文件

```
ptu_captures/
├── car_req_<MMdd_HHmmss>.b64.txt     车机请求原文（base64）
├── server_resp_<...>.json            服务端响应（明文 HTTP body）
└── server_data_<...>.b64.txt         从响应里抽出的 data[0]
```

日志关键行：

```
★★ 补丁钩子命中：车机策略请求已交给 app（官方版这里是拿不到的）
   url=http://policies.telematics.ford.com/api/policies  timeout=60
   requestType=...  legacyData=1 条 / 12076 字符
   mode=off → 不接管，让库自己发（观察真实交换）
```

---

## 8. 下一步

1. **插回手机，冒烟测试**：装好后建 proxy，确认无 `NoClassDefFoundError`
2. `ptu_mode.txt` 写 `off`，让车机跑一次真实交换 → 看 `sendSystemRequestToUrl` 是否不再 IOException
3. 切 `capture` → 手机自己 POST，**这一步就能回答"响应是明文还是密文"**（72 号文的枢纽问题）
4. 根据第 3 步结果决定走 `forward` 还是 `table`

---

## 9. 如何退回官方版

```kotlin
implementation("com.smartdevicelink:sdl_android:4.12.2")
```

删掉 `app/libs/sdl_android-4.12.2-fork.aar` 即可。app 代码里对 `SdlHook` 的调用
需要一起删（`SdlService.installSdlHook()` 与 `com.ford.syncpro.sdl.SdlHook`）。

---

## 10. 文件清单

| 路径 | 作用 |
|---|---|
| `D:\DSH\syncdev\sdlfork\src\...\SdlProxyBase.java` | 打了补丁的源码（唯一改动的库文件） |
| `D:\DSH\syncdev\sdlfork\stub\android\support\annotation\NonNull.java` | 编译桩（不进 jar） |
| `D:\DSH\syncdev\sdlfork\build_fork.ps1` | 一键重建（纯 ASCII） |
| `...\app\libs\sdl_android-4.12.2-fork.aar` | 产物 |
| `...\app\src\main\java\com\ford\syncpro\sdl\SdlHook.java` | 库与 app 的桥 |
| `...\app\src\main\java\com\ford\syncpro\service\SdlService.java` | `installSdlHook()` + `handlePolicyRequest()` + 五模式 |
