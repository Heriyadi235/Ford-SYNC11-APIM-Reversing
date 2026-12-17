# -*- coding: utf-8 -*-
"""通用 IMGFS 分区重建（imgfs_detag2.py + imgfs_merge.py 的合并版）。

历史流程是三个脚本接力：
    imgfs_detag2.py  → imgfs_part.bin        （固定窗口 0x3A0000..0x500000，689 扇区）
    （另有全镜像扫描）→ imgfs_part_full.bin
    imgfs_merge.py   → imgfs_part_merged.bin （以窗口版为底，98% 以上是 0xFF 的空洞用全量版补）

本脚本用同一逻辑处理任意镜像：
  - 窗口版：标签只取扇区号 ≤ MAXIDX 的，避免异常值把跨度撑大
  - 全量版：全镜像扫描同样过滤
  - 合并：空洞补齐
  - 自检：探针找 aacdmo.dll / AppLinkCoreApp

用法：python imgfs_build_any.py <srpx_image.bin> <out.bin>
"""
import os
import struct
import sys

MARK = b"\xff\xff\xfb\xff"
MAXIDX = 0x100000
SECTOR = 0x800
WINDOW = (0x3A0000, 0x500000)
# 55 号文已验证的分区边界：起始扇区 0x6C0，共 0x6580 个扇区（= 53,215,232 字节）
IDX_LO = 0x6C0
IDX_N = 0x6580
PROBES = [
    (b"a\x00a\x00c\x00d\x00m\x00o\x00", "aacdmo.dll"),
    (b"A\x00p\x00p\x00L\x00i\x00n\x00k\x00C\x00o\x00r\x00e", "AppLinkCoreApp.exe"),
]


def collect(d, lo, hi):
    """返回 [(idx, data_start)]，数据在标签**之前**（原始脚本已验证）。"""
    out = []
    pos = lo
    while True:
        i = d.find(MARK, pos, hi)
        if i < 0:
            break
        pos = i + 1
        if i < 4 + SECTOR:
            continue
        idx = struct.unpack_from("<I", d, i - 4)[0]
        if idx > MAXIDX:
            continue
        out.append((idx, i - 4 - SECTOR))
    return out


def build_fixed(items):
    """按 55 号文的固定分区边界重建：idx 0x6C0 起，共 0x6580 扇区。"""
    det = bytearray(b"\xff" * (IDX_N * SECTOR))
    filled = 0
    seen = set()
    for idx, start in items:
        if start < 0:
            continue
        off = idx - IDX_LO
        if not (0 <= off < IDX_N):
            continue
        # 同一扇区号可能重复出现，取第一个（与原始脚本一致）
        if idx in seen:
            continue
        seen.add(idx)
        det[off * SECTOR:(off + 1) * SECTOR] = d_global[start:start + SECTOR]
        filled += 1
    return bytes(det), filled, IDX_N


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    img_path, out_path = sys.argv[1], sys.argv[2]
    global d_global
    d_global = open(img_path, "rb").read()
    d = d_global
    print("镜像 %s  %d 字节" % (os.path.basename(img_path), len(d)), flush=True)

    win = collect(d, WINDOW[0], min(WINDOW[1], len(d)))
    print("窗口版标签 %d 个（区间 0x%X..0x%X）" % (len(win), WINDOW[0], WINDOW[1]), flush=True)
    base, f1, N1 = build_fixed(win)
    print("  窗口版: %d 扇区，填充 %d" % (N1, f1), flush=True)

    full = collect(d, 0, len(d))
    print("全量版标签 %d 个" % len(full), flush=True)
    ful, f2, N2 = build_fixed(full)
    print("  全量版: %d 扇区，填充 %d" % (N2, f2), flush=True)

    out = bytearray(base)
    filled = 0
    if ful is not None and len(ful) == len(base):
        for k in range(0, len(base), SECTOR):
            blk = base[k:k + SECTOR]
            if blk.count(0xFF) > len(blk) * 0.98:
                out[k:k + SECTOR] = ful[k:k + SECTOR]
                filled += 1
        print("合并: 空洞补齐 %d 扇区" % filled, flush=True)
    else:
        print("全量版尺寸不一致（%s vs %s），跳过合并"
              % (len(ful) if ful else None, len(base)), flush=True)

    out = bytes(out)
    open(out_path, "wb").write(out)
    print("输出 %s（%d 字节）" % (out_path, len(out)), flush=True)
    ok = 0
    for pr, name in PROBES:
        off = out.find(pr)
        print("  探针 %-20s %s" % (name, ("0x%X" % off) if off >= 0 else "未找到"), flush=True)
        if off >= 0:
            ok += 1
    return 0 if ok == 2 else 1


if __name__ == "__main__":
    sys.exit(main())
