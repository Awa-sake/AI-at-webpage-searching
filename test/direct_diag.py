#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断「直连模式」失败原因：抓扩展 service worker 的真实网络请求。

做法：
  1. 从 relay/config.json 读 base / model / key（不打印 key）
  2. 用 options 页写入 storage: mode=direct + 直连 key
  3. 挂到 service worker 的 Network 域，记录 requestWillBeSent / responseReceived / loadingFailed
  4. 触发一次提问，打印面板错误文本与网络事件

用法: python test/direct_diag.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js, pick, targets  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def new_tab(url):
    req = urllib.request.Request("http://127.0.0.1:9333/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    cfg = json.load(open(os.path.join(ROOT, "relay", "config.json"), encoding="utf-8-sig"))
    base = cfg["upstream_base_url"].rstrip("/")
    model = cfg["model"]
    key = cfg["api_key"]
    print(f"目标: {base}  模型: {model}  key 长度: {len(key)}")

    # 1) options 页：写配置
    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")

    print("写入 storage …")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{
          mode: 'direct',
          directBase: {json.dumps(base)},
          directModel: {json.dumps(model)},
          autoOpen: true,
          cache: false
        }});
        const r = await chrome.runtime.sendMessage({{type:'AF_SET_DIRECT_KEY', key: {json.dumps(key)}}});
        const st = await chrome.runtime.sendMessage({{type:'AF_DIRECT_KEY_STATE'}});
        return JSON.stringify({{saved: r, state: st}});
      }})()
    """, await_promise=True)

    # 2) 挂到 service worker 抓网络
    sw = None
    for t in targets():
        if t.get("type") == "service_worker" and "/src/background.js" in (t.get("url") or ""):
            sw = t
            break
    if not sw:
        print("!! 没找到 service worker 目标")
        return 1
    ws_sw = WS(sw["webSocketDebuggerUrl"])
    ws_sw.call("Runtime.enable")
    ws_sw.call("Network.enable")

    # 3) 打开测试页并提问
    page = new_tab("http://127.0.0.1:8899/test-page.html")
    time.sleep(2.2)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    eval_js(ws, HOST + ".getElementById('btnPage').click()")

    # 4) 收集 25 秒内的网络事件
    events = []
    t0 = time.time()
    ws_sw.send({"id": 9001, "method": "Network.enable", "params": {}})
    while time.time() - t0 < 25:
        try:
            msg = ws_sw.recv()
        except Exception:
            break
        m = msg.get("method")
        if m == "Network.requestWillBeSent":
            p = msg["params"]
            req = p["request"]
            if "chat/completions" in req["url"] or "tongji" in req["url"] or "127.0.0.1" in req["url"]:
                auth = "有" if any(k.lower() == "authorization" for k in req.get("headers", {})) else "无"
                events.append(("REQ", req["method"], req["url"], f"Authorization={auth}"))
        elif m == "Network.responseReceived":
            p = msg["params"]
            if "tongji" in p["response"]["url"] or "chat/completions" in p["response"]["url"]:
                events.append(("RESP", p["response"]["status"], p["response"]["url"], p["response"].get("mimeType")))
        elif m == "Network.loadingFailed":
            p = msg["params"]
            events.append(("FAIL", p.get("errorText"), p.get("blockedReason") or "", p.get("corsErrorStatus") or ""))

    print("\n=== service worker 网络事件 ===")
    if not events:
        print("（没有任何请求发出去）")
    for e in events:
        print("  ", " | ".join(str(x) for x in e))

    # 5) 面板上的错误文本
    time.sleep(1)
    out = eval_js(ws, HOST + ".querySelector('#afanswer') ? " + HOST + ".querySelector('#afanswer').innerText : " + HOST + ".innerText")
    print("\n=== 面板显示 ===")
    print((out or "(空)")[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
