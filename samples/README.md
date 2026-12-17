# 样本清单

样本分两类：**入库的小样本**（可直接阅读/复现）与 **不入库的大固件样本**（给出大小与 SHA256，便于自行比对）。

> 所有样本均为本人研究用途。固件版权归福特公司所有，仅作研究/教学用途，请勿再分发牟利。

---

## 一、已入库（小样本）

### samples/policy/ —— 策略表与 schema

| 文件 | 大小 | 说明 |
|---|---|---|
| `policy_template_v1.json` | 3.6 KB | `validatePolicyTable` 使用的 schema 模板 1（含 `preloaded_pt`，SYNC 1.1 实际用） |
| `policy_template_v2.json` | 1.9 KB | schema 模板 2（无 `preloaded_pt`，较老版本） |
| `policy_template_v3.json` | 20 B | schema 模板 3（空壳） |
| `policy_templates.txt` | 7.1 KB | 上述三个模板的汇总说明 |
| `policy_schema_fields.txt` | 2.8 KB | policy 表字段清单 |
| `preloaded_policy_table.json` | 1.6 KB | 出厂预置策略表（解析版） |
| `preloaded_policy_table_readable.txt` | 22 KB | 出厂预置策略表的可读转储 |
| `policy_priv_sample.json` | 1.1 KB | 构造的提权样例（`PrivGroup` 挂 `GetDTCs` 等 11 个 RPC） |
| `ptu_max.json` | 13 KB | 手工构造的完整策略表（42/44 个 RPC 的权限全集） |
| `rpc_names.txt` | 1.2 KB | 车机上的 RPC 名字表 |
| `策略表-已确认部分.md` | 4.3 KB | 策略表结构分析结论（中文） |

### samples/ptu/ —— 车机 PTU 抓包与构造包

| 文件 | 大小 | 说明 |
|---|---|---|
| `ptu_clean_1.b64.txt` / `ptu_clean_2.b64.txt` | 12.6 KB | 车机发往手机的真实 PTU 请求（base64，重复抓两次验证一致性） |
| `ptu_clean_1.bin` / `ptu_clean_2.bin` | 9,459 B | 上面 base64 解码后的原始报文 |
| `REPORT.txt` | 1.8 KB | 抓包分析报告（头/尾结构、字段、熵） |
| `DIFF.txt` | 2.2 KB | 两次抓包的差分（99.46% 不同 → 随机 IV 加密） |
| `SERVER_RESPONSE_CLEAN.txt` | 1.1 KB | 福特服务端对合法请求的响应 |
| `SERVER_PROBES.txt` | 2.3 KB | 服务端探测记录（400/500/非法字符等） |
| `REPLAY_NEW.txt` | 0.5 KB | 回放实验记录 |
| `ptu_reproduce_v1.json` / `v2` / `v3` | 6–8 KB | 三轮构造的 PTU 回灌载荷（逐级加分功能组） |
| `车机实测-抓包与回灌.md` | 4.5 KB | 车机实测方法、抓包与回灌记录（中文） |

### samples/cab/ —— USB 更新包小样本

| 文件 | 大小 | 说明 |
|---|---|---|
| `E1BT-14D546-AA.cab` | 17.7 KB | 最小的官方更新 cab（USB OS 安装） |
| `E1BT-14D546-DA.cab` | 137 KB | 更新加载器 |
| `E1BT-14D546-EA.cab` | 287 KB | 版本检查器 |
| `8L2T-14D546-AF.cab` | 110 KB | Interrogator |
| `autoinstall.lst` | 161 B | 官方安装清单原文 |
| `install.lst` | 817 B | 官方安装清单（另一份） |

---

## 二、库外大样本（不入库，按 SHA256 比对）

| 名称 | 大小（字节） | SHA256 |
|---|---|---|
| `EV6T-14D544-AL.sec`（车机 5.9 包的主镜像） | 707,146,788 | `675723700003B14043CF21F6977BE61883DC75AE6F71D4E28EA4102DB8433DA9` |
| `EV6T-14D544-AN.sec` | 746,487,972 | `259722FB6F3F2B98462020C265070C8E3420A6D2DE7836007443D8C0DF641FDB` |
| `E1BT-14D544-AL.sec` | 707,158,004 | `B4DC16B3D388A3E1B92E101A26EF0F5895BBF13AD4A3360048A673B4ED6E7FE1` |
| `E1BT-14D544-AN.sec` | 746,487,668 | `82F61D956A5E5BFE3094CDAD3691CEEA2C89BB720A4A8C8BD686F5FE2B5E71DB` |
| `E1BT-14D544-AK.SEC` | 577,290,776 | `C15AF307D9704286FE0C4E697381CDF82D220ECBB3A499773B3B418CFB312084` |
| `EV6T-14D544-AL-PKS.zip` | 723,773,697 | `D3D054053151AF600A3E96363EA24EB2E7061DE5B7C0EF455ADB46D8AAE11833` |
| `EE8T-14D205-AB.VBF`（VMCU 应用，2015 款美版全顺节点 `7D0`） | 310,959 | `BFC535D786B1B23E842ECA8C36A96F6D00C9E87D3986C56FD1611A41E98CCE7A` |
| `E1BT-14D205-AG.VBF` | 482,079 | `4EFC40AA3F63E566ADDDE3ACABD7B429E29655376A8F2300E69F6867B09A8421` |
| `E1BT-14D205-AJ.vbf` | 482,568 | `6C047AB5EA7C79C444ABA89F795C34AE3CA6D092F8F625091B8A6A9721842ADC` |
| `CK4T-14D358-DC.VBF`（FCDIM 屏幕） | 33,424,581 | `E9F8DB5094A9F3F81593B20A1C3A2D5EC6969D217778D2F6BA9BE86E04607644` |

**怎么拿到这些样本**：福特官方 SYNC 更新下载通道已停（项目实测确认 `download.py` 查证的通道已死）。
这些 `.sec`/`.zip` 属于当年 2015 年前后公开发布的 SYNC 更新包，可在车载论坛/归档站/网盘中找到同版本文件，
用上面的 SHA256 核对即可。

原始样本（本研究实际使用的那个包）已放在百度网盘：

- 网盘分享的文件：`EV6T-14D544-AL-PKS.zip`
- 链接：https://pan.baidu.com/s/1oYAnBbm5MbL9Fg_bD0JdKA
- 提取码：`ford`

> 注：`EV6T-14D544-AL.sec` 是车上那台（中国市场 EV6T）；`E1BT-14D544-AL.sec` 是同版本跨平台（E1BT）。
> 两者 SRPX 压缩流约 96.2% 页相同；XPR/IMGFS 层面可以互相补页。
> `AN` 是更新的版本（布局重排），`AK` 更旧。

---

## 三、复现时不要往仓库放的东西

- `.sec`、`.zip`、`*.vbf`、大 `.cab`、解包后的 `*.bin`（1 GB 的 991 MB 镜像等）
- `AppLinkCoreApp.exe` 完整二进制（福特代码）
- 从镜像提取的模块文件

仓库只保留结论、工具和小样本。整个流水线的用法见
[`../docs/reproduce.md`](../docs/reproduce.md)。
