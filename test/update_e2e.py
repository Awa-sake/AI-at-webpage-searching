#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""更新自检回归。

覆盖：
  A) 更新源版本更高 → 返回 update，面板出现「发现新版本」提示条
  B) 点「忽略」→ 写入 skippedVersion，提示条消失
  C) 源版本与当前相同 → 不提示
  D) 非 https 更新源 → 明确拒绝

前置：http.server 8899（test/ 目录）、headless Edge + CDP 9333
用法: python test/update_e2e.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
PAGE = "http://127.0.0.1:8899/test-page.html"
NEWER = "http://127.0.0.1:8899/update-newer.json"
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
    ws_opt = WS(new_tab(f"chrome-extension://{ext_id}/src/options.html")["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    cur = eval_js(ws_opt, "chrome.runtime.getManifest().version")
    print(f"   当前版本 v{cur}")

    # ---------- A) 更高版本 ----------
    print("== A) 源版本更高 ==")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{updateUrl:{json.dumps(NEWER)}, autoCheckUpdate:true,
          skippedVersion:'', updateIntervalHours:6, autoOpen:true}});
        await chrome.storage.local.remove('af_update_checked_at');
        return 1;
      }})()
    """, await_promise=True)
    r = eval_js(ws_opt,
        "chrome.runtime.sendMessage({type:'AF_CHECK_UPDATE', force:true}).then(x=>JSON.stringify(x))",
        await_promise=True) or "{}"
    print("       ", str(r)[:160])
    check("检测到新版本", '"update":{"version":"9.9.9"' in str(r).replace(" ", ""), str(r)[:80])
    check("返回下载地址", "example.com" in str(r), "")

    ws = WS(new_tab(PAGE)["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)
    bar = eval_js(ws, HOST + ".getElementById('afupdate')") or {}
    visible = eval_js(ws, "!" + HOST + ".getElementById('afupdate').hidden")
    text = eval_js(ws, HOST + ".getElementById('afupdate').textContent") or ""
    check("面板显示更新提示条", visible is True, text[:60])
    check("提示条含新版本号", "9.9.9" in text, "")

    # ---------- B) 忽略 ----------
    print("== B) 点「忽略」==")
    eval_js(ws, HOST + '.querySelector(\'[data-upd="skip"]\').click()')
    time.sleep(1.0)
    skipped = eval_js(ws_opt,
        "chrome.storage.sync.get('skippedVersion').then(o=>o.skippedVersion)", await_promise=True)
    hidden = eval_js(ws, HOST + ".getElementById('afupdate').hidden")
    check("写入 skippedVersion", skipped == "9.9.9", str(skipped))
    check("提示条已隐藏", hidden is True, str(hidden))

    r2 = eval_js(ws_opt,
        "chrome.runtime.sendMessage({type:'AF_CHECK_UPDATE', force:true}).then(x=>JSON.stringify(x))",
        await_promise=True) or "{}"
    check("忽略后不再提示", '"update":null' in str(r2).replace(" ", ""), str(r2)[:100])

    # ---------- C) 同版本 ----------
    print("== C) 源版本与当前相同 ==")
    same = {"version": cur, "notes": "same"}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update-same.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(same, f, ensure_ascii=False)
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({updateUrl:'http://127.0.0.1:8899/update-same.json', skippedVersion:''});
        await chrome.storage.local.remove('af_update_checked_at');
        return 1;
      })()
    """, await_promise=True)
    r3 = eval_js(ws_opt,
        "chrome.runtime.sendMessage({type:'AF_CHECK_UPDATE', force:true}).then(x=>JSON.stringify(x))",
        await_promise=True) or "{}"
    check("同版本不提示", '"update":null' in str(r3).replace(" ", ""), str(r3)[:100])

    # ---------- D) 非 https ----------
    print("== D) 非 https 更新源 ==")
    eval_js(ws_opt,
        "chrome.storage.sync.set({updateUrl:'http://example.com/update.json'}).then(()=>1)",
        await_promise=True)
    r4 = eval_js(ws_opt,
        "chrome.runtime.sendMessage({type:'AF_CHECK_UPDATE', force:true}).then(x=>JSON.stringify(x))",
        await_promise=True) or "{}"
    check("拒绝非 https 源", "insecure-url" in str(r4), str(r4)[:100])

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
