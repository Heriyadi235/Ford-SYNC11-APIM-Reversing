# -*- coding: utf-8 -*-
"""Generic SRPX (XPRS) container decoder.

Header (base B, magic at B+0x40):
  +0x30 u32 version (5)
  +0x34 u32 f1 = offset of data from B   -> table spans [B+0x44, B+f1)
  +0x38 u32 nblocks
  +0x3C u32 page size (0x1000)
  +0x40 'SRPX'
  +0x44 u16[nblocks] stored sizes

Block i decodes to exactly `page` bytes; stored size == page means raw memcpy.
The LZ window is the whole output produced so far (proven from ARM 0x1183c /
0x14730).

Usage: python srpx_container.py <image> <hex_base> [outfile]
"""
import mmap, os, struct, sys


def decode(src, base, out_path, maxout=None):
    ver, f1, nb, page = struct.unpack_from('<4I', src, base + 0x30)
    magic = bytes(src[base + 0x40:base + 0x44])
    print('base %08x  ver %d  magic %r  f1 %#x  nblocks %d  page %d' %
          (base, ver, magic, f1, nb, page))
    if magic != b'SRPX' or ver != 5 or page != 0x1000:
        print('  not a v5 SRPX container')
        return None
    table = base + 0x44
    data = base + f1
    sizes = struct.unpack_from('<%dH' % nb, src, table)
    span = sum(sizes)
    print('  table %08x data %08x  sum(sizes) %d  table_len_field %d  entries*2 %d' %
          (table, data, span, f1 - 0x44, nb * 2))
    total = nb * page
    out = bytearray()
    pos = data
    fails = 0
    nib = 0
    for bi in range(nb):
        s = sizes[bi]
        if s == page:
            out += src[pos:pos + page]
            pos += page
            continue
        inp = pos
        pos += s
        end = (bi + 1) * page
        nib = 0                      # nibble latch is reset per block (ARM 0x14748)
        while len(out) < end:
            if inp + 4 > len(src):
                break
            F = src[inp] | (src[inp + 1] << 8) | (src[inp + 2] << 16) | (src[inp + 3] << 24)
            inp += 4
            brk = False
            for b in range(31, -1, -1):
                if (F >> b) & 1:
                    t = src[inp] | (src[inp + 1] << 8)
                    inp += 2
                    cls = t & 7
                    dist = (t >> 3) + 1
                    if cls != 7:
                        ln = cls + 3
                    else:
                        if nib:
                            k = nib >> 4; nib = 0
                        else:
                            x = src[inp]; inp += 1
                            k = x & 0xF; nib = x
                        if k != 0xF:
                            ln = k + 10
                        else:
                            x = src[inp]; inp += 1
                            if x != 0xFF:
                                ln = x + 25
                            else:
                                u = src[inp] | (src[inp + 1] << 8); inp += 2
                                if u < 277:
                                    fails += 1; brk = True; break
                                ln = u + 3
                    sp = len(out) - dist
                    if sp < 0:
                        fails += 1; brk = True; break
                    avail = total - len(out)
                    if ln > avail:
                        ln = avail
                    if dist >= ln:
                        out += out[sp:sp + ln]
                    else:
                        for i in range(ln):
                            out.append(out[sp + i])
                else:
                    out.append(src[inp]); inp += 1
            if brk:
                break
        if maxout and len(out) >= maxout:
            break
    with open(out_path, 'wb') as g:
        g.write(bytes(out))
    print('  decoded %d bytes (expected %d), failures %d -> %s' %
          (len(out), total, fails, out_path))
    return len(out)


if __name__ == '__main__':
    img = sys.argv[1]
    base = int(sys.argv[2], 16)
    outp = sys.argv[3] if len(sys.argv) > 3 else r'D:\DSH\SyncFirmware\analysis\nested_srpx.bin'
    f = open(img, 'rb')
    m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    decode(m, base, outp)
    m.close(); f.close()
