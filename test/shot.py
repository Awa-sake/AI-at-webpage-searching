#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截取悬浮窗实际渲染效果（headless Edge + CDP）。"""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import CDP, PAGE_URL, WS, eval_js, pick, targets  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.png")


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})

    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(1.2)
    eval_js(ws, "chrome.storage.sync.set({autoOpen:true}).then(()=>1)", await_promise=True)

    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.0)
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    time.sleep(2.2)

    shot = ws.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("saved", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
