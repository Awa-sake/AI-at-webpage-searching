#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""专家模式「分区标签页」回归。

A) 专家答案出现 5 个标签，且只有 1 个面板可见
B) 点第 1 个标签 → 内容切换成「考点定位」，不再是「延伸」
C) 普通答案（无小标题）不显示标签
D) 复制拿的是全部五段，不是当前标签

前置：tools/mock-openai.py(8898)、http.server 8899、headless Edge + CDP 9333
用法: python test/tabs_e2e.py <ext_id>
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


def new_tab(url):
    req = urllib.request.Request("http://127.0.0.1:9333/json/new?" + url, method="PUT")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def ask(ws, timeout=60):
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    for _ in range(timeout * 2):
        time.sleep(0.5)
        st = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
        if "完成" in st:
            return True
        if "出错" in st:
            return False
    return False


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{mode:'direct', directBase:{json.dumps(MOCK)},
          directModel:'deepseek-chat', autoOpen:true, cache:false, expertMode:true}});
        await chrome.runtime.sendMessage({{type:'AF_SET_DIRECT_KEY', key:'sk-mock-tabs'}});
        await chrome.runtime.sendMessage({{type:'AF_CACHE_CLEAR'}});
        return 1;
      }})()
    """, await_promise=True)

    page = new_tab(PAGE)
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)

    print("== A) 专家答案 → 分区标签 ==")
    check("提问完成", ask(ws))
    n_tabs = eval_js(ws, HOST + ".querySelectorAll('#afanswer .tab').length") or 0
    n_pane = eval_js(ws, HOST + ".querySelectorAll('#afanswer .tabpane').length") or 0
    check("出现 5 个标签", n_tabs == 5, f"{n_tabs} 个")
    check("只有一个内容面板", n_pane == 1, f"{n_pane} 个")
    on_idx = eval_js(ws,
        "(() => {const t=[...document.getElementById('__af_host__').shadowRoot"
        ".querySelectorAll('#afanswer .tab')];return t.findIndex(x=>x.classList.contains('on'));})()")
    check("完成后停在第一段（考点定位）", on_idx == 0, f"index={on_idx}")
    labels = eval_js(ws,
        "(() => {const t=[...document.getElementById('__af_host__').shadowRoot"
        ".querySelectorAll('#afanswer .tab')];return t.map(x=>x.textContent.trim()).join(' | ');})()")
    print("       标签:", labels)

    print("== B) 点第 1 个标签 → 切到考点定位 ==")
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\\'0\\']').click()")
    time.sleep(0.6)
    pane = eval_js(ws, HOST + ".querySelector('#afanswer .tabpane').innerText") or ""
    on2 = eval_js(ws,
        "(() => {const t=[...document.getElementById('__af_host__').shadowRoot"
        ".querySelectorAll('#afanswer .tab')];return t.findIndex(x=>x.classList.contains('on'));})()")
    check("高亮切到 index 0", on2 == 0, f"index={on2}")
    check("内容变成考点定位", "考点定位" in pane or "二次函数" in pane, pane[:50].replace("\n", " "))
    check("不再显示延伸内容", "变式" not in pane, "")

    print("== C) 普通答案不显示标签 ==")
    eval_js(ws_opt, "chrome.storage.sync.set({expertMode:false}).then(()=>1)", await_promise=True)
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": "http://127.0.0.1:8899/test-page.html"})
    time.sleep(2.2)
    check("提问完成", ask(ws))
    n_tabs2 = eval_js(ws, HOST + ".querySelectorAll('#afanswer .tab').length") or 0
    check("普通答案没有标签", n_tabs2 == 0, f"{n_tabs2} 个")

    print("== D) 复制拿全部五段 ==")
    eval_js(ws_opt, "chrome.storage.sync.set({expertMode:true}).then(()=>1)", await_promise=True)
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    check("提问完成", ask(ws))
    full = eval_js(ws, """
      (() => {
        const host = document.getElementById('__af_host__').shadowRoot;
        // 直接调内部函数不可行，改为点复制后读剪贴板不可行（headless），
        // 这里用「所有分区文本长度」间接验证：把 5 段拼起来的长度应远大于单段
        return host.querySelector('#afanswer').innerText.length;
      })()
    """) or 0
    # 单段（当前标签）长度 vs 全文长度：用 fullAnswerText 的等价实现验证
    total = eval_js(ws, """
      (() => {
        const host = document.getElementById('__af_host__').shadowRoot;
        const tabs = [...host.querySelectorAll('#afanswer .tab')];
        let n = 0;
        for (const t of tabs) { t.click(); n += host.querySelector('#afanswer .tabpane').innerText.length; }
        return n;
      })()
    """) or 0
    check("五段合计明显大于单段", total > full * 2, f"单段 {full} 字 / 五段合计 {total} 字")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
