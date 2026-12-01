#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证配置页(HTML) + 模型名 + 结果缓存。

前置: relay 在跑(日志路径经 AF_RELAY_LOG 传入), http.server 8899 在跑, headless Edge 带扩展 + CDP。
用法: python test/config_e2e.py <ext_id>
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_check import PAGE_URL, WS, eval_js, pick  # noqa: E402

RELAY = "http://127.0.0.1:8787"
LOG = os.environ.get("AF_RELAY_LOG", "")
ok_all = True


def check(name, cond, extra=""):
    global ok_all
    print(f"   {'PASS' if cond else 'FAIL'}  {name}" + (f"  -> {extra}" if extra else ""))
    if not cond:
        ok_all = False


def relay_requests():
    if not LOG or not os.path.exists(LOG):
        return -1
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        return sum(1 for line in f if "recv msgs=" in line)


def relay_cfg():
    with urllib.request.urlopen(RELAY + "/config", timeout=5) as r:
        return json.load(r)


def wait_text(ws, expr, needle, timeout=20.0):
    t0 = time.time()
    last = ""
    while time.time() - t0 < timeout:
        last = eval_js(ws, expr) or ""
        if needle in last:
            return last
        time.sleep(0.4)
    return last


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    pg = pick("page", "about:blank") or pick("page", "http://127.0.0.1") or pick("page")
    ws = WS(pg["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Emulation.setDeviceMetricsOverride",
            {"width": 1100, "height": 900, "deviceScaleFactor": 1, "mobile": False})

    print("== 配置页(HTML) ==")
    ws.call("Page.navigate", {"url": f"chrome-extension://{ext_id}/src/options.html"})
    time.sleep(2.0)

    cfg0 = relay_cfg()
    check("页面标题", eval_js(ws, "document.title").endswith("配置"), eval_js(ws, "document.title"))
    check("模型字段回填", eval_js(ws, "document.getElementById('model').value") == cfg0.get("model"),
          eval_js(ws, "document.getElementById('model').value"))
    up = eval_js(ws, "document.getElementById('upstream').value") or ""
    check("上游回填", up.startswith("http") and up == cfg0.get("upstream_base_url"), up)
    check("中继状态徽标", "在线" in (eval_js(ws, "document.getElementById('relayBadge').textContent") or ""),
          eval_js(ws, "document.getElementById('relayBadge').textContent"))
    badge = eval_js(ws, "document.getElementById('demoBadge').textContent") or ""
    check("模式徽标", ("demo" in badge) or ("真实" in badge), badge)

    print("== 写入中继配置 ==")
    eval_js(ws, "document.getElementById('temperature').value='0.4';"
                "document.getElementById('btnSaveRelay').click()")
    time.sleep(1.5)
    cfg = relay_cfg()
    check("config.json 已更新", abs(cfg.get("temperature", 0) - 0.4) < 1e-6, str(cfg.get("temperature")))
    check("模型名与中继一致", cfg.get("model") == cfg0.get("model"), cfg.get("model"))

    print("== 测试连通 ==")
    eval_js(ws, "document.getElementById('log').textContent='';"
                "document.getElementById('btnTest').click()")
    log = ""
    t0 = time.time()
    while time.time() - t0 < 60:
        log = eval_js(ws, "document.getElementById('log').textContent") or ""
        if any(k in log for k in ("连通正常", "连通失败", "demo 模式")):
            break
        time.sleep(0.5)
    ok_test = any(k in log for k in ("连通正常", "连通失败", "demo 模式"))
    check("测试按钮有反馈", ok_test, log.splitlines()[0][:90] if log else "")

    print("== 缓存 ==")
    eval_js(ws, "chrome.storage.sync.set({autoOpen:true, cache:true, cacheDays:7,"
                "relay:'http://127.0.0.1:8787', model:'dsv4.1flash'}).then(()=>1)",
            await_promise=True)
    eval_js(ws, "chrome.runtime.sendMessage({type:'AF_CACHE_CLEAR'})", await_promise=True)
    ws.call("Page.navigate", {"url": PAGE_URL})
    time.sleep(2.2)

    before = relay_requests()
    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    first = wait_text(ws,
        "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText", "答案", 120)
    check("首次回答", "答案" in first or len(first) > 80, first[:40].replace("\n", " | "))

    # 等这一轮真正结束（按钮重新可用）再点第二次，否则点击会被 disabled 吞掉
    wait_text(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('ptitle').textContent",
              "完成", 180)

    eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('btnPage').click()")
    second = wait_text(ws,
        "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText", "缓存", 60)
    check("第二次命中缓存", "来自缓存" in second, second[:40].replace("\n", " | "))
    title = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('ptitle').textContent")
    check("状态显示缓存命中", "缓存" in (title or ""), title)

    after = relay_requests()
    if before >= 0:
        # 首次请求可能因上游空回包自动重试一次，故允许 1~2 次
        check("没有为缓存结果重复请求", 1 <= after - before <= 2, f"{before} -> {after}")
    else:
        print("   INFO  未提供 AF_RELAY_LOG，跳过请求计数")

    stat = eval_js(ws, "document.getElementById('__af_host__').shadowRoot.getElementById('out').innerText")
    print("---- 最终悬浮窗 ----")
    print(stat[:260])
    print("RESULT:", "PASS" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
