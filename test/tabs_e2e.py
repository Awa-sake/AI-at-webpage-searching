#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""专家模式「分区标签页」回归（v1.6.0 交互改版）。

A) 顶层只出现五个规范标签（考点解析/知识点呈现/详细解答/易错点与验证/延伸）
B) 知识点呈现：默认显示第 1 个知识点；箭头展开 3 个知识点，点第 2 个切换内容
C) 详细解答：箭头展开 3 个小问（A/B/C），点 B 只显示 B 的解答
D) 标签条滑块：溢出时出现，滚动时滑块同步，点轨道可跳转
E) 普通答案不显示标签
F) 别名/多余标题：旧标题仍归到五个规范标签，多余 ## 不产生第六个标签
G) 复制拿全部五段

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
ALIAS_PAGE = "http://127.0.0.1:8899/alias-page.html"
NORMAL_PAGE = "http://127.0.0.1:8899/test-page.html"
EXPECTED = ["1. 考点解析", "2. 知识点呈现", "3. 详细解答", "4. 易错点与验证", "5. 延伸"]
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


def tab_labels(ws):
    return eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                       "return [...s.querySelectorAll('#afanswer .tab')].map(x=>x.textContent.trim());})()") or []


def pane_text(ws):
    return eval_js(ws, HOST + ".querySelector('#afanswer .tabpane').innerText") or ""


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

    print("== A) 专家答案 → 只有五个规范顶层标签 ==")
    check("提问完成", ask(ws))
    labels = tab_labels(ws)
    check("恰好 5 个标签", len(labels) == 5, f"{len(labels)} 个")
    check("标签文案正确", labels == EXPECTED, " | ".join(labels))
    n_pane = eval_js(ws, HOST + ".querySelectorAll('#afanswer .tabpane').length") or 0
    check("只有一个内容面板", n_pane == 1, f"{n_pane} 个")
    on_idx = eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                         "return [...s.querySelectorAll('#afanswer .tab')].findIndex(x=>x.classList.contains('on'));})()")
    check("完成后停在第一段（考点解析）", on_idx == 0, f"index={on_idx}")
    arrows = eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                         "return [...s.querySelectorAll('#afanswer [data-menu]')].map(x=>x.dataset.menu);})()") or []
    check("知识点呈现/详细解答带箭头，其余不带", arrows == ["knowledge", "solution"], str(arrows))

    print("== B) 知识点呈现：箭头 → 知识点列表 → 点进观看 ==")
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\"1\"]').click()")
    time.sleep(0.5)
    p = pane_text(ws)
    check("默认只显示第 1 个知识点", "二次函数" in p and "判别式" not in p, p[:60].replace("\n", " "))
    eval_js(ws, HOST + ".querySelector('#afanswer [data-menu=\"knowledge\"]').click()")
    time.sleep(0.5)
    n_items = eval_js(ws, HOST + ".querySelectorAll('#afanswer .submenu .subitem').length") or 0
    check("下拉列出 3 个知识点", n_items == 3, f"{n_items} 项")
    titles = eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                         "return [...s.querySelectorAll('#afanswer .submenu .subitem')].map(x=>x.innerText.replace(/\\n/g,' ').trim());})()") or []
    print("       菜单:", " / ".join(titles))
    check("菜单项是知识点标题", any("二次函数" in t for t in titles) and any("判别式" in t for t in titles) and any("求根公式" in t for t in titles), "")
    eval_js(ws, HOST + ".querySelectorAll('#afanswer .submenu .subitem')[1].click()")
    time.sleep(0.5)
    p = pane_text(ws)
    check("点第 2 项后显示「判别式」", "判别式" in p and "二次函数" not in p, p[:60].replace("\n", " "))
    check("点选后菜单收起", eval_js(ws, HOST + ".querySelector('#afanswer .submenu') === null") is True, "")
    check("仍停在知识点呈现标签", eval_js(ws, HOST + ".querySelector('#afanswer .tab.on').dataset.tab") == "1", "")

    print("== C) 详细解答：箭头 → 小问 ABCD → 点进看解答 ==")
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\"2\"]').click()")
    time.sleep(0.5)
    p = pane_text(ws)
    check("默认显示第 1 小问", "求判别式" in p and "求两个根" not in p, p[:60].replace("\n", " "))
    eval_js(ws, HOST + ".querySelector('#afanswer [data-menu=\"solution\"]').click()")
    time.sleep(0.5)
    n_items = eval_js(ws, HOST + ".querySelectorAll('#afanswer .submenu .subitem').length") or 0
    check("下拉列出 3 个小问", n_items == 3, f"{n_items} 项")
    tags = eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                       "return [...s.querySelectorAll('#afanswer .submenu .subitem .subtag')].map(x=>x.textContent.trim());})()") or []
    check("小问标签是 A/B/C", tags == ["A", "B", "C"], str(tags))
    eval_js(ws, HOST + ".querySelectorAll('#afanswer .submenu .subitem')[1].click()")
    time.sleep(0.5)
    p = pane_text(ws)
    check("点 B 后显示「求两个根」的解答", "求两个根" in p and "求根公式" in p, p[:70].replace("\n", " "))
    check("不再显示 A 小问", "求判别式" not in p, "")
    check("点选后菜单收起", eval_js(ws, HOST + ".querySelector('#afanswer .submenu') === null") is True, "")

    print("== D) 标签条滑块 ==")
    info = eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const tabs = s.querySelector('#afanswer .tabs');
        const slider = s.querySelector('#afanswer .tabslider');
        const thumb = s.querySelector('#afanswer .tabslider .thumb');
        return JSON.stringify({
          hasSlider: !!slider, hidden: slider && slider.hidden,
          overflow: tabs ? tabs.scrollWidth - tabs.clientWidth : 0,
          scrollLeft: tabs ? tabs.scrollLeft : 0,
          thumbW: thumb ? thumb.getBoundingClientRect().width : 0,
          transform: thumb ? thumb.style.transform : ''
        });
      })()
    """) or "{}"
    st = json.loads(info)
    print("       ", st)
    check("滑块存在且溢出时可见", st.get("hasSlider") and st.get("hidden") is False and st.get("overflow", 0) > 0, f"overflow={st.get('overflow')}")
    check("滑块有宽度", st.get("thumbW", 0) >= 22, f"{st.get('thumbW')} px")
    before = st.get("transform", "")
    after = eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const tabs = s.querySelector('#afanswer .tabs');
        tabs.scrollLeft = tabs.scrollWidth;
        tabs.dispatchEvent(new Event('scroll'));
        const thumb = s.querySelector('#afanswer .tabslider .thumb');
        return JSON.stringify({transform: thumb.style.transform, scrollLeft: tabs.scrollLeft});
      })()
    """) or "{}"
    st2 = json.loads(after)
    check("滚动时滑块同步移动", st2.get("transform") != before and st2.get("scrollLeft", 0) > 0, f"{before} -> {st2.get('transform')}")
    jumped = eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const tabs = s.querySelector('#afanswer .tabs');
        const slider = s.querySelector('#afanswer .tabslider');
        tabs.scrollLeft = 0;
        tabs.dispatchEvent(new Event('scroll'));
        const r = slider.getBoundingClientRect();
        slider.dispatchEvent(new PointerEvent('pointerdown', {bubbles:true, clientX:r.right-2, clientY:r.top+2}));
        window.dispatchEvent(new PointerEvent('pointerup', {bubbles:true}));
        return tabs.scrollLeft;
      })()
    """)
    check("点滑块轨道右侧可跳到末尾", isinstance(jumped, (int, float)) and jumped > 0, f"scrollLeft={jumped}")

    print("== E) 普通答案不显示标签 ==")
    eval_js(ws_opt, "chrome.storage.sync.set({expertMode:false}).then(()=>1)", await_promise=True)
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": NORMAL_PAGE})
    time.sleep(2.2)
    check("提问完成", ask(ws))
    n_tabs2 = eval_js(ws, HOST + ".querySelectorAll('#afanswer .tab').length") or 0
    check("普通答案没有标签", n_tabs2 == 0, f"{n_tabs2} 个")

    print("== F) 别名 / 多余标题 ==")
    eval_js(ws_opt, "chrome.storage.sync.set({expertMode:true}).then(()=>1)", await_promise=True)
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": ALIAS_PAGE})
    time.sleep(2.2)
    check("提问完成", ask(ws))
    labels2 = tab_labels(ws)
    check("旧标题仍归到五个规范标签", labels2 == EXPECTED, " | ".join(labels2))
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\"1\"]').click()")
    time.sleep(0.4)
    eval_js(ws, HOST + ".querySelector('#afanswer [data-menu=\"knowledge\"]').click()")
    time.sleep(0.4)
    n2 = eval_js(ws, HOST + ".querySelectorAll('#afanswer .submenu .subitem').length") or 0
    check("编号列表也能拆成知识点（2 项）", n2 == 2, f"{n2} 项")
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\"2\"]').click()")
    time.sleep(0.4)
    eval_js(ws, HOST + ".querySelector('#afanswer [data-menu=\"solution\"]').click()")
    time.sleep(0.4)
    tags2 = eval_js(ws, "(() => {const s=document.getElementById('__af_host__').shadowRoot;"
                        "return [...s.querySelectorAll('#afanswer .submenu .subitem .subtag')].map(x=>x.textContent.trim());})()") or []
    check("字母小问 A/B 也能拆出", tags2 == ["A", "B"], str(tags2))
    eval_js(ws, HOST + ".querySelector('#afanswer .tab[data-tab=\"4\"]').click()")
    time.sleep(0.4)
    p4 = pane_text(ws)
    check("多余标题不产生第六个标签，内容并入延伸", "额外小结" in p4 and len(tab_labels(ws)) == 5, p4[:50].replace("\n", " "))

    print("== G) 复制拿全部五段 ==")
    eval_js(ws_opt, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    check("提问完成", ask(ws))
    try:
        eval_js(ws_opt, """
          (async () => {
            const tabs = await chrome.tabs.query({url:'http://127.0.0.1:8899/*'});
            const tab = tabs.find(t => t.url.includes('math-page.html')) || tabs[0];
            await chrome.scripting.executeScript({target:{tabId:tab.id}, world:'ISOLATED',
              func: () => { window.__afCopied = ''; navigator.clipboard.writeText = async (t) => { window.__afCopied = t; }; }});
            return 1;
          })()
        """, await_promise=True)
        eval_js(ws, HOST + ".getElementById('btnCopy').click()")
        time.sleep(0.8)
        copied = eval_js(ws_opt, """
          (async () => {
            const tabs = await chrome.tabs.query({url:'http://127.0.0.1:8899/*'});
            const tab = tabs.find(t => t.url.includes('math-page.html')) || tabs[0];
            const r = await chrome.scripting.executeScript({target:{tabId:tab.id}, world:'ISOLATED',
              func: () => window.__afCopied || ''});
            return r[0].result || '';
          })()
        """, await_promise=True) or ""
        print(f"       复制长度: {len(copied)} 字")
        check("复制包含五个分区标题", all(k in copied for k in ("考点解析", "知识点呈现", "详细解答", "易错点与验证", "延伸")), "")
        check("复制包含各知识点与小问", all(k in copied for k in ("二次函数", "判别式", "求根公式", "求两个根", "验证")), "")
    except Exception as e:
        check("复制校验", False, f"{type(e).__name__}: {e}")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
