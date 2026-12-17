# -*- coding: utf-8 -*-
"""最终提取 AppLinkCoreApp：
1. 解 EV6T-AL（imgfs_EV6T_AL_cross.bin）用窗口修复+跨section+大缓冲，标记坏页
2. 解 E1BT-AL（imgfs_AL.bin）同样修复，对比 4 个坏页能否补
3. 生成最终 exe（S000+S001+S002 拼接）
"""
import struct, os, sys

sys.path.insert(0, r'D:\DSH\SyncFirmware\analysis')
from l2_xpr_file import xpr_decode

MOD_MARK = b'\x40\x00\x00\x00\xfb\xfe\xff\xff'
SEC_MARK = b'\xfd\xf6\xff\xff'
OUT = r'D:\DSH\SyncFirmware\analysis\AppLinkCoreApp_final.exe'

def wstr(b):
    o = []
    for i in range(0, len(b) - 1, 2):
        c = b[i] | (b[i + 1] << 8)
        if c == 0: break
        o.append(chr(c) if 32 <= c < 127 else '?')
    return ''.join(o)

def find_module(det):
    p = 0
    while True:
        i = det.find(MOD_MARK, p)
        if i < 0: return -1
        p = i + 1
        if 'AppLinkCoreApp' in wstr(det[i + 8:i + 0x38]):
            return i

def parse_sections(det, mi):
    s = mi + 0x38
    sections = []
    while s + 0x34 <= len(det) and det[s:s + 4] == SEC_MARK:
        sn = wstr(det[s + 0x10:s + 0x18])
        ln = struct.unpack_from('<I', det, s + 0x18)[0]
        do = struct.unpack_from('<I', det, s + 0x1C)[0]
        if not (0 < do < len(det)):
            break
        ent = []
        for k in range(4096):
            pp = do + k * 8
            if pp + 8 > len(det): break
            c, u, ss = struct.unpack_from('<HHI', det, pp)
            if c == 0 and u == 0 and ss == 0: break
            if not (0 < u <= 0x4000) or not (0 < ss < len(det) - 4) or c > 0x4000: break
            ent.append((c, u, ss))
        sections.append((sn, ent))
        s += 0x34
    return sections

def decode_sections(det, sections):
    """返回 (data_bytes, bad_pages)。跨 section 窗口 + c+256 缓冲 + 假成功检测。"""
    window = b''
    out = bytearray()
    bad = []
    for sn, ent in sections:
        for idx, (c, u, ss) in enumerate(ent):
            if c == u:
                data = det[ss:ss + u]
                ok = True
            else:
                raw = det[ss:ss + c]
                ff_ratio = raw.count(0xFF) / max(1, len(raw))
                pg, used, err = xpr_decode(det[ss:ss + c + 256], u, window)
                if len(pg) == u and err is None and ff_ratio < 0.95:
                    data = pg
                    ok = True
                else:
                    # 失败或空洞假成功
                    data = b'\x00' * u
                    ok = False
                    bad.append((sn, idx, c, u, ss, err, used, ff_ratio))
            out += data
            window = (window + data)[-8192:]
    return bytes(out), bad

# EV6T-AL
det_al = open(r'D:\DSH\SyncFirmware\analysis\imgfs_EV6T_AL_cross.bin', 'rb').read()
mi = find_module(det_al)
sec_al = parse_sections(det_al, mi)
data_al, bad_al = decode_sections(det_al, sec_al)
print('EV6T-AL AppLinkCoreApp: 总 %d 字节, 坏页 %d' % (len(data_al), len(bad_al)))
for b in bad_al:
    print('  坏页 %s 页%d c=%d u=%d 扇区%d err=%s used=%d FF%.0f%%'
          % (b[0], b[1], b[2], b[3], b[4] // 0x800, b[5], b[6], b[7] * 100))

# E1BT-AL
det_e1 = open(r'D:\DSH\SyncFirmware\analysis\imgfs_AL.bin', 'rb').read()
mi2 = find_module(det_e1)
print('\nE1BT-AL 模块定位: mi=%s (AL=%s)' % (hex(mi2) if mi2 >= 0 else 'N/A', hex(mi)))
if mi2 >= 0:
    sec_e1 = parse_sections(det_e1, mi2)
    data_e1, bad_e1 = decode_sections(det_e1, sec_e1)
    print('E1BT-AL AppLinkCoreApp: 总 %d 字节, 坏页 %d' % (len(data_e1), len(bad_e1)))
    for b in bad_e1:
        print('  坏页 %s 页%d c=%d u=%d 扇区%d err=%s used=%d FF%.0f%%'
              % (b[0], b[1], b[2], b[3], b[4] // 0x800, b[5], b[6], b[7] * 100))
    # 对比坏页：E1BT-AL 对应页能否补 EV6T-AL
    print('\n补页对比（EV6T-AL 坏页 -> E1BT-AL 对应页）:')
    sec_map_al = {sn: ent for sn, ent in sec_al}
    sec_map_e1 = {sn: ent for sn, ent in sec_e1}
    for sn, idx, c, u, ss, err, used, ff in bad_al:
        if sn in sec_map_e1 and idx < len(sec_map_e1[sn]):
            c2, u2, ss2 = sec_map_e1[sn][idx]
            raw2 = det_e1[ss2:ss2 + c2]
            ff2 = raw2.count(0xFF) / max(1, len(raw2)) if c2 != u2 else 0
            window2 = b''
            # 需要正确 window，这里简化：直接从 E1BT-AL 完整解码对应页
            if c2 == u2:
                ok2 = True
            else:
                # 用 E1BT-AL 已解码的 data_e1 重建 window 太复杂，先看 FF 比例
                ok2 = ff2 < 0.5
            print('  %s 页%d: E1BT-AL c=%d FF%.0f%% %s'
                  % (sn, idx, c2, ff2 * 100, '可补' if ok2 else '也是空洞/损坏'))

open(OUT, 'wb').write(data_al)
print('\n已写 %s (%d 字节)' % (OUT, len(data_al)))
