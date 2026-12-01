#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 AnswerFloat 是否已装进某个 Edge 配置文件，并给出下一步动作。

用法:
  python tools/check-installed.py            # 查所有配置文件
  python tools/check-installed.py Default    # 只查某个
"""
import json
import os
import sys

UD = os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Edge", "User Data")
MARK = "answer-float-ext"
EXT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def load_prefs(profile):
    """解压加载(location=4)的扩展记在 Secure Preferences，商店扩展也可能在 Preferences。
    两份都读，优先 Secure Preferences。"""
    base = os.path.join(UD, profile)
    for fn in ("Secure Preferences", "Preferences"):
        p = os.path.join(base, fn)
        if not os.path.exists(p):
            continue
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            raw = f.read()
        try:
            d = json.loads(raw)
        except Exception:
            d = {"__raw__": raw}
        st = ((d.get("extensions") or {}).get("settings") or {}) if "__raw__" not in d else {}
        if st:
            d["__source__"] = fn
            return d
        if "__raw__" in d and MARK in raw:
            return d
    return None


def profiles():
    out = []
    if not os.path.isdir(UD):
        return out
    for name in os.listdir(UD):
        if name == "Default" or name.startswith("Profile "):
            if os.path.isdir(os.path.join(UD, name)):
                out.append(name)
    return sorted(out, key=lambda n: (n != "Default", n))


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    print(f"扩展目录: {EXT_DIR}")
    print(f"manifest 存在: {os.path.exists(os.path.join(EXT_DIR, 'manifest.json'))}")
    print(f"Edge 用户数据: {UD}\n")

    found_any = False
    for prof in profiles():
        if only and prof != only:
            continue
        prefs = load_prefs(prof)
        if prefs is None:
            print(f"[{prof}] 没找到 Preferences / Secure Preferences")
            continue
        if "__raw__" in prefs:
            hit = MARK in prefs["__raw__"]
            print(f"[{prof}] 配置文件解析失败（Edge 正在运行会写锁），文本匹配 {MARK}: {hit}")
            found_any = found_any or hit
            continue

        src = prefs.get("__source__", "?")
        settings = (prefs.get("extensions") or {}).get("settings") or {}
        ours = {
            k: v for k, v in settings.items()
            if MARK in json.dumps(v, ensure_ascii=False).lower()
            or MARK in str(v.get("path", "")).lower()
        }
        total = len(settings)
        if ours:
            found_any = True
            print(f"[{prof}] 已安装 {len(ours)} 个本扩展（{src} 共 {total} 条）:")
            for k, v in ours.items():
                loc = v.get("location")
                loc_txt = {1: "商店", 4: "解压加载", 10: "crx"}.get(loc, str(loc))
                print(f"    id={k}")
                print(f"    path={v.get('path')}")
                print(f"    location={loc} ({loc_txt})  from_webstore={v.get('from_webstore')}")
                print(f"    disable_reasons={v.get('disable_reasons')}  state={v.get('state')}")
        else:
            print(f"[{prof}] 未安装（{src} 共 {total} 条，均不含 {MARK}）")

    print()
    if found_any:
        print("结论: 已安装。若界面看不到，检查 edge://extensions 是否处于「开发人员模式」。")
    else:
        print("结论: 还没装。下一步在 Edge 里手动加载一次（见 README 2.1）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
