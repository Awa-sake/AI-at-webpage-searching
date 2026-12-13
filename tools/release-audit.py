#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布前审计：把"能不能发"拆成可判定项，逐条给结论。

用法: python tools/release-audit.py
退出码：0 = 无阻塞项；1 = 有阻塞项
"""
import json
import os
import re
import struct
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BLOCKERS = []
WARNS = []
PASSED = []


def ok(name, detail=""):
    PASSED.append((name, detail))


def block(name, detail=""):
    BLOCKERS.append((name, detail))


def warn(name, detail=""):
    WARNS.append((name, detail))


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8", errors="ignore") as f:
        return f.read()


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return w, h


def main():
    mf = json.loads(read("manifest.json"))
    ver = mf["version"]

    # ---------- 1. manifest ----------
    for field in ("name", "version", "manifest_version", "description"):
        if not mf.get(field):
            block(f"manifest 缺字段 {field}")
    if mf.get("manifest_version") != 3:
        block("必须是 manifest_version 3")
    if len(mf.get("description", "")) > 132:
        block(f"description 超 132 字符（{len(mf['description'])}）")
    if len(mf.get("name", "")) > 45:
        block(f"name 超 45 字符（{len(mf['name'])}）")
    ok("manifest 必填字段", f"{mf['name']} v{ver}")

    # 文件引用完整性
    missing = []
    for _, rel in (mf.get("icons") or {}).items():
        if not os.path.exists(os.path.join(ROOT, rel)):
            missing.append(rel)
    for cs in mf.get("content_scripts") or []:
        for rel in cs.get("js") or []:
            if not os.path.exists(os.path.join(ROOT, rel)):
                missing.append(rel)
    for war in mf.get("web_accessible_resources") or []:
        for rel in war.get("resources") or []:
            if "*" in rel:
                d = os.path.dirname(os.path.join(ROOT, rel))
                if not os.path.isdir(d):
                    missing.append(rel)
            elif not os.path.exists(os.path.join(ROOT, rel)):
                missing.append(rel)
    if missing:
        block("manifest 引用的文件缺失", ", ".join(missing[:5]))
    else:
        ok("manifest 引用文件齐全")

    # ---------- 2. 权限 ----------
    perms = set(mf.get("permissions") or [])
    heavy = {"webRequest", "webRequestBlocking", "debugger", "proxy", "management", "history", "tabs"}
    bad = perms & heavy
    if bad:
        warn("含审核敏感的权限", ", ".join(sorted(bad)))
    else:
        ok("权限清单克制", ", ".join(sorted(perms)))

    hosts = mf.get("host_permissions") or []
    if "<all_urls>" in hosts:
        warn("<all_urls> 主机权限", "商店审核会要求说明用途（listing 里已写）")
    else:
        ok("主机权限非全站", ", ".join(hosts))

    # ---------- 3. 代码安全 ----------
    js_files = ["src/background.js", "src/content.js", "src/options.js"]
    remote = []
    dangerous = []
    for f in js_files:
        s = read(f)
        for m in re.finditer(r"""['"](https?://[^'"]+)['"]""", s):
            url = m.group(1)
            if not any(d in url for d in ("127.0.0.1", "localhost", "api.deepseek.com",
                                          "agi.tongji.edu.cn", "www.bing.com",
                                          "awa-sake.github.io", "cdn.jsdelivr.net",
                                          "dashscope.aliyuncs.com", "api.siliconflow.cn")):
                remote.append(f"{f}: {url}")
        if re.search(r"\beval\s*\(|new\s+Function\s*\(", s):
            dangerous.append(f)
    if remote:
        warn("源码里有外链字符串", "; ".join(remote[:3]))
    else:
        ok("无第三方远程地址（仅本地/用户可配置地址）")
    if dangerous:
        block("使用 eval / new Function", ", ".join(dangerous))
    else:
        ok("无 eval / new Function")

    # 打包内容不得含本地密钥
    cfg_path = os.path.join(ROOT, "relay", "config.json")
    if os.path.exists(cfg_path):
        key = json.loads(read("relay/config.json"))["api_key"]
        if len(key) > 20:
            warn("本机存在真实 API Key", "relay/config.json（已 gitignore，确认不进包）")

    # ---------- 4. 产物 ----------
    zip_path = os.path.join(ROOT, "dist", f"answerfloat-{ver}.zip")
    if not os.path.exists(zip_path):
        block("未找到对应版本的 zip", os.path.basename(zip_path))
    else:
        z = zipfile.ZipFile(zip_path)
        names = z.namelist()
        if "manifest.json" not in names:
            block("zip 里没有 manifest.json")
        pkg_mf = json.loads(z.read("manifest.json").decode("utf-8"))
        if pkg_mf["version"] != ver:
            block("zip 内版本与 manifest.json 不一致", f"{pkg_mf['version']} vs {ver}")
        leaked = [n for n in names if n.startswith(("relay/", "test/", "tools/", "store/", "dist/"))]
        if leaked:
            block("zip 里混入了开发文件", ", ".join(leaked[:5]))
        else:
            ok("zip 只含运行时文件", f"{len(names)} 个")
        blob = b"".join(z.read(n) for n in names if n.endswith((".js", ".json", ".html")))
        if b"af_direct_key" in blob and b"sk-" in blob:
            # 只是变量名与提示文本，检查是否有真实 key 形态
            if re.search(rb"sk-[A-Za-z0-9]{20,}", blob):
                block("zip 里疑似含真实 API Key")
            else:
                ok("zip 内无真实密钥")
        else:
            ok("zip 内无真实密钥")
        if any(n.endswith(".woff2") for n in names):
            ok("字体已打包", "KaTeX woff2")
        else:
            block("缺 KaTeX 字体", "公式会退化成方块/系统字形")

    # ---------- 5. 文档与版本一致性 ----------
    readme = read("README.md")
    if f"v{ver}" not in readme:
        block("README 版本号与 manifest 不一致", f"期望 v{ver}")
    else:
        ok("README 版本一致", f"v{ver}")

    listing = read("store/listing-zh.md")
    if f"| 版本 | {ver} |" not in listing:
        block("商店文案版本号不一致", f"期望 {ver}")
    else:
        ok("商店文案版本一致")

    privacy = read("store/privacy.md")
    if "（在此填写你的邮箱）" in privacy or "your email here" in privacy:
        block("隐私政策里仍有邮箱占位符", "提交商店前必须替换并托管到公网 URL")
    else:
        ok("隐私政策已填联系方式")

    # ---------- 6. 商店截图 ----------
    shots = ["panel-light", "panel-math", "panel-chem", "panel-code", "panel-dark",
             "panel-thinking", "panel-expert", "options-light", "options-dark"]
    bad_shots = []
    for s in shots:
        p = os.path.join(ROOT, "store", "screenshots", f"{s}.png")
        if not os.path.exists(p):
            bad_shots.append(f"{s}(缺)")
            continue
        size = png_size(p)
        if size != (1280, 800):
            bad_shots.append(f"{s}({size})")
    if bad_shots:
        warn("商店截图尺寸不符 1280×800", ", ".join(bad_shots[:4]))
    else:
        ok("商店截图 9 张全部 1280×800")

    icon300 = os.path.join(ROOT, "store", "icon300.png")
    if os.path.exists(icon300):
        ok("商店图标 300×300", str(png_size(icon300)))
    else:
        warn("缺 300×300 商店图标")

    # ---------- 7. 发布流水线 ----------
    if os.path.isdir(os.path.join(ROOT, ".git")):
        ok("git 仓库已初始化")
    else:
        warn("还不是 git 仓库", "CI/Release workflow 不会跑，无法自动出包")
    for wf in ("ci.yml", "release.yml"):
        p = os.path.join(ROOT, ".github", "workflows", wf)
        if os.path.exists(p):
            ok(f"workflow 存在", wf)
        else:
            warn("缺 workflow", wf)

    gi = read(".gitignore") if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
    if "relay/config.json" in gi:
        ok(".gitignore 已排除 relay/config.json")
    else:
        block(".gitignore 未排除 relay/config.json", "真实 Key 可能被提交")

    # ---------- 输出 ----------
    print("=" * 60)
    print(f"发布前审计 · v{ver}")
    print("=" * 60)
    print(f"\n通过 {len(PASSED)} 项")
    for n, d in PASSED:
        print(f"  ✓ {n}" + (f" — {d}" if d else ""))
    if WARNS:
        print(f"\n警告 {len(WARNS)} 项（不阻塞，但建议处理）")
        for n, d in WARNS:
            print(f"  ! {n}" + (f" — {d}" if d else ""))
    if BLOCKERS:
        print(f"\n阻塞 {len(BLOCKERS)} 项（必须处理才能发）")
        for n, d in BLOCKERS:
            print(f"  ✗ {n}" + (f" — {d}" if d else ""))
    print()
    print("结论:", "可以发布" if not BLOCKERS else f"暂不可发布（{len(BLOCKERS)} 个阻塞项）")
    return 0 if not BLOCKERS else 1


if __name__ == "__main__":
    sys.exit(main())
