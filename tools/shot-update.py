#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截一张「发现新版本」提示条（1280×800），用于文档/商店。

用法: python tools/shot-update.py <ext_id>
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
OUT = os.path.join(ROOT, "store", "screenshots", "panel-update.png")
PAGE = "http://127.0.0.1:8899/test-page.html"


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
        await chrome.storage.sync.set({
          updateUrl:'http://127.0.0.1:8899/update-newer.json',
          autoCheckUpdate:true, skippedVersion:'', autoOpen:true,
          mode:'direct', directBase:'http://127.0.0.1:8898/v1',
          directModel:'deepseek-chat', cache:false, expertMode:false
        });
        await chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:'sk-mock-screenshot'});
        await chrome.storage.local.remove('af_update_checked_at');
        return 1;
      })()
    """, await_promise=True)

    page = new_tab(PAGE)
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    ws.call("Emulation.setEmulatedMedia",
            {"features": [{"name": "prefers-color-scheme", "value": "light"}]})
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    eval_js(ws, HOST + ".getElementById('wrap').style.cssText="
                "'left:826px;top:72px;right:auto;width:430px;height:520px'")
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    for _ in range(40):
        time.sleep(0.5)
        if eval_js(ws, "!" + HOST + ".getElementById('afupdate').hidden"):
            break
    time.sleep(0.6)
    data = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)["data"]
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(data))
    print("saved", os.path.relpath(OUT, ROOT), os.path.getsize(OUT), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
