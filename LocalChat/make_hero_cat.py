# -*- coding: utf-8 -*-
"""把"鲨鱼兜帽小猫"做成透明图标。

踩过的两个坑（都记在这里，免得以后重犯）：

1. 这张图背景是**两种颜色**：上面浅蓝天空、下面米白纸面。用"四角取一个背景色"
   会把地面当成角色，抠不干净。
2. 试过"从边缘逐像素区域生长"（相邻色差小于阈值就并入），结果水彩的柔边
   让生长一路爬进了猫的毛里，整只猫被抠没了（透明 90%）。

最后用的是**两色连通判断**：分别取天空色和地面色，只有颜色接近这两者、
并且**和图片边缘连通**的像素才算背景。角色的白毛虽然也很浅，但被轮廓线
围在里面，从边缘走不进去，于是完整的保留下来。
"""
import os
from collections import deque

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
CANVAS = 1024
SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
TOL = 20   # 与天空/地面色的最大色差


def cut_border(img, pad=4, thresh=70):
    """裁掉四周可能存在的深色细边框。"""
    a = np.array(img.convert("RGB"))
    if a.shape[0] > pad * 2 and a.shape[1] > pad * 2:
        a = a[pad:-pad, pad:-pad]
    dark = (a.max(axis=2) < thresh)
    for _ in range(6):
        changed = False
        if dark.shape[0] > 2 and dark[0, :].mean() > 0.3:
            a, dark = a[1:], dark[1:]; changed = True
        if dark.shape[0] > 2 and dark[-1, :].mean() > 0.3:
            a, dark = a[:-1], dark[:-1]; changed = True
        if dark.shape[1] > 2 and dark[:, 0].mean() > 0.3:
            a, dark = a[:, 1:], dark[:, 1:]; changed = True
        if dark.shape[1] > 2 and dark[:, -1].mean() > 0.3:
            a, dark = a[:, :-1], dark[:, :-1]; changed = True
        if not changed:
            break
    return Image.fromarray(a)


def flood_from_border(mask):
    """把 mask 中与四条边连通的区域标出来。"""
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


def dilate(mask, r=1):
    out = mask.copy()
    for _ in range(r):
        m = out.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                m |= np.roll(np.roll(out, dy, axis=0), dx, axis=1)
        out = m
    return out


def build(src, name, tol=TOL):
    img = cut_border(Image.open(src))
    rgb = np.array(img.convert("RGB")).astype(np.int16)
    h, w, _ = rgb.shape

    sky = np.median(np.concatenate([rgb[:30, :].reshape(-1, 3),
                                    rgb[:, :30].reshape(-1, 3)]), axis=0)
    ground = np.median(rgb[-25:, :].reshape(-1, 3), axis=0)

    d_sky = np.sqrt(((rgb - sky) ** 2).sum(axis=2))
    d_ground = np.sqrt(((rgb - ground) ** 2).sum(axis=2))
    bg = flood_from_border((d_sky < tol) | (d_ground < tol))

    alpha = np.full((h, w), 255, np.uint8)
    alpha[bg] = 0
    band = dilate(bg, 2) & ~bg       # 只在外沿做 2px 半透明，主体一点不动
    alpha[band] = 110

    out = Image.fromarray(np.dstack([np.array(img.convert("RGB")), alpha]), "RGBA")
    box = out.getbbox()
    if box:
        out = out.crop(box)
    side = max(out.size)
    pad = int(side * 0.05)
    canvas = Image.new("RGBA", (side + pad * 2,) * 2, (0, 0, 0, 0))
    canvas.paste(out, ((canvas.size[0] - out.size[0]) // 2,
                       (canvas.size[1] - out.size[1]) // 2), out)
    canvas = canvas.resize((CANVAS, CANVAS), Image.LANCZOS)
    canvas.resize((512, 512), Image.LANCZOS).save(os.path.join(HERE, f"hero_{name}.png"))
    canvas.save(os.path.join(HERE, f"hero_{name}.ico"), format="ICO", sizes=SIZES)
    a = np.array(canvas)[:, :, 3]
    print(f"hero_{name}: 透明 {100 - (a > 200).mean() * 100:.1f}%")


if __name__ == "__main__":
    build(os.path.join(HERE, "src_cat2.png"), "cat")
    im = Image.open(os.path.join(HERE, "hero_cat.png")).convert("RGBA")
    bgc = Image.new("RGBA", im.size, (255, 0, 255, 255))
    bgc.alpha_composite(im)
    bgc.convert("RGB").save(os.path.join(HERE, "check_cat.png"))
