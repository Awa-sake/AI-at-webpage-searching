#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成扩展图标（纯标准库，无 Pillow）。

设计: 蓝色圆角方块 + 白色对话气泡 + 蓝色问号。
用法: python tools/gen-icons.py
"""
import os
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "icons")

BG = (37, 99, 235)      # 蓝
FG = (255, 255, 255)    # 白
Q = (37, 99, 235)       # 问号用蓝色

# 8x8 问号位图
QMARK = [
    "..####..",
    ".##..##.",
    ".....##.",
    "....##..",
    "...##...",
    "...##...",
    "........",
    "...##...",
]


def rounded_alpha(x, y, size, radius):
    """圆角矩形内部返回 True。"""
    r = radius
    cx = min(max(x, r), size - 1 - r)
    cy = min(max(y, r), size - 1 - r)
    dx, dy = x - cx, y - cy
    return dx * dx + dy * dy <= r * r + 0.5


def sample(size):
    """返回 size*size 的 RGBA 行列表。"""
    radius = max(2, size // 5)
    # 气泡区域（占 56%~88%，底部留出尾巴）
    bx0, bx1 = int(size * 0.18), int(size * 0.82)
    by0, by1 = int(size * 0.20), int(size * 0.66)
    br = max(1, size // 12)

    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            if not rounded_alpha(x, y, size, radius):
                row.append((0, 0, 0, 0))
                continue
            px = BG + (255,)
            # 气泡
            if bx0 <= x <= bx1 and by0 <= y <= by1:
                inside = True
                if x < bx0 + br and y < by0 + br:
                    inside = (x - (bx0 + br)) ** 2 + (y - (by0 + br)) ** 2 <= br * br
                elif x > bx1 - br and y < by0 + br:
                    inside = (x - (bx1 - br)) ** 2 + (y - (by0 + br)) ** 2 <= br * br
                elif x < bx0 + br and y > by1 - br:
                    inside = (x - (bx0 + br)) ** 2 + (y - (by1 - br)) ** 2 <= br * br
                elif x > bx1 - br and y > by1 - br:
                    inside = (x - (bx1 - br)) ** 2 + (y - (by1 - br)) ** 2 <= br * br
                if inside:
                    px = FG + (255,)
            # 尾巴
            ty = by1
            tw = max(2, size // 8)
            if by1 < y <= by1 + tw and bx0 + tw <= x <= bx0 + tw * 3:
                k = (y - by1) / max(1, tw)
                if x >= bx0 + tw + k * tw * 0.9:
                    px = FG + (255,)
            # 问号（画在气泡内）
            qy0 = by0 + max(1, (by1 - by0) // 5)
            qh = by1 - by0 - max(2, (by1 - by0) // 3)
            qx0 = bx0 + max(1, (bx1 - bx0) // 3)
            qw = max(4, (bx1 - bx0) // 3)
            if qh >= 8 and qw >= 4:
                gx = int((x - qx0) * 8 / qw)
                gy = int((y - qy0) * 8 / qh)
                if 0 <= gx < 8 and 0 <= gy < 8 and QMARK[gy][gx] == "#":
                    px = Q + (255,)
            row.append(px)
        rows.append(row)
    return rows


def png(rows):
    size = len(rows)
    raw = b""
    for row in rows:
        raw += b"\x00" + b"".join(bytes(px) for px in row)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main():
    os.makedirs(OUT, exist_ok=True)
    for s in (16, 32, 48, 128):
        p = os.path.join(OUT, f"icon{s}.png")
        with open(p, "wb") as f:
            f.write(png(sample(s)))
        print("wrote", p, os.path.getsize(p), "bytes")

    # 商店列表用的 300×300（Edge / Chrome 后台要求的大图）
    store_dir = os.path.join(HERE, "..", "store")
    os.makedirs(store_dir, exist_ok=True)
    p300 = os.path.join(store_dir, "icon300.png")
    with open(p300, "wb") as f:
        f.write(png(sample(300)))
    print("wrote", p300, os.path.getsize(p300), "bytes")


if __name__ == "__main__":
    main()
