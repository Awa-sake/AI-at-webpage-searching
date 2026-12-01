#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成商店用截图（1280×800）：悬浮窗浅色 / 深色、配置页浅色 / 深色。

用法: python tools/screenshot.py <ext_id> [--keep-open]
前置: http.server 8899 提供 test/ 目录；headless Edge 带扩展 + CDP 9333。
"""
import base64
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "store", "screenshots")
sys.path.insert(0, os.path.join(ROOT, "test"))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"


def set_scheme(ws, scheme):
    ws.call("Emulation.setEmulatedMedia", {
        "features": [{"name": "prefers-color-scheme", "value": scheme}]
    })


def shot(ws, name):
    os.makedirs(OUT, exist_ok=True)
    data = None
    for attempt in range(3):
        try:
            data = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)["data"]
            break
        except Exception as e:  # 渲染器忙时偶发超时，重试即可
            print(f"  retry {attempt + 1}: {type(e).__name__}")
            time.sleep(1.0)
    if data is None:
        raise RuntimeError(f"截图失败: {name}")
    p = os.path.join(OUT, name)
    with open(p, "wb") as f:
        f.write(base64.b64decode(data))
    print("  saved", os.path.relpath(p, ROOT), os.path.getsize(p), "bytes")
    return p


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})

    def ex(js, await_promise=False):
        return eval_js(ws, js, await_promise=await_promise)

    # 设置：截图统一用「直连 + 公网端点」的发布版默认形态
    MOCK = "--mock" in sys.argv
    mode = "direct"
    base = "http://127.0.0.1:8898/v1" if MOCK else "https://api.deepseek.com/v1"
    model = "deepseek-chat"
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(2.0)
    ex(f"""chrome.storage.sync.set({{autoOpen:true, cache:true, mode:'{mode}',
        directBase:'{base}', directModel:'{model}', expertMode:false}}).then(()=>1)""", True)
    if MOCK:
        ex("chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:'sk-mock-screenshot'}).then(()=>1)", True)
    ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)

    print("配置页：")
    set_scheme(ws, "light")
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(2.2)
    shot(ws, "options-light.png")

    set_scheme(ws, "dark")
    time.sleep(0.6)
    shot(ws, "options-dark.png")

    if "--options-only" in sys.argv:
        print("（只更新配置页截图，跳过悬浮窗）")
        return 0

    def wait_panel(timeout=10.0):
        """等面板挂载，避免点击早于 content script 建 UI。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            if ex("!!document.getElementById('__af_host__')"):
                return True
            time.sleep(0.3)
        return False

    print("悬浮窗：")
    OPTIONS = f"chrome-extension://{ext_id}/src/options.html"
    for scheme in ("light", "dark"):
        set_scheme(ws, scheme)
        # 清缓存要在扩展页里做（网页上下文没有 chrome.runtime）
        ws.call("Page.navigate", {"url": OPTIONS})
        time.sleep(1.2)
        ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)
        ws.call("Page.navigate", {"url": PAGE_URL})
        time.sleep(1.2)
        wait_panel()
        # 固定到右侧，构图统一
        ex(HOST + ".getElementById('wrap').style.cssText='left:826px;top:72px;right:auto;width:430px;height:520px'")
        ex(HOST + ".getElementById('btnPage').click()")

        if scheme == "light":
            time.sleep(2.6)  # 抓一张「思考中」的状态
            shot(ws, "panel-thinking.png")

        ok = False
        for _ in range(90):
            time.sleep(0.5)
            txt = ex(HOST + ".querySelector('#afanswer').innerText") or ""
            if len(txt) > 80 and "读取题目" not in txt:
                ok = True
                break
        print(f"  {scheme}: 答案 {'已到达' if ok else '未到达'}")
        time.sleep(0.8)
        shot(ws, f"panel-{scheme}.png")

    # 数学题：展示 LaTeX 渲染
    print("数学题：")
    MATH = "http://127.0.0.1:8899/math-page.html"
    set_scheme(ws, "light")
    ws.call("Page.navigate", {"url": OPTIONS})
    time.sleep(1.2)
    ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)
    ws.call("Page.navigate", {"url": MATH})
    time.sleep(1.2)
    wait_panel()
    ex(HOST + ".getElementById('wrap').style.cssText='left:826px;top:72px;right:auto;width:430px;height:520px'")
    ex(HOST + ".getElementById('btnPage').click()")
    for _ in range(120):
        time.sleep(0.5)
        n = ex(HOST + ".querySelectorAll('#afanswer .katex').length") or 0
        if n >= 3:
            break
    print(f"  公式节点 {n} 个")
    time.sleep(0.8)
    shot(ws, "panel-math.png")

    # 化学题：展示 mhchem
    print("化学题：")
    CHEM = "http://127.0.0.1:8899/chem-page.html"
    ws.call("Page.navigate", {"url": OPTIONS})
    time.sleep(1.2)
    ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)
    ws.call("Page.navigate", {"url": CHEM})
    time.sleep(1.2)
    wait_panel()
    ex(HOST + ".getElementById('wrap').style.cssText='left:826px;top:72px;right:auto;width:430px;height:520px'")
    ex(HOST + ".getElementById('btnPage').click()")
    for _ in range(120):
        time.sleep(0.5)
        n = ex(HOST + ".querySelectorAll('#afanswer .katex').length") or 0
        if n >= 2:
            break
    print(f"  公式节点 {n} 个")
    time.sleep(0.8)
    shot(ws, "panel-chem.png")

    # 编程题：展示代码高亮
    print("编程题：")
    CODE = "http://127.0.0.1:8899/code-page.html"
    ws.call("Page.navigate", {"url": OPTIONS})
    time.sleep(1.2)
    ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)
    ws.call("Page.navigate", {"url": CODE})
    time.sleep(1.2)
    wait_panel()
    ex(HOST + ".getElementById('wrap').style.cssText='left:826px;top:72px;right:auto;width:430px;height:520px'")
    ex(HOST + ".getElementById('btnPage').click()")
    for _ in range(120):
        time.sleep(0.5)
        n = ex(HOST + ".querySelectorAll('#afanswer pre code.hljs').length") or 0
        if n >= 1:
            break
    print(f"  高亮代码块 {n} 个")
    time.sleep(0.8)
    shot(ws, "panel-code.png")

    return 0


if __name__ == "__main__":
    sys.exit(main())
