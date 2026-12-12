#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
裴纵 · 主动说话

它不是定时弹广告，而是"看你一直在干活，过一会儿说一句"。

规则（都可以改）：
  · 你至少 10 分钟内动过键盘/鼠标，才算"在场"；
  · 最近 2 小时累计活动 ≥ 25 分钟，才算"有事可聊"；
  · 距上一条主动消息 ≥ 75 分钟；
  · 23:30–07:30 不说话（免得吵你睡觉）；
  · 同一句话不重复（最近 20 条做过相似度过滤）。

消息写进 inbox/*.json，悬浮窗每 45 秒来取一次，取到就当作裴纵主动发的消息显示。
"""
import glob
import json
import os
import random
import time
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(BASE, "inbox")
STATE = os.path.join(BASE, "proactive_state.json")
KEY_FILE = r"C:\AI\Tools\LocalChat\.deepseek.key"
MEM_DIR = r"C:\AI\Tools\LocalChat"

MIN_IDLE_OK = 600          # 10 分钟内动过
MIN_ACTIVE_MINUTES = 25    # 最近 2 小时至少活动这么久
MIN_GAP_MINUTES = 75       # 两条主动消息的最小间隔
QUIET_FROM, QUIET_TO = (23, 30), (7, 30)
CLOUD_MODEL = "deepseek-chat"


def _key():
    """和 server.py 用同一套找法：环境变量 → CodexBridge 配置 → .deepseek.key。"""
    env = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env.startswith("sk-"):
        return env
    import re
    for path in (r"C:\AI\Tools\CodexBridge\config.yaml",
                 os.path.join(MEM_DIR, ".deepseek.key")):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        m = re.search(r"sk-[A-Za-z0-9]{20,}", text)
        if m:
            return m.group(0)
    return ""


def _load_state():
    try:
        with open(STATE, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return {"last_ts": 0, "recent": []}


def _save_state(st):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def _in_quiet_hours(now=None):
    now = now or datetime.now()
    h, m = now.hour, now.minute
    cur = h * 60 + m
    a = QUIET_FROM[0] * 60 + QUIET_FROM[1]
    b = QUIET_TO[0] * 60 + QUIET_TO[1]
    return cur >= a or cur < b     # 跨零点


def _persona():
    try:
        with open(os.path.join(MEM_DIR, "persona.md"), "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _facts():
    try:
        with open(os.path.join(MEM_DIR, "memory", "facts.json"), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return "；".join("%s：%s" % (k, v.get("value", v) if isinstance(v, dict) else v)
                        for k, v in list(data.items())[:8])
    except Exception:
        return ""


def _activity(minutes=180):
    try:
        import activity as act
        conn = act.connect()
        data = act.summary(conn, hours=minutes / 60.0)
        conn.close()
        return data
    except Exception:
        return {"segments": [], "total_minutes": 0, "top": []}


def _idle_seconds():
    try:
        import activity as act
        return act.idle_seconds()
    except Exception:
        return 0


def _recent_chat(n=6):
    """取最近几条对话，避免说的话跟刚才重复。"""
    path = os.path.join(INBOX, "..", "chat_tail.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            rows = json.load(f)
        return rows[-n:]
    except Exception:
        return []


def _already_said(text, recent):
    """粗去重：前 8 个字相同就当作重复。"""
    head = text[:8]
    return any(head and head in r for r in recent)


def _similar(a, b):
    a, b = (a or "")[:8], (b or "")[:8]
    return a == b


def build_prompt(act, facts):
    lines = []
    for s in act["segments"][-14:]:
        lines.append("%s-%s %s（%d 分钟）" % (s["start"], s["end"], s["title"], s["minutes"]))
    timeline = "\n".join(lines) or "（最近没有记录到明显活动）"
    top = "、".join("%s %d分钟" % (k, v) for k, v in act.get("top", [])[:3] if k)
    now = datetime.now()
    weekday = "一二三四五六日"[now.weekday()]
    return (
        "现在是 %s（星期%s）。\n" % (now.strftime("%Y-%m-%d %H:%M"), weekday) +
        "你看到的时间线（最近 3 小时）：\n" + timeline + "\n" +
        ("最花时间：" + top + "\n" if top else "") +
        ("你记得关于他的事：" + facts + "\n" if facts else "") +
        "\n现在请你主动说一句话。要求：\n"
        "1) 1~2 句，像熟人发消息，不要客服腔，不要「有什么可以帮您」；\n"
        "2) 可以顺着时间线提一句他正在做的事，或提醒他歇一会儿、喝水、别熬夜；提到几点必须和上面的「现在」一致；\n"
        "3) 时间线里没有的事一律不许编，不要猜他在看什么内容；不要用列表、不要用表情符号；\n"
        "4) 只输出这句话本身。"
    )


def ask_cloud(system, user):
    key = _key()
    if not key:
        return ""
    body = json.dumps({
        "model": CLOUD_MODEL,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "stream": False,
        "temperature": 0.9,
        "max_tokens": 120,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "https://api.deepseek.com/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            data = json.loads(r.read().decode("utf-8"))
        return (data["choices"][0]["message"]["content"] or "").strip()
    except Exception as e:
        print("[主动] 云端失败：%s" % e, flush=True)
        return ""


def ask_local(system, user):
    payload = {
        "model": "qwen3:4b-instruct-2507-q4_K_M",
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "stream": False,
        "think": False,
        "options": {"num_ctx": 4096, "num_thread": 8, "temperature": 0.9},
    }
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
        return (data.get("message", {}).get("content") or "").strip()
    except Exception as e:
        print("[主动] 本地失败：%s" % e, flush=True)
        return ""


def maybe_speak(force=False):
    st = _load_state()
    now = time.time()
    if not force:
        if _in_quiet_hours():
            return None
        if now - st.get("last_ts", 0) < MIN_GAP_MINUTES * 60:
            return None
        if _idle_seconds() > MIN_IDLE_OK:
            return None
        act = _activity(180)
        if act.get("total_minutes", 0) < MIN_ACTIVE_MINUTES:
            return None
    else:
        act = _activity(180)

    persona = _persona()
    facts = _facts()
    prompt = build_prompt(act, facts)
    text = ask_cloud(persona, prompt) or ask_local(persona, prompt)
    text = (text or "").strip().strip('"“”')
    if len(text) < 4 or len(text) > 160:
        return None
    if _already_said(text, st.get("recent", [])):
        return None

    os.makedirs(INBOX, exist_ok=True)
    item = {"ts": int(now), "text": text,
            "time": datetime.now().strftime("%H:%M"), "read": False}
    with open(os.path.join(INBOX, "msg-%d.json" % int(now)), "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False)

    st["last_ts"] = now
    st["recent"] = (st.get("recent", []) + [text])[-20:]
    _save_state(st)
    print("[主动] %s → %s" % (item["time"], text), flush=True)
    return item


def pending():
    """给悬浮窗用：取最早一条没读的。"""
    os.makedirs(INBOX, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(INBOX, "msg-*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                item = json.load(f)
        except Exception:
            continue
        if not item.get("read"):
            item["path"] = path
            return item
    return None


def mark_read(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            item = json.load(f)
        item["read"] = True
        item.pop("path", None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(item, f, ensure_ascii=False)
    except Exception:
        pass


def daemon():
    print("主动说话已启动（每 10 分钟判断一次）", flush=True)
    while True:
        try:
            maybe_speak()
        except Exception as e:
            print("[主动] 出错：%s" % e, flush=True)
        time.sleep(600)


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        item = maybe_speak(force=True)
        print(item or "这次没生成（可能太短/太长/重复）")
    elif "--pending" in sys.argv:
        print(json.dumps(pending(), ensure_ascii=False))
    else:
        daemon()
