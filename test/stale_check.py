#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证「组件缺失」自检：正常版应无提示，旧版（无 vendor 脚本）应显示提示条。

前置：
  正常版 Edge: --remote-debugging-port=9333 --load-extension=<dist/unpacked>
  旧版   Edge: --remote-debugging-port=9334 --load-extension=<stale copy>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"


def targets(port):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
        return json.load(r)


def new_tab(port, url):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def probe(port, label, expect_warn):
    pages = [t for t in targets(port) if t["type"] == "page" and "8899" in (t.get("url") or "")]
    if not pages:
        page = new_tab(port, "http://127.0.0.1:8899/test-page.html")
        time.sleep(2.0)
    else:
        page = pages[0]
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Runtime.enable")
    ws.call("Page.enable")
    ws.call("Page.navigate", {"url": "http://127.0.0.1:8899/test-page.html"})
    time.sleep(2.0)

    # 面板要出现才有提示条：用 autoOpen
    ext = [t for t in targets(port) if t["type"] == "service_worker"
           and "/src/background.js" in (t.get("url") or "")]
    ext_id = ext[0]["url"].split("/")[2]
    opt = new_tab(port, f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(1.6)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, "chrome.storage.sync.set({autoOpen:true}).then(()=>1)", await_promise=True)
    ws.call("Page.navigate", {"url": "http://127.0.0.1:8899/test-page.html"})
    time.sleep(2.2)

    warn_hidden = eval_js(ws, HOST + ".getElementById('afwarn').hidden")
    warn_text = eval_js(ws, HOST + ".getElementById('afwarn').textContent") or ""
    ping = eval_js(ws_opt, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/*'});
        const r = await chrome.tabs.sendMessage(tabs[0].id, {type:'AF_PING'});
        return JSON.stringify(r);
      })()
    """, await_promise=True)

    ok = True
    if expect_warn:
        ok = (warn_hidden is False) and ("渲染组件未加载" in warn_text)
        print(f"   {'PASS' if ok else 'FAIL'}  {label}：显示缺失提示")
        print(f"        提示文案：{warn_text.splitlines()[0][:70] if warn_text else '(空)'}")
    else:
        ok = (warn_hidden is True) and ("渲染组件未加载" not in warn_text)
        print(f"   {'PASS' if ok else 'FAIL'}  {label}：无缺失提示")
    print(f"        AF_PING = {ping}")
    return ok


def main():
    ok = True
    print("== 正常版（9333）==")
    ok &= probe(9333, "v1.1.0", expect_warn=False)
    print("== 旧版（9334，模拟未重新加载）==")
    ok &= probe(9334, "v1.0.0", expect_warn=True)
    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
