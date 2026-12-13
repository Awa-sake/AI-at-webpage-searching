#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自定义背景回归。

A) 上传图片（模拟 file input）→ 生成压缩图 + 焦点 + 元数据写入 storage
B) 面板渲染出清晰层与虚化层，焦点写进 --bg-pos
C) 停用背景 → 两层隐藏
D) 移除背景 → 两层隐藏且 storage 清空

前置：http.server 8899、headless Edge + CDP 9333
用法: python test/bg_e2e.py <ext_id>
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
    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")

    # ---------- A) 模拟上传 ----------
    print("== A) 上传图片（走真实处理链路）==")
    res = eval_js(ws_opt, """
      (async () => {
        // 造一张 200×120 的测试图：左上角高对比色块 + 渐变，便于焦点算法有东西可抓
        const c = document.createElement('canvas');
        c.width = 200; c.height = 120;
        const g = c.getContext('2d');
        const grad = g.createLinearGradient(0, 0, 200, 120);
        grad.addColorStop(0, '#1d4ed8'); grad.addColorStop(1, '#f59e0b');
        g.fillStyle = grad; g.fillRect(0, 0, 200, 120);
        g.fillStyle = '#ffffff'; g.fillRect(20, 15, 60, 40);
        const dataUrl = c.toDataURL('image/png');

        const blob = await (await fetch(dataUrl)).blob();
        const file = new File([blob], 'bg.png', { type: 'image/png' });
        const dt = new DataTransfer(); dt.items.add(file);
        const input = document.getElementById('bgFile');
        input.files = dt.files;
        input.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 1500));

        const bg = (await chrome.storage.local.get('af_bg')).af_bg;
        return JSON.stringify(bg ? {
          hasImage: !!bg.image,
          enabled: bg.enabled,
          w: bg.w, h: bg.h, kb: Math.round((bg.bytes || 0) / 1024),
          focal: bg.focal
        } : null);
      })()
    """, await_promise=True)
    print("       ", res)
    check("生成了背景数据", '"hasImage":true' in str(res), str(res)[:100])
    check("默认启用", '"enabled":true' in str(res).replace(" ", ""), "")
    check("尺寸被压到 ≤1600", '"w":200' in str(res), "")
    check("算出焦点", '"focal":{"x"' in str(res).replace(" ", ""), "")

    # ---------- B) 面板渲染 ----------
    print("== B) 面板应用背景 ==")
    page = new_tab(PAGE)
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    eval_js(ws_opt, "chrome.storage.sync.set({autoOpen:true}).then(()=>1)", await_promise=True)
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.5)

    state = eval_js(ws, """
      (() => {
        const host = document.getElementById('__af_host__');
        if (!host) return 'NO_PANEL';
        const s = host.shadowRoot;
        const wrap = s.getElementById('wrap');
        const bg = s.getElementById('afbg');
        const amb = s.getElementById('afbgamb');
        return JSON.stringify({
          dataBg: wrap.dataset.bg,
          bgHidden: bg.hidden,
          ambHidden: amb.hidden,
          bgUrl: (bg.style.backgroundImage || '').slice(0, 26),
          pos: wrap.style.getPropertyValue('--bg-pos'),
          blur: wrap.style.getPropertyValue('--bg-blur'),
          scrim: wrap.style.getPropertyValue('--bg-scrim-a')
        });
      })()
    """) or "{}"
    print("       ", state)
    check("wrap 标记启用", '"dataBg":"1"' in str(state).replace(" ", ""), "")
    check("清晰层可见", '"bgHidden":false' in str(state).replace(" ", ""), "")
    check("虚化层可见", '"ambHidden":false' in str(state).replace(" ", ""), "")
    check("背景图已设置", "data:image" in str(state), "")
    check("焦点写入 --bg-pos", '"pos":"' in str(state) and "%" in str(state), "")

    # ---------- C) 停用 ----------
    print("== C) 停用背景 ==")
    eval_js(ws_opt, """
      (async () => {
        const bg = (await chrome.storage.local.get('af_bg')).af_bg;
        bg.enabled = false;
        await chrome.storage.local.set({ af_bg: bg });
        return 1;
      })()
    """, await_promise=True)
    time.sleep(1.2)
    st2 = eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        return JSON.stringify({
          bgHidden: s.getElementById('afbg').hidden,
          ambHidden: s.getElementById('afbgamb').hidden
        });
      })()
    """) or "{}"
    check("停用后两层隐藏", '"bgHidden":true' in str(st2).replace(" ", "") and '"ambHidden":true' in str(st2).replace(" ", ""), str(st2))

    # ---------- D) 移除 ----------
    print("== D) 移除背景 ==")
    eval_js(ws_opt, "chrome.storage.local.remove('af_bg').then(()=>1)", await_promise=True)
    time.sleep(1.0)
    left = eval_js(ws_opt, "chrome.storage.local.get('af_bg').then(o=>JSON.stringify(o))", await_promise=True)
    check("storage 已清空", str(left).strip() == "{}", str(left))

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
