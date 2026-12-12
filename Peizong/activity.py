#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
裴纵 · 活动记录器（本地、离线、可关闭）

它做什么：
  每 20 秒看一眼「现在最前面那个窗口是谁、标题是什么」，把时间点记到本地数据库里。
  不做截图、不记录键盘、不联网上传。

为什么要它：
  裴纵要能回答「我昨天下午在干什么」，就必须有这种时间线；靠猜是不行的。

隐私保护（默认开启）：
  1. 标题命中黑名单（密码/银行/支付/隐私…）→ 直接丢弃，不写库；
  2. 你离开电脑超过 5 分钟（无键盘鼠标输入）→ 不记录；
  3. 只存「时间 + 程序名 + 窗口标题」，30 天后自动删除；
  4. 随时可以 `python activity.py --pause` 暂停、`--resume` 恢复。

用法：
  pythonw activity.py            后台常驻（开机自启用的就是这个）
  python activity.py --summary 24    打印最近 24 小时的时间线
  python activity.py --pause / --resume / --status
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "activity.db")
PAUSE_FLAG = os.path.join(BASE, "activity.paused")

SAMPLE_GAP = 20              # 采样间隔（秒）
IDLE_LIMIT = 300             # 离开超过这个秒数就不记
RETENTION_DAYS = 30          # 数据保留天数
MERGE_GAP = 600              # 同一程序相邻片段间隔小于这个秒数就合并
MIN_SEGMENT = 40             # 短于这个秒数的片段不展示（两次采样≈40秒）

# 命中这些词的窗口一律不记录
BLACKLIST = (
    "密码", "password", "passwd", "银行", "支付", "支付宝", "微信支付",
    "隐私", "无痕", "incognito", "inprivate", "验证码", "身份证", "保险",
    "1password", "bitwarden", "keepass", "lastpass", "密钥", "wallet",
)

# 这些窗口记录但没有信息量，统计时按低优先级处理
NOISE_PROCS = {"explorer.exe", "searchhost.exe", "shellexperiencehost.exe"}

# 进程名 → 人话，时间线里好读
APP_NAMES = {
    "winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PPT",
    "wps.exe": "WPS", "wpp.exe": "WPS 演示", "et.exe": "WPS 表格",
    "msedge.exe": "Edge", "chrome.exe": "Chrome", "firefox.exe": "Firefox",
    "code.exe": "VS Code", "pycharm64.exe": "PyCharm", "notepad.exe": "记事本",
    "notepad++.exe": "Notepad++", "acrobat.exe": "Acrobat", "acrord32.exe": "Acrobat",
    "sumatrapdf.exe": "PDF", "wechat.exe": "微信", "weixin.exe": "微信",
    "qq.exe": "QQ", "dingtalk.exe": "钉钉", "wxwork.exe": "企业微信",
    "explorer.exe": "资源管理器", "typora.exe": "Typora", "obsidian.exe": "Obsidian",
    "deepseek harness.exe": "DeepSeek Harness", "pythonw.exe": "裴纵",
    "python.exe": "Python", "pwsh.exe": "PowerShell", "windowsterminal.exe": "终端",
    "cmd.exe": "命令行", "mstsc.exe": "远程桌面", "vlc.exe": "VLC",
}

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def idle_seconds():
    """系统闲置了多少秒（距最后一次键盘/鼠标输入）。"""
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    return (kernel32.GetTickCount() - info.dwTime) / 1000.0


def foreground():
    """返回 (进程名, 窗口标题)；拿不到就返回 ("", "")。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    title = buf.value.strip()

    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = ""
    if pid.value:
        # PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(0x1000, False, pid.value)
        if handle:
            try:
                path = ctypes.create_unicode_buffer(1024)
                size = wt.DWORD(1024)
                # QueryFullProcessImageNameW 不需要 psapi，权限要求也低
                if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                    proc = os.path.basename(path.value).lower()
            finally:
                kernel32.CloseHandle(handle)
    return proc, title


def is_private(title):
    t = (title or "").lower()
    return any(w in t for w in BLACKLIST)


def connect():
    os.makedirs(BASE, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    # WAL：记录器在写、服务在读，两边不互相锁
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
    except Exception:
        pass
    conn.execute("""CREATE TABLE IF NOT EXISTS samples(
        ts INTEGER NOT NULL,
        proc TEXT,
        title TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts)")
    conn.commit()
    return conn


def paused():
    return os.path.exists(PAUSE_FLAG)


def record_once(conn):
    """采一次样。返回写没写进去。"""
    if paused():
        return False
    if idle_seconds() > IDLE_LIMIT:
        return False
    proc, title = foreground()
    if not title or is_private(title):
        return False
    if proc in ("activity.exe",) or (proc.startswith("python") and "activity" in title):
        return False
    conn.execute("INSERT INTO samples(ts, proc, title) VALUES(?,?,?)",
                 (int(time.time()), proc, title[:300]))
    return True


def cleanup(conn):
    cut = int(time.time()) - RETENTION_DAYS * 86400
    conn.execute("DELETE FROM samples WHERE ts < ?", (cut,))


