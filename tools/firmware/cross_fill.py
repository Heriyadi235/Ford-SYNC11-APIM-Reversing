# -*- coding: utf-8 -*-
"""SRPX 块级交叉补页：用 E1BT-AL 补 EV6T-AL 的 SRPX 解码失败块。

原理：EV6T-AL 与 E1BT-AL 是同版本(AL)跨平台，SRPX 压缩流约 96% 页相同，
但两者的压缩流不同 → 解码失败块位置不同 → EV6T-AL 失败但 E1BT-AL 成功的块
可用 E1BT-AL 的正确解压结果补齐。

用法：
    python cross_fill.py

输出：srpx_EV6T_AL_cross.bin（交叉补后的 1GB 镜像），并打印可补/都失败统计。
"""
import mmap
import os
import struct
import sys
import time

SEC_A = r'D:\DSH\SyncFirmware\ev6t\EV6T-14D544-AL.sec'
IMG_A = r'D:\DSH\SyncFirmware\analysis\srpx_EV6T_AL.bin'
SEC_B = r'D:\DSH\SyncFirmware\样本\extracted\sync59\E1BT-14D544-AL\SyncMyRide\E1BT-14D544-AL.sec'
IMG_B = r'D:\DSH\SyncFirmware\analysis\srpx_E1BT_AL.bin'
OUT = r'D:\DSH\SyncFirmware\analysis\srpx_EV6T_AL_cross.bin'


def find_container(m):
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
        if (ver == 5 and page == 0x1000 and 0 < nb < 0x1000000
                and abs(f1 - (0x44 + nb * 2)) <= 16):
            cands.append((nb, base, ver, f1, nb, page))
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][1:]


def decode_fails(m, base, f1, nb, page, outpath):
    """解码 SRPX 并返回失败块索引列表。镜像写到 outpath。"""
    tab = base + 0x44
    data = base + f1
    sizes = struct.unpack_from('<%dH' % nb, m, tab)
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
    for bi in range(nb):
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
        if bi % 50000 == 0 and bi:
            print('  page %6d  %.1fs  fails %d' % (bi, time.time() - t0, len(fails)), flush=True)

    print('  解码完成 %.1fs，失败块 %d' % (time.time() - t0, len(fails)), flush=True)
    img.flush()
    img.close()
    os.close(fd)
    return set(fails)


def main():
    print('== 解码 EV6T-AL ==')
    fa = open(SEC_A, 'rb')
    ma = mmap.mmap(fa.fileno(), 0, access=mmap.ACCESS_READ)
    ra = find_container(ma)
    base_a, ver_a, f1_a, nb_a, page_a = ra
    print('  EV6T-AL: base=0x%X nb=%d' % (base_a, nb_a))
    fails_a = decode_fails(ma, base_a, f1_a, nb_a, page_a, IMG_A)
    ma.close(); fa.close()

    print('== 解码 E1BT-AL ==')
    fb = open(SEC_B, 'rb')
    mb = mmap.mmap(fb.fileno(), 0, access=mmap.ACCESS_READ)
    rb = find_container(mb)
    base_b, ver_b, f1_b, nb_b, page_b = rb
    print('  E1BT-AL: base=0x%X nb=%d' % (base_b, nb_b))
    fails_b = decode_fails(mb, base_b, f1_b, nb_b, page_b, IMG_B)
    mb.close(); fb.close()

    if nb_a != nb_b:
        print('!! 块数不一致 %d vs %d，中止' % (nb_a, nb_b))
        return

    print('== 交叉补 ==')
    page = page_a
    total = nb_a * page
    can_fill = sorted(fails_a - fails_b)
    both_fail = sorted(fails_a & fails_b)
    b_only = sorted(fails_b - fails_a)
    print('  EV6T-AL 失败块 %d，E1BT-AL 失败块 %d' % (len(fails_a), len(fails_b)))
    print('  EV6T-AL 失败但 E1BT-AL 成功（可补）: %d' % len(can_fill))
    print('  两边都失败: %d' % len(both_fail))
    print('  仅 E1BT-AL 失败: %d' % len(b_only))

    # 读两个镜像，交叉补
    fda = os.open(IMG_A, os.O_RDWR)
    ia = mmap.mmap(fda, total, access=mmap.ACCESS_WRITE)
    fdb = os.open(IMG_B, os.O_RDONLY)
    ib = mmap.mmap(fdb, total, access=mmap.ACCESS_READ)

    filled = 0
    for bi in can_fill:
        o = bi * page
        ia[o:o + page] = ib[o:o + page]
        filled += 1
    ia.flush()

    # 写输出（复制补好的 EV6T-AL）
    with open(OUT, 'wb') as g:
        g.truncate(total)
    fdo = os.open(OUT, os.O_RDWR)
    io = mmap.mmap(fdo, total, access=mmap.ACCESS_WRITE)
    io[:] = ia[:]
    io.flush()
    io.close(); os.close(fdo)

    ia.close(); os.close(fda)
    ib.close(); os.close(fdb)

    print('  已用 E1BT-AL 补齐 %d 个失败块 -> %s' % (filled, OUT))
    print('  剩余无法补（两边都失败）%d 块，前 12 个: %s'
          % (len(both_fail), both_fail[:12]))
    # 保存失败块清单
    lst = os.path.join(os.path.dirname(OUT), 'cross_fill_fails.txt')
    with open(lst, 'w') as f:
        f.write('EV6T-AL fails %d\n' % len(fails_a))
        f.write('E1BT-AL fails %d\n' % len(fails_b))
        f.write('can_fill %d\n' % len(can_fill))
        f.write('both_fail %d\n' % len(both_fail))
        f.write('\ncan_fill:\n' + ','.join(map(str, can_fill)) + '\n')
        f.write('\nboth_fail:\n' + ','.join(map(str, both_fail)) + '\n')
    print('  失败块清单已写 %s' % lst)


if __name__ == '__main__':
    main()
