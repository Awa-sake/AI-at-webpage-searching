#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 Key 清洗：脏 key（带引号 / Bearer / 空格）在直连模式下应仍能正常工作。

用法: python test/key_sanitize.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js, pick  # noqa: E402

HOST = "document.getElementById('__af_host__').shadowRoot"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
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


def run_case(ws_opt, ws_page, label, raw_key, expect_ok):
    """把脏 key 直接写进 storage.local（绕过保存时的清洗），然后提问。"""
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.local.set({{af_direct_key: {json.dumps(raw_key)}}});
        return 1;
      }})()
    """, await_promise=True)
    ws_page.call("Page.navigate", {"url": "http://127.0.0.1:8899/test-page.html"})
    time.sleep(2.0)
    eval_js(ws_page, HOST + ".getElementById('btnPage').click()")

    ans = ""
    for _ in range(90):
        time.sleep(0.5)
        ans = eval_js(ws_page,
            "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        if "请求失败" in ans or (len(ans) > 40 and "读取题目" not in ans):
            break

    got_ok = "请求失败" not in ans and len(ans) > 40
    check(f"{label} → {'应成功' if expect_ok else '应失败'}", got_ok == expect_ok,
          ans[:80].replace("\n", " "))
    if not expect_ok:
        check(f"{label} → 错误里有排查提示", "引号" in ans or "Bearer" in ans or "API Key" in ans,
              ans[:100].replace("\n", " "))


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    cfg = json.load(open(os.path.join(ROOT, "relay", "config.json"), encoding="utf-8-sig"))
    key = cfg["api_key"]

    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{
          mode: 'direct',
          directBase: {json.dumps(cfg['upstream_base_url'])},
          directModel: {json.dumps(cfg['model'])},
          autoOpen: true, cache: false
        }});
        return 1;
      }})()
    """, await_promise=True)

    page = new_tab("http://127.0.0.1:8899/test-page.html")
    time.sleep(2.2)
    ws_page = WS(page["webSocketDebuggerUrl"])
    ws_page.call("Page.enable")
    ws_page.call("Runtime.enable")

    run_case(ws_opt, ws_page, "干净 key", key, True)
    run_case(ws_opt, ws_page, "双引号包裹", '"' + key + '"', True)
    run_case(ws_opt, ws_page, "单引号+空格", " '" + key + "' ", True)
    run_case(ws_opt, ws_page, "Bearer 前缀", "Bearer " + key, True)
    run_case(ws_opt, ws_page, "错误 key（对照）", "sk-invalid-0000000000000000000000000", False)

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
