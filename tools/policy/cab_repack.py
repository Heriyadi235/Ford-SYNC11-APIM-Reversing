# -*- coding: utf-8 -*-
"""按官方 cab 为骨架，替换其中一个载荷并重新打包。

为什么用"重打包"而不是从零构造：
    官方包里有 field 语义还没完全吃透（如 reserve 里第二字段恒等于文件总长、
    条目命名 .000/.999/.NNN 的规则），复刻骨架能把这些未知因素全部保持原样。

已掌握且必须重算的部分：
    cbCabinet、reserve 里的总长、CFFOLDER.coffCabStart、CFFILE.uoffFolderStart、
    CFDATA 的 cbData/cbUncomp、CFDATA 块切分（≤32768）、以及 csum=0

用法：
    python cab_repack.py <src.cab> <out.cab> <payload-entry-name> <new-payload-file>
    python cab_repack.py <src.cab> <out.cab> --list
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cab_tool import parse          # noqa: E402

MAXBLK = 32768


def repack(src, out, target_name, payload, renames=None):
    info, d = parse(src)
    files = info["files"]
    folders = info["folders"]
    blocks = info["blocks"]
    renames = renames or {}

    def final_name(of):
        return renames.get(of, of)

    # 1) 按 folder 重建解压流
    folder_data = {}
    for fi, f in enumerate(folders):
        buf = bytearray()
        for b in blocks:
            if b["folder"] != fi:
                continue
            if b["compressed"]:
                raise SystemExit("该包有压缩块，本工具只处理 typeCompress=0")
            buf += b["data"]
        folder_data[fi] = bytearray(buf[:sum(f["cbFile"] for f in files if f["iFolder"] == fi)])

    # 2) 替换目标文件内容
    hit = [f for f in files if target_name in f["name"]]
    if len(hit) != 1:
        raise SystemExit("目标名匹配到 %d 个文件，需唯一" % len(hit))
    tgt = hit[0]
    newdata = open(payload, "rb").read()

    # 3) 重建该 folder 的内容流（保持文件顺序，就地替换）
    fi = tgt["iFolder"]
    stream = bytearray()
    new_offsets = {f["name"]: f["uoffFolderStart"] for f in files}   # 其它 folder 保持原值
    for f in files:
        if f["iFolder"] != fi:
            continue
        if f["name"] == tgt["name"]:
            new_offsets[f["name"]] = len(stream)
            stream += newdata
        else:
            new_offsets[f["name"]] = len(stream)
            stream += folder_data[fi][f["uoffFolderStart"]:f["uoffFolderStart"] + f["cbFile"]]

    # 4) 重新切 CFDATA
    chunks = [stream[i:i + MAXBLK] for i in range(0, len(stream), MAXBLK)] or [b""]

    # 5) 组装
    nfolders = len(folders)
    nfiles = len(files)
    hdr_end = info["header_end"]
    reserve_hdr = info["reserve_header"]
    cbCFData = info["cbCFData"]

    # 先算各 folder 的数据起点
    folder_offsets = []
    pos = hdr_end + nfolders * (8 + info["cbCFFolder"])
    # 所有 CFFILE 都在数据之前
    file_tbl_size = sum(16 + len(final_name(f["name"])) + 1 for f in files)
    pos += file_tbl_size
    for k in range(nfolders):
        folder_offsets.append(pos)
        if k == fi:
            pos += sum(8 + cbCFData + len(c) for c in chunks)
        else:
            # 其它 folder 原样搬
            other = [b for b in blocks if b["folder"] == k]
            pos += sum(8 + cbCFData + len(b["data"]) for b in other)
    total = pos

    outb = bytearray(total)
    # --- 头部 ---
    outb[0:0x18] = d[0:0x18]
    struct.pack_into("<I", outb, 8, total)          # cbCabinet
    struct.pack_into("<I", outb, 16, hdr_end + nfolders * (8 + info["cbCFFolder"]))  # coffFiles
    off = 0x18
    # 0x18..0x23: version(2) + cFolders(2) + cFiles(2) + flags(2) + setID(2) + iCabinet(2)
    outb[off:off + 12] = d[off:off + 12]
    off = 0x24
    if info["flags"] & 4:
        struct.pack_into("<HBB", outb, off, info["cbCFHeader"], info["cbCFFolder"], cbCFData)
        off += 4
        rh = bytearray(reserve_hdr)
        # reserve 里第二个 u32 恒等于文件总长（86 号文实测）
        if len(rh) >= 8:
            struct.pack_into("<I", rh, 4, total)
        outb[off:off + len(rh)] = rh
        off += len(rh)

    # --- CFFOLDER ---
    for k in range(nfolders):
        nblk = len(chunks) if k == fi else len([b for b in blocks if b["folder"] == k])
        struct.pack_into("<IHH", outb, off, folder_offsets[k], nblk, folders[k]["typeCompress"])
        off += 8
        if info["cbCFFolder"]:
            outb[off:off + info["cbCFFolder"]] = folders[k]["reserve"]
            off += info["cbCFFolder"]

    # --- CFFILE ---
    for f in files:
        cbFile = len(newdata) if f["name"] == tgt["name"] else f["cbFile"]
        uoff = new_offsets[f["name"]]
        struct.pack_into("<IIHHHH", outb, off, cbFile, uoff, f["iFolder"],
                         f["date"], f["time"], f["attribs"])
        off += 16
        nb = final_name(f["name"]).encode("latin-1") + b"\x00"
        outb[off:off + len(nb)] = nb
        off += len(nb)

    # --- CFDATA ---
    for k in range(nfolders):
        if k == fi:
            for c in chunks:
                struct.pack_into("<IHH", outb, off, 0, len(c), len(c))   # csum = 0
                off += 8
                if cbCFData:
                    off += cbCFData
                outb[off:off + len(c)] = c
                off += len(c)
        else:
            for b in blocks:
                if b["folder"] != k:
                    continue
                struct.pack_into("<IHH", outb, off, 0, len(b["data"]), b["cbUncomp"])
                off += 8
                if cbCFData:
                    off += cbCFData
                outb[off:off + len(b["data"])] = b["data"]
                off += len(b["data"])
    assert off == total, "组装长度不符: %d vs %d" % (off, total)
    open(out, "wb").write(bytes(outb))
    print("已生成 %s (%d 字节)：替换 %r → %d 字节的 %s"
          % (out, total, tgt["name"], len(newdata), os.path.basename(payload)))


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    if sys.argv[3] == "--list":
        info, _d = parse(sys.argv[1])
        for f in info["files"]:
            print("%-20s %8d 字节" % (f["name"], f["cbFile"]))
        return 0
    renames = {}
    rest = list(sys.argv[4:])
    positional = []
    i = 0
    while i < len(rest):
        if rest[i] == "--rename" and i + 1 < len(rest):
            old, _, new = rest[i + 1].partition("=")
            renames[old] = new
            i += 2
        else:
            positional.append(rest[i])
            i += 1
    if not positional:
        raise SystemExit("缺少载荷文件")
    repack(sys.argv[1], sys.argv[2], sys.argv[3], positional[0], renames)
    return 0


if __name__ == "__main__":
    sys.exit(main())
