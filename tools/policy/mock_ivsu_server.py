# -*- coding: utf-8 -*-
"""本地 mock 服务 —— 用来抓车机通过 OnEncodedSyncPData 交给手机的真实报文。

为什么用它：
  SYNC 1 车机不联网。它把「策略表交换请求」打包成 SyncP 包，连同 URL 和超时
  一起交给手机，由手机去 POST。所以只要把那个 URL 指到我们自己这里，
  就能完整看到车机到底发了什么 —— 这是我们现在唯一缺的情报。

用法：
  python mock_ivsu_server.py                 # 默认监听 0.0.0.0:8080
  python mock_ivsu_server.py --port 9000

  App 侧让 OnEncodedSyncPData 把 payload POST 到：
      http://<你电脑的局域网IP>:8080/api/getsoftwareupdates

  Windows 查 IP:  ipconfig | findstr IPv4
  防火墙要放行该端口（或第一次弹窗时允许）。

产物：
  capture\req_<时间戳>_<序号>.json   每个请求的完整记录
       method / path / headers / body_raw / body_text /
       body_base64_decoded / note
  capture\all.log                    人眼可读的流水

返回内容：
  默认返回 capture_ok 响应；如果你把 ptu\ptu_max.b64.txt 放在同级目录，
  会自动改成回灌 ptu_max（用于测试「车机接受我们自己的策略表」）。
"""
import argparse
import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CAP = os.path.join(HERE, 'capture')
os.makedirs(CAP, exist_ok=True)
LOCK = threading.Lock()
SEQ = [0]
LOG = os.path.join(CAP, 'all.log')


def log(msg):
    line = '[%s] %s' % (time.strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    with LOCK:
        with open(LOG, 'a', encoding='utf-8') as g:
            g.write(line + '\n')


def maybe_ptu():
    """如果存在 ptu_max.b64.txt，就返回它（测试回灌我们自己的策略表）。"""
    for p in (os.path.join(HERE, 'ptu', 'ptu_max.b64.txt'),
              os.path.join(HERE, 'ptu_max.b64.txt')):
        if os.path.exists(p):
            return open(p, encoding='utf-8').read().strip(), p
    return None, None


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _handle(self, method):
        with LOCK:
            SEQ[0] += 1
            seq = SEQ[0]
        ts = time.strftime('%Y%m%d_%H%M%S')
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else b''

        rec = {
            'seq': seq,
            'time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'method': method,
            'path': self.path,
            'client': self.client_address[0],
            'headers': dict(self.headers.items()),
            'body_len': len(body),
            'body_text': None,
            'body_base64_decoded': None,
        }
        try:
            rec['body_text'] = body.decode('utf-8')
        except UnicodeDecodeError:
            try:
                rec['body_text'] = body.decode('latin-1')
            except Exception:
                pass
        # 车机的 payload 很可能是 base64，试着解一层
        try:
            txt = (rec['body_text'] or '').strip()
            if txt and len(txt) % 4 == 0:
                dec = base64.b64decode(txt, validate=True)
                rec['body_base64_decoded'] = dec.decode('utf-8', 'replace')[:200000]
        except Exception:
            pass

        fn = os.path.join(CAP, 'req_%s_%03d.json' % (ts, seq))
        with open(fn, 'w', encoding='utf-8') as g:
            json.dump(rec, g, indent=1, ensure_ascii=False)

        log('#' * 60)
        log('%s %s  from %s  (%d bytes)' % (method, self.path, rec['client'], len(body)))
        for k in ('User-Agent', 'Content-Type', 'Content-Length', 'Accept'):
            if k in self.headers:
                log('   %-14s %s' % (k, self.headers[k]))
        if rec['body_base64_decoded']:
            log('   body(base64 -> text):')
            log(rec['body_base64_decoded'][:4000])
        elif rec['body_text']:
            log('   body:')
            log(rec['body_text'][:4000])
        else:
            log('   body: <empty>')
        log('   -> saved %s' % os.path.basename(fn))

        ptu, src = maybe_ptu()
        if ptu:
            payload = ptu.encode()
            log('   [reply] 回灌 %s (%d bytes base64)' % (src, len(ptu)))
        else:
            payload = json.dumps({
                'status': 'ok',
                'note': 'mock capture server',
                'seq': seq,
            }, indent=1).encode()
            log('   [reply] 默认应答（把 ptu/ptu_max.b64.txt 放进来可改成回灌策略表）')

        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self._handle('GET')

    def do_POST(self):
        self._handle('POST')

    def do_PUT(self):
        self._handle('PUT')

    def log_message(self, *a):
        pass          # 关掉默认的 stderr 刷屏


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8080)
    ap.add_argument('--host', default='0.0.0.0')
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print('=' * 64)
    print(' mock capture server  listening on  %s:%d' % (a.host, a.port))
    print(' 让 App 把 OnEncodedSyncPData 里的 payload POST 到：')
    print('   http://<本机局域网IP>:%d/api/getsoftwareupdates' % a.port)
    print(' 抓包结果写到: %s' % CAP)
    print('=' * 64)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nbye')


if __name__ == '__main__':
    main()
