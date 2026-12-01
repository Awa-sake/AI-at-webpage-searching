#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端验证「截屏解题」链路: 框选 → captureVisibleTab → 裁剪 → 多模态请求。

前置: relay 在跑, http.server 8899 在跑, headless Edge 带扩展 + CDP 在跑。
用法: python test/shot_e2e.py <ext_id>
"""
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel-image.png")


def drag(ws, x1, y1, x2, y2):
    ws.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x1, "y": y1,
                                         "button": "left", "clickCount": 1})
    for i in range(1, 9):
        ws.call("Input.dispatchMouseEvent", {
            "type": "mouseMoved",
            "x": x1 + (x2 - x1) * i / 8,
            "y": y1 + (y2 - y1) * i / 8,
            "button": "left"})
        time.sleep(0.03)
    ws.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x2, "y": y2,
                                         "button": "left", "clickCount": 1})


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})

    # 关掉 autoOpen，用按钮手动开，模拟真实使用
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(1.2)
    eval_js(ws, "chrome.storage.sync.set({autoOpen:true}).then(()=>1)", await_promise=True)

    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.0)
    print("注入:", eval_js(ws, "document.documentElement.getAttribute('data-af-ready')"))

    # 点「截屏解题」→ 覆盖层出现
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnShot').click()")
    time.sleep(0.4)
    has_layer = eval_js(ws, "!!document.getElementById('__af_host__').shadowRoot.querySelector('.shot')")
    print("框选覆盖层:", has_layer)

    # 框住题干+选项区域
    drag(ws, 40, 100, 560, 340)

    # 真模型首 token 可能要几秒，轮询到出答案
    out = ""
    for _ in range(60):
        time.sleep(0.5)
        out = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText") or ""
        if "答案" in out and len(out) > 40:
            break
    thumb = eval_js(ws, "!!document.getElementById('__af_host__').shadowRoot.querySelector('img.thumb')")
    src_len = eval_js(ws,
        "(document.getElementById('__af_host__').shadowRoot.querySelector('img.thumb')||{src:''}).src.length") or 0
    print("缩略图已插入:", thumb, " dataURL 长度:", src_len)
    print("回答片段:", out[:90].replace("\n", " | "))

    src = eval_js(ws,
        "(document.getElementById('__af_host__').shadowRoot.querySelector('img.thumb')||{src:''}).src") or ""
    if src.startswith("data:image"):
        raw = base64.b64decode(src.split(",", 1)[1])
        crop_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel-crop.jpg")
        with open(crop_path, "wb") as f:
            f.write(raw)
        print("裁剪图:", crop_path, len(raw), "bytes")

    shot = ws.call("Page.captureScreenshot", {"format": "png"})
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("screenshot:", OUT)

    ok = bool(thumb) and src_len > 2000 and ("答案" in out or "已收到图片" in out)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
