#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐秒观察一次真实请求：面板文本长度 + 中继日志增量。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

LOG = os.environ.get("AF_RELAY_LOG", "")


def log_lines():
    if not LOG or not os.path.exists(LOG):
        return -1
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        return len(f.readlines())


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "http://127.0.0.1") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")

    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(1.5)
    eval_js(ws, "chrome.storage.sync.set({autoOpen:true, cache:false}).then(()=>1)", await_promise=True)
    eval_js(ws, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)

    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.2)

    l0 = log_lines()
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    print(f"点击完成，中继日志基线 {l0}")
    for i in range(45):
        time.sleep(1)
        out = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText") or ""
        title = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('ptitle').textContent") or ""
        ln = log_lines()
        print(f"  t={i+1:02d}s  len={len(out):4d}  title={title!r}  日志+{ln - l0}  {out[:40]!r}")
        if len(out) > 80 and "思考中" not in out:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
