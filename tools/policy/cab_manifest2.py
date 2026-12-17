# -*- coding: utf-8 -*-
"""WinCE cab 清单（<NAME>.000）解析 / 重建 —— 带逐字节往返自检（第 2 版）。

修正：第一版把「8 字节列表头」当成了 type=4 条目的一部分，导致偏移表错位。

真实布局（六个官方样本交叉验证）：

    0x00  'MSCE'
    0x04  u32 0
    0x08  u32 文件总长
    0x0C  u32 0
    0x10  u32 1
    0x14  u32 0
    0x18..0x2F  全零
    0x30  u16 1, u16 1, u32 2, u32 0
    0x38  u32 × 6  =  [ 0, path_off, hdr8_off, entries_off, end, end ]
    0x50  u32 文件总长
    0x54  u16 provider_off, u16 provider_len
    0x58  u16 company_off,  u16 company_len
    0x5C  u32 路径描述符偏移（= path_off）
    0x60  u32 0
    0x64  provider 串 NUL, company 串 NUL
    path_off   : u16 type=1, u16 len, szPath NUL
    hdr8_off   : u16 2, u16 4, u16 1, u16 0        （8 字节，六样本一致）
    entries_off: u16 idx, u16 2, u16 idx+1, u16 0, u16 0, u16 namelen, szName NUL
                 （idx 从 1 开始，namelen = strlen+1）

用法：
    python cab_manifest2.py roundtrip <dir>
    python cab_manifest2.py dump <file.000>
"""
import os
import struct
import sys

HDR_FIXED = 0x38
TBL_N = 6
TAIL_OFF = 0x50


def cstr(d, off):
    e = d.find(b"\x00", off)
    return d[off:e], e + 1


def parse(d):
    m = {"raw": d, "size": len(d)}
    m["head"] = d[:HDR_FIXED]
    m["table"] = list(struct.unpack_from("<%dI" % TBL_N, d, 0x38))
    m["tail_total"] = struct.unpack_from("<I", d, 0x50)[0]
    prov_off, prov_len = struct.unpack_from("<HH", d, 0x54)
    comp_off, comp_len = struct.unpack_from("<HH", d, 0x58)
    path_off = struct.unpack_from("<I", d, 0x5C)[0]
    m["f0x60"] = struct.unpack_from("<I", d, 0x60)[0]

    m["provider"], _ = cstr(d, prov_off)
    m["company"], _ = cstr(d, comp_off)
    m["provider_off"], m["provider_len"] = prov_off, prov_len
    m["company_off"], m["company_len"] = comp_off, comp_len
    m["path_off"] = path_off

    ptype, plen = struct.unpack_from("<HH", d, path_off)
    m["path"], m["path_end"] = cstr(d, path_off + 4)
    m["path_type"] = ptype

    hdr8_off = m["table"][2]
    m["hdr8"] = d[hdr8_off:hdr8_off + 8]
    entries_off = m["table"][3]

    entries = []
    pos = entries_off
    while pos + 12 <= len(d):
        idx, typ, val, z1, z2, nlen = struct.unpack_from("<6H", d, pos)
        if typ != 2 or z1 or z2 or nlen == 0:
            break
        name, nxt = cstr(d, pos + 12)
        if len(name) + 1 != nlen:
            break
        entries.append({"idx": idx, "val": val, "name": name})
        pos = nxt
    m["entries"] = entries
    m["entries_off"] = entries_off
    m["end_pos"] = pos
    return m


def build(m):
    prov = m["provider"] + b"\x00"
    comp = m["company"] + b"\x00"
    path = m["path"] + b"\x00"

    prov_off = 0x64
    comp_off = prov_off + len(prov)
    path_off = comp_off + len(comp)
    hdr8_off = path_off + 4 + len(path)      # 不做对齐（USB_OS 原包是奇数 159）
    entries_off = hdr8_off + 8
    body = bytearray()
    for e in m["entries"]:
        nlen = len(e["name"]) + 1
        body += struct.pack("<6H", e["idx"], 2, e["val"], 0, 0, nlen)
        body += e["name"] + b"\x00"
    total = entries_off + len(body)          # 同样不做对齐

    out = bytearray(total)
    out[:HDR_FIXED] = m["head"]
    struct.pack_into("<I", out, 0x08, total)
    struct.pack_into("<%dI" % TBL_N, out, 0x38,
                     0, path_off, hdr8_off, entries_off, total, total)
    struct.pack_into("<I", out, 0x50, total)
    struct.pack_into("<HH", out, 0x54, prov_off, len(prov))
    struct.pack_into("<HH", out, 0x58, comp_off, len(comp))
    struct.pack_into("<I", out, 0x5C, path_off)
    struct.pack_into("<I", out, 0x60, m["f0x60"])

    out[prov_off:prov_off + len(prov)] = prov
    out[comp_off:comp_off + len(comp)] = comp
    struct.pack_into("<HH", out, path_off, m["path_type"], len(path))
    out[path_off + 4:path_off + 4 + len(path)] = path
    out[hdr8_off:hdr8_off + 8] = m["hdr8"]
    out[entries_off:entries_off + len(body)] = body
    return bytes(out)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    if sys.argv[1] == "dump":
        d = open(sys.argv[2], "rb").read()
        m = parse(d)
        print("provider=%r company=%r path=%r" % (m["provider"], m["company"], m["path"]))
        print("table=%s" % ["0x%X" % x for x in m["table"]])
        print("hdr8=%s" % m["hdr8"].hex(" "))
        for e in m["entries"]:
            print("  idx=%d val=%d name=%r" % (e["idx"], e["val"], e["name"]))
        return 0
    if sys.argv[1] == "roundtrip":
        root = sys.argv[2]
        files = []
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                if fn.endswith(".000"):
                    files.append(os.path.join(dp, fn))
        ok = bad = 0
        for p in sorted(files):
            d = open(p, "rb").read()
            r = build(parse(d))
            if r == d:
                ok += 1
            else:
                bad += 1
                n = min(len(r), len(d))
                first = next((i for i in range(n) if r[i] != d[i]), n)
                print("DIFF %-16s len %d/%d  first@0x%X  expect=%s got=%s"
                      % (os.path.basename(p), len(d), len(r), first,
                         d[max(0, first - 2):first + 6].hex(),
                         r[max(0, first - 2):first + 6].hex()))
        print("\n往返: 一致 %d / 不一致 %d" % (ok, bad))
        return 0 if bad == 0 else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
