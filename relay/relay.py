#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AnswerFloat 本地中继 (relay)
--------------------------------
职责:
  1) 把扩展的 /v1/chat 请求转发给任意 OpenAI 兼容上游 (OpenAI / DeepSeek / 通义 / 自建 vLLM 等)
  2) 以 SSE 原样流式回传，浏览器侧边收边渲染
  3) API Key 只存在本机 config.json，不写进扩展
  4) 未配置 Key 时进入 demo 模式，返回一段结构化示例，用于先验证 UI 与链路

用法:
  python relay/relay.py                # 读取同目录 config.json
  python relay/relay.py --port 8787
依赖: requests (已装)。无第三方 Web 框架，纯标准库。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import requests
except ImportError:
    print("需要 requests: python -m pip install requests", file=sys.stderr)
    raise

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(HERE, "config.json")
DEFAULT_CFG = {
    "upstream_base_url": "https://api.deepseek.com/v1",
    "api_key": "",
    "model": "dsv4.1flash",
    "temperature": 0.2,
    "max_tokens": 4096,
    "host": "127.0.0.1",
    "port": 8787,
    "timeout": 120,
    "vision": True,
    "allow_client_model": False,
}
WRITABLE = set(DEFAULT_CFG) - {"host", "port"}


def load_cfg() -> dict:
    cfg = dict(DEFAULT_CFG)
    for name in ("config.json", "config.example.json"):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            # utf-8-sig: 容忍记事本/PowerShell 写出的 BOM
            with open(p, "r", encoding="utf-8-sig") as f:
                cfg.update(json.load(f))
            break
    return cfg


def save_cfg(patch: dict) -> dict:
    """把白名单字段写回 config.json，并热更新内存配置。"""
    clean = {k: v for k, v in patch.items() if k in WRITABLE}
    if "temperature" in clean:
        clean["temperature"] = max(0.0, min(2.0, float(clean["temperature"])))
    if "max_tokens" in clean:
        clean["max_tokens"] = max(64, min(8192, int(clean["max_tokens"])))
    if "timeout" in clean:
        clean["timeout"] = max(10, min(600, int(clean["timeout"])))
    if "upstream_base_url" in clean:
        clean["upstream_base_url"] = str(clean["upstream_base_url"]).strip().rstrip("/")
    if "vision" in clean:
        clean["vision"] = bool(clean["vision"])

    disk = {}
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8-sig") as f:
                disk = json.load(f)
        except Exception:
            disk = {}
    disk.update(clean)
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(disk, f, ensure_ascii=False, indent=2)
    CFG.update(clean)
    return disk


def public_cfg() -> dict:
    """给前端看的配置：api_key 只回显尾 4 位。"""
    key = str(CFG.get("api_key", "")).strip()
    is_set = bool(key) and key not in PLACEHOLDERS
    shown = (("*" * 8) + key[-4:]) if (is_set and len(key) > 4) else ("已设置" if is_set else "")
    out = dict(CFG)
    out["api_key"] = ""
    out["api_key_masked"] = shown
    out["api_key_set"] = is_set
    out["demo"] = not is_set
    return out


CFG = load_cfg()


def clean_key(raw) -> str:
    """去掉误粘进来的引号 / Bearer 前缀 / 零宽字符 / 内部空白。

    常见事故：把 JSON 里的 "sk-xxx"（带引号）或 "Bearer sk-xxx" 整段贴进配置，
    上游会返回 403「密钥不存在」，很难排查。
    """
    k = str(raw or "")
    k = re.sub(r"[\u200b-\u200d\ufeff]", "", k).strip()
    k = re.sub(r"^Bearer\s+", "", k, flags=re.I).strip()
    k = re.sub(r"^[\"'`\u201c\u201d\u2018\u2019]+", "", k)
    k = re.sub(r"[\"'`\u201c\u201d\u2018\u2019]+$", "", k)
    return re.sub(r"\s+", "", k)


_raw_key = str(CFG.get("api_key", ""))
CFG["api_key"] = clean_key(_raw_key)
if _raw_key and CFG["api_key"] != _raw_key.strip():
    sys.stderr.write("[relay] 注意：config.json 的 api_key 含多余引号/空格，已自动清理\n")

PLACEHOLDERS = ("", "sk-xxx", "YOUR_API_KEY", "PASTE_KEY_HERE", "ds-xxx")


def demo_mode() -> bool:
    return str(CFG.get("api_key", "")).strip() in PLACEHOLDERS


