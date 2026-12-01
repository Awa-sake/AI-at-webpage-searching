#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把第三方 vendored 库改成"被动模式"（只在我们调用时才工作）。

highlight.js 的浏览器包在加载时会注册 DOMContentLoaded → highlightAll，
在 content script 里会顺手把**页面自身**的代码块也高亮（往页面 DOM 注入 span），
这是不该有的副作用。这里把那行自动注册去掉，只保留 hljs.highlightElement 手动调用。

用法: python tools/patch_vendor.py
幂等：已经打过补丁的文件会跳过。
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HLJS = os.path.join(ROOT, "src", "vendor", "hljs", "highlight.min.js")

# 压缩后的代码里可能夹换行/空格，用正则匹配
AUTO = re.compile(
    r'window\.addEventListener\(\s*["\']DOMContentLoaded["\']\s*,\s*'
    r'\(\(\)\s*=>\s*\{\s*N\s*&&\s*w\(\)\s*\}\)\s*,\s*!1\s*\)'
)


def main():
    if not os.path.exists(HLJS):
        print("找不到", HLJS)
        return 1
    with open(HLJS, encoding="utf-8") as f:
        s = f.read()

    if "/* af-patched" in s:
        print("已打过补丁，跳过")
        return 0

    new, n = AUTO.subn("void 0", s)
    if n == 0:
        print("!! 没找到自动高亮注册代码，highlight.js 版本可能变了，请手动确认")
        return 2

    new = "/* af-patched: 去掉 DOMContentLoaded 自动高亮，避免影响宿主页面 */\n" + new
    with open(HLJS, "w", encoding="utf-8") as f:
        f.write(new)
    print(f"已打补丁：移除 {n} 处自动高亮注册 -> {os.path.relpath(HLJS, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
