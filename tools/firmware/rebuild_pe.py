# -*- coding: utf-8 -*-
"""重建 Windows CE XIP 模块为 PE 文件，供 Ghidra 加载。

AppLinkCoreApp 在 IMGFS 里是 XIP 模块（无 PE 头），3 个 section：
  S000 = .text+.rdata (代码+只读数据, 2.86MB)
  S001 = .bss (未初始化数据, 64KB, 全0)
  S002 = .pdata/.idata (指针表, 118KB)
基址 0x40000000。重建 PE32 (ARM) 头，让 Ghidra 识别节结构。
"""
import struct

ROOT = r'D:\DSH\SyncFirmware\unpacked\05-ev6t-cross\AppLinkCoreApp.exe'
OUT = r'D:\DSH\SyncFirmware\analysis\AppLinkCoreApp_pe.exe'

secs = [
    # name, rva, vsize, rawsize, characteristics, file
    # 注：RVA 人为 +0x1000，ImageBase 前移 0x1000，使代码实际 VA 仍是 0x40000000（XIP 真实基址），
    # 同时避开 PE headers 与 .text RVA=0 的冲突（否则 Ghidra 会把 .text 塞进 overlay 地址空间）。
    ('.text',  0x1000,   0x2DB7FC, 0x2DB7FC, 0x60000020, ROOT + r'\S000.bin'),  # CODE|EXEC|READ
    ('.bss',   0x2DD000, 0xF200,   0xF200,   0xC0000080, ROOT + r'\S001.bin'),  # UNINIT|READ|WRITE
    ('.pdata', 0x2ED000, 0x1CE18,  0x1CE18,  0x40000040, ROOT + r'\S002.bin'),  # INIT_DATA|READ
]

IMAGE_BASE = 0x3FFFF000  # 0x40000000 - 0x1000：配合 .text RVA=0x1000 使代码 VA 落回 0x40000000
MACHINE = 0x01C4  # ARMv7 (Thumb-2)
ENTRY_RVA = 0x0B1001  # 代码区起始 + 0x1000，bit0=1 表示 Thumb

# 组装节数据，计算文件偏移
FILE_ALIGN = 0x200
SECT_ALIGN = 0x1000

rawptr = FILE_ALIGN  # 从文件头之后开始
sec_data = []
sec_headers = []
for name, rva, vsize, rsize, chars, path in secs:
    data = open(path, 'rb').read()
    if len(data) < rsize:
        data = data + b'\x00' * (rsize - len(data))
    data = data[:rsize]
    sec_data.append(data)
    sec_headers.append((name, rva, vsize, rsize, chars, rawptr))
    rawptr += (rsize + FILE_ALIGN - 1) & ~(FILE_ALIGN - 1)

# 计算头大小（MZ 0x40 + PE 头 + 可选头 + 节表）
nsec = len(secs)
size_opt = 0xE0  # PE32 可选头
pe_off = 0x40
coff_off = pe_off + 4
opt_off = coff_off + 20
sectab_off = opt_off + size_opt
headers_size = sectab_off + nsec * 40
# 对齐到 FILE_ALIGN
headers_size = (headers_size + FILE_ALIGN - 1) & ~(FILE_ALIGN - 1)
# 修正 rawptr：节数据从头之后开始
rawptr = headers_size
sec_headers = []
for name, rva, vsize, rsize, chars, _ in secs:
    sec_headers.append((name, rva, vsize, rsize, chars, rawptr))
    rawptr += (rsize + FILE_ALIGN - 1) & ~(FILE_ALIGN - 1)

total_raw = rawptr
size_of_image = 0x2ED000 + 0x1CE18  # 最后一个节 .pdata 的 RVA + VSize
size_of_image = (size_of_image + SECT_ALIGN - 1) & ~(SECT_ALIGN - 1)

# 写 PE 头
out = bytearray(total_raw)

# MZ 头
out[0:2] = b'MZ'
struct.pack_into('<I', out, 0x3C, pe_off)

# PE 签名
out[pe_off:pe_off + 4] = b'PE\x00\x00'

# COFF 头
struct.pack_into('<H', out, coff_off, MACHINE)         # machine
struct.pack_into('<H', out, coff_off + 2, nsec)         # nsections
struct.pack_into('<I', out, coff_off + 4, 0)            # timestamp
struct.pack_into('<I', out, coff_off + 8, 0)            # symtab
struct.pack_into('<I', out, coff_off + 12, 0)           # nsyms
struct.pack_into('<H', out, coff_off + 16, size_opt)    # sizeof optional header
struct.pack_into('<H', out, coff_off + 18, 0x2102)      # chars: 32bit + DLL

# 可选头 (PE32)
struct.pack_into('<H', out, opt_off, 0x10B)             # magic PE32
struct.pack_into('<I', out, opt_off + 16, ENTRY_RVA)    # entry
struct.pack_into('<I', out, opt_off + 28, IMAGE_BASE)   # image base
struct.pack_into('<I', out, opt_off + 32, SECT_ALIGN)   # section align
struct.pack_into('<I', out, opt_off + 36, FILE_ALIGN)   # file align
struct.pack_into('<I', out, opt_off + 56, size_of_image)  # size of image
struct.pack_into('<I', out, opt_off + 60, headers_size)   # size of headers
struct.pack_into('<H', out, opt_off + 68, 0x0104)       # subsystem: WinCE GUI
struct.pack_into('<H', out, opt_off + 72, 0x8540)       # dll chars

# 节表
for i, (name, rva, vsize, rsize, chars, rptr) in enumerate(sec_headers):
    so = sectab_off + i * 40
    nb = name.encode('ascii')
    out[so:so + len(nb)] = nb
    struct.pack_into('<I', out, so + 8, vsize)          # virtual size
    struct.pack_into('<I', out, so + 12, rva)           # RVA
    struct.pack_into('<I', out, so + 16, rsize)         # raw size
    struct.pack_into('<I', out, so + 20, rptr)          # raw ptr
    struct.pack_into('<I', out, so + 36, chars)         # characteristics

# 写节数据
for i, data in enumerate(sec_data):
    _, _, _, rsize, _, rptr = sec_headers[i]
    out[rptr:rptr + rsize] = data

open(OUT, 'wb').write(out)
print('已生成 %s (%d 字节)' % (OUT, len(out)))
print('节表:')
for name, rva, vsize, rsize, chars, rptr in sec_headers:
    print('  %-8s RVA=0x%X VSize=0x%X RawPtr=0x%X RawSize=0x%X' % (name, rva, vsize, rptr, rsize))
print('ImageBase=0x%X SizeOfImage=0x%X Entry=0x%X' % (IMAGE_BASE, size_of_image, ENTRY_RVA))