DEMO_TEXT = """**答案：C**

**推理要点**
1. 题干给出的条件可归约为两个独立约束，分别对应选项中的两组数值。
2. 代入 A、B 后第二个约束不成立，可直接排除。
3. D 项与题干“必须满足”的表述矛盾。
4. 剩余 C 项同时满足两个约束，且量纲一致。

**提示** 当前是 demo 模式：relay/config.json 里的 api_key 还是占位符，所以返回的是示例文本。填入真实 Key 与 upstream_base_url 后即为真实模型输出。"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # 关闭 keep-alive，便于流式直接写
    server_version = "AnswerFloatRelay/0.1"

    # ---------- 基础 ----------
    def log_message(self, fmt, *args):  # 精简日志
        sys.stderr.write("[relay] %s - %s\n" % (self.address_string(), fmt % args))

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")

    def _json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _sse_head(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self._cors()
        self.end_headers()

    @staticmethod
    def _sse(text: str) -> bytes:
        payload = json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False)
        return ("data: " + payload + "\n\n").encode("utf-8")

    @staticmethod
    def _sse2(content: str, reasoning: str) -> bytes:
        d = {}
        if content:
            d["content"] = content
        if reasoning:
            d["reasoning"] = reasoning
        payload = json.dumps({"choices": [{"delta": d}]}, ensure_ascii=False)
        return ("data: " + payload + "\n\n").encode("utf-8")

    # ---------- 路由 ----------
    def do_OPTIONS(self):
        # 用 200 + Content-Length: 0，而不是 204：HTTP/1.0 close 定界下 204 会被部分浏览器判为无效预检
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.send_header("Access-Control-Max-Age", "600")
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json(200, {
                "ok": True,
                "demo": demo_mode(),
                "model": CFG.get("model"),
                "upstream": CFG.get("upstream_base_url"),
            })
        elif self.path.startswith("/v1/models"):
            # 透传上游模型列表，供配置页做「拉取模型列表 / 自动纠错」
            url = CFG["upstream_base_url"].rstrip("/") + "/models"
            try:
                r = requests.get(url, timeout=20, headers={
                    "Authorization": "Bearer " + str(CFG["api_key"]).strip()})
                try:
                    self._json(r.status_code, r.json())
                except Exception:
                    self._json(r.status_code, {"error": r.text[:300]})
            except Exception as e:
                self._json(502, {"error": f"upstream unreachable: {e}"})
        elif self.path.startswith("/config"):
            self._json(200, public_cfg())
        else:
            self._json(404, {"error": "not found"})

    def _test_upstream(self) -> dict:
        if demo_mode():
            return {"ok": True, "demo": True, "latency_ms": 0,
                    "note": "demo 模式：未配置 api_key，未真正请求上游"}
        url = CFG["upstream_base_url"].rstrip("/") + "/chat/completions"
        body = {"model": CFG["model"], "stream": False, "max_tokens": 16,
                "messages": [{"role": "user", "content": "ping, reply with OK"}]}
        t0 = time.time()
        try:
            r = requests.post(url, json=body, timeout=20,
                              headers={"Authorization": "Bearer " + str(CFG["api_key"]).strip(),
                                       "Content-Type": "application/json"})
            ms = int((time.time() - t0) * 1000)
            if r.status_code >= 400:
                return {"ok": False, "status": r.status_code,
                        "latency_ms": ms, "detail": r.text[:400]}
            j = r.json()
            reply = ""
            try:
                reply = j["choices"][0]["message"]["content"][:80]
            except Exception:
                reply = str(j)[:80]
            return {"ok": True, "status": r.status_code, "latency_ms": ms,
                    "model": j.get("model"), "reply": reply}
        except Exception as e:
            return {"ok": False, "latency_ms": int((time.time() - t0) * 1000),
                    "detail": f"{type(e).__name__}: {e}"}

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            req = json.loads(raw or b"{}")
        except Exception as e:
            self._json(400, {"error": f"bad json: {e}"})
            return

        if self.path.startswith("/config/test"):
            self._json(200, self._test_upstream())
            return

        if self.path.startswith("/config"):
            try:
                save_cfg(req)
            except Exception as e:
                self._json(400, {"error": f"save failed: {e}"})
                return
            self._json(200, {"ok": True, "config": public_cfg()})
            return

        if not self.path.startswith("/v1/chat"):
            self._json(404, {"error": "not found"})
            return

        sys.stderr.write("[relay] recv " + self._describe(req, len(raw)) + "\n")
        if demo_mode():
            self._stream_demo(req)
        else:
            self._stream_upstream(req)

    @staticmethod
    def _describe(req, raw_len: int) -> str:
        msgs = req.get("messages") or []
        text_len = img_bytes = 0
        imgs = 0
        for m in msgs:
            c = m.get("content")
            if isinstance(c, str):
                text_len += len(c)
            elif isinstance(c, list):
                for part in c:
                    if part.get("type") == "text":
                        text_len += len(part.get("text") or "")
                    elif part.get("type") == "image_url":
                        imgs += 1
                        u = (part.get("image_url") or {}).get("url") or ""
                        if u.startswith("data:"):
                            img_bytes += len(u) * 3 // 4
        return (f"msgs={len(msgs)} text={text_len}字 images={imgs} "
                f"img≈{img_bytes // 1024}KB payload={raw_len // 1024}KB")

    # ---------- 流式: demo ----------
    def _stream_demo(self, req):
        text = DEMO_TEXT
        if self._describe(req, 0).find("images=0") < 0:
            text = "**（demo 模式：已收到图片，未真实解析像素）**\n\n" + text
        self._sse_head()
        try:
            for i in range(0, len(text), 3):
                self.wfile.write(self._sse(text[i:i + 3]))
                self.wfile.flush()
                time.sleep(0.012)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---------- 流式: 上游 ----------
    def _stream_upstream(self, req):
        url = CFG["upstream_base_url"].rstrip("/") + "/chat/completions"
        # 模型名以 config.json 为准：扩展里的默认模型名（如 dsv4.1flash）不应覆盖真实模型
        model = req.get("model") if CFG.get("allow_client_model") else CFG["model"]
        payload = {
            "model": model or CFG["model"],
            "messages": req.get("messages") or [],
            "temperature": req.get("temperature", CFG["temperature"]),
            "max_tokens": req.get("max_tokens", CFG["max_tokens"]),
            "stream": True,
        }
        headers = {
            "Authorization": "Bearer " + str(CFG["api_key"]).strip(),
            "Content-Type": "application/json",
        }
        try:
            r = requests.post(url, json=payload, headers=headers,
                              stream=True, timeout=CFG["timeout"])
        except Exception as e:
            self._json(502, {"error": f"upstream unreachable: {e}"})
            return

        if r.status_code >= 400:
            detail = r.text[:500]
            self._json(r.status_code, {"error": "upstream error", "detail": detail})
            return

        # 上游有时用 200 返回 JSON（错误体或非流式结果），此时不能当 SSE 硬解，
        # 否则浏览器侧只会看到"空回答"。
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "event-stream" not in ctype:
            body = r.text
            try:
                j = json.loads(body)
            except Exception:
                j = None
            err = None
            if isinstance(j, dict):
                err = j.get("error") or (j.get("base_resp") or {}).get("status_msg")
            if err:
                sys.stderr.write("[relay] upstream 200 但含 error: %s\n" % str(err)[:200])
                self._json(502, {"error": "upstream returned error", "detail": str(err)[:400]})
                return
            text = ""
            if isinstance(j, dict):
                try:
                    text = j["choices"][0]["message"]["content"] or ""
                except Exception:
                    text = ""
            if not text:
                sys.stderr.write("[relay] upstream 非 SSE 且无内容: %s\n" % body[:200])
                self._json(502, {"error": "upstream returned empty/non-SSE body",
                                 "detail": body[:400]})
                return
            self._sse_head()
            self.wfile.write(self._sse(text))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            r.close()
            return

        self._sse_head()
        try:
            for raw in r.iter_lines(chunk_size=1):
                if not raw:
                    continue
                line = raw.decode("utf-8", "replace")
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if body == "[DONE]":
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    break
                try:
                    j = json.loads(body)
                except Exception:
                    continue
                ch = j.get("choices") or []
                if not ch:          # 只带 usage 的收尾块
                    continue
                d = ch[0].get("delta") or {}
                content = d.get("content") or ""
                # 推理模型（如 DeepSeek-V4.1-Flash）把思考过程放在 reasoning 里，必须一起透传
                reasoning = d.get("reasoning") or d.get("reasoning_content") or ""
                if content or reasoning:
                    self.wfile.write(self._sse2(content, reasoning))
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            r.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=CFG["host"])
    ap.add_argument("--port", type=int, default=int(CFG["port"]))
    a = ap.parse_args()

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"relay 已启动  http://{a.host}:{a.port}")
    print(f"  模式: {'DEMO (未配置 api_key)' if demo_mode() else 'UPSTREAM ' + CFG['upstream_base_url']}")
    print(f"  模型: {CFG['model']}")
    print("  Ctrl+C 退出")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
