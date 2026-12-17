# -*- coding: utf-8 -*-
"""Decode one XPR stream out of the image (layer-2 == layer-1 == cecompr XPR).

  python l2_xpr_file.py <hex_off> [max_out]
"""
import sys

IMG = r'D:\DSH\SyncFirmware\analysis\srpx_image.bin'


def xpr_decode(src, limit, window=b''):
    """XPR decompress.  `window` preloads the dictionary (for page-chained streams)."""
    out = bytearray(window)
    base = len(out)
    lim = base + limit
    pos = 0
    n = len(src)
    nib = 0
    err = None
    while len(out) < lim:
        if pos + 4 > n:
            err = 'eof-flag'; break
        F = src[pos] | (src[pos + 1] << 8) | (src[pos + 2] << 16) | (src[pos + 3] << 24)
        pos += 4
        for bit in range(31, -1, -1):
            if len(out) >= lim:
                break
            if not ((F >> bit) & 1):
                if pos >= n:
                    err = 'eof-lit'; break
                out.append(src[pos]); pos += 1
                continue
            if pos + 2 > n:
                err = 'eof-tok'; break
            t = src[pos] | (src[pos + 1] << 8)
            pos += 2
            cls = t & 7
            dist = (t >> 3) + 1
            if cls != 7:
                ln = cls + 3
            else:
                if nib:
                    k = nib >> 4; nib = 0
                else:
                    if pos >= n:
                        err = 'eof-nib'; break
                    b = src[pos]; pos += 1
                    k = b & 0xF; nib = b
                if k != 0xF:
                    ln = k + 10
                else:
                    if pos >= n:
                        err = 'eof-b'; break
                    b = src[pos]; pos += 1
                    if b != 0xFF:
                        ln = b + 25
                    else:
                        if pos + 2 > n:
                            err = 'eof-u16'; break
                        u = src[pos] | (src[pos + 1] << 8); pos += 2
                        if u < 277:
                            err = 'len16-short'; break
                        ln = u + 3
            sp = len(out) - dist
            if sp < 0:
                err = 'dist'; break
            if dist >= ln:
                room = lim - len(out)
                if ln > room:
                    ln = room
                out += out[sp:sp + ln]
            else:
                room = lim - len(out)
                if ln > room:
                    ln = room
                for i in range(ln):
                    out.append(out[sp + i])
        if err:
            break
    return bytes(out[base:]), pos, err


if __name__ == '__main__':
    off = int(sys.argv[1], 16)
    lim = int(sys.argv[2]) if len(sys.argv) > 2 else 200000
    d = open(IMG, 'rb').read()
    out, used, err = xpr_decode(d[off:off + 0x40000], lim)
    print('# start %08x  consumed %d  out %d  err %s' % (off, used, len(out), err))
    try:
        s = out.decode('utf-8')
    except UnicodeDecodeError:
        s = out.decode('latin-1')
    print(s)
