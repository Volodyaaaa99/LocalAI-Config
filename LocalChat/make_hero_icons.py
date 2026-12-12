# -*- coding: utf-8 -*-
"""把三张手绘骑士图做成透明背景图标。

思路（为什么不能简单地"把浅色都抠掉"）：
鸭子和小鼠身上的毛、肚子本来就很浅，如果按颜色一刀切，会把毛也抠穿。
所以改成"从图片四边往里灌水"——只有和边框连通的背景才变透明，
被轮廓围住的浅色皮毛一律保留。
"""
import os
import sys
from collections import deque

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
CANVAS = 1024
SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]


def flood_from_border(mask):
    """mask: True 表示"像背景"。从四条边把 True 的连通区域标记出来。"""
    h, w = mask.shape
    seen = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if mask[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if mask[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                q.append((ny, nx))
    return seen


def cut_border(img, thresh=60):
    """去掉图片四周偶发的黑边/扫描线。

    这几张图的左/上边有一条 1~2px 的深色边框，先统一裁掉 4px 保险，
    再逐行逐列判断"这一行是不是基本都被深色占满"，是就继续裁。"""
    a = np.array(img.convert("RGB"))
    pad = 4
    if a.shape[0] > pad * 2 and a.shape[1] > pad * 2:
        a = a[pad:-pad, pad:-pad]
    dark = (a.max(axis=2) < thresh)
    h, w = dark.shape

    def strip_rows():
        nonlocal a, dark, h
        while h > 2 and dark[0, :].mean() > 0.25:
            a, dark, h = a[1:], dark[1:], h - 1
        while h > 2 and dark[h - 1, :].mean() > 0.25:
            a, dark, h = a[:h - 1], dark[:h - 1], h - 1

    def strip_cols():
        nonlocal a, dark, w
        while w > 2 and dark[:, 0].mean() > 0.25:
            a, dark, w = a[:, 1:], dark[:, 1:], w - 1
        while w > 2 and dark[:, w - 1].mean() > 0.25:
            a, dark, w = a[:, :w - 1], dark[:, :w - 1], w - 1

    strip_rows()
    strip_cols()
    # 再收一圈 1.5%：手绘图四周本来就有留白，这样能彻底清掉残留的细边框
    h, w = a.shape[:2]
    m = max(3, int(min(h, w) * 0.015))
    if h > m * 2 + 8 and w > m * 2 + 8:
        a = a[m:h - m, m:w - m]
    return Image.fromarray(a)


def dilate(mask, r=1):
    """方形膨胀，用来做边缘羽化带（不依赖 scipy）。"""
    out = mask.copy()
    for _ in range(r):
        m = out.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                m |= np.roll(np.roll(out, dy, axis=0), dx, axis=1)
        out = m
    return out


def remove_bg(img, near=16, far=42, feather=3, blur=5):
    img = cut_border(img)
    rgb = np.array(img.convert("RGB")).astype(np.int16)
    h, w, _ = rgb.shape

    # 四角取中位数当背景色（比取单点稳）
    k = max(8, min(h, w) // 40)
    corners = np.concatenate([
        rgb[:k, :k].reshape(-1, 3), rgb[:k, -k:].reshape(-1, 3),
        rgb[-k:, :k].reshape(-1, 3), rgb[-k:, -k:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)

    # 先模糊再判断：手绘稿的轮廓线是断断续续的，原图上"从四边灌水"会顺着
    # 线条之间的缝隙漏进白毛里，把绒毛抠成筛子。模糊之后笔触连成一片，
    # 水面就被挡在角色外面了。
    from PIL import ImageFilter
    blurred = np.array(img.convert("RGB").filter(ImageFilter.GaussianBlur(blur))).astype(np.int16)
    dist_blur = np.sqrt(((blurred - bg) ** 2).sum(axis=2))
    core = flood_from_border(dist_blur < near)

    dist = np.sqrt(((rgb - bg) ** 2).sum(axis=2))
    alpha = np.full((h, w), 255, np.uint8)
    alpha[core] = 0
    # 羽化：只在背景边缘外侧几像素里做渐变，避免锯齿白边
    band = dilate(core, feather) & ~core
    if band.any():
        ramp = np.clip((dist[band] - near * 0.4) / max(1.0, far - near * 0.4), 0, 1) * 255
        alpha[band] = ramp.astype(np.uint8)

    out = np.dstack([np.array(img.convert("RGB")), alpha])
    return Image.fromarray(out, "RGBA")


def fit_square(img, canvas=CANVAS, pad_ratio=0.06):
    box = img.getbbox()
    if box:
        img = img.crop(box)
    side = max(img.size)
    pad = int(side * pad_ratio)
    out = Image.new("RGBA", (side + pad * 2, side + pad * 2), (0, 0, 0, 0))
    out.paste(img, ((out.size[0] - img.size[0]) // 2, (out.size[1] - img.size[1]) // 2), img)
    return out.resize((canvas, canvas), Image.LANCZOS)


if __name__ == "__main__":
    for name in ("duck", "mouse", "cat"):
        src = os.path.join(HERE, f"src_{name}.png")
        if not os.path.exists(src):
            print(f"缺少 {src}")
            continue
        im = fit_square(remove_bg(Image.open(src)))
        im.resize((512, 512), Image.LANCZOS).save(os.path.join(HERE, f"hero_{name}.png"))
        im.save(os.path.join(HERE, f"hero_{name}.ico"), format="ICO", sizes=SIZES)
        # 统计透明比例，确认真的抠掉了
        a = np.array(im)[:, :, 3]
        print(f"hero_{name}.ico 透明像素 {100 - (a > 200).mean() * 100:.1f}%")
