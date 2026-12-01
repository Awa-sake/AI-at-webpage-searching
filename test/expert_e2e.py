#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""专家模式回归：
  A) 打开专家模式后，请求体里应带 max_tokens 与专家提示词（考点定位…）
  B) 答案应包含结构化小节
  C) 关闭专家模式后，请求体里不应再带专家提示词

用法: python test/expert_e2e.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import WS, eval_js, targets  # noqa: E402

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


def find_sw():
    for t in targets():
        if t.get("type") == "service_worker" and "/src/background.js" in (t.get("url") or ""):
            return t
    return None


def capture_request(ws_sw, timeout=25):
    """抓一条 /chat/completions 的请求体。"""
    ws_sw.send({"id": 7001, "method": "Network.enable", "params": {}})
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            msg = ws_sw.recv()
        except Exception:
            break
        if msg.get("method") == "Network.requestWillBeSent":
            p = msg["params"]
            url = p["request"]["url"]
            if "chat/completions" in url or "/v1/chat" in url:
                return p["request"].get("postData") or ""
    return ""


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    cfg = json.load(open(os.path.join(ROOT, "relay", "config.json"), encoding="utf-8-sig"))

    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")

    page = new_tab("http://127.0.0.1:8899/math-page.html")
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")

    def ask_and_wait(tag, timeout=180):
        eval_js(ws, HOST + ".getElementById('btnPage').click()")
        ans = ""
        for _ in range(timeout * 2):
            time.sleep(0.5)
            ans = eval_js(ws,
                "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
            status = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
            if "完成" in status and len(ans) > 40:
                break
            if "请求失败" in ans:
                break
        return ans

    # ---------- A) 专家模式 ----------
    print("== A) 专家模式：请求体与结构 ==")
    eval_js(ws_opt, f"""
      (async () => {{
        await chrome.storage.sync.set({{expertMode:true, cache:false, mode:'relay',
          relay:{json.dumps(cfg['upstream_base_url'] and 'http://127.0.0.1:8787')}}});
        await chrome.runtime.sendMessage({{type:'AF_CACHE_CLEAR'}});
        return 1;
      }})()
    """, await_promise=True)
    ws.call("Page.reload")
    time.sleep(2.2)

    sw = find_sw()
    ws_sw = WS(sw["webSocketDebuggerUrl"]) if sw else None
    body = ""
    if ws_sw:
        ws_sw.call("Runtime.enable")
        ws_sw.send({"id": 7000, "method": "Network.enable", "params": {}})
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    if ws_sw:
        body = capture_request(ws_sw, 20)
    print(f"   请求体长度: {len(body)}")
    check("请求体带 max_tokens", '"max_tokens"' in body, body[:80])
    check("请求体带专家提示词", "考点定位" in body, "")
    check("请求体带知识点讲解", "知识点讲解" in body, "")

    ans = ""
    for _ in range(240):
        time.sleep(0.5)
        ans = eval_js(ws,
            "(" + HOST + ".querySelector('#afanswer')||{innerText:''}).innerText") or ""
        status = eval_js(ws, HOST + ".getElementById('status').textContent") or ""
        if "完成" in status and len(ans) > 100:
            break
        if "请求失败" in ans:
            break
    hits = [k for k in ("考点", "知识点", "详细解答", "易错", "延伸") if k in ans]
    print(f"   答案 {len(ans)} 字，命中小节: {hits}")
    check("答案包含专家结构", len(hits) >= 2, f"{hits}")
    check("答案足够详细", len(ans) > 300, f"{len(ans)} 字")

    shot = ws.call("Page.captureScreenshot", {"format": "png"}, timeout=60)
    import base64
    p = os.path.join(ROOT, "test", "panel-expert.png")
    with open(p, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("   screenshot:", p)

    # ---------- C) 关闭专家模式 ----------
    print("== C) 关闭专家模式：请求体不应再带专家提示词 ==")
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({expertMode:false});
        await chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'});
        return 1;
      })()
    """, await_promise=True)
    ws.call("Page.reload")
    time.sleep(2.2)
    sw = find_sw()
    ws_sw2 = WS(sw["webSocketDebuggerUrl"]) if sw else None
    body2 = ""
    if ws_sw2:
        ws_sw2.call("Runtime.enable")
        ws_sw2.send({"id": 7002, "method": "Network.enable", "params": {}})
    eval_js(ws, HOST + ".getElementById('btnPage').click()")
    if ws_sw2:
        body2 = capture_request(ws_sw2, 20)
    print(f"   请求体长度: {len(body2)}")
    check("普通模式不带专家提示词", "考点定位" not in body2, body2[:80])
    check("普通模式不带 max_tokens", '"max_tokens"' not in body2, "")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
