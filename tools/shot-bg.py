#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截一张「自定义背景」效果图（1280×800）：上传渐变图 → 出答案 → 截图。

前置：mock-openai.py(8898)、http.server 8899、headless Edge + CDP 9333
用法: python tools/shot-bg.py <ext_id>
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
OUT = os.path.join(ROOT, "store", "screenshots", "panel-bg.png")
PAGE = "http://127.0.0.1:8899/math-page.html"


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

    # 造一张有主体（左上偏中）的渐变图，走真实上传链路
    res = eval_js(ws_opt, """
      (async () => {
        const c = document.createElement('canvas');
        c.width = 900; c.height = 600;
        const g = c.getContext('2d');
        const grad = g.createLinearGradient(0, 0, 900, 600);
        grad.addColorStop(0, '#0ea5e9');
        grad.addColorStop(0.45, '#6366f1');
        grad.addColorStop(1, '#f472b6');
        g.fillStyle = grad; g.fillRect(0, 0, 900, 600);
        // 一个亮色主体，验证「智能裁切」会往它靠
        g.fillStyle = 'rgba(255,255,255,.85)';
        g.beginPath(); g.arc(300, 210, 90, 0, Math.PI * 2); g.fill();
        g.fillStyle = 'rgba(15,23,42,.35)';
        g.fillRect(0, 470, 900, 130);

        const blob = await (await fetch(c.toDataURL('image/png'))).blob();
        const file = new File([blob], 'bg.png', { type: 'image/png' });
        const dt = new DataTransfer(); dt.items.add(file);
        const input = document.getElementById('bgFile');
        input.files = dt.files;
        input.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 1500));

        // 调一下参数：氛围强一点、遮罩略降，画面更有质感
        document.getElementById('bgBlur').value = 34;
        document.getElementById('bgAmbient').value = 0.65;
        document.getElementById('bgScrim').value = 0.86;
        document.getElementById('btnSaveBg').click();
        await new Promise(r => setTimeout(r, 600));

        const bg = (await chrome.storage.local.get('af_bg')).af_bg;
        return JSON.stringify({ ok: !!bg, focal: bg && bg.focal, kb: bg && Math.round(bg.bytes/1024) });
      })()
    """, await_promise=True)
    print("背景:", res)

    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({autoOpen:true, cache:false, expertMode:false,
          mode:'direct', directBase:'http://127.0.0.1:8898/v1', directModel:'deepseek-chat'});
        await chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:'sk-mock-bg'});
        await chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'});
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
                "'left:826px;top:64px;right:auto;width:430px;height:560px'")
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    for _ in range(80):
        time.sleep(0.5)
        st = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
        if "完成" in st:
            break
    time.sleep(0.8)
    data = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)["data"]
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(data))
    print("saved", os.path.relpath(OUT, ROOT), os.path.getsize(OUT), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
