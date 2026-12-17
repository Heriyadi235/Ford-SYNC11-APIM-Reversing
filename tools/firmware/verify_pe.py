# -*- coding: utf-8 -*-
"""验证 AppLinkCoreApp_final.exe 的 PE 结构完整性，定位 6 个坏页的影响。"""
import struct

exe = open(r'D:\DSH\SyncFirmware\analysis\AppLinkCoreApp_final.exe', 'rb').read()
print('总大小 %d 字节' % len(exe))

# MZ 头
print('MZ:', exe[:2])
e_lfanew = struct.unpack_from('<I', exe, 0x3C)[0]
print('e_lfanew=0x%x' % e_lfanew)

# PE 头
sig = exe[e_lfanew:e_lfanew + 4]
print('PE签名:', sig)
if sig == b'PE\x00\x00':
    machine = struct.unpack_from('<H', exe, e_lfanew + 4)[0]
    nsect = struct.unpack_from('<H', exe, e_lfanew + 6)[0]
    optsize = struct.unpack_from('<H', exe, e_lfanew + 20)[0]
    print('machine=0x%x nsect=%d optsize=%d' % (machine, nsect, optsize))
    optoff = e_lfanew + 24
    magic = struct.unpack_from('<H', exe, optoff)[0]
    print('可选头 magic=0x%x (0x10b=PE32, 0x20b=PE32+)' % magic)
    entry = struct.unpack_from('<I', exe, optoff + 16)[0]
    imagebase = struct.unpack_from('<I', exe, optoff + 28)[0]
    sizeofimage = struct.unpack_from('<I', exe, optoff + 56)[0]
    print('EntryPoint=0x%x ImageBase=0x%x SizeOfImage=0x%x' % (entry, imagebase, sizeofimage))
    # 节表
    sectab = optoff + optsize
    print('\n节表:')
    for k in range(nsect):
        so = sectab + k * 40
        name = exe[so:so + 8].rstrip(b'\x00').decode('latin-1')
        vsize = struct.unpack_from('<I', exe, so + 8)[0]
        vaddr = struct.unpack_from('<I', exe, so + 12)[0]
        rsize = struct.unpack_from('<I', exe, so + 16)[0]
        rptr = struct.unpack_from('<I', exe, so + 20)[0]
        print('  %-8s vaddr=0x%08x vsize=0x%x rawptr=0x%x rsize=0x%x'
              % (name, vaddr, vsize, rptr, rsize))

# 6 个坏页的字节偏移
bad_offsets = {
    'S000页1': 4096,
    'S000页51': 51 * 4096,
    'S000页536': 536 * 4096,
    'S001页1': 2996220 + 4096,
    'S002页20': 3061164 + 20 * 4096,
    'S002页21': 3061164 + 21 * 4096,
}
print('\n6 个坏页（填充 0x00 的区域）:')
for name, off in bad_offsets.items():
    # 检查该页是否真的全 0x00
    page = exe[off:off + 4096]
    zeros = page.count(0x00)
    print('  %-10s 偏移 0x%08x, 0x00 占比 %.0f%%' % (name, off, zeros / 4096 * 100))

# 关键：检查页1（偏移4096）在哪个节
print('\n坏页所属节:')
for name, off in bad_offsets.items():
    sec = None
    for k in range(nsect):
        so = sectab + k * 40
        rptr = struct.unpack_from('<I', exe, so + 20)[0]
        rsize = struct.unpack_from('<I', exe, so + 16)[0]
        if rptr <= off < rptr + rsize:
            sname = exe[so:so + 8].rstrip(b'\x00').decode('latin-1')
            sec = (sname, off - rptr)
            break
    print('  %-10s -> %s' % (name, sec if sec else '节间隙/未映射'))
