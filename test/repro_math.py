#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复现用户截图里的原文，检查为什么公式没渲染。"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js, pick  # noqa: E402

TEXT = r"""答案： 若新坐标变量记为 \(x'\)，则

\[
y=A\cos\left[2\pi\left(\frac{t}{T}+\frac{x'}{\lambda}\right)+\varphi\right]
\]

（写为 \(\varphi-2\pi\)）也等价。）

推理要点：
1. 新原点对应原坐标 \(x=\lambda\)，且新轴正方向与原轴相反，因此 \(x=\lambda-x'\)。
"""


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

    tab_id = eval_js(ws, """
      (async () => {
        const tabs = await chrome.tabs.query({url: 'http://127.0.0.1:8899/test-page.html'});
        return tabs.length ? tabs[0].id : 0;
      })()
    """, await_promise=True)

    res = eval_js(ws, f"""
      (async () => {{
        const r = await chrome.tabs.sendMessage({tab_id}, {{type:'AF_DEBUG_RENDER', text: {json.dumps(TEXT)}}});
        if (!r) return 'NO_REPLY';
        return JSON.stringify({{
          katex: r.katex, hljs: r.hljs,
          katex_nodes: (r.html.match(/class="katex"/g) || []).length,
          errors: (r.html.match(/katex-error/g) || []).length,
          leftover_paren: (r.html.match(/\\\\\\(/g) || []).length,
          leftover_bracket: (r.html.match(/\\\\\\[/g) || []).length,
          head: r.html.slice(0, 220)
        }});
      }})()
    """, await_promise=True)
    print("结果:", res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
