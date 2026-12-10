# -*- coding: utf-8 -*-
"""生成三只 Q 版小动物图标：小猫（粉）、小狗（蓝）、小狐狸（橙）。

统一风格：圆脸、大眼带高光、腮红、粗描边、柔和的圆形底色，
保证缩到 32px 也认得出是什么动物。
"""
import os
from PIL import Image, ImageDraw

S = 1024
INK = (74, 55, 40, 255)          # 描边：暖褐色，比纯黑柔和
OUT = 16                          # 描边粗细


def new_canvas(bg):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([42, 42, S - 42, S - 42], fill=bg)
    return img, d


def eyes(d, cx, cy, r=54, gap=112):
    for dx in (-gap, gap):
        d.ellipse([cx + dx - r, cy - r, cx + dx + r, cy + r], fill=(58, 43, 34, 255))
        # 高光：左上一点大、右下一点小，眼睛立刻"活"起来
        d.ellipse([cx + dx - r + 12, cy - r + 12, cx + dx - r + 46, cy - r + 46],
                  fill=(255, 255, 255, 245))
        d.ellipse([cx + dx + r - 34, cy + r - 30, cx + dx + r - 16, cy + r - 12],
                  fill=(255, 255, 255, 255))


def blush(d, cy, gap=196, w=62, h=34):
    for dx in (-gap, gap):
        d.ellipse([512 + dx - w, cy - h, 512 + dx + w, cy + h], fill=(246, 176, 174, 255))


def head(d, color, cy=560, rx=300, ry=286):
    d.ellipse([512 - rx, cy - ry, 512 + rx, cy + ry], fill=color, outline=INK, width=OUT)


# ---------------- 小猫：粉色 ----------------
def make_cat():
    img, d = new_canvas((255, 224, 235, 255))
    fur = (250, 216, 199, 255)
    # 耳朵（先画，后画脸盖住根部）
    for sign in (-1, 1):
        x = 512 + sign * 168
        d.polygon([(x - 118, 386), (x - 8, 186), (x + 110, 360)],
                  fill=fur, outline=INK, width=OUT)
        d.polygon([(x - 66, 348), (x - 12, 246), (x + 58, 336)],
                  fill=(240, 168, 176, 255))
    head(d, fur)
    eyes(d, 512, 566)
    # 鼻子 + 嘴
    d.ellipse([486, 638, 538, 672], fill=(232, 138, 146, 255))
    d.arc([452, 646, 512, 706], 0, 110, fill=INK, width=10)
    d.arc([512, 646, 572, 706], 70, 180, fill=INK, width=10)
    blush(d, 664)
    # 胡须
    for sign in (-1, 1):
        for i, dy in enumerate((-18, 10, 38)):
            x0 = 512 + sign * 250
            x1 = 512 + sign * (356 - i * 6)
            d.line([(x0, 646 + dy), (x1, 636 + dy + i * 4)], fill=INK, width=9)
    return img


# ---------------- 小狗：蓝色 ----------------
def make_dog():
    img, d = new_canvas((222, 238, 255, 255))
    fur = (238, 202, 163, 255)
    ear = (160, 112, 76, 255)
    # 垂耳
    for sign in (-1, 1):
        x = 512 + sign * 258
        d.ellipse([x - 78, 404, x + 78, 800], fill=ear, outline=INK, width=OUT)
    head(d, fur)
    # 眼睛周围的花斑
    d.ellipse([330, 486, 500, 646], fill=(224, 178, 132, 255))
    eyes(d, 512, 566)
    # 口鼻部
    d.ellipse([372, 618, 652, 812], fill=(249, 231, 210, 255), outline=INK, width=10)
    d.ellipse([470, 640, 554, 700], fill=(58, 43, 34, 255))
    d.arc([448, 690, 512, 748], 0, 110, fill=INK, width=10)
    d.arc([512, 690, 576, 748], 70, 180, fill=INK, width=10)
    # 小舌头
    d.ellipse([488, 736, 536, 784], fill=(240, 140, 148, 255))
    blush(d, 668, gap=214)
    return img


# ---------------- 小狐狸：橙色 ----------------
def make_fox():
    img, d = new_canvas((255, 240, 214, 255))
    fur = (244, 150, 68, 255)
    # 大尖耳
    for sign in (-1, 1):
        x = 512 + sign * 176
        d.polygon([(x - 108, 360), (x - 30, 132), (x + 104, 340)],
                  fill=fur, outline=INK, width=OUT)
        d.polygon([(x - 58, 330), (x - 26, 206), (x + 56, 320)],
                  fill=(255, 246, 238, 255))
    head(d, fur)
    # 白口鼻：窄一点，更像狐狸而不是小熊
    d.ellipse([392, 636, 632, 828], fill=(255, 247, 240, 255), outline=INK, width=10)
    eyes(d, 512, 552, r=50)
    d.ellipse([490, 664, 534, 698], fill=(58, 43, 34, 255))
    d.arc([460, 690, 512, 744], 0, 110, fill=INK, width=10)
    d.arc([512, 690, 564, 744], 70, 180, fill=INK, width=10)
    blush(d, 660, gap=244)
    return img


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    for name, fn in (("cat", make_cat), ("dog", make_dog), ("fox", make_fox)):
        im = fn()
        # 按内容裁紧再居中补边：桌面图标只有 48px 左右，
        # 原来四周留白太多，脸会显得很小，这一步让动物占满画面。
        box = im.getbbox()
        if box:
            im = im.crop(box)
        side = max(im.size)
        pad = int(side * 0.05)
        canvas = Image.new("RGBA", (side + pad * 2, side + pad * 2), (0, 0, 0, 0))
        canvas.paste(im, ((canvas.size[0] - im.size[0]) // 2,
                          (canvas.size[1] - im.size[1]) // 2), im)
        im = canvas.resize((S, S), Image.LANCZOS)
        im.resize((512, 512), Image.LANCZOS).save(os.path.join(here, f"icon_{name}.png"))
        im.save(os.path.join(here, f"icon_{name}.ico"), format="ICO", sizes=sizes)
        print(f"生成 icon_{name}.ico")
