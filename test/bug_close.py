#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证两个修复：
  1) ✕ 真的能关掉悬浮窗（display:none）
  2) 装扩展前就开着的标签页（无 content script）也能被兜底注入并呼出

用法: python test/bug_close.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
CDP = "http://127.0.0.1:9333"


def new_tab(url):
    req = urllib.request.Request(CDP + "/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    ok = True

    pg = pick("page", "http://127.0.0.1") or pick("page", "about:blank") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")

    def ex(js, w=None):
        return eval_js(w or ws, js)

    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(1.5)
    ex("chrome.storage.sync.set({autoOpen:true}).then(()=>1)")
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.5)

    # 面板需要先出现：用 AF_TOGGLE_TAB 从扩展页触发更真实，但这里直接用 autoOpen
    print("== 1) 关闭按钮 ==")
    if not ex("!!document.getElementById('__af_host__')"):
        print("  FAIL 面板未出现（autoOpen 未生效？）")
        return 1

    ex(HOST + ".getElementById('btnClose').click()")
    time.sleep(0.3)
    hidden = ex(HOST + ".getElementById('wrap').hidden")
    disp = ex("getComputedStyle(" + HOST + ".getElementById('wrap')).display")
    hgt = ex(HOST + ".getElementById('wrap').getBoundingClientRect().height")
    good = bool(hidden) and disp == "none" and hgt == 0
    print(f"  hidden={hidden} display={disp} height={hgt} -> {'PASS' if good else 'FAIL'}")
    ok = ok and good

    # 再点一次应该能开回来
    ex(HOST + ".getElementById('wrap').hidden = false")
    disp2 = ex("getComputedStyle(" + HOST + ".getElementById('wrap')).display")
    good2 = disp2 == "flex"
    print(f"  重新显示 display={disp2} -> {'PASS' if good2 else 'FAIL'}")
    ok = ok and good2

    # 2) 兜底注入 / 自愈
    print("== 2) 旧标签页兜底注入 ==")

    # 打开 options 页（扩展源）作为指挥端，并借它的 scripting 权限清掉隔离世界里的状态
    tab = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws2 = WS(tab["webSocketDebuggerUrl"])
    ws2.call("Runtime.enable")

    cleanup = eval_js(ws2, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/*'});
        if (!tabs.length) return 'NO_TAB';
        await chrome.scripting.executeScript({target:{tabId: tabs[0].id}, func: () => {
          window.__AF_LOADED__ = false;
          document.getElementById('__af_host__')?.remove();
          document.documentElement.removeAttribute('data-af-ready');
        }});
        return 'CLEANED:' + tabs[0].id;
      })()
    """, await_promise=True)
    print("  隔离世界清理 ->", cleanup)
    print("  清理后标记:", ex("document.documentElement.getAttribute('data-af-ready')"),
          "| 面板:", ex("!!document.getElementById('__af_host__')"))

    res = eval_js(ws2, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/*'});
        const r = await chrome.runtime.sendMessage({type:'AF_TOGGLE_TAB', tabId: tabs[0].id});
        return JSON.stringify(r);
      })()
    """, await_promise=True)
    print("  AF_TOGGLE_TAB ->", res)
    time.sleep(1.2)

    panel = ex("!!document.getElementById('__af_host__')")
    visible = ex("!!document.getElementById('__af_host__') && "
                 "!document.getElementById('__af_host__').shadowRoot.getElementById('wrap').hidden")
    good3 = panel and visible
    print(f"  宿主被移除后自愈: 面板={panel} 可见={visible} -> {'PASS' if good3 else 'FAIL'}")
    ok = ok and good3

    # 再按一次应当关闭（toggle 语义）
    eval_js(ws2, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/*'});
        await chrome.runtime.sendMessage({type:'AF_TOGGLE_TAB', tabId: tabs[0].id});
        return 1;
      })()
    """, await_promise=True)
    time.sleep(0.8)
    closed = ex("document.getElementById('__af_host__').shadowRoot.getElementById('wrap').hidden")
    print(f"  再按一次关闭: hidden={closed} -> {'PASS' if closed else 'FAIL'}")
    ok = ok and bool(closed)

    # 2b) 直接验证"注入 src/content.js"这条兜底路径本身可用
    inj = eval_js(ws2, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/*'});
        const id = tabs[0].id;
        await chrome.scripting.executeScript({target:{tabId:id}, func:() => {
          window.__AF_LOADED__ = false;
          document.getElementById('__af_host__')?.remove();
          document.documentElement.removeAttribute('data-af-ready');
        }});
        await chrome.scripting.executeScript({target:{tabId:id}, files:['src/content.js']});
        return 'INJECTED';
      })()
    """, await_promise=True)
    time.sleep(0.8)
    marker = ex("document.documentElement.getAttribute('data-af-ready')")
    print(f"  兜底注入 content.js: {inj} marker={marker} -> {'PASS' if marker == '1' else 'FAIL'}")
    ok = ok and marker == "1"

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
