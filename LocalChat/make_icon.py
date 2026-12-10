# -*- coding: utf-8 -*-
"""生成 Q 版手绘风格的「小光」图标，并导出 ico。"""
import math
from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

CREAM = (250, 238, 221, 255)
CREAM2 = (243, 225, 203, 255)
INK = (74, 55, 40, 255)
PINK = (240, 168, 166, 150)
LEAF = (126, 176, 122, 255)
LEAF_D = (96, 146, 94, 255)

cx, cy = S // 2, int(S * 0.56)
r = int(S * 0.335)

# 身体：微微不规则的圆（手绘感靠两层轻微错位实现）
d.ellipse([cx - r - 6, cy - r + 2, cx + r - 2, cy + r + 6], fill=CREAM2)
d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CREAM, outline=INK, width=18)
# 左下角补一笔，像铅笔勾线没接严
d.arc([cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2], 200, 250, fill=INK, width=14)

# 头顶小芽
sx, sy = cx + int(S * 0.02), cy - r - int(S * 0.01)
d.line([(sx, sy + 26), (sx, sy - 24)], fill=INK, width=15)
d.ellipse([sx + 4, sy - 92, sx + 120, sy - 16], fill=LEAF, outline=INK, width=12)
d.ellipse([sx - 112, sy - 78, sx - 6, sy - 6], fill=LEAF_D, outline=INK, width=12)

# 眼睛
ex, ey = int(S * 0.085), int(S * 0.055)
for dx in (-int(S * 0.115), int(S * 0.115)):
    d.ellipse([cx + dx - ex, cy - ey - int(S * 0.05), cx + dx + ex, cy - ey + int(S * 0.055)], fill=INK)
    # 高光
    d.ellipse([cx + dx - ex + 10, cy - ey - int(S * 0.04), cx + dx - ex + 44, cy - ey - int(S * 0.005)],
              fill=(255, 255, 255, 235))

# 腮红
for dx in (-int(S * 0.185), int(S * 0.185)):
    d.ellipse([cx + dx - 52, cy + 34, cx + dx + 52, cy + 34 + 50], fill=PINK)

# 嘴：小弧线笑
d.arc([cx - 62, cy + 22, cx + 62, cy + 116], 20, 160, fill=INK, width=16)

# 描边收尾：外圈再轻描一次，强调手绘
d.ellipse([cx - r - 3, cy - r - 2, cx + r + 3, cy + r + 2], outline=(120, 96, 74, 120), width=5)

img.save(r"C:\AI\Tools\LocalChat\icon_q.png")
# ico 多尺寸
sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
img.save(r"C:\AI\Tools\LocalChat\icon_q.ico", format="ICO", sizes=sizes)
print("已生成 icon_q.png 与 icon_q.ico")
