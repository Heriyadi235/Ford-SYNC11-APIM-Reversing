# -*- coding: utf-8 -*-
"""带 XPR 滑动窗口(8192 字节)修复的完整资源提取器。

根因：XPR 是页链式压缩，dist 最大 8193（16 位 token >>3 +1），滑动窗口 8192 字节
（前 2 页）。旧 extract_all.py 每页独立解压不传 window，跨页引用 → err=dist → 174 坏页。
本脚本按页链式解压，每页传 window=(前 2 页解压结果)，坏页从 174 降到 4。
"""
import struct, os, re, sys, json

sys.path.insert(0, r'D:\DSH\SyncFirmware\analysis')
from l2_xpr_file import xpr_decode

PART = r'D:\DSH\SyncFirmware\analysis\imgfs_EV6T_AL_cross.bin'
OUTROOT = r'D:\DSH\SyncFirmware\unpacked\05-ev6t-cross'
WINSZ = 8192

det = open(PART, 'rb').read()
MOD_MARK = b'\x40\x00\x00\x00\xfb\xfe\xff\xff'
SEC_MARK = b'\xfd\xf6\xff\xff'

def wstr(b):
    o = []
    for i in range(0, len(b) - 1, 2):
        c = b[i] | (b[i + 1] << 8)
        if c == 0: break
        o.append(chr(c) if 32 <= c < 127 else '?')
    return ''.join(o)

def decode_section(det, do, limit):
    """读页描述符表并按页链式(XPR 滑动窗口)解码。返回 (bytes, pages_ok, pages_bad)。"""
    ent = []
    for k in range(4096):
        p = do + k * 8
        if p + 8 > len(det):
            break
        c, u, s = struct.unpack_from('<HHI', det, p)
        if c == 0 and u == 0 and s == 0:
            break
        if not (0 < u <= 0x4000) or not (0 < s < len(det) - 4) or c > 0x4000:
            return None, 0, 0
        ent.append((c, u, s))
    if not ent:
        return None, 0, 0
    out = bytearray(); g = b = 0
    window = b''
    for c, u, s in ent:
        if c == u:
            data = det[s:s + u]; g += 1
        else:
            pg, used, err = xpr_decode(det[s:s + c + 64], u, window)
            if len(pg) == u and err is None:
                data = pg; g += 1
            else:
                data = b'\x00' * u; b += 1
        out += data
        window = (window + data)[-WINSZ:]
    return bytes(out), g, b

manifest = []
def safe(name):
    return re.sub(r'[^A-Za-z0-9_.\-]', '_', name)
def emit(name, kind, sections, data_bytes, ok_pages, bad_pages, note):
    d = os.path.join(OUTROOT, safe(name))
    os.makedirs(d, exist_ok=True)
    if kind == 'module':
        for sn, secdata in sections:
            open(os.path.join(d, sn + '.bin'), 'wb').write(secdata or b'')
    else:
        open(os.path.join(d, safe(name)), 'wb').write(data_bytes or b'')
    manifest.append({'name': name, 'kind': kind, 'bytes': len(data_bytes or b''),
                     'sections': [s[0] for s in sections], 'pages_ok': ok_pages,
                     'pages_bad': bad_pages, 'note': note})

entries = []
p = 0
while True:
    i = det.find(MOD_MARK, p)
    if i < 0: break
    p = i + 1
    name = wstr(det[i + 8:i + 0x38])
    entries.append((i, name))

nmod = nfile = 0
for off, name in entries:
    if not re.match(r'^[A-Za-z0-9_.\-]+\.(dll|exe)$', name):
        magic = struct.unpack_from('<I', det, off + 0x38)[0]
        size = struct.unpack_from('<I', det, off + 0x50)[0]
        pgtab = struct.unpack_from('<I', det, off + 0x64)[0]
        if magic != 0xFFFFF6FE or not (0 < size < 0x1000000) or not (0 < pgtab < len(det)):
            emit(name, 'file', [], None, 0, 0, 'bad-record'); nfile += 1; continue
        data, g, b = decode_section(det, pgtab, size)
        if data is None:
            emit(name, 'file', [], None, 0, 0, 'no-page-table')
        else:
            emit(name, 'file', [], data, g, b, 'ok' if b == 0 else 'partial')
        nfile += 1; continue
    sections = []
    s = off + 0x38
    while s + 0x34 <= len(det) and det[s:s + 4] == SEC_MARK:
        sn = wstr(det[s + 0x10:s + 0x18])
        ln = struct.unpack_from('<I', det, s + 0x18)[0]
        do = struct.unpack_from('<I', det, s + 0x1C)[0]
        if not re.match(r'^S\d{3}$', sn) or not (0 < ln <= 0x1000000):
            break
        secdata, g, b = (None, 0, 0) if not (0 < do < len(det)) else decode_section(det, do, ln)
        sections.append((sn, secdata, ln, g, b))
        s += 0x34
    tot = sum((len(sd) if sd else 0) for _, sd, _, _, _ in sections)
    ok = sum(g for _, _, _, g, _ in sections)
    bad = sum(b for _, _, _, _, b in sections)
    note = 'ok' if all(sd is not None for _, sd, _, _, _ in sections) and bad == 0 else 'partial/missing'
    emit(name, 'module', [(sn, sd) for sn, sd, _, _, _ in sections], None, ok, bad, note)
    nmod += 1

with open(os.path.join(OUTROOT, 'manifest.json'), 'w', encoding='utf-8') as f:
    json.dump(manifest, f, indent=1, ensure_ascii=False)

print('modules=%d files=%d' % (nmod, nfile))
total_bytes = sum(m['bytes'] for m in manifest)
print('total extracted bytes = %d (%.1f MB)' % (total_bytes, total_bytes / 1048576.0))
print('->', OUTROOT)
for m in manifest:
    if m['kind'] == 'module':
        print('  %-28s %8d B  pages %d/%d  %s'
              % (m['name'], m['bytes'], m['pages_ok'], m['pages_ok'] + m['pages_bad'], m['note']))
