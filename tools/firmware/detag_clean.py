# -*- coding: utf-8 -*-
"""正确去标签：按 0x808 单元对齐扫描，只认对齐位置的 tag，
彻底排除 FF 魔数在数据里的假阳性。重建 logical_flash_clean.bin。"""
import struct, os, time

IMG  = r'D:\DSH\SyncFirmware\analysis\srpx_image.bin'
OUT  = r'D:\DSH\SyncFirmware\analysis\logical_flash_clean.bin'
RPT  = r'D:\DSH\SyncFirmware\analysis\detag_clean_report.txt'

CELL = 0x808          # 0x800 data + 4 idx + 4 magic
NSEC = 0xAC40 + 0x709C0   # 逻辑扇区总数
MAGICS = {b'\xfd\xff\xfb\xff', b'\xff\xff\xfb\xff'}

f = open(IMG,'rb')
f.seek(0, 2); size = f.tell()
f.seek(0)

# 目标文件
if os.path.exists(OUT): os.remove(OUT)
with open(OUT,'wb') as g: g.truncate(NSEC*0x800)
g = open(OUT,'r+b')

lines = []
placed = 0
dup = 0
bad = 0
ncell = 0
no_magic = 0
# 扫描每个 cell 的对齐位置（magic 在 cell+0x804）
# 先用一次顺序读
buf = f.read()
lines.append('image %d bytes, cells = %d' % (size, size//CELL))
seen = bytearray(NSEC)

pos = 0
while pos + CELL <= size:
    magic = buf[pos+0x804:pos+0x808]
    ncell += 1
    if magic in MAGICS:
        idx = struct.unpack_from('<I', buf, pos+0x800)[0]
        if idx < NSEC:
            if seen[idx]:
                dup += 1
            else:
                g.seek(idx*0x800)
                g.write(buf[pos:pos+0x800])
                seen[idx] = 1
                placed += 1
        else:
            bad += 1
    else:
        no_magic += 1
    pos += CELL

g.close(); f.close()

lines.append('cells scanned = %d' % ncell)
lines.append('placed = %d' % placed)
lines.append('dup = %d' % dup)
lines.append('bad idx = %d' % bad)
lines.append('no-magic cells = %d' % no_magic)
lines.append('coverage = %.1f%% of %d sectors' % (100.0*placed/NSEC, NSEC))
lines.append('')

# 自检
d = open(OUT,'rb').read()
lines.append('=== 自检 ===')
lines.append('sector0 [0:8] = %s (期望 boot vector e9 fd ff 00)' % d[0:8].hex(' '))
lines.append('sector1 [0:8] = %s (期望 MSFLSH50)' % d[0x800:0x808].hex(' '))
lines.append('IMGFS @0x360000 GUID = %s' % d[0x360000:0x360010].hex(' '))
lines.append('  IMGFS "XPR" @0x36002C = %r' % d[0x36002C:0x360030])
lines.append('MBR @0x1BE = %s' % d[0x1BE:0x1C2].hex(' '))
lines.append('')
# 分区覆盖
def cov(lo, total):
    have = sum(1 for k in range(lo, lo+total) if seen[k])
    return '%d/%d (%.1f%%)' % (have, total, 100.0*have/total)
lines.append('BOOT/XIP 0x40..0x680 : %s' % cov(0x40, 0x680))
lines.append('IMGFS    0x6C0..0x6C40: %s' % cov(0x6C0, 0x6580))
lines.append('TFAT2    0x6C40..0xAC40: %s' % cov(0x6C40, 0x4000))
lines.append('TFAT1    0xAC40..0x7B600: %s' % cov(0xAC40, 0x709C0))

open(RPT,'w',encoding='ascii',errors='replace').write('\n'.join(lines))
print('written', RPT)
print('\n'.join(lines))
