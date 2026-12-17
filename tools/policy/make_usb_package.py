# -*- coding: utf-8 -*-
"""生成一个完整的 USB 更新包目录（含我们自己的 cab + autoinstall.lst）。

输出结构：
    <out>/
      autoinstall.lst
      SyncMyRide/
        <PART>.CAB          ← 我们造的包

造包三步，每一步都已单独验证过：
    1. cab_manifest2.build()  生成清单（provider / company / 目标路径 / 文件条目）
    2. cab_repack.repack()    以官方 cab 为骨架，替换内容并重命名条目
    3. 本脚本                 拼目录 + 写 autoinstall.lst

⚠ 语义未验证：cab 条目 8.3 名与清单文件名的对应、installer 是否接受新包。
   只能在台架备件机上试（72 号文 §13：车上那台一次都不试）。

用法：
    python make_usb_package.py \
        --template 样本\\extracted\\cabs\\E1BT-14D546-AA.cab \
        --part DSH-14D546-01 \
        --provider dsh_probe --company Ford --path "\\UserData\\DshProbe" \
        --file dsh_probe.txt=载荷.bin \
        --out 样本\\usb_pkg
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cab_manifest2 import parse as mparse, build as mbuild   # noqa: E402
from cab_repack import repack                                # noqa: E402
from cab_tool import parse as cparse                         # noqa: E402


def mangle83(name):
    """Ford 风格短名：取前 6 个字母数字/下划线 + '~1'。

    样本参照：usb_osinstall→USB_OS~1, MavMinPopup.dll→MAVMIN~1,
              VersionChecker→VERSIO~1, DisableDisplayService.exe→DISABL~1
    """
    base = os.path.splitext(name)[0]
    keep = []
    for ch in base:
        if ch.isalnum() or ch == "_":
            keep.append(ch.upper())
        if len(keep) == 6:
            break
    return ("".join(keep) or "X") + "~1"


def extract_entry(cab, entry_name, outdir):
    os.makedirs(outdir, exist_ok=True)
    subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "expand.exe"),
                    cab, "-F:" + entry_name, outdir], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p = os.path.join(outdir, entry_name)
    if not os.path.isfile(p):
        raise SystemExit("解不出条目 %s" % entry_name)
    return p


def build_package(a):
    ride = os.path.join(a.out, "SyncMyRide")
    os.makedirs(ride, exist_ok=True)
    work = os.path.join(a.out, "_work")
    os.makedirs(work, exist_ok=True)

    tpl_info, _d = cparse(a.template)
    mf_entries = [f["name"] for f in tpl_info["files"]
                  if f["name"].lower().endswith(".000")]
    if not mf_entries:
        raise SystemExit("模板里没有 .000 清单")
    tpl_mf = mf_entries[0]

    # 1) 清单
    mf_src = extract_entry(a.template, tpl_mf, work)
    m = mparse(open(mf_src, "rb").read())
    m["provider"] = a.provider.encode()
    m["company"] = a.company.encode()
    m["path"] = a.path.encode()
    specs = [s.split("=", 1) for s in a.file]
    m["entries"] = [{"idx": i, "val": i + 1, "name": specs[i - 1][0].encode()}
                    for i in range(1, len(specs) + 1)]
    mf_new = os.path.join(work, "manifest.000")
    open(mf_new, "wb").write(mbuild(m))
    chk = mparse(open(mf_new, "rb").read())
    print("清单  : %d 字节  provider=%r company=%r path=%r 条目=%s"
          % (len(chk["raw"]), chk["provider"].decode(), chk["company"].decode(),
             chk["path"].decode(), [e["name"].decode() for e in chk["entries"]]))

    base = mangle83(specs[0][0])
    stage = os.path.join(work, "stage.cab")
    repack(a.template, stage, tpl_mf, mf_new, {tpl_mf: base + ".000"})

    # 2) 载荷
    st_info, _x = cparse(stage)
    pay = None
    for f in st_info["files"]:
        n = f["name"]
        if n.endswith(".000") or "setup" in n.lower():
            continue
        pay = n
        break
    if pay is None:
        raise SystemExit("模板里找不到载荷条目")
    out_cab = os.path.join(ride, a.part.upper() + ".CAB")
    repack(stage, out_cab, pay, specs[0][1], {pay: base + ".999"})

    # 2b) 安装脚本里的 OEMSTRING 改成我们的件号
    st2, _z = cparse(out_cab)
    setup_entry = None
    for f in st2["files"]:
        if "setup" in f["name"].lower():
            setup_entry = f["name"]
            break
    if setup_entry:
        sp = extract_entry(out_cab, setup_entry, work)
        txt = open(sp, "rb").read()
        import re
        new_txt = re.sub(rb"OEMSTRING\s*=\s*\S+", b"OEMSTRING = " + a.part.upper().encode(), txt)
        if new_txt != txt:
            open(sp, "wb").write(new_txt)
            tmp_cab = os.path.join(work, "stage2.cab")
            repack(out_cab, tmp_cab, setup_entry, sp)
            shutil.move(tmp_cab, out_cab)
            print("脚本  : OEMSTRING → %s" % a.part.upper())

    info, _y = cparse(out_cab)
    print("cab   : %s  %d 字节" % (os.path.basename(out_cab), info["size"]))
    for f in info["files"]:
        print("         %-14s %6d 字节" % (f["name"], f["cbFile"]))

    # 3) autoinstall.lst
    lines = [b"[Windows Mobile for Automotive 5.8]",
             ("Item1 = %s" % a.part.upper()).encode(),
             ("Open1 = SyncMyRide\\%s.CAB" % a.part.upper()).encode()]
    open(os.path.join(a.out, "autoinstall.lst"), "wb").write(b"\r\n".join(lines) + b"\r\n")
    print("lst   : autoinstall.lst（1 项）")

    shutil.rmtree(work, ignore_errors=True)
    print("\n包目录: %s" % os.path.abspath(a.out))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--part", required=True, help="件号，如 DSH-14D546-01")
    ap.add_argument("--provider", required=True)
    ap.add_argument("--company", default="Ford")
    ap.add_argument("--path", required=True, help='目标目录，如 "\\UserData\\DshProbe"')
    ap.add_argument("--file", action="append", required=True, help="逻辑文件名=载荷文件")
    ap.add_argument("--out", required=True)
    return build_package(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
