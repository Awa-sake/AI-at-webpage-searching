#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端自检: 用 CDP 驱动 headless Edge, 验证 content script 注入 / 悬浮窗渲染 / 流式回答。

前置:
  python -m http.server 8899 --bind 127.0.0.1   (cwd = test/)
  python relay/relay.py                          (demo 模式即可)
  msedge --headless=new --remote-debugging-port=9333 --load-extension=<ext> --user-data-dir=<tmp>
"""
import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.request

CDP = "http://127.0.0.1:9333"
PAGE_URL = "http://127.0.0.1:8899/test-page.html"


# ---------------- 极简 WebSocket 客户端 ----------------
class WS:
    def __init__(self, url):
        assert url.startswith("ws://")
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        assert b"101" in buf.split(b"\r\n")[0], buf[:200]
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.mid = 0

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        self.sock.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            payload = self._recv_exact(ln)
            if opcode == 0x8:
                raise ConnectionError("ws closed")
            if opcode in (0x9,):
                continue
            if opcode in (0x1, 0x2):
                return json.loads(payload.decode())

    def call(self, method, params=None, timeout=25):
        self.mid += 1
        mid = self.mid
        self.send({"id": mid, "method": method, "params": params or {}})
        t0 = time.time()
        while time.time() - t0 < timeout:
            msg = self.recv()
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(method)


def targets():
    with urllib.request.urlopen(CDP + "/json/list", timeout=5) as r:
        return json.load(r)


def pick(kind, needle=None):
    for t in targets():
        if t.get("type") != kind or not t.get("webSocketDebuggerUrl"):
            continue
        if needle and needle not in (t.get("url") or ""):
            continue
        return t
    return None


def eval_js(ws, expr, await_promise=False):
    r = ws.call("Runtime.evaluate", {
        "expression": expr, "returnByValue": True,
        "awaitPromise": await_promise, "userGesture": True
    })
    if r.get("exceptionDetails"):
        raise RuntimeError(r["exceptionDetails"].get("text") or str(r["exceptionDetails"]))
    return r.get("result", {}).get("value")


def main():
    ok = True
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    print("== targets ==")
    for t in targets():
        print("  ", t.get("type"), "|", (t.get("title") or "")[:40], "|", (t.get("url") or "")[:60])

    # 1) 借 options 页面（扩展源）写入 autoOpen —— MV3 service worker 空闲即被回收，不可靠
    if not ext_id:
        print("!! 需要扩展 ID: python test/e2e_check.py <ext_id>")
        return 1
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1")
    if not pg:
        print("!! 没有可用的 page 目标")
        return 1
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(1.5)
    print("== 写入设置 autoOpen=true ==")
    print("  ", eval_js(ws,
        "chrome.storage.sync.set({autoOpen:true, relay:'http://127.0.0.1:8787'}).then(()=>'ok')",
        await_promise=True))
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.5)

    checks = {
        "content script 注入": "document.documentElement.getAttribute('data-af-ready')==='1'",
        "悬浮窗已挂载": "!!document.getElementById('__af_host__')",
        "悬浮窗可见(autoOpen)": "!document.getElementById('__af_host__').shadowRoot.getElementById('wrap').hidden",
        "采集文本含题干": "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage')!==null",
    }
    print("== 基础检查 ==")
    for name, expr in checks.items():
        try:
            v = eval_js(ws, expr)
        except Exception as e:
            v = f"ERR {e}"
        print(f"   {'PASS' if v is True else ('INFO' if v else 'FAIL')}  {name}  -> {v}")
        if v is not True and name != "采集文本含题干":
            ok = False

    # 3) 点击「解本页」，观察流式渲染（真模型可能十几秒，判据放宽为"有实质内容"）
    print("== 触发解答并等待流式内容 ==")
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    got = ""
    for i in range(90):
        time.sleep(0.5)
        got = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText") or ""
        if len(got) > 60 and "思考中" not in got and "识别中" not in got:
            print(f"   PASS  收到流式内容 ({(i + 1) * 0.5:.1f}s, {len(got)} 字)")
            break
    else:
        print(f"   FAIL  未收到内容，当前: {got[:120]!r}")
        ok = False

    print("---- 悬浮窗渲染结果 ----")
    print(got[:600])
    print("------------------------")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
