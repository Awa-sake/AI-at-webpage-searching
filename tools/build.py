#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包可发布版本。

产物:
  dist/answerfloat-<version>.zip   → 上传商店 / 分发
  dist/unpacked/                   → 直接「加载解压缩的扩展」验收

只打包运行时需要的文件：manifest.json、src/、icons/。
relay/、test/、tools/、README 等开发文件不进包。
"""
import json
import os
import shutil
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIST = os.path.join(ROOT, "dist")
RUNTIME_FILES = ["manifest.json"]
RUNTIME_DIRS = ["src", "icons"]
# 打包时强制排除的杂项
EXCLUDE_NAMES = {".DS_Store", "Thumbs.db"}
EXCLUDE_EXT = {".pyc", ".map", ".log", ".md"}


def load_manifest():
    with open(os.path.join(ROOT, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def validate(mf):
    """检查 manifest 引用的文件是否都存在。缺文件会导致扩展直接加载失败。"""
    errors = []

    def need(rel):
        if not os.path.exists(os.path.join(ROOT, rel)):
            errors.append(f"缺少文件: {rel}")

    for _, rel in (mf.get("icons") or {}).items():
        need(rel)
    for _, rel in ((mf.get("action") or {}).get("default_icon") or {}).items():
        need(rel)
    need((mf.get("background") or {}).get("service_worker", ""))
    need(mf.get("options_page", ""))
    for cs in mf.get("content_scripts") or []:
        for rel in cs.get("js") or []:
            need(rel)
    for field in ("name", "version", "manifest_version", "description"):
        if not mf.get(field):
            errors.append(f"manifest 缺字段: {field}")
    if mf.get("manifest_version") != 3:
        errors.append("必须是 manifest_version 3")
    if len(mf.get("description", "")) > 132:
        errors.append(f"description 超过 132 字符（{len(mf['description'])}）")
    if len(mf.get("name", "")) > 45:
        errors.append(f"name 超过 45 字符（{len(mf['name'])}）")
    return errors


def collect():
    """返回 [(绝对路径, zip 内相对路径)]。"""
    out = []
    for rel in RUNTIME_FILES:
        out.append((os.path.join(ROOT, rel), rel))
    for d in RUNTIME_DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, _, files in os.walk(base):
            for fn in sorted(files):
                if fn in EXCLUDE_NAMES:
                    continue
                if os.path.splitext(fn)[1].lower() in EXCLUDE_EXT:
                    continue
                full = os.path.join(dirpath, fn)
                out.append((full, os.path.relpath(full, ROOT).replace("\\", "/")))
    return out


def main():
    mf = load_manifest()
    errs = validate(mf)
    if errs:
        print("打包前校验失败：")
        for e in errs:
            print("  -", e)
        return 1

    version = mf["version"]
    files = collect()

    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    unpacked = os.path.join(DIST, "unpacked")
    os.makedirs(unpacked, exist_ok=True)

    for src, rel in files:
        dst = os.path.join(unpacked, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

    zip_path = os.path.join(DIST, f"answerfloat-{version}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for src, rel in files:
            z.write(src, rel)

    total_raw = sum(os.path.getsize(s) for s, _ in files)
    print(f"版本      : {version}")
    print(f"文件数    : {len(files)}")
    print(f"原始大小  : {total_raw / 1024:.1f} KB")
    print(f"zip       : {zip_path} ({os.path.getsize(zip_path) / 1024:.1f} KB)")
    print(f"解压目录  : {unpacked}")
    print("\n包内清单:")
    for _, rel in files:
        print(f"  {rel}")
    print("\n验收：edge://extensions → 加载解压缩的扩展 → 选 dist/unpacked")
    print("上传：Edge 加载项 / Chrome 应用商店 → 上传 zip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
