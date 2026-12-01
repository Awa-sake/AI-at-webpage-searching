#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本号递增。只改 manifest.json，输出新版本号（方便 shell 捕获）。

用法:
  python tools/bump_version.py            # patch: 1.0.1 -> 1.0.2
  python tools/bump_version.py minor      # 1.0.1 -> 1.1.0
  python tools/bump_version.py major      # 1.0.1 -> 2.0.0
  python tools/bump_version.py --set 1.2.3
"""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MANIFEST = os.path.join(ROOT, "manifest.json")


def parse(v):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", v.strip())
    if not m:
        raise SystemExit(f"版本号格式不合法: {v!r}（需要 x.y.z）")
    return tuple(int(x) for x in m.groups())


def main():
    with open(MANIFEST, encoding="utf-8") as f:
        mf = json.load(f)
    cur = parse(mf["version"])

    args = sys.argv[1:]
    if not args or args[0] == "patch":
        new = (cur[0], cur[1], cur[2] + 1)
    elif args[0] == "minor":
        new = (cur[0], cur[1] + 1, 0)
    elif args[0] == "major":
        new = (cur[0] + 1, 0, 0)
    elif args[0] == "--set" and len(args) > 1:
        new = parse(args[1])
    else:
        raise SystemExit(__doc__)

    ver = ".".join(str(x) for x in new)
    if new <= cur:
        raise SystemExit(f"新版本 {ver} 不大于当前 {mf['version']}")

    mf["version"] = ver
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(mf, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(ver)
    return 0


if __name__ == "__main__":
    sys.exit(main())
