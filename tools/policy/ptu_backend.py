# -*- coding: utf-8 -*-
"""PTU 替代接口（本地策略服务）——福特已停用端点的替身。

背景（已在 75 号文实测确认）：
    福特 https://policies.telematics.ford.com/api/policies
    对**任何通过 schema 校验的请求**都返回 500，只有非法字符才 400。
    即服务功能已死，但网关和校验层还在。

本服务实现车机期望的契约：
    请求: POST /api/policies   Content-Type: application/json
          body = {"data": ["<car_request_b64>"]}
    应答: 200 application/json
          body = {"data": ["<policy_response_b64>"]}

车机侧的 SynthP 报文结构（76 号文实测，E1BT/EV6T 均适用）：
    [0x00] 1F 07                  魔数
    [0x02] 变                         未知（疑似校验/会话字节）
    [0x03..0x06] BE32 长度            = 密文长度（9459 总长时是 9403）
    [0x07] 37                        保留
    [0x08..0x0E] "V420478"           模块/部件标识（运行时取得，固件里搜不到）
    [0x0F..0x11] 00 00 00            保留
    [0x12] 单调递增                   SyncP message id
    [0x13..0x17] 00×5                保留
    [0x18..] 密文                     长度 = 头部长度字段
    尾部 32 字节                     疑似 HMAC-SHA256

⚠ 现状：报文是 AES-CCM 加密 + 认证的（libtomcrypt，见 77/81 号文），
   密钥未知。所以本服务**目前只能**：
     - 完整解析并归档车机请求
     - 原样回放一份已知有效的响应（若有）
     - 在未配置响应时明确返回"密钥未就绪"，而不是假装成功
   拿到密钥后，只需实现 `crypto_backend` 两个函数即可闭环。

用法：
    python ptu_backend.py --self-test <已抓到的 car_req_*.b64.txt>
        离线自检：解析请求、打印头部字段，不联网
    python ptu_backend.py --port 8080 [--reply reply.b64.txt]
        起服务，供手机 App 或车机（经 App）访问
"""

import argparse
import base64
import json
import os
import struct
import sys
import time

# ────────────────────────────── 报文解析 ──────────────────────────────
MAGIC = b"\x1f\x07"
HDR_LEN = 24
TAIL_LEN = 32
MODULE_ID_DEFAULT = "V420478"


class SyncPRequest:
    """把车机的 SyncP 请求拆成字段。"""

    def __init__(self, raw: bytes):
        self.raw = raw
        self.size = len(raw)
        self.magic_ok = raw[:2] == MAGIC
        self.magic = raw[:2].hex()
        self.byte2 = raw[2] if self.size > 2 else None
        # 长度字段（BE32）——76 号文已用 7 帧验证：总长 = 24 + 密文长度 + 32
        self.declared_len = int.from_bytes(raw[3:7], "big") if self.size >= 7 else None
        self.reserved07 = raw[7] if self.size >= 8 else None
        # 模块标识：0x08 起 7 字节 ASCII
        self.module_id = (
            raw[8:15].decode("latin-1", "replace") if self.size >= 15 else None
        )
        self.msg_id = raw[0x12] if self.size > 0x12 else None
        # 密文与尾部
        self.cipher = raw[HDR_LEN:self.size - TAIL_LEN] if self.size > HDR_LEN + TAIL_LEN else b""
        self.tail = raw[-TAIL_LEN:] if self.size > TAIL_LEN else b""
        self.consistent = (
            self.declared_len is not None
            and self.declared_len == len(self.cipher)
        )

    def describe(self) -> str:
        return (
            "SyncP 请求: %d 字节\n"
            "   magic          = %s (ok=%s)\n"
            "   [0x02]         = %s\n"
            "   声明长度        = %s (实际密文 %d, 一致=%s)\n"
            "   [0x07]         = %s\n"
            "   模块标识        = %r\n"
            "   msg id [0x12]  = %s\n"
            "   尾部 32 字节    = %s…\n"
            "   密文熵级抽样    = %s"
            % (
                self.size,
                self.magic,
                self.magic_ok,
                ("0x%02X" % self.byte2) if self.byte2 is not None else "-",
                self.declared_len,
                len(self.cipher),
                self.consistent,
                ("0x%02X" % self.reserved07) if self.reserved07 is not None else "-",
                self.module_id,
                self.msg_id,
                self.tail[:8].hex(),
                self.cipher[:16].hex(),
            )
        )


