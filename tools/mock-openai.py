#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 mock OpenAI 兼容服务，用于在没有任何真实 Key 的情况下验证直连链路。

  GET  /v1/models            -> 模型列表
  POST /v1/chat/completions  -> 按 system prompt 判断专家/普通模式，流式返回带 LaTeX 的答案

用法: python tools/mock-openai.py [--port 8898]
"""
import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["deepseek-chat", "mock-vision"]

NORMAL = (
    "答案：**C**\n\n"
    "推理要点：\n"
    "1. 由 $x^2+1>0$ 恒成立，可排除 A、B；\n"
    "2. 代入得 $\\frac{1}{2}$ 与题干一致；\n"
    "3. 故答案为 C。\n"
)

MATH = (
    "答案：\n"
    "1. $\\displaystyle\\int_0^1 x^2\\,dx=\\frac{1}{3}$\n"
    "2. $x^2-5x+6=0$ 的解为 $x=2$ 或 $x=3$\n"
    "3. $(a+b)^2-(a-b)^2=4ab$\n"
    "4. $\\displaystyle\\lim_{x\\to0}\\frac{\\sin x}{x}=1$\n\n"
    "推理要点：\n"
    "1. 积分：$\\int x^2dx=\\frac{x^3}{3}$，代入上下限得 $\\frac13-0=\\frac13$。\n"
    "2. 方程：判别式 $\\Delta=25-24=1$，由求根公式 $x=\\frac{5\\pm1}{2}$，得 $x=2,3$。\n"
    "3. 化简：展开相减得 $(a^2+2ab+b^2)-(a^2-2ab+b^2)=4ab$。\n"
    "4. 极限：这是重要极限，$\\lim_{x\\to0}\\frac{\\sin x}{x}=1$。\n"
)

CHEM = (
    "答案：\n"
    "1. $\\ce{2H2 + O2 ->[点燃] 2H2O}$\n"
    "2. $\\ce{Ba^2+ + SO4^2- -> BaSO4 v}$\n"
    "3. $2\\,\\mathrm{mol}$ 水中氢原子数约为 $2.41\\times10^{24}$\n\n"
    "推理要点：\n"
    "1. 先配平：氢 4 个、氧 2 个，系数比为 2:1:2。\n"
    "2. 硫酸与氢氧化钡：$\\ce{H2SO4 + Ba(OH)2 -> BaSO4 v + 2H2O}$。\n"
    "3. $N=2\\times2\\times6.022\\times10^{23}\\approx2.41\\times10^{24}$。\n"
)

CODE = (
    "答案：\n"
    "```python\n"
    "def fib(n):\n"
    "    a, b = 0, 1\n"
    "    for _ in range(n):\n"
    "        a, b = b, a + b\n"
    "    return a\n\n"
    "print(fib(10))  # 55\n"
    "```\n\n"
    "第二题：`[x for x in [1, 2, 3, 4] if x % 2 == 0]` → `[2, 4]`\n\n"
    "推理要点：\n"
    "1. 迭代法：从 $F(0)=0,F(1)=1$ 起累加，$n=10$ 时为 55。\n"
    "2. 列表推导式用取模判断偶奇。\n"
)


def pick_answer(user_text: str) -> str:
    t = user_text or ""
    if any(k in t for k in ("化学", "H2", "H₂", "反应", "mol", "SO4")):
        return CHEM
    if any(k in t for k in ("Python", "python", "fib", "函数", "列表")):
        return CODE
    if any(k in t for k in ("积分", "∫", "极限", "方程", "化简")):
        return MATH
    return NORMAL


EXPERT = (
    "## 一、考点解析\n"
    "- 二次函数：形如 $y=ax^2+bx+c$ 的函数，图像是抛物线。\n"
    "- 判别式：$\\Delta=b^2-4ac$，决定实根个数。\n"
    "本题属于「应用」层，考的是把条件翻译成判别式。\n\n"
    "## 二、知识点呈现\n"
    "### 1. 二次函数\n"
    "定义：形如 $y=ax^2+bx+c$ 的函数，图像是抛物线。\n"
    "最小例子：$y=x^2-5x+6$。\n\n"
    "### 2. 判别式\n"
    "定义：$\\Delta=b^2-4ac$，决定实根个数。\n"
    "常见变形：$x_1+x_2=-\\frac{b}{a}$，$x_1x_2=\\frac{c}{a}$。\n\n"
    "### 3. 求根公式\n"
    "公式：$x=\\frac{-b\\pm\\sqrt{\\Delta}}{2a}$。\n\n"
    "## 三、详细解答\n"
    "### （1）求判别式\n"
    "依据判别式，计算 $\\Delta=25-24=1>0$，所以有两个不等实根。\n\n"
    "### （2）求两个根\n"
    "由求根公式 $x=\\frac{5\\pm1}{2}$，得 $x_1=2$，$x_2=3$。\n\n"
    "### （3）验证\n"
    "代入 $x=2$：$2^2-5\\times2+6=0$，成立。\n\n"
    "## 四、易错点与验证\n"
    "- 忘记开方导致漏解；\n"
    "- 代入验证：$2^2-5\\times2+6=0$ ✔。\n\n"
    "## 五、延伸\n"
    "把常数项换成参数 $m$，讨论根的情况。\n"
)


ALIAS = (
    "## 一、考点定位\n"
    "本题考查找判别式与求根公式。\n\n"
    "## 二、知识点讲解\n"
    "1. **概念A**：这是概念 A 的定义。\n"
    "2. **概念B**：这是概念 B 的定义。\n\n"
    "## 三、详细解答\n"
    "A. 第一问：由判别式得 $\\Delta=1$。\n"
    "B. 第二问：由求根公式得 $x=2$ 或 $x=3$。\n\n"
    "## 四、易错点与验证\n"
    "忘记开方会漏解。\n\n"
    "## 五、延伸\n"
    "换参数讨论。\n\n"
    "## 六、小结\n"
    "额外小结不应成为第六个标签。\n"
)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            self._json(200, {"object": "list",
                             "data": [{"id": m, "object": "model"} for m in MODELS]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/v1/chat/completions"):
            self._json(404, {"error": "not found"})
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            self._json(400, {"error": "bad json"})
            return

        if not (self.headers.get("Authorization") or "").startswith("Bearer "):
            self._json(401, {"error": {"message": "missing api key"}})
            return

        sys_prompt = ""
        user_text = ""
        for m in req.get("messages") or []:
            if m.get("role") == "system":
                sys_prompt = m.get("content") or ""
            elif m.get("role") == "user":
                c = m.get("content")
                user_text += (c if isinstance(c, str) else json.dumps(c, ensure_ascii=False))
        if any(k in sys_prompt for k in ("专家级精讲", "考点解析", "考点定位")):
            text = ALIAS if "别名测试" in user_text else EXPERT
        else:
            text = pick_answer(user_text)

        if not req.get("stream"):
            self._json(200, {
                "id": "chatcmpl-mock", "object": "chat.completion", "model": req.get("model"),
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": text}}]
            })
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            for i in range(0, len(text), 12):
                chunk = {"choices": [{"index": 0, "delta": {"content": text[i:i + 12]}}]}
                self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
                time.sleep(0.01)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8898)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"mock OpenAI 服务: http://127.0.0.1:{a.port}/v1  （Ctrl+C 退出）")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
