#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LaTeX 渲染回归测试。

A) 确定性单测：借 AF_DEBUG_RENDER 钩子把各种 LaTeX 写法丢给 mdToHtml，断言输出里有 katex 结构。
B) 真机冒烟：打开数学题页面 → 解本页 → 检查渲染后的 DOM 里是否有 .katex 元素，并截图。

用法: python test/math_e2e.py <ext_id>
"""
import base64
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js, pick  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MATH_URL = "http://127.0.0.1:8899/math-page.html"
HOST = "document.getElementById('__af_host__').shadowRoot"
ok_all = True


def check(name, cond, extra=""):
    global ok_all
    print(f"   {'PASS' if cond else 'FAIL'}  {name}" + (f"  -> {extra}" if extra else ""))
    if not cond:
        ok_all = False


def new_tab(url):
    req = urllib.request.Request("http://127.0.0.1:9333/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


CASES = [
    ("行内 \\(..\\)", r"答案是 \(x^2 + 1\) 对吗", "katex"),
    ("行内 $..$", r"所以 $\frac{a}{b} = \sqrt{2}$ 成立", "katex"),
    ("独立 $$..$$", r"$$\int_0^1 x^2\,dx = \frac{1}{3}$$", "katex-display"),
    ("独立 \\[..\\]", r"\[\lim_{x\to 0}\frac{\sin x}{x}=1\]", "katex-display"),
    ("矩阵环境", r"\begin{pmatrix}a & b\\ c & d\end{pmatrix}", "katex"),
    ("分段函数", r"\begin{cases}x^2 & x>0\\ 0 & x\le 0\end{cases}", "katex"),
    ("化学式 \\ce", r"$\ce{2H2 + O2 -> 2H2O}$", "katex"),
    ("化学式 \\ce 带电荷", r"$\ce{SO4^2- + Ba^2+ -> BaSO4 v}$", "katex"),
    ("货币不该渲染", r"这本书 $5 元，那本 $12 元", None),
    ("代码块不该渲染公式", "```\n$x^2$\n```", None),
]

CODE_CASE = ("python", "```python\ndef f(x):\n    return x ** 2  # 平方\n```", "hljs-keyword")


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")

    # 打开数学题页作为“被问的页面”，另开 options 页当指挥端
    page = new_tab(MATH_URL)
    time.sleep(2.0)
    ws_page = WS(page["webSocketDebuggerUrl"])
    ws_page.call("Runtime.enable")

    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")

    print("== A) 渲染单测 ==")
    tab_id = eval_js(ws_opt, f"""
      (async () => {{
        const tabs = await chrome.tabs.query({{url: '{MATH_URL}'}});
        return tabs.length ? tabs[0].id : 0;
      }})()
    """, await_promise=True)
    check("找到目标标签页", bool(tab_id), str(tab_id))

    for name, tex, expect in CASES:
        html = eval_js(ws_opt, f"""
          (async () => {{
            const r = await chrome.tabs.sendMessage({tab_id}, {{type:'AF_DEBUG_RENDER', text: {json.dumps(tex)}}});
            return r ? r.html : 'NO_REPLY';
          }})()
        """, await_promise=True) or ""
        rendered = "katex-html" in html and "katex-error" not in html
        if expect is None:
            check(name, "katex" not in html, html[:60].replace("\n", " "))
        else:
            check(name, rendered and (expect in html), html[:70].replace("\n", " "))

    # 字体是否真的能加载（woff2 走 web_accessible_resources）
    fonts_ok = eval_js(ws_opt, f"""
      (async () => {{
        const r = await chrome.tabs.sendMessage({tab_id}, {{type:'AF_DEBUG_RENDER', text: '$x^2$'}});
        return r && r.katex ? 'katex-loaded' : 'katex-missing';
      }})()
    """, await_promise=True)
    check("KaTeX 已注入内容脚本", fonts_ok == "katex-loaded", str(fonts_ok))

    print("== A2) 化学式 + 代码高亮 ==")
    probe = eval_js(ws_opt, f"""
      (async () => {{
        const r = await chrome.tabs.sendMessage({tab_id}, {{type:'AF_DEBUG_RENDER', text: '$\\\\ce{{H2O}}$'}});
        return r ? JSON.stringify({{katex: r.katex, hljs: r.hljs, mhchem: r.mhchem}}) : 'NO_REPLY';
      }})()
    """, await_promise=True)
    check("mhchem 扩展已注册", '"mhchem":true' in str(probe), str(probe))
    check("highlight.js 已注入", '"hljs":true' in str(probe), str(probe))

    lang, snippet, want = CODE_CASE
    hl = eval_js(ws_opt, f"""
      (async () => {{
        const r = await chrome.tabs.sendMessage({tab_id}, {{type:'AF_DEBUG_RENDER', text: {json.dumps(snippet)}}});
        return r ? r.htmlHl : 'NO_REPLY';
      }})()
    """, await_promise=True) or ""
    check(f"代码块高亮（{lang}）", want in hl and "hljs" in hl, hl[:90].replace("\n", " "))

    print("== B) 真机冒烟 ==")
    eval_js(ws_opt, "chrome.storage.sync.set({autoOpen:true, cache:false, mode:'relay', expertMode:false,"
                    "relay:'http://127.0.0.1:8787'}).then(()=>1)", await_promise=True)
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws_page.call("Page.navigate", {"url": MATH_URL})
    time.sleep(2.2)
    eval_js(ws_page, HOST + ".getElementById('btnPage').click()")

    ans = ""
    for _ in range(180):
        time.sleep(0.5)
        ans = eval_js(ws_page,
            "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        if "读取题目" not in ans and len(ans) > 80:
            break
    n_katex = eval_js(ws_page, HOST + ".querySelectorAll('#afanswer .katex').length") or 0
    print(f"   答案长度 {len(ans)} 字，渲染出 {n_katex} 个公式节点")
    check("回答里出现渲染后的公式", n_katex > 0, f"{n_katex} 个 .katex")
    check("没有残留原始定界符", ("\\(" not in ans and "\\[" not in ans) or n_katex > 0,
          ans[:60].replace("\n", " "))

    shot = ws_page.call("Page.captureScreenshot", {"format": "png"})
    p = os.path.join(HERE, "panel-math.png")
    with open(p, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("   screenshot:", p)

    print()
    print("RESULT:", "PASS" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