# ────────────────────────────── 加密后端 ──────────────────────────────
class CryptoBackend:
    """待实现：AES-CCM（libtomcrypt 风格）。

    参数集来自 77 号文的断言字符串：
        taglen / tag / ct / pt / header / nonce  +  skey / keysize
    其中 header 很可能就是那 24 字节明文头（CCM 的 AAD）。

    拿到密钥后实现这两个方法即可闭环：
        decrypt(header_bytes, cipher_bytes, tail_bytes) -> plaintext_bytes
        encrypt(header_bytes, plaintext_bytes) -> (cipher_bytes, tail_bytes)
    """

    def __init__(self, key: bytes = None):
        self.key = key

    @property
    def ready(self) -> bool:
        return bool(self.key)

    def note(self) -> str:
        if self.ready:
            return "密钥已配置（%d 字节）" % len(self.key)
        return (
            "密钥未配置 —— 无法解密请求/无法生成车机认可的策略表。\n"
            "  这不是本服务的缺陷，而是 77 号文记录的现状：\n"
            "  SyncP 报文用 AES-CCM 加密并带 32 字节 MAC，密钥在车机侧。\n"
            "  替代路线见 82 号文 §4（DataPool / consent / 预载表）。"
        )


# ────────────────────────────── HTTP 服务 ──────────────────────────────
def build_response_payload(reply_b64: str) -> str:
    return json.dumps({"data": [reply_b64]})


def serve(port: int, reply_path: str, capture_dir: str, force_reply: bool = False):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    reply_b64 = None
    if reply_path and os.path.isfile(reply_path):
        reply_b64 = open(reply_path, "r").read().strip()
    crypto = CryptoBackend()
    os.makedirs(capture_dir, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        server_version = "PtuBackend/0.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

        def do_GET(self):
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.end_headers()

        def do_POST(self):
            if not self.path.startswith("/api/policies"):
                self.send_response(404)
                self.end_headers()
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(n).decode("utf-8", "replace")
                obj = json.loads(body)
                arr = obj.get("data")
                if not isinstance(arr, list) or not arr:
                    raise ValueError("data 必须是非空数组")
                b64 = arr[0]
                raw = base64.b64decode(b64, validate=True)
            except Exception as e:
                self.send_response(400)
                self.end_headers()
                self.log_message("请求非法: %s", e)
                return

            req = SyncPRequest(raw)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            open(os.path.join(capture_dir, "req_%s.b64.txt" % stamp), "w").write(b64)
            open(os.path.join(capture_dir, "req_%s.bin" % stamp), "wb").write(raw)
            print(req.describe(), flush=True)

            if not crypto.ready and not force_reply:
                # 明确拒绝，而不是给一个车机可能崩溃的半成品
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"crypto key not configured"}')
                self.log_message("已归档请求，但密钥未就绪：%s", crypto.note().splitlines()[0])
                return

            if reply_b64 is None:
                self.send_response(503)
                self.end_headers()
                self.wfile.write(b'{"error":"no reply payload"}')
                return

            payload = build_response_payload(reply_b64)
            data = payload.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.log_message("已回包 %d 字节 b64", len(reply_b64))

    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("PTU 替代服务已启动  http://0.0.0.0:%d/api/policies" % port, flush=True)
    print("  捕获目录: %s" % capture_dir, flush=True)
    print("  %s" % crypto.note(), flush=True)
    srv.serve_forever()


# ────────────────────────────── 自检 ──────────────────────────────
def self_test(path: str) -> int:
    b64 = open(path, "r").read().strip()
    raw = base64.b64decode(b64)
    req = SyncPRequest(raw)
    print("=== 离线自检：%s ===" % os.path.basename(path))
    print(req.describe())
    ok = True
    if not req.magic_ok:
        print("  ✗ 魔数不是 1F 07")
        ok = False
    if not req.consistent:
        print("  ✗ 长度字段与实际密文长度不一致")
        ok = False
    if req.module_id and req.module_id.strip("\x00") and not req.module_id.isascii():
        print("  ✗ 模块标识不可打印")
        ok = False
    print("\n  解析结论: %s" % ("通过" if ok else "不通过"))
    print("  尾部 32 字节全长: %s" % req.tail.hex())
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", metavar="B64_FILE")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--reply", default=os.path.join(os.path.dirname(__file__), "reply.b64.txt"))
    ap.add_argument("--captures", default=os.path.join(os.path.dirname(__file__), "captures"))
    ap.add_argument("--force-reply", action="store_true",
                    help="测试用：跳过密钥检查，直接回 reply.b64.txt（用于验证 HTTP 契约/信封层实验）")
    a = ap.parse_args()
    if a.self_test:
        return self_test(a.self_test)
    if a.force_reply:
        print("⚠ --force-reply 已启用：跳过密钥检查，回包内容未经过车机认可的加密。", flush=True)
        print("  车机大概率在解密/认证阶段静默丢弃；本开关只用于验证 HTTP 契约与信封层行为。", flush=True)
    serve(a.port, a.reply, a.captures, a.force_reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
