#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在"旧版"实例上真问一道数学题，确认答案末尾会出现「公式没有渲染」兜底提示，并截图。"""
import base64
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
PORT = 9334
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel-stale.png")


def new_tab(url):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    page = new_tab("http://127.0.0.1:8899/math-page.html")
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    ws.call("Page.navigate", {"url": "http://127.0.0.1:8899/math-page.html"})
    time.sleep(2.2)

    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    ans = ""
    for _ in range(150):
        time.sleep(0.5)
        ans = eval_js(ws, "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        if "公式没有渲染" in ans:
            break
    print("答案含兜底提示:", "公式没有渲染" in ans)
    print("片段:", ans[-160:].replace("\n", " | "))

    data = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)["data"]
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(data))
    print("screenshot:", OUT)
    return 0 if "公式没有渲染" in ans else 1


if __name__ == "__main__":
    sys.exit(main())
