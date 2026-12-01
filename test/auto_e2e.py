#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置页截图 + 「一键解题」策略验证。用法: python test/auto_e2e.py <ext_id>"""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1000, "height": 1400, "deviceScaleFactor": 1, "mobile": False})

    # 配置页整页截图
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(2.2)
    shot = ws.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})
    p = os.path.join(HERE, "config-page.png")
    with open(p, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("配置页截图:", p, os.path.getsize(p), "bytes")

    # 一键解题：有选区 → 走选区
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.0)
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    time.sleep(0.2)

    eval_js(ws, """
      const p = document.querySelectorAll('main p')[0];
      const r = document.createRange(); r.selectNodeContents(p);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    """)
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnAuto').click()")
    got = ""
    for _ in range(40):
        time.sleep(0.4)
        got = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText") or ""
        if "答案" in got:
            break
    has_prompt = "仅解答选中内容" in got or "答案" in got
    print("一键解题(有选区) ->", "PASS" if has_prompt else "FAIL", "|", got[:50].replace("\n", " "))
    return 0 if has_prompt else 1


if __name__ == "__main__":
    sys.exit(main())
