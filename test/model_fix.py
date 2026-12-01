#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证：base URL 规范化 + 模型名自动纠错 + 500 时的提示。

用法: python test/model_fix.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HOST = "document.getElementById('__af_host__').shadowRoot"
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


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    cfg = json.load(open(os.path.join(ROOT, "relay", "config.json"), encoding="utf-8-sig"))
    base = cfg["upstream_base_url"]
    model = cfg["model"]
    key = cfg["api_key"]

    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws = WS(opt["webSocketDebuggerUrl"])
    ws.call("Runtime.enable")

    # 故意弄脏：base 带尾斜杠且缺 /v1；模型名大小写错
    dirty_base = base.replace("/v1", "") + "/"
    dirty_model = model.replace("-Flash", "-flash")
    eval_js(ws, f"""
      (async () => {{
        await chrome.storage.sync.set({{
          mode: 'direct',
          directBase: {json.dumps(dirty_base)},
          directModel: {json.dumps(dirty_model)},
          autoOpen: false, cache: false
        }});
        await chrome.runtime.sendMessage({{type:'AF_SET_DIRECT_KEY', key: {json.dumps(key)}}});
        return 1;
      }})()
    """, await_promise=True)
    ws.call("Page.reload")
    time.sleep(2.2)

    print(f"初始：base={dirty_base!r}  model={dirty_model!r}")

    print("== 测试直连（应自动纠正 base 与模型名）==")
    eval_js(ws, "document.getElementById('log').textContent='';"
                "document.getElementById('btnTestDirect').click()")
    log_text = ""
    for _ in range(40):
        time.sleep(0.5)
        log_text = eval_js(ws, "document.getElementById('log').textContent") or ""
        if "直连正常" in log_text or "直连失败" in log_text:
            break
    first = log_text.splitlines()[0] if log_text else ""
    check("直连成功", "直连正常" in log_text, first[:110])

    cur_base = eval_js(ws, "document.getElementById('directBase').value") or ""
    cur_model = eval_js(ws, "document.getElementById('directModel').value") or ""
    check("base 自动补全 /v1", cur_base.rstrip("/") == base, cur_base)
    check("模型名自动纠正", cur_model == model, cur_model)

    n_opt = eval_js(ws, "document.querySelectorAll('#modelList option').length") or 0
    check("datalist 已填充", n_opt >= 3, f"{n_opt} 个")

    print("== 错误模型名 → 提问时应给出明确提示 ==")
    eval_js(ws, f"""
      (async () => {{
        await chrome.storage.sync.set({{mode:'direct', directBase:{json.dumps(base)},
          directModel:{json.dumps('DeepSeek-V4.1-flash')}, autoOpen:true, cache:false}});
        return 1;
      }})()
    """, await_promise=True)
    page = new_tab("http://127.0.0.1:8899/test-page.html")
    time.sleep(2.2)
    ws_page = WS(page["webSocketDebuggerUrl"])
    ws_page.call("Page.enable")
    ws_page.call("Runtime.enable")
    eval_js(ws_page, HOST + ".getElementById('btnPage').click()")
    ans = ""
    for _ in range(60):
        time.sleep(0.5)
        ans = eval_js(ws_page,
            "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        if "请求失败" in ans:
            break
    check("错误里指出模型名不匹配", "模型名" in ans, ans[:130].replace("\n", " "))

    # 收尾：恢复正确配置
    eval_js(ws, f"""
      (async () => {{
        await chrome.storage.sync.set({{mode:'direct', directBase:{json.dumps(base)},
          directModel:{json.dumps(model)}}});
        return 1;
      }})()
    """, await_promise=True)

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
