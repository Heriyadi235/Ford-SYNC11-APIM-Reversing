# -*- coding: utf-8 -*-
"""把 IMGFS 分区按真实模块结构导出成目录树。

输入： imgfs_part_merged.bin   （de-tag 后的 IMGFS 分区，53,215,232 字节）
输出： D:\\DSH\\SyncFirmware\\unpacked\\imgfs\\<模块名>\\S000.bin ...

结构说明（已验证）：
  分区偏移 0x000   IMGFS 头（GUID + "XPR" + pageSize 0x1000）
  分区偏移 0x838   第一个模块记录
  模块记录 0x38 : {u32 0x40, u32 0xFFFFFEFB, wchar[24] 文件名}
  section  0x34 : {u32 0xFFFFF6FD, ... , +0x10 wchar[8] "S000",
                   +0x18 u32 原始总长度, +0x1C u32 页描述符表偏移,
                   +0x20 u32 标志}
  页描述符 8    : {u16 压缩长度, u16 原始长度, u32 数据偏移}
  解码          : 每页独立 XPR 流，窗口留空，limit = 原始长度

用法：
  python unpack_imgfs.py            # 全量
  python unpack_imgfs.py --dry      # 只列清单不落盘
"""
import argparse
import csv
import json
import os
import re
import struct
import sys
import time

sys.path.insert(0, r'D:\DSH\SyncFirmware\analysis')
from l2_xpr_file import xpr_decode

PART = r'D:\DSH\SyncFirmware\analysis\imgfs_part_merged.bin'
OUTROOT = r'D:\DSH\SyncFirmware\unpacked'

MOD_MARK = b'\x40\x00\x00\x00\xfb\xfe\xff\xff'
SEC_MARK = b'\xfd\xf6\xff\xff'
NAME_RE = re.compile(r'^[A-Za-z0-9_.\-]+\.(dll|exe)$', re.I)
SECNAME_RE = re.compile(r'^S\d{3}$')

MAX_SECTION = 0x01000000      # 单 section 上限 16 MB
MAX_PAGE_UNC = 0x4000         # 单页解压上限 16 KB
MAX_PAGES = 4096


def wstr(b):
    o = []
    for i in range(0, len(b) - 1, 2):
        c = b[i] | (b[i + 1] << 8)
        if c == 0:
            break
        o.append(chr(c) if 32 <= c < 127 else '\ufffd')
    return ''.join(o)


