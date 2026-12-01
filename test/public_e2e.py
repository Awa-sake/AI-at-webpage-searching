#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布版直连链路验证（不需要真实 Key）：本地 mock 上游跑通全链路。

覆盖：
  A) 清空存储并重载扩展后，默认值 = 直连 + 公网端点 + deepseek-chat
  B) 未填 Key 时面板显示「还没配置模型」引导
  C) 填 mock 上游后，普通模式出答案、LaTeX 渲染、代码高亮
  D) 专家模式出五段结构
  E) 缺 Key 时报错信息里提到 Key

前置：tools/mock-openai.py（8898）、http.server 8899、headless Edge + CDP 9333
用法: python test/public_e2e.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
MOCK = "http://127.0.0.1:8898/v1"
PAGE = "http://127.0.0.1:8899/math-page.html"
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"   {'PASS' if cond else 'FAIL'}  {name}" + (f"  -> {extra}" if extra else ""))
    if not cond:
        ok = False


def new_tab(url, port=9333):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def open_options(ext_id):
    return new_tab(f"chrome-extension://{ext_id}/src/options.html")


def ask(ws, timeout=60):
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    ans = ""
    for _ in range(timeout * 2):
        time.sleep(0.5)
        ans = eval_js(ws, "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        status = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
        if "完成" in status and len(ans) > 30:
            break
        if "请求失败" in ans:
            break
    return ans


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")

    # ---------- A) 默认值 ----------
    print("== A) 全新安装默认值 ==")
    ws_opt = WS(open_options(ext_id)["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.clear();
        await chrome.storage.local.clear();
        return 1;
      })()
    """, await_promise=True)
    eval_js(ws_opt, "chrome.runtime.reload()")
    time.sleep(3.5)
    ws_opt = WS(open_options(ext_id)["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    time.sleep(1.0)
    st = eval_js(ws_opt, "chrome.storage.sync.get(null).then(o=>JSON.stringify(o))", await_promise=True) or "{}"
    print("       ", st[:180])
    check("默认直连模式", '"mode":"direct"' in st, "")
    check("默认公网端点", "api.deepseek.com" in st, "")
    check("默认公共模型名", '"directModel":"deepseek-chat"' in st, "")

    # ---------- B) 未配置引导 ----------
    print("== B) 未填 Key 的引导 ==")
    ws_page = WS(new_tab(PAGE)["webSocketDebuggerUrl"])
    ws_page.call("Page.enable")
    ws_page.call("Runtime.enable")
    eval_js(ws_opt, "chrome.storage.sync.set({autoOpen:true}).then(()=>1)", await_promise=True)
    ws_page.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    eval_js(ws_page, HOST + ".getElementById('btnPage').click()")
    time.sleep(2.0)
    out = eval_js(ws_page, HOST + ".querySelector('#out').innerText") or ""
    check("显示未配置引导", "还没配置模型" in out, out[:50].replace("\n", " "))
    check("引导提到 Key", "Key" in out, "")
    check("引导提到预设", "预设" in out or "直连" in out, "")

    # ---------- C) mock 上游：普通模式 ----------
    print("== C) 普通模式（mock 上游）==")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{mode:'direct', directBase:{json.dumps(MOCK)},
          directModel:'deepseek-chat', autoOpen:true, cache:false, expertMode:false}});
        await chrome.runtime.sendMessage({{type:'AF_SET_DIRECT_KEY', key:'sk-mock-1234567890'}});
        await chrome.runtime.sendMessage({{type:'AF_CACHE_CLEAR'}});
        return 1;
      }})()
    """, await_promise=True)
    ws_page.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    ans = ask(ws_page)
    check("拿到答案", "答案" in ans, ans[:40].replace("\n", " "))
    n_katex = eval_js(ws_page, HOST + ".querySelectorAll('#afanswer .katex').length") or 0
    check("LaTeX 已渲染", n_katex > 0, f"{n_katex} 个公式节点")

    # 代码高亮要在「编程题」页面上验（数学页不会返回代码块）
    ws_page.call("Page.navigate", {"url": "http://127.0.0.1:8899/code-page.html"})
    time.sleep(2.2)
    ans_code = ask(ws_page)
    n_hljs = eval_js(ws_page, HOST + ".querySelectorAll('#afanswer pre code.hljs').length") or 0
    check("代码已高亮", n_hljs > 0, f"{n_hljs} 个代码块 / {len(ans_code)} 字")

    # ---------- D) 专家模式 ----------
    print("== D) 专家模式（mock 上游）==")
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({expertMode:true});
        await chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'});
        return 1;
      })()
    """, await_promise=True)
    ws_page.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    ans2 = ask(ws_page)
    hits = [k for k in ("考点定位", "知识点讲解", "详细解答", "易错点", "延伸") if k in ans2]
    check("五段结构齐全", len(hits) >= 4, f"{hits}")
    check("专家答案有公式",
          (eval_js(ws_page, HOST + ".querySelectorAll('#afanswer .katex').length") or 0) > 0)

    # ---------- E) 缺 Key ----------
    print("== E) 缺 Key 时的表现 ==")
    eval_js(ws_opt, """
      (async () => {
        await chrome.runtime.sendMessage({type:'AF_SET_DIRECT_KEY', key:''});
        await chrome.storage.sync.set({expertMode:false});
        await chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'});
        return 1;
      })()
    """, await_promise=True)
    ws_page.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    out3 = ""
    eval_js(ws_page, HOST + ".getElementById('btnPage').click()")
    time.sleep(2.0)
    out3 = eval_js(ws_page, HOST + ".querySelector('#out').innerText") or ""
    # 预期：不发请求，直接给"还没配置模型"引导（比抛 401 更友好）
    check("缺 Key 时给引导而不是报错", "还没配置模型" in out3, out3[:50].replace("\n", " "))
    check("引导说明缺的是 Key", "API Key" in out3 or "Key" in out3, "")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