def coarse_title(proc, title):
    """把冗长的窗口标题压成能读的短标题。"""
    t = title.strip().lstrip("#").strip()
    # 浏览器：优先取页面标题（通常在第一段）
    if proc in ("msedge.exe", "chrome.exe", "firefox.exe", "360se.exe"):
        for sep in (" - ", " | ", " — "):
            if sep in t:
                t = t.split(sep)[0]
                break
    if " — " in t:
        t = t.split(" — ")[0]
    for tail in (" - 记事本", " - Notepad", " - Microsoft Word", " - Word",
                 " - PowerPoint", " - Excel", " - WPS Office", " - 微信"):
        if t.endswith(tail):
            t = t[: -len(tail)]
    return t[:60]


def segments(conn, hours=24, now=None):
    """把采样点合并成「时间段」。"""
    now = now or time.time()
    start = int(now - hours * 3600)
    rows = conn.execute(
        "SELECT ts, proc, title FROM samples WHERE ts >= ? ORDER BY ts", (start,)
    ).fetchall()
    out = []
    cur = None
    for ts, proc, title in rows:
        key = (proc, coarse_title(proc, title))
        if cur and key == cur["key"] and ts - cur["end"] <= MERGE_GAP:
            cur["end"] = ts
            continue
        if cur:
            out.append(cur)
        cur = {"key": key, "start": ts, "end": ts}
    if cur:
        out.append(cur)

    result = []
    for s in out:
        dur = max(s["end"] - s["start"] + SAMPLE_GAP, SAMPLE_GAP)
        if dur < MIN_SEGMENT:
            continue
        result.append({
            "start": datetime.fromtimestamp(s["start"]).strftime("%H:%M"),
            "end": datetime.fromtimestamp(s["end"]).strftime("%H:%M"),
            "proc": s["key"][0],
            "title": s["key"][1],
            "minutes": max(1, int(round(dur / 60.0))),
            "_ts": s["start"],
        })
    return result


def summary(conn, hours=24):
    segs = segments(conn, hours)
    total = {}
    for s in segs:
        total[s["title"]] = total.get(s["title"], 0) + s["minutes"]
    top = sorted(total.items(), key=lambda kv: -kv[1])[:6]
    return {"hours": hours, "segments": segs, "top": top,
            "total_minutes": sum(s["minutes"] for s in segs)}


def brief(hours=24, max_lines=14, max_chars=1200):
    """给模型看的紧凑版时间线：一行一段，太长就截断。"""
    try:
        conn = connect()
        data = summary(conn, hours)
        conn.close()
    except Exception as e:
        return "（活动记录暂时读不到：%s）" % e

    lines = []
    for s in data["segments"]:
        lines.append("%s-%s %s（%d 分钟）" % (s["start"], s["end"], s["title"], s["minutes"]))
    if not lines:
        return "（最近 %d 小时没有活动记录）" % hours

    # 段落太多时保留最长的那些，按时间排序
    if len(lines) > max_lines:
        keep = sorted(data["segments"], key=lambda s: -s["minutes"])[:max_lines]
        keep.sort(key=lambda s: s["_ts"])
        lines = ["%s-%s %s（%d 分钟）" % (s["start"], s["end"], s["title"], s["minutes"])
                 for s in keep]
        lines.append("（还有若干零碎片段未列出）")

    top = "、".join("%s %d分钟" % (k, v) for k, v in data["top"][:4] if k)
    if top:
        lines.append("合计最花时间：" + top)

    text = "\n".join(lines)
    return text[:max_chars]


def daemon():
    conn = connect()
    last_cleanup = 0
    print("活动记录已启动，数据库：%s" % DB_PATH, flush=True)
    while True:
        try:
            if record_once(conn):
                conn.commit()
            now = time.time()
            if now - last_cleanup > 3600:
                cleanup(conn)
                conn.commit()
                last_cleanup = now
        except Exception as e:
            print("采样出错：%s" % e, flush=True)
            try:
                conn.close()
            except Exception:
                pass
            time.sleep(5)
            conn = connect()
        time.sleep(SAMPLE_GAP)


def main():
    argv = sys.argv[1:]
    if "--pause" in argv:
        open(PAUSE_FLAG, "w").write(datetime.now().isoformat())
        print("已暂停记录。")
        return
    if "--resume" in argv:
        if os.path.exists(PAUSE_FLAG):
            os.remove(PAUSE_FLAG)
        print("已恢复记录。")
        return
    if "--status" in argv:
        conn = connect()
        n = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        first = conn.execute("SELECT MIN(ts) FROM samples").fetchone()[0]
        conn.close()
        print("暂停中" if paused() else "记录中")
        print("采样点 %d 条，最早 %s" % (
            n, datetime.fromtimestamp(first).strftime("%Y-%m-%d %H:%M") if first else "无"))
        return
    if "--summary" in argv:
        i = argv.index("--summary")
        hours = 24
        if i + 1 < len(argv):
            try:
                hours = int(argv[i + 1])
            except ValueError:
                pass
        conn = connect()
        data = summary(conn, hours)
        conn.close()
        for s in data["segments"]:
            print("%s-%s  %s（%d 分钟）" % (s["start"], s["end"], s["title"], s["minutes"]))
        print("—— 合计 %d 分钟" % data["total_minutes"])
        return
    if "--brief" in argv:
        print(brief())
        return
    print(json.dumps({"db": DB_PATH, "gap": SAMPLE_GAP}, ensure_ascii=False))
    daemon()


if __name__ == "__main__":
    main()
