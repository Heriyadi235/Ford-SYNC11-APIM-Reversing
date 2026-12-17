# -*- coding: utf-8 -*-
"""通用 SRPX 解码器：给定 .sec 路径，自动定位 SRPX 容器并解出镜像。

用法：
    python srpx_any.py <sec路径> <输出镜像路径> [起始页 结束页]

自动做的自检：
    0x44 + nblocks*2 == f1     （尺寸表长度必须严丝合缝）
    page == 0x1000
    ver == 5
"""
import mmap
import os
import struct
import sys
import time


def find_container(m):
    """返回 (base, ver, f1, nb, page) """
    q = 0
    cands = []
    while True:
        i = m.find(b'SRPX', q)
        if i < 0:
            break
        q = i + 1
        if i < 0x40:
            continue
        base = i - 0x40
        try:
            ver, f1, nb, page = struct.unpack_from('<4I', m, base + 0x30)
        except Exception:
            continue
        # 实测尺寸表末尾与 f1 之间可能有 8 字节对齐填充，所以允许 ±16
        if (ver == 5 and page == 0x1000 and 0 < nb < 0x1000000
                and abs(f1 - (0x44 + nb * 2)) <= 16):
            cands.append((nb, base, ver, f1, nb, page))
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][1:]


def decode(m, base, f1, nb, page, outpath, start=0, end=None):
    tab = base + 0x44
    data = base + f1
    sizes = struct.unpack_from('<%dH' % nb, m, tab)
    span = sum(sizes)
    print('  base=0x%X  nblocks=%d  page=%d  f1=0x%X' % (base, nb, page, f1))
    print('  数据 0x%X..0x%X  压缩 %d  解压 %d (%.1f MB)  比 %.2f'
          % (data, data + span, span, nb * page, nb * page / 1048576.0,
             float(nb * page) / span if span else 0))
    raw_blocks = sum(1 for s in sizes if s == page)
    print('  未压缩块 %d / %d' % (raw_blocks, nb))

    if end is None:
        end = nb
    total = nb * page
    if not os.path.exists(outpath) or os.path.getsize(outpath) != total:
        with open(outpath, 'wb') as g:
            g.truncate(total)
    fd = os.open(outpath, os.O_RDWR)
    img = mmap.mmap(fd, total, access=mmap.ACCESS_WRITE)

    offs = [0] * (nb + 1)
    o = data
    for i in range(nb):
        offs[i] = o
        o += sizes[i]
    offs[nb] = o

    t0 = time.time()
    fails = []
    for bi in range(start, end):
        s = sizes[bi]
        slot = bi * page
        if s == page:
            img[slot:slot + page] = m[offs[bi]:offs[bi] + page]
            continue
        pos = offs[bi]
        nib = 0
        op = slot
        endp = slot + page
        ok = True
        while op < endp:
            if pos + 4 > offs[nb]:
                ok = False
                break
            F = m[pos] | (m[pos + 1] << 8) | (m[pos + 2] << 16) | (m[pos + 3] << 24)
            pos += 4
            for b in range(31, -1, -1):
                if op >= endp:
                    break
                if (F >> b) & 1:
                    t = m[pos] | (m[pos + 1] << 8)
                    pos += 2
                    cls = t & 7
                    dist = (t >> 3) + 1
                    if cls != 7:
                        ln = cls + 3
                    else:
                        if nib:
                            n = nib >> 4
                            nib = 0
                        else:
                            x = m[pos]
                            pos += 1
                            n = x & 0xF
                            nib = x
                        if n != 0xF:
                            ln = n + 10
                        else:
                            x = m[pos]
                            pos += 1
                            if x != 0xFF:
                                ln = x + 25
                            else:
                                u = m[pos] | (m[pos + 1] << 8)
                                pos += 2
                                if u < 277:
                                    ok = False
                                    break
                                ln = u + 3
                    sp = op - dist
                    if sp < 0:
                        ok = False
                        break
                    avail = total - op
                    if ln > avail:
                        ln = avail
                    if dist >= ln:
                        img[op:op + ln] = img[sp:sp + ln]
                    else:
                        pat = img[sp:op]
                        reps, rem = divmod(ln, dist)
                        img[op:op + ln] = pat * reps + pat[:rem]
                    op += ln
                else:
                    img[op] = m[pos]
                    pos += 1
                    op += 1
            if not ok:
                break
        want = offs[bi] + s
        if not ok or pos != want:
            fails.append(bi)
        if bi % 20000 == 0 and bi:
            print('  page %6d  %.1fs  fails %d' % (bi, time.time() - t0, len(fails)), flush=True)

    print('  完成 %.1fs，失败块 %d %s' % (time.time() - t0, len(fails), fails[:8]))
    img.flush()
    img.close()
    os.close(fd)


def main():
    sec = sys.argv[1]
    out = sys.argv[2]
    f = open(sec, 'rb')
    m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    print('%s  (%d 字节)' % (sec, len(m)))
    r = find_container(m)
    if not r:
        print('  找不到合法的 SRPX v5 容器')
        return
    base, ver, f1, nb, page = r
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    end = int(sys.argv[4]) if len(sys.argv) > 4 else None
    decode(m, base, f1, nb, page, out, start, end)
    m.close()
    f.close()


if __name__ == '__main__':
    main()
