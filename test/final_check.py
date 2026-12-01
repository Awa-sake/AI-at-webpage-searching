#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布前终检：真实答案到达 + 未配置引导卡 + 关闭/重开。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"   {'PASS' if cond else 'FAIL'}  {name}" + (f"  -> {extra}" if extra else ""))
    if not cond:
        ok = False


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "http://127.0.0.1") or pick("page", "about:blank") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")

    def ex(js, aw=False):
        return eval_js(ws, js, await_promise=aw)

    OPT = f"chrome-extension://{ext_id}/src/options.html"
    ws.call("Page.navigate", {"url": OPT})
    time.sleep(1.6)
    ex("chrome.storage.sync.set({autoOpen:true, cache:false, mode:'relay',"
       "relay:'http://127.0.0.1:8787'}).then(()=>1)", True)
    ex("chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", True)

    print("== 真实答案 ==")
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.2)
    ex(HOST + ".getElementById('btnPage').click()")
    ans = ""
    for _ in range(120):
        time.sleep(0.5)
        ans = ex(HOST + ".querySelector('#afanswer').innerText") or ""
        if "读取题目" not in ans and len(ans) > 60:
            break
    check("答案到达", "读取题目" not in ans and len(ans) > 60, ans[:50].replace("\n", " "))
    status = ""
    for _ in range(40):
        status = ex(HOST + ".getElementById('status').textContent") or ""
        if "完成" in status or "缓存" in status:
            break
        time.sleep(0.5)
    check("状态为完成", "完成" in status or "缓存" in status, status)

    print("== 未配置引导 ==")
    ws.call("Page.navigate", {"url": OPT})
    time.sleep(1.4)
    ex("chrome.storage.sync.set({mode:'direct'}).then(()=>1)", True)
    ex("chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:''})", True)
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.2)
    ex(HOST + ".getElementById('btnPage').click()")
    time.sleep(1.5)
    setup = ex(HOST + ".textContent") or ""
    check("显示配置引导", "还没配置模型" in setup, setup[:40].replace("\n", " "))
    btn = ex("!!" + HOST + ".querySelector('[data-open-cfg]')")
    check("引导卡有「打开设置」按钮", btn is True)

    # 恢复
    ws.call("Page.navigate", {"url": OPT})
    time.sleep(1.4)
    ex("chrome.storage.sync.set({mode:'relay'}).then(()=>1)", True)

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
