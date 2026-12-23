#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自定义背景 · 动图 / 视频回归（v1.7.0）。

A) 上传 GIF：原样保存（不被压成 JPEG），面板背景是 GIF data URL
B) 上传 WebM：原样保存，面板出现两个静音循环视频（清晰层 + 氛围层），确实在播放
C) 停用背景：视频暂停并隐藏
D) 移除背景：storage 清空

前置：http.server 8899（test/ 目录）、headless Edge + CDP 9333
用法: python test/bg_dynamic_e2e.py <ext_id>
"""
import base64
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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


def upload(ws, b64, mime, name, wait_ms=2200):
    # 配置页要在前台，后台标签会节流视频元数据加载
    try:
        ws.call("Page.bringToFront")
    except Exception:
        pass
    time.sleep(0.3)
    js = f"""
      (async () => {{
        const b64 = {json.dumps(b64)};
        const bin = atob(b64); const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        const blob = new Blob([arr], {{type: {json.dumps(mime)}}});
        const file = new File([blob], {json.dumps(name)}, {{type: {json.dumps(mime)}}});
        const dt = new DataTransfer(); dt.items.add(file);
        const input = document.getElementById('bgFile');
        input.files = dt.files;
        input.dispatchEvent(new Event('change'));
        // 轮询直到处理完成（视频首次解码可能较慢）
        const t0 = Date.now();
        while (Date.now() - t0 < 15000) {{
          await new Promise(r => setTimeout(r, 200));
          const h = document.getElementById('bgHint').textContent || '';
          if (!h.includes('处理中')) break;
        }}
        await new Promise(r => setTimeout(r, 400));
        const bg = (await chrome.storage.local.get('af_bg')).af_bg;
        const pv = document.querySelector('#bgPreview video');
        return JSON.stringify(bg ? {{
          kind: bg.kind, mime: bg.mime, hasImage: !!bg.image, hasVideo: !!bg.video,
          imageHead: (bg.image || '').slice(0, 22), videoHead: (bg.video || '').slice(0, 22),
          w: bg.w, h: bg.h, kb: Math.round((bg.bytes || 0) / 1024), focal: bg.focal,
          hint: document.getElementById('bgHint').textContent,
          previewImg: document.getElementById('bgPreview').style.backgroundImage.slice(0, 28),
          previewVideo: pv ? {{muted: pv.muted, loop: pv.loop, paused: pv.paused}} : null
        }} : null);
      }})()
    """
    raw = eval_js(ws, js, await_promise=True)
    return json.loads(raw)


def main():
    ext_id = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AF_EXT_ID", "")
    opt = new_tab(f"chrome-extension://{ext_id}/src/options.html")
    time.sleep(2.0)
    ws_opt = WS(opt["webSocketDebuggerUrl"])
    ws_opt.call("Runtime.enable")
    eval_js(ws_opt, """
      (async () => {
        await chrome.storage.sync.set({autoOpen:true, expertMode:false, cache:false});
        await chrome.storage.local.remove('af_bg');
        return 1;
      })()
    """, await_promise=True)

    page = new_tab(PAGE)
    time.sleep(2.0)
    ws = WS(page["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Page.navigate", {"url": PAGE})
    time.sleep(2.2)

    # ---------- A) GIF ----------
    print("== A) 动图（GIF）原样保存并作为背景 ==")
    gif_b64 = base64.b64encode(open(os.path.join(HERE, "assets", "anim.gif"), "rb").read()).decode()
    r = upload(ws_opt, gif_b64, "image/gif", "anim.gif")
    print("       ", {k: r.get(k) for k in ("kind", "mime", "hasImage", "hasVideo", "w", "h", "kb", "focal")})
    check("类型为 animated", r.get("kind") == "animated", str(r.get("kind")))
    check("保留 GIF 原数据（未转 JPEG）", r.get("mime") == "image/gif" and r.get("imageHead", "").startswith("data:image/gif"), r.get("imageHead", ""))
    check("尺寸 80×60", r.get("w") == 80 and r.get("h") == 60, f"{r.get('w')}×{r.get('h')}")
    check("算出焦点", isinstance(r.get("focal"), dict) and "x" in r.get("focal", {}), str(r.get("focal")))
    check("配置页预览用 GIF 背景", r.get("previewImg", "").startswith('url("data:image/gif'), r.get("previewImg", ""))
    ws.call("Page.bringToFront")
    time.sleep(1.2)
    st = json.loads(eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const bg = s.getElementById('afbg'), amb = s.getElementById('afbgamb');
        const v1 = s.getElementById('afbgvideo'), v2 = s.getElementById('afbgambvideo');
        return JSON.stringify({
          dataBg: s.getElementById('wrap').dataset.bg,
          bgHidden: bg.hidden, bgUrl: bg.style.backgroundImage.slice(0, 26),
          ambHidden: amb.hidden, ambUrl: amb.style.backgroundImage.slice(0, 26),
          v1Hidden: v1.hidden, v2Hidden: v2.hidden
        });
      })()
    """) or "{}")
    print("       ", st)
    check("面板启用背景", st.get("dataBg") == "1", "")
    check("清晰层/氛围层都用 GIF", st.get("bgUrl", "").startswith('url("data:image/gif') and st.get("ambUrl", "").startswith('url("data:image/gif'), st.get("bgUrl", ""))
    check("GIF 模式下视频元素隐藏", st.get("v1Hidden") is True and st.get("v2Hidden") is True, "")

    # ---------- B) 视频 ----------
    print("== B) 视频（WebM）静音循环播放 ==")
    webm_b64 = base64.b64encode(open(os.path.join(HERE, "assets", "bg.webm"), "rb").read()).decode()
    r = upload(ws_opt, webm_b64, "video/webm", "bg.webm", wait_ms=2600)
    print("       ", {k: r.get(k) for k in ("kind", "mime", "hasImage", "hasVideo", "w", "h", "kb", "videoHead", "hint")})
    check("类型为 video", r.get("kind") == "video", str(r.get("kind")))
    check("保存视频原数据", r.get("mime") == "video/webm" and r.get("videoHead", "").startswith("data:video/webm"), r.get("videoHead", ""))
    check("尺寸 160×90", r.get("w") == 160 and r.get("h") == 90, f"{r.get('w')}×{r.get('h')}")
    check("已清除旧图片", r.get("hasImage") is False, "")
    pv = r.get("previewVideo") or {}
    check("配置页预览是静音视频", pv.get("muted") is True and pv.get("loop") is True, str(pv))
    ws.call("Page.bringToFront")
    time.sleep(1.6)
    st = json.loads(eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const bg = s.getElementById('afbg'), amb = s.getElementById('afbgamb');
        const pick = (v) => ({
          hidden: v.hidden, muted: v.muted, volume: v.volume, loop: v.loop, paused: v.paused,
          t: v.currentTime, ready: v.readyState, controls: v.controls,
          src: (v.getAttribute('src') || '').slice(0, 22), fit: getComputedStyle(v).objectFit,
          pos: getComputedStyle(v).objectPosition, attrMuted: v.hasAttribute('muted')
        });
        return JSON.stringify({
          dataBg: s.getElementById('wrap').dataset.bg,
          bgUrl: bg.style.backgroundImage, bgHidden: bg.hidden, ambHidden: amb.hidden,
          v1: pick(s.getElementById('afbgvideo')), v2: pick(s.getElementById('afbgambvideo'))
        });
      })()
    """) or "{}")
    print("       ", json.dumps(st, ensure_ascii=False))
    for key, label in (("v1", "清晰层"), ("v2", "氛围层")):
        v = st.get(key, {})
        check(f"{label}视频可见且加载完成", v.get("hidden") is False and v.get("ready", 0) >= 2, f"ready={v.get('ready')}")
        check(f"{label}视频静音、无控件", v.get("muted") is True and v.get("attrMuted") is True and v.get("volume") == 0 and v.get("controls") is False, f"muted={v.get('muted')} volume={v.get('volume')}")
        check(f"{label}视频循环 + cover 裁切", v.get("loop") is True and v.get("fit") == "cover", f"loop={v.get('loop')} fit={v.get('fit')}")
        check(f"{label}视频正在播放", v.get("paused") is False, f"paused={v.get('paused')}")
        check(f"{label}视频源为 WebM", v.get("src", "").startswith("data:video/webm"), v.get("src", ""))
    check("视频模式下背景 div 不再显示图片", st.get("bgUrl", "") == "", str(st.get("bgUrl"))[:30])
    t1 = (st.get("v1") or {}).get("t", 0)
    time.sleep(0.4)
    t2 = eval_js(ws, HOST + ".getElementById('afbgvideo').currentTime") or 0
    check("播放时间在推进（确实在动，允许跨循环点）", abs(t2 - t1) > 0.05, f"{t1:.2f}s -> {t2:.2f}s")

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
    st2 = json.loads(eval_js(ws, """
      (() => {
        const s = document.getElementById('__af_host__').shadowRoot;
        const v1 = s.getElementById('afbgvideo'), v2 = s.getElementById('afbgambvideo');
        return JSON.stringify({
          bgHidden: s.getElementById('afbg').hidden, ambHidden: s.getElementById('afbgamb').hidden,
          v1Hidden: v1.hidden, v1Paused: v1.paused, v2Hidden: v2.hidden, v2Paused: v2.paused
        });
      })()
    """) or "{}")
    check("停用后图层隐藏、视频暂停", st2.get("bgHidden") is True and st2.get("ambHidden") is True and st2.get("v1Hidden") is True and st2.get("v2Hidden") is True and st2.get("v1Paused") is True and st2.get("v2Paused") is True, str(st2))

    # ---------- D) 移除 ----------
    print("== D) 移除背景 ==")
    eval_js(ws_opt, "chrome.storage.local.remove('af_bg').then(()=>1)", await_promise=True)
    time.sleep(1.0)
    left = eval_js(ws_opt, "chrome.storage.local.get('af_bg').then(o=>JSON.stringify(o))", await_promise=True)
    check("storage 已清空", str(left).strip() == "{}", str(left))
    check("面板背景已关闭", eval_js(ws, HOST + ".getElementById('wrap').dataset.bg") == "0", "")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
