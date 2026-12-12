#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""裴纵 · 桌面消息弹窗（仿微信）

用法：
    pythonw toast.py "消息正文" ["小标题"]

设计要点：
  * 无边框、始终置顶、右下角出现，8 秒后自己消失；
  * 点一下就收起并把悬浮窗叫到前面，等于"点开消息"；
  * 只是独立的一次性小进程：悬浮窗那边一条消息起一个，互不影响，
    弹窗崩了也不会连累主程序。
"""

import os
import sys
import ctypes
import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
AVATAR = r"C:\AI\Tools\LocalChat\avatar.png"
WIDGET_TITLE = "裴纵"

BG = "#FFFFFF"
EDGE = "#D8DEE9"
NAME_FG = "#1F2328"
TEXT_FG = "#3A4048"
TIME_FG = "#9AA3AE"


def _dpi_scale():
    """返回屏幕缩放比例（200% 屏返回 2.0）。"""
    try:
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        except Exception:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        dpi = user32.GetDpiForSystem()
        return max(1.0, dpi / 96.0)
    except Exception:
        return 1.0


def _focus_widget():
    """把裴纵悬浮窗叫到最前面。"""
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        hwnd = user32.FindWindowW(None, WIDGET_TITLE)
        if hwnd:
            user32.ShowWindow(ctypes.c_void_p(hwnd), 9)      # SW_RESTORE
            user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    except Exception:
        pass


def show(text, subtitle="", seconds=None):
    if seconds is None:
        try:
            seconds = float(os.environ.get("PEIZONG_TOAST_SECONDS", "8"))
        except Exception:
            seconds = 8.0
    scale = _dpi_scale()
    width = int(360 * scale)
    # 微信那种小卡片：最多三行，行数多了卡片就往下长一点，不会被截断
    body = text if len(text) <= 63 else text[:62] + "…"
    per_line = 20
    lines = max(1, min(3, (len(body) + per_line - 1) // per_line))
    height = int((78 + (lines - 1) * 26) * scale)

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=EDGE)          # 外圈当作 1px 描边

    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    x = sw - width - int(24 * scale)
    y = sh - height - int(72 * scale)     # 让开任务栏
    root.geometry(f"{width}x{height}+{x}+{y}")

    card = tk.Frame(root, bg=BG)
    card.place(x=1, y=1, width=width - 2, height=height - 2)

    # 头像
    try:
        from PIL import Image, ImageTk
        size = int(48 * scale)
        img = Image.open(AVATAR).convert("RGB").resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        from PIL import ImageDraw
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        out = Image.new("RGB", (size, size), BG)
        out.paste(img, (0, 0), mask)
        photo = ImageTk.PhotoImage(out)
        lab = tk.Label(card, image=photo, bg=BG, bd=0)
        lab.image = photo
        lab.place(x=int(14 * scale), y=int(14 * scale))
    except Exception:
        pass

    # 注意：Tk 的字号是按"点"算的，会被系统 DPI 再放大一次；
    # 这里的坐标已经是物理像素，所以字号一律用负数（Tk 把负数当像素）。
    tk.Label(card, text="裴纵", bg=BG, fg=NAME_FG, bd=0, anchor="w",
             font=("Microsoft YaHei UI", -int(19 * scale), "bold")
             ).place(x=int(74 * scale), y=int(12 * scale))

    tk.Label(card, text=subtitle, bg=BG, fg=TIME_FG, bd=0, anchor="w",
             font=("Microsoft YaHei UI", -int(13 * scale))
             ).place(x=int(132 * scale), y=int(17 * scale))

    tk.Label(card, text=body, bg=BG, fg=TEXT_FG, bd=0, justify="left",
             anchor="nw", wraplength=width - int(100 * scale),
             font=("Microsoft YaHei UI", -int(17 * scale))
             ).place(x=int(74 * scale), y=int(44 * scale),
                     width=width - int(92 * scale), height=height - int(50 * scale))

    def close(_event=None):
        try:
            root.destroy()
        except Exception:
            pass

    def open_chat(_event=None):
        close()
        _focus_widget()

    for w in (root, card) + tuple(card.winfo_children()):
        w.bind("<Button-1>", open_chat)

    root.after(int(seconds * 1000), close)
    root.mainloop()


if __name__ == "__main__":
    msg = sys.argv[1] if len(sys.argv) > 1 else ""
    sub = sys.argv[2] if len(sys.argv) > 2 else ""
    if not msg:
        sys.exit(0)
    show(msg, sub)