def arm_density(b):
    if len(b) < 64:
        return 0.0
    n = sum(1 for i in range(0, len(b) - 3, 4) if (b[i + 3] >> 4) == 0xE)
    return n / float(len(b) // 4)


def printable(b):
    if not b:
        return 0.0
    n = sum(1 for c in b if 32 <= c < 127 or c in (9, 10, 13))
    return n / float(len(b))


def parse_pages(det, off):
    """读页描述符表；返回 (entries, reason)。校验不通过返回 (None, reason)。"""
    ent = []
    for k in range(MAX_PAGES):
        p = off + k * 8
        if p + 8 > len(det):
            break
        c, u, s = struct.unpack_from('<HHI', det, p)
        if c == 0 and u == 0 and s == 0:
            break
        if not (0 < u <= MAX_PAGE_UNC):
            return (None, 'bad unc 0x%X @%d' % (u, k))
        if not (0 < s < len(det) - 4):
            return (None, 'bad src 0x%X @%d' % (s, k))
        if c == 0 or c > 0x4000:
            return (None, 'bad comp 0x%X @%d' % (c, k))
        ent.append((c, u, s))
    if not ent:
        return (None, 'empty table')
    return (ent, None)


def enumerate_modules(det):
    mods = []
    p = 0
    while True:
        i = det.find(MOD_MARK, p)
        if i < 0:
            break
        p = i + 1
        name = wstr(det[i + 8:i + 0x38])
        if not NAME_RE.match(name):
            continue
        secs = []
        s = i + 0x38
        while s + 0x34 <= len(det) and det[s:s + 4] == SEC_MARK:
            sn = wstr(det[s + 0x10:s + 0x18])
            ln, do = struct.unpack_from('<II', det, s + 0x18)
            flags = struct.unpack_from('<I', det, s + 0x20)[0]
            if not SECNAME_RE.match(sn) or not (0 < ln <= MAX_SECTION) or not (0 < do < len(det)):
                break
            ent, why = parse_pages(det, do)
            secs.append({'name': sn, 'len': ln, 'table': do, 'flags': flags,
                         'pages': ent, 'why': why, 'rec': s})
            s += 0x34
        mods.append({'name': name, 'rec': i, 'sections': secs})
    return mods


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--part', default=None, help='IMGFS 分区文件（默认用内置常量）')
    ap.add_argument('--outroot', default=None, help='输出根目录（默认用内置常量）')
    a = ap.parse_args()
    global PART, OUTROOT
    if a.part: PART = a.part
    if a.outroot: OUTROOT = a.outroot

    det = open(PART, 'rb').read()
    print('partition %d bytes (0x%X)' % (len(det), len(det)))
    mods = enumerate_modules(det)

    ok_pages = bad_pages = 0
    declared = decoded = 0
    manifest = []
    t0 = time.time()
    n = 0

    for m in mods:
        n += 1
        mdir = os.path.join(OUTROOT, 'imgfs', m['name'])
        tot_dec = 0
        tot_dec_expect = 0
        line = {'module': m['name'], 'record_off': '0x%X' % m['rec'],
                'sections': len(m['sections'])}
        parts = []
        for sec in m['sections']:
            declared += sec['len']
            if sec['pages'] is None:
                bad_pages += 0
                line['%s_state' % sec['name']] = 'no-page-table:' + (sec['why'] or '?')
                tot_dec_expect += sec['len']
                continue
            out = bytearray()
            g = b = 0
            for (c, u, s) in sec['pages']:
                pg, used, err = xpr_decode(det[s:], u)
                if len(pg) == u and err is None:
                    g += 1
                else:
                    b += 1
                out += pg
            ok_pages += g
            bad_pages += b
            decoded += len(out)
            tot_dec += len(out)
            tot_dec_expect += sec['len']
            arm = arm_density(bytes(out))
            pr = printable(bytes(out))
            line['%s_state' % sec['name']] = 'ok %d/%d pages arm=%.2f print=%.2f' % (
                g, len(sec['pages']), arm, pr)
            parts.append((sec['name'], bytes(out)))
            if not a.dry:
                os.makedirs(mdir, exist_ok=True)
                with open(os.path.join(mdir, sec['name'] + '.bin'), 'wb') as fh:
                    fh.write(bytes(out))
        line['decoded'] = tot_dec
        line['expect'] = tot_dec_expect
        manifest.append(line)
        cov = (100.0 * tot_dec / tot_dec_expect) if tot_dec_expect else 0
        print('[%2d/%d] %-26s secs=%2d  %8d/%8d bytes (%5.1f%%)'
              % (n, len(mods), m['name'], len(m['sections']), tot_dec, tot_dec_expect, cov))

    print('\n' + '=' * 70)
    print('modules %d   sections %d' % (len(mods), sum(len(m['sections']) for m in mods)))
    print('declared %d bytes   decoded %d bytes (%.1f%%)'
          % (declared, decoded, 100.0 * decoded / declared if declared else 0))
    print('pages ok=%d bad=%d   %.1fs' % (ok_pages, bad_pages, time.time() - t0))

    if not a.dry:
        os.makedirs(OUTROOT, exist_ok=True)
        with open(os.path.join(OUTROOT, 'manifest.json'), 'w', encoding='utf-8') as fh:
            json.dump({'partition_bytes': len(det), 'modules': manifest},
                      fh, indent=1, ensure_ascii=False)
        keys = ['module', 'record_off', 'sections', 'decoded', 'expect']
        with open(os.path.join(OUTROOT, 'manifest.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh)
            w.writerow(keys + ['S000', 'S001', 'S002', 'S003', 'S004', 'S005'])
            for l in manifest:
                w.writerow([l.get(k, '') for k in keys] +
                           [l.get('S%03d_state' % i, '') for i in range(6)])
        print('-> %s\\manifest.csv / manifest.json' % OUTROOT)


if __name__ == '__main__':
    main()
