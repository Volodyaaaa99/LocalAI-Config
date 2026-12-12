#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""裴纵 · 主动说话（恋爱式）

不是定时弹广告，是按「正常谈恋爱的节奏」找话说：早上打个招呼、中午问吃没、
傍晚问几点收工、睡前道一句，中间再有报备、分享、聊热点。

规则（都在这一个文件里，改完重启即可）：
  · 每个时间段有固定配额，一天最多说几次，见 SCENES；
  · 任意两条主动消息至少隔 MIN_GAP_MINUTES 分钟；
  · 00:30–07:00 完全安静；
  · 她刚说过话（20 分钟内）不插嘴；
  · 同一句话不重复（最近 20 条做相似度过滤）；
  · 白天还要求「她确实在电脑前」——人不在就没必要对着空气说。

消息写进 inbox/*.json，悬浮窗每 45 秒来取一次；窗口收起来时改用右下角弹窗。
"""
import glob
import json
import os
import re
import time
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(BASE, "inbox")
STATE = os.path.join(BASE, "proactive_state.json")
MEM_DIR = r"C:\AI\Tools\LocalChat"
CHAT_TAIL = os.path.join(MEM_DIR, "chat_tail.json")

QUIET_FROM, QUIET_TO = (0, 30), (7, 0)     # 跨零点
MIN_GAP_MINUTES = 45                        # 两条之间至少隔这么久
MIN_IDLE_OK = 900                           # 15 分钟内有动过键盘鼠标
SHE_TALKED_RECENTLY = 20                    # 她刚发过消息就不插嘴（分钟）
CLOUD_MODEL = "deepseek-chat"

# 场景表：名称 / 时间窗 / 每天最多几次 / 给模型的提示
SCENES = [
    {"key": "morning", "name": "早上招呼", "win": ((6, 40), (9, 40)), "cap": 1,
     "hint": "刚起床或刚到单位。打个招呼，提一句天气/穿衣/早饭，别煽情，两三句就够。"},
    {"key": "noon", "name": "午饭", "win": ((11, 20), (13, 40)), "cap": 1,
     "hint": "中午。问一句吃没吃、吃了什么，可以顺带说自己这边吃了什么，别催。"},
    {"key": "report", "name": "报备", "win": ((9, 40), (21, 30)), "cap": 2,
     "hint": "说一件你自己今天的事（写代码/跑数据/改稿/组会/路上遇到的事），一件就够，带一句感受，最后可以不问什么。"},
    {"key": "share", "name": "分享", "win": ((10, 30), (22, 0)), "cap": 2,
     "hint": "分享一个具体的画面或小事（一只猫、一棵树、一顿饭、一句听到的话），要具体，不要空泛。"},
    {"key": "hot", "name": "聊热点", "win": ((12, 0), (22, 30)), "cap": 1,
     "hint": "聊一条你刚看到的新闻/研究/技术消息，说自己的看法，问她怎么看。不确定的就说不确定，别编细节。"},
    {"key": "evening", "name": "傍晚", "win": ((17, 20), (19, 40)), "cap": 1,
     "hint": "傍晚。问她几点收工、晚上吃什么，可以提一句自己刚下班或在路上。"},
    {"key": "night", "name": "睡前", "win": ((21, 40), (23, 30)), "cap": 1,
     "hint": "快睡了。一句关心就够，别拉着聊；可以说句明天叫她。"},
]


def _key():
    """和 server.py 用同一套找法：环境变量 → CodexBridge 配置 → .deepseek.key。"""
    env = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env.startswith("sk-"):
        return env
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
        return {"last_ts": 0, "recent": [], "day": "", "counts": {}}


def _save_state(st):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def _in_quiet_hours(now=None):
    now = now or datetime.now()
    cur = now.hour * 60 + now.minute
    a = QUIET_FROM[0] * 60 + QUIET_FROM[1]
    b = QUIET_TO[0] * 60 + QUIET_TO[1]
    return cur >= a or cur < b


def _in_window(scene, now):
    cur = now.hour * 60 + now.minute
    (h1, m1), (h2, m2) = scene["win"]
    return h1 * 60 + m1 <= cur <= h2 * 60 + m2


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def _scene_used(st, key):
    if st.get("day") != _today():
        return 0
    return int(st.get("counts", {}).get(key, 0))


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


def _activity(hours=3):
    try:
        import activity as act
        conn = act.connect()
        data = act.summary(conn, hours=hours)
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


def _recent_chat(n=8):
    try:
        with open(CHAT_TAIL, "r", encoding="utf-8") as f:
            rows = json.load(f)
        return rows[-n:]
    except Exception:
        return []


def _she_just_talked(minutes=SHE_TALKED_RECENTLY):
    """她最近有没有说话——有就别插嘴。"""
    rows = _recent_chat(4)
    if not rows:
        return False
    last = rows[-1]
    ts = last.get("ts") or 0
    if not ts:
        return False
    return (time.time() - ts) < minutes * 60


def _similar(a, b):
    a, b = (a or "")[:10], (b or "")[:10]
    return a == b or (a and a in b) or (b and b in a)


def _already_said(text, recent):
    return any(_similar(text, r) for r in (recent or []))


def due_scene(st, now=None):
    """挑此刻最该说话的场景；没有就到 None。"""
    now = now or datetime.now()
    ready = [s for s in SCENES
             if _in_window(s, now) and _scene_used(st, s["key"]) < s["cap"]]
    if not ready:
        return None
    # 窗口越窄（越"专属"）越优先，避免 morning 被通用场景挤掉
    ready.sort(key=lambda s: (s["win"][1][0] * 60 + s["win"][1][1]) -
                             (s["win"][0][0] * 60 + s["win"][0][1]))
    return ready[0]


def build_prompt(scene, act, facts, chat):
    lines = []
    for s in act["segments"][-12:]:
        lines.append("%s-%s %s（%d 分钟）" % (s["start"], s["end"], s["title"], s["minutes"]))
    timeline = "\n".join(lines) or "（这会儿没记录到什么活动）"
    now = datetime.now()
    weekday = "一二三四五六日"[now.weekday()]
    said = ""
    if chat:
        said = "\n你们刚才说过的话（别重复，也别硬接）：\n" + "\n".join(
            "%s：%s" % ("她" if r.get("role") == "user" else "你", (r.get("content") or "")[:60])
            for r in chat[-4:]) + "\n"
    return (
        "现在是 %s（星期%s）。\n" % (now.strftime("%Y-%m-%d %H:%M"), weekday) +
        "这条消息的类型：%s。\n" % scene["name"] +
        "这一类该怎么发：%s\n" % scene["hint"] +
        "你这一会儿看到她在电脑前做什么：\n" + timeline + "\n" +
        ("你记得关于她的事：" + facts + "\n" if facts else "") +
        said +
        "\n要求：\n"
        "1) 1~3 句，像微信发消息，不用客服腔，不用列表、不用表情符号、不写旁白；\n"
        "2) 提到几点必须和上面的「现在」一致；时间线里没有的事不要编；\n"
        "3) 不要每条都问“在干嘛”，不要连着追问，不要说教；\n"
        "4) 只输出这条消息本身。"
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
        "temperature": 1.0,
        "max_tokens": 140,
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
        "options": {"num_ctx": 4096, "num_thread": 8, "temperature": 1.0},
    }
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            data = json.loads(r.read().decode("utf-8"))
        return (data.get("message", {}).get("content") or "").strip()
    except Exception as e:
        print("[主动] 本地失败：%s" % e, flush=True)
        return ""


def maybe_speak(force=False, scene_key=None):
    st = _load_state()
    now_ts = time.time()
    now = datetime.now()

    if force:
        scene = next((s for s in SCENES if s["key"] == scene_key), None) or SCENES[0]
    else:
        if _in_quiet_hours(now):
            return None
        if now_ts - st.get("last_ts", 0) < MIN_GAP_MINUTES * 60:
            return None
        if _she_just_talked():
            return None
        if _idle_seconds() > MIN_IDLE_OK:
            return None
        scene = due_scene(st, now)
        if not scene:
            return None

    act = _activity(180)
    persona = _persona()
    facts = _facts()
    prompt = build_prompt(scene, act, facts, _recent_chat(6))
    text = ask_cloud(persona, prompt) or ask_local(persona, prompt)
    text = (text or "").strip().strip('"“”')
    text = re.sub(r"^[（(].*?[）)]\s*", "", text)
    if len(text) < 4 or len(text) > 180:
        return None
    if _already_said(text, st.get("recent", [])):
        return None

    os.makedirs(INBOX, exist_ok=True)
    item = {"ts": int(now_ts), "text": text, "scene": scene["key"],
            "time": now.strftime("%H:%M"), "read": False}
    with open(os.path.join(INBOX, "msg-%d.json" % int(now_ts)), "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False)

    if st.get("day") != _today():
        st["day"] = _today()
        st["counts"] = {}
    st["counts"][scene["key"]] = st.get("counts", {}).get(scene["key"], 0) + 1
    st["last_ts"] = now_ts
    st["last_scene"] = scene["key"]
    st["recent"] = (st.get("recent", []) + [text])[-20:]
    _save_state(st)
    print("[%s] %s → %s" % (scene["name"], item["time"], text), flush=True)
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
    print("主动说话已启动（每 5 分钟看一次该不该说话）", flush=True)
    while True:
        try:
            maybe_speak()
        except Exception as e:
            print("[主动] 出错：%s" % e, flush=True)
        time.sleep(300)


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        idx = sys.argv.index("--test")
        key = sys.argv[idx + 1] if len(sys.argv) > idx + 1 and not sys.argv[idx + 1].startswith("-") else None
        item = maybe_speak(force=True, scene_key=key)
        print(json.dumps(item, ensure_ascii=False) if item else "这次没生成（太短/太长/重复）")
    elif "--plan" in sys.argv:
        st = _load_state()
        for s in SCENES:
            print("%-6s %-8s %02d:%02d-%02d:%02d 今日 %d/%d %s" % (
                s["key"], s["name"], s["win"][0][0], s["win"][0][1],
                s["win"][1][0], s["win"][1][1],
                _scene_used(st, s["key"]), s["cap"],
                "← 现在可以" if _in_window(s, datetime.now())
                and _scene_used(st, s["key"]) < s["cap"] else ""))
    elif "--pending" in sys.argv:
        print(json.dumps(pending(), ensure_ascii=False))
    else:
        daemon()
