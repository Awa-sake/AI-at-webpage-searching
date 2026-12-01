#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验 $...$ 行内公式的判定规则（避免 PowerShell 转义干扰，独立成文件）。

用法: python test/dollar_check.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

CASES = [
    ("简单数字 $2,3$", r"故根为 $2,3$", True),
    ("带等号 $a=1,b=2$", r"取 $a=1,b=2$ 代入", True),
    ("小数 $x=0.1$", r"取 $x=0.1$ 试试", True),
    ("上下标 $x^2$", r"所以 $x^2$ 成立", True),
    ("纯数字 $5$", r"答案是 $5$", None),          # 允许渲染
    ("货币 $5 元", r"这本书 $5 元，那本 $12 元", False),
    ("中文内容 $甲$", r"设 $甲$ 为变量", False),
]


def new_tab(url):
    req = urllib.request.Request("http://127.0.0.1:9333/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    page = new_tab("http://127.0.0.1:8899/test-page.html")
    time.sleep(1.8)
    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(1.8)
    ws = WS(opt["webSocketDebuggerUrl"])
    ws.call("Runtime.enable")
    tab_id = eval_js(ws,
        "(async()=>{const t=await chrome.tabs.query({url:'http://127.0.0.1:8899/*'});return t[0].id})()",
        await_promise=True)

    ok = True
    for name, text, expect in CASES:
        html = eval_js(ws, f"""
          (async () => {{
            const r = await chrome.tabs.sendMessage({tab_id},
              {{type:'AF_DEBUG_RENDER', text: {json.dumps(text)}}});
            return r ? r.html : '';
          }})()
        """, await_promise=True) or ""
        rendered = "katex-html" in html
        good = (expect is None) or (rendered == expect)
        ok = ok and good
        print(f"   {'PASS' if good else 'FAIL'}  {name:28} -> katex={rendered}"
              + ("" if expect is None else f"（期望 {expect}）"))
    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
