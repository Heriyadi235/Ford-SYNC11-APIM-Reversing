# -*- coding: utf-8 -*-
"""Microsoft Cabinet (MSCF / MSCE) 解析器 —— 为"构造我们自己的 cab"打基础。

CAB 结构（MS-CAB 规范）：
    CFHEADER
        u32 signature 'MSCF'
        u32 reserved1
        u32 cbCabinet          （整个文件长度）
        u32 reserved2
        u32 coffFiles          （第一个 CFFILE 的偏移）
        u32 reserved3
        u8  versionMinor, versionMajor
        u16 cFolders, cFiles, flags, setID, iCabinet
        [若 flags & 4: u16 cbCFHeader; u8 cbCFFolder; u8 cbCFData; abReserve[cbCFHeader]]
    CFFOLDER[cFolders]
        u32 coffCabStart       （该 folder 第一个 CFDATA 的偏移）
        u16 cCFData            （CFDATA 块数）
        u16 typeCompress
        [若 flags & 4: abReserve[cbCFFolder]]
    CFFILE[cFiles]
        u32 cbFile             （解压后大小）
        u32 uoffFolderStart    （在该 folder 解压流中的偏移）
        u16 iFolder
        u16 date, time
        u16 attribs
        szName (以 0 结尾)
    CFDATA[...]（按 folder 顺序）
        u32 csum
        u16 cbData, cbUncomp
        ab[cbData]
    （若 flags & 4: abReserve[cbCFData] 在每个 CFDATA 头之后）

WinCE 的 MSCE cab 与本格式兼容（signature 仍为 MSCF），
"MSCE" 出现在**载荷文件内容**里（那是 WinCE 安装头），不是 cab 头。

用法：
    python cab_tool.py parse <cab>
"""
import os
import struct
import sys


def parse(path):
    d = open(path, "rb").read()
    info = {"path": path, "size": len(d)}
    if d[:4] != b"MSCF":
        raise SystemExit("不是 MSCF: %r" % d[:4])
    (sig, r1, cbCabinet, r2, coffFiles, r3,
     vminor, vmajor, cFolders, cFiles, flags, setID, iCabinet) = struct.unpack_from(
        "<4sIIIIIBBHHHHH", d, 0)
    info.update(dict(cbCabinet=cbCabinet, coffFiles=coffFiles,
                     version="%d.%d" % (vmajor, vminor),
                     cFolders=cFolders, cFiles=cFiles, flags=flags,
                     setID=setID, iCabinet=iCabinet))
    off = 0x24
    reserve_header = b""
    cbCFHeader = cbCFFolder = cbCFData = 0
    if flags & 0x0004:
        cbCFHeader, cbCFFolder, cbCFData = struct.unpack_from("<HBB", d, off)
        off += 4
        reserve_header = d[off:off + cbCFHeader]
        off += cbCFHeader
    info.update(dict(cbCFHeader=cbCFHeader, cbCFFolder=cbCFFolder,
                     cbCFData=cbCFData, reserve_header=reserve_header,
                     header_end=off))

    folders = []
    for i in range(cFolders):
        coffCabStart, cCFData_, typeCompress = struct.unpack_from("<IHH", d, off)
        off += 8
        res = b""
        if flags & 0x0004 and cbCFFolder:
            res = d[off:off + cbCFFolder]
            off += cbCFFolder
        folders.append(dict(coffCabStart=coffCabStart, cCFData=cCFData_,
                            typeCompress=typeCompress, reserve=res))
    info["folders"] = folders

    files = []
    off = coffFiles
    for i in range(cFiles):
        cbFile, uoffFolderStart, iFolder, fdate, ftime, attribs = struct.unpack_from(
            "<IIHHHH", d, off)
        off += 16
        end = d.find(b"\x00", off)
        name = d[off:end].decode("latin-1")
        off = end + 1
        files.append(dict(name=name, cbFile=cbFile, uoffFolderStart=uoffFolderStart,
                          iFolder=iFolder, date=fdate, time=ftime, attribs=attribs))
    info["files"] = files

    # CFDATA 块
    blocks = []
    for fi, f in enumerate(folders):
        pos = f["coffCabStart"]
        acc = 0
        for k in range(f["cCFData"]):
            csum, cbData, cbUncomp = struct.unpack_from("<IHH", d, pos)
            pos += 8
            if flags & 0x0004 and cbCFData:
                pos += cbCFData
            data = d[pos:pos + cbData]
            pos += cbData
            blocks.append(dict(folder=fi, idx=k, csum=csum, cbData=cbData,
                               cbUncomp=cbUncomp, data=data,
                               compressed=(f["typeCompress"] & 0x000F) != 0))
    info["blocks"] = blocks
    return info, d


def describe(info):
    lines = []
    lines.append("=== %s ===" % os.path.basename(info["path"]))
    lines.append("  文件 %d 字节  cbCabinet=%d  coffFiles=0x%X  v%s"
                 % (info["size"], info["cbCabinet"], info["coffFiles"], info["version"]))
    lines.append("  cFolders=%d  cFiles=%d  flags=0x%X  setID=%d  iCabinet=%d"
                 % (info["cFolders"], info["cFiles"], info["flags"],
                    info["setID"], info["iCabinet"]))
    if info["cbCFHeader"]:
        lines.append("  reserve: cbCFHeader=%d cbCFFolder=%d cbCFData=%d  hdr=%s"
                     % (info["cbCFHeader"], info["cbCFFolder"], info["cbCFData"],
                        info["reserve_header"].hex(" ")))
    lines.append("  header_end = 0x%X" % info["header_end"])
    for i, f in enumerate(info["folders"]):
        lines.append("  folder[%d]: coffCabStart=0x%08X cCFData=%d typeCompress=0x%X%s"
                     % (i, f["coffCabStart"], f["cCFData"], f["typeCompress"],
                        "  reserve=" + f["reserve"].hex(" ") if f["reserve"] else ""))
    for i, f in enumerate(info["files"]):
        lines.append("  file[%d] %-18s cbFile=%-8d uoff=0x%06X folder=%d attr=0x%04X"
                     % (i, f["name"], f["cbFile"], f["uoffFolderStart"],
                        f["iFolder"], f["attribs"]))
    lines.append("  CFDATA 块: %d" % len(info["blocks"]))
    for b in info["blocks"]:
        lines.append("     folder=%d idx=%d csum=0x%08X cbData=%d cbUncomp=%d compressed=%s"
                     % (b["folder"], b["idx"], b["csum"], b["cbData"],
                        b["cbUncomp"], b["compressed"]))
    return "\n".join(lines)


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "parse":
        print(__doc__)
        return 2
    info, _d = parse(sys.argv[2])
    print(describe(info))
    return 0


if __name__ == "__main__":
    sys.exit(main())
