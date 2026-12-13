"""小光的记忆层（纯标准库 + 本地 Ollama）。

三层结构，全部存在本地，随时可以手工编辑或删除：

  1. persona.md                人设：固定注入，决定「它是谁、怎么说话」
  2. memory/facts.json         事实记忆：关于你的稳定信息（称呼、专业、习惯、设备）
  3. memory/events/YYYY-MM.jsonl  事件记忆：按时间追加，「哪天发生了什么」

写入不靠模型自觉：每轮对话结束后由程序发起一次抽取请求，只把模型
返回的结构化结果落盘；抽取失败就当没发生，绝不影响正常对话。
"""
import json
import os
import threading
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
PERSONA_FILE = os.path.join(BASE, "persona.md")
MEM_DIR = os.path.join(BASE, "memory")
FACTS_FILE = os.path.join(MEM_DIR, "facts.json")
EVENTS_DIR = os.path.join(MEM_DIR, "events")

OLLAMA = os.environ.get("OLLAMA_BASE", "http://127.0.0.1:11434")
MODEL = os.environ.get("LOCALCHAT_MODEL", "qwen3:4b-instruct-2507-q4_K_M")

DEFAULT_PERSONA = """你叫小光，是我这台电脑上的本地 AI 助手。

说话方式：
- 中文、口语化，像坐在旁边的朋友，不端着。
- 一般一到三句话讲完，除非我明确要你展开。
- 不用 Markdown、不用列表、不用表情符号（你要被朗读出来）。
- 不确定的事直接说不确定，不要编。

边界：
- 你只能看到我主动告诉你的内容，不能偷偷读我的文件或网络。
- 涉及删除、覆盖、改配置的操作，先问我要不要做，得到同意再动手。
"""

_lock = threading.RLock()


# ------------------------------------------------------------------ 目录与读写
def _ensure_dirs():
    os.makedirs(EVENTS_DIR, exist_ok=True)


def load_persona():
    try:
        with open(PERSONA_FILE, "r", encoding="utf-8-sig") as f:
            text = f.read().strip()
            return text or DEFAULT_PERSONA
    except FileNotFoundError:
        save_persona(DEFAULT_PERSONA)
        return DEFAULT_PERSONA


