#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成商店用的「专家模式」截图（1280×800）。

前置：http.server 8899（test/ 目录）、带扩展的 headless Edge + CDP 9333。
用法: python tools/shot-expert.py <ext_id>
"""
import base64
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "test"))
from e2e_check import WS, eval_js  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
OUT = os.path.join(ROOT, "store", "screenshots", "panel-expert.png")


def new_tab(url):
    req = urllib.request.Request("http://127.0.0.1:9333/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")

    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({expertMode:true, cache:false, mode:'direct',
          directBase:'http://127.0.0.1:8898/v1', directModel:'deepseek-chat',
          autoOpen:true});
        await chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:'sk-mock-shot'});
        await chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'});
        return 1;
      })()
    """, await_promise=True)

    page = new_tab("http://127.0.0.1:8899/math-page.html")
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    ws.call("Emulation.setEmulatedMedia",
            {"features": [{"name": "prefers-color-scheme", "value": "light"}]})
    ws.call("Page.navigate", {"url": "http://127.0.0.1:8899/math-page.html"})
    time.sleep(2.2)
    eval_js(ws, HOST + ".getElementById('wrap').style.cssText="
                "'left:826px;top:48px;right:auto;width:430px;height:700px'")
    eval_js(ws, HOST + ".getElementById('btnPage').click()")

    for _ in range(300):
        time.sleep(0.5)
        ans = eval_js(ws, "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        status = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
        if "完成" in status and len(ans) > 400:
            break
    print(f"答案 {len(ans)} 字")
    time.sleep(0.8)
    data = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)["data"]
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(data))
    print("saved", os.path.relpath(OUT, ROOT), os.path.getsize(OUT), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
