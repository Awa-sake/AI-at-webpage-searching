#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取 Edge 里扩展的真实存储状态（LevelDB 里捞字符串），用于诊断直连配置。

只报告"有没有 / 长度 / 前缀"，绝不打印 key 本身。
"""
import os
import re
import sys

EXT_ID = "dnfalfomakbdcjkbfacbofcjhmlfepab"
UD = os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Edge", "User Data")

DIRS = [
    os.path.join(UD, "Default", "Local Extension Settings", EXT_ID),
    os.path.join(UD, "Default", "Sync Extension Settings", EXT_ID),
    os.path.join(UD, "Default", "Extension State"),
]

INTEREST = [
    "mode", "direct", "relay", "directBase", "directModel", "agi.tongji",
    "af_direct_key", "api_key", "base_url", "cacheDays", "defaultMode", "systemPrompt",
]


def strings(path):
    with open(path, "rb") as f:
        raw = f.read()
    # LevelDB 里 value 是 UTF-8，直接把可打印段捞出来
    out = []
    for m in re.finditer(rb"[\x20-\x7e\x80-\xff]{4,}", raw):
        try:
            out.append(m.group().decode("utf-8", "ignore"))
        except Exception:
            pass
    return out


def main():
    print(f"扩展 ID: {EXT_ID}")
    for d in DIRS:
        print(f"\n=== {os.path.relpath(d, UD)} ===")
        if not os.path.isdir(d):
            print("  (不存在)")
            continue
        for root, _, files in os.walk(d):
            for fn in sorted(files):
                p = os.path.join(root, fn)
                size = os.path.getsize(p)
                if not fn.endswith((".log", ".ldb", ".sst")):
                    continue
                print(f"  {fn}  {size} B")
                for s in strings(p):
                    low = s.lower()
                    if not any(k.lower() in low for k in INTEREST):
                        continue
                    if "af_direct_key" in low or (s.startswith("sk-") and len(s) > 20):
                        # 敏感：只报告存在与长度
                        print(f"     [key 存在] 长度 {len(s)} 前缀 {s[:3]}…")
                    else:
                        print(f"     {s[:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