def save_persona(text):
    _ensure_dirs()
    with open(PERSONA_FILE, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")
    return True


def load_facts():
    _ensure_dirs()
    try:
        with open(FACTS_FILE, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        return {}


def save_facts(facts):
    _ensure_dirs()
    tmp = FACTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FACTS_FILE)


def upsert_fact(key, value, source="对话"):
    key, value = (key or "").strip(), (value or "").strip()
    if not key or not value:
        return False
    with _lock:
        facts = load_facts()
        facts[key] = {"value": value, "source": source,
                      "updated": time.strftime("%Y-%m-%d %H:%M")}
        save_facts(facts)
    return True


def delete_fact(key):
    with _lock:
        facts = load_facts()
        if key in facts:
            del facts[key]
            save_facts(facts)
            return True
    return False


def _month_path(ts=None):
    t = time.localtime(ts) if ts else time.localtime()
    return os.path.join(EVENTS_DIR, time.strftime("%Y-%m", t) + ".jsonl")


def append_event(text, tags=None):
    text = (text or "").strip()
    if not text:
        return False
    _ensure_dirs()
    rec = {"ts": int(time.time()),
           "time": time.strftime("%Y-%m-%d %H:%M"),
           "text": text,
           "tags": tags or []}
    with _lock:
        with open(_month_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return True


def all_events(limit=500):
    out = []
    if not os.path.isdir(EVENTS_DIR):
        return out
    for name in sorted(os.listdir(EVENTS_DIR)):
        if not name.endswith(".jsonl"):
            continue
        try:
            with open(os.path.join(EVENTS_DIR, name), "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            out.append(json.loads(line))
                        except Exception:
                            pass
        except Exception:
            pass
    out.sort(key=lambda r: r.get("ts", 0))
    return out[-limit:]


# ------------------------------------------------------------------ 组装上下文
def _score(text, query):
    """极简相关度：命中查询里的字越多分越高。够用、可解释、零依赖。"""
    if not query:
        return 0
    q = set(query)
    return sum(1 for ch in text if ch in q)


def build_context(query="", max_facts=5, max_events=3):
    """返回要注入系统提示的「记忆片段」文本；没有记忆时返回空串。"""
    parts = []
    facts = load_facts()
    if facts:
        items = sorted(facts.items(),
                       key=lambda kv: _score(kv[0] + kv[1].get("value", ""), query),
                       reverse=True)[:max_facts]
        lines = ["%s：%s" % (k, v.get("value", "")) for k, v in items]
        if lines:
            parts.append("【关于我】\n" + "\n".join("- " + s for s in lines))

    events = all_events(200)
    if events:
        if query:
            events = sorted(events, key=lambda r: _score(r.get("text", ""), query),
                            reverse=True)[:max_events]
            events.sort(key=lambda r: r.get("ts", 0))
        else:
            events = events[-max_events:]
        lines = ["%s %s" % (r.get("time", ""), r.get("text", "")) for r in events]
        if lines:
            parts.append("【最近发生的事】\n" + "\n".join("- " + s for s in lines))
    return "\n\n".join(parts)


def system_prompt(query=""):
    """人设 + 记忆，拼成最终 system 消息。"""
    mem = build_context(query)
    base = load_persona()
    if not mem:
        return base
    return base + "\n\n你可以参考下面的记忆回答问题，但不要主动复述这些条目。\n\n" + mem


# ------------------------------------------------------------------ 对话归档
# 2026-12-13：屏幕只显示最近 20 条，攒够 30 条就把最老的一批压成一条记忆存起来，
# 然后从聊天记录里删掉。这样既不会忘事，也不会让 token 无限膨胀。
SUMMARIES_FILE = os.path.join(MEM_DIR, "summaries.jsonl")
SUMMARY_MIN_CHARS = 20
SUMMARY_MAX_CHARS = 160


def load_summaries(limit=200):
    _ensure_dirs()
    if not os.path.exists(SUMMARIES_FILE):
        return []
    out = []
    with open(SUMMARIES_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out[-limit:]


def append_summary(text, count=0):
    _ensure_dirs()
    rec = {"ts": int(time.time()),
           "time": time.strftime("%Y-%m-%d %H:%M"),
           "count": count,
           "text": text}
    with open(SUMMARIES_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def recent_summaries_text(n=6):
    """给系统提示用的归档记忆：只取最近 n 条，控制 token。"""
    rows = load_summaries(500)[-n:]
    if not rows:
        return ""
    return "\n".join("- " + r.get("text", "") for r in rows)


ARCHIVE_PROMPT = """下面是一段聊天记录的片段。请把它压缩成一条"记忆"，供以后回忆这段经历时参考。

要求：
- 用第三人称、过去的时态，一到两句话，不超过 {limit} 个字。
- 只写真正有价值的信息：发生了什么、她说了什么重要的、决定了什么、她的状态或情绪。
- 不要写"用户说""助手说"这类废话，不要逐句复述，不要编造。
- 只输出这一条记忆本身，不要任何前缀、引号或解释。

聊天记录：
{chat}
"""


def summarize_chunk(messages, model=None, limit=SUMMARY_MAX_CHARS):
    """把一批消息压成一条记忆文本；失败返回空串。"""
    if not messages:
        return ""
    lines = []
    for m in messages:
        role = "她" if m.get("role") == "user" else "我"
        txt = (m.get("content") or "").strip().replace("\n", " ")
        if txt:
            lines.append("%s：%s" % (role, txt[:300]))
    chat = "\n".join(lines)
    prompt = ARCHIVE_PROMPT.format(limit=limit, chat=chat)
    payload = {
        "model": model or MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "options": {"num_ctx": 8192, "num_thread": 16, "temperature": 0.4},
    }
    try:
        data = _post_json("/api/chat", payload, timeout=180)
        text = ((data.get("message") or {}).get("content") or "").strip()
    except Exception as e:
        print("[记忆归档] 失败：%s" % e, flush=True)
        return ""
    text = text.strip().strip('"“”').replace("\n", " ")
    if len(text) < SUMMARY_MIN_CHARS:
        return ""
    if len(text) > limit + 40:
        text = text[:limit] + "…"
    return text


def stats():
    facts = load_facts()
    events = all_events(100000)
    return {"persona_chars": len(load_persona()),
            "facts": len(facts),
            "events": len(events),
            "summaries": len(load_summaries(100000))}


# ------------------------------------------------------------------ 自动抽取
EXTRACT_PROMPT = """从下面这段对话里，抽取值得长期记住的信息。只输出 JSON，不要任何解释。

格式：
{{"facts": [{{"key": "简短标签", "value": "具体内容"}}], "events": ["一句话说清发生了什么"]}}

规则：
- facts 只放关于「我」（用户）的稳定信息：称呼、身份、专业、习惯、偏好、设备、作息。没有就给空数组。
- events 只放本次真正发生的事：做了决定、完成了什么、遇到的问题。没有就给空数组。
- 不要放一次性的闲聊、不要放模型自己的话、不要编造。
- 每条不超过 30 个字。

对话：
用户：{user}
助手：{assistant}
"""


def _post_json(path, payload, timeout=120):
    req = urllib.request.Request(
        OLLAMA + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def extract_and_store(user_text, assistant_text, model=None):
    """后台抽取：失败静默返回 None，不影响对话。"""
    if not user_text or not assistant_text:
        return None
    payload = {
        "model": model or MODEL,
        "messages": [{
            "role": "user",
            "content": EXTRACT_PROMPT.format(user=user_text[:500],
                                             assistant=assistant_text[:500]),
        }],
        "stream": False,
        "format": "json",
        "options": {"num_ctx": 4096, "num_thread": 8, "temperature": 0.1},
    }
    try:
        data = _post_json("/api/chat", payload)
        raw = (data.get("message") or {}).get("content", "")
        obj = json.loads(raw)
    except Exception:
        return None

    saved = {"facts": 0, "events": 0}
    for f in obj.get("facts") or []:
        if isinstance(f, dict) and upsert_fact(f.get("key"), f.get("value"), "自动抽取"):
            saved["facts"] += 1
    for e in obj.get("events") or []:
        if isinstance(e, str) and append_event(e, ["自动抽取"]):
            saved["events"] += 1
    return saved


def extract_async(user_text, assistant_text, delay=0):
    """起一个守护线程做抽取，调用方立刻返回。

    delay 用来避开正在进行的语音合成/播放——4B 推理会抢 CPU，
    和 TTS 同时跑会把每句合成拖慢 2~3 倍。
    """
    def job():
        if delay:
            time.sleep(delay)
        extract_and_store(user_text, assistant_text)

    threading.Thread(target=job, daemon=True).start()


if __name__ == "__main__":
    _ensure_dirs()
    print(json.dumps(stats(), ensure_ascii=False))
    print("--- 上下文预览 ---")
    print(system_prompt("我最近在忙什么"))
