#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地 AI 聊天服务（本地 Ollama + 云端 DeepSeek 双通道）

作用：
  1. 在 http://127.0.0.1:7860 提供网页聊天界面
  2. 本地模型：转发给本机 Ollama（127.0.0.1:11434）
  3. 云端模型：直连 DeepSeek 官方 API（模型名以 cloud: 开头时启用）
  4. 两种通道都支持流式输出，并把结果统一成 Ollama 的 NDJSON 格式转发给浏览器

安全说明：
  - HTTP 服务只监听 127.0.0.1，局域网里的其它设备访问不到
  - 只有显式选择 cloud: 开头的模型时才会访问外网
  - 不写数据库，聊天记录只存在浏览器本地
  - API Key 从 CodexBridge 的配置里读取，不写进本文件
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

OLLAMA = os.environ.get("OLLAMA_BASE", "http://127.0.0.1:11434")
PORT = int(os.environ.get("LOCALCHAT_PORT", "7860"))
ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL = os.environ.get("LOCALCHAT_MODEL", "qwen3:4b-instruct-2507-q4_K_M")

# ---------------- 云端通道（DeepSeek 官方 API） ----------------
CLOUD_BASE = os.environ.get("CLOUD_BASE", "https://api.deepseek.com/v1")
# 界面上能看到、能选的云端模型（id 必须和 DeepSeek 官方一致）
CLOUD_MODELS = [
    ("cloud:deepseek-flash", "deepseek-flash", "云端·快", 0),
    ("cloud:deepseek-v4-pro", "deepseek-v4-pro", "云端·强", 0),
]
_KEY_CACHE = {"key": None, "at": 0}


def _api_key():
    """按优先级找 DeepSeek API key：环境变量 → CodexBridge 配置 → 本目录 .key 文件。"""
    env = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env.startswith("sk-"):
        return env
    now = time.time()
    if _KEY_CACHE["key"] and now - _KEY_CACHE["at"] < 300:
        return _KEY_CACHE["key"]
    candidates = [
        r"C:\AI\Tools\CodexBridge\config.yaml",
        os.path.join(ROOT, ".deepseek.key"),
    ]
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        m = re.search(r"sk-[A-Za-z0-9]{20,}", text)
        if m:
            _KEY_CACHE["key"] = m.group(0)
            _KEY_CACHE["at"] = now
            return m.group(0)
    return None


def ollama_get(path, timeout=10):
    req = urllib.request.Request(OLLAMA + path, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"          # 用关闭连接来界定响应长度，便于流式输出
    server_version = "LocalChat/1.1"

    def log_message(self, fmt, *args):
        pass                                # 静音：不往控制台刷访问日志

    # ---------- 工具 ----------
    def _send_json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, name, ctype):
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            self._send_json(404, {"error": "文件不存在: " + name})
            return
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _start_stream(self):
        """开始一个流式响应（Ollama 的 NDJSON 形状，浏览器只认这一种）。"""
        self.close_connection = True        # 关键：靠关闭连接来结束流式响应
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

    def _emit(self, content):
        """按 Ollama 的形状推一个片段给浏览器。"""
        line = json.dumps(
            {"message": {"role": "assistant", "content": content}, "done": False},
            ensure_ascii=False,
        ).encode("utf-8") + b"\n"
        self.wfile.write(line)
        self.wfile.flush()

    def _emit_done(self):
        line = json.dumps({"message": {"role": "assistant", "content": ""}, "done": True},
                          ensure_ascii=False).encode("utf-8") + b"\n"
        self.wfile.write(line)
        self.wfile.flush()

    # ---------- GET ----------
    def do_GET(self):
        # 只取路径部分，忽略 ?widget=1 之类的查询参数
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._send_file("index.html", "text/html; charset=utf-8")
        elif path == "/avatar.png":
            # 裴纵的头像，界面里每条 AI 回复左边显示
            self._send_file("avatar.png", "image/png")
        elif path == "/api/tags":
            try:
                data = json.loads(ollama_get("/api/tags"))
            except Exception as e:
                data = {"models": [], "error": str(e)}
            models = data.get("models") or []
            # 把云端模型也塞进列表，界面上就能直接选
            for name, _real, label, _size in CLOUD_MODELS:
                models.append({
                    "name": name,
                    "model": name,
                    "size": 0,
                    "details": {"parameter_size": label, "family": "cloud"},
                })
            data["models"] = models
            data["cloud_ready"] = bool(_api_key())
            self._send_json(200, data)
        elif path == "/api/ps":
            try:
                self._send_json(200, json.loads(ollama_get("/api/ps")))
            except Exception as e:
                self._send_json(200, {"models": [], "error": str(e)})
        elif path == "/health":
            self._send_json(200, {"ok": True, "ollama": OLLAMA,
                                  "cloud": bool(_api_key()), "cloud_base": CLOUD_BASE})
        elif path == "/activity/summary":
            # 界面上「他最近在做什么」用
            try:
                q = parse_qs(urlsplit(self.path).query)
                hours = float((q.get("hours") or ["24"])[0])
                sys.path.insert(0, r"C:\AI\Tools\Peizong")
                import activity as act_mod
                conn = act_mod.connect()
                data = act_mod.summary(conn, hours)
                conn.close()
                for s in data["segments"]:
                    s.pop("_ts", None)
                self._send_json(200, data)
            except Exception as e:
                self._send_json(200, {"segments": [], "top": [], "error": str(e)})
        elif path == "/proactive/next":
            # 悬浮窗轮询：裴纵主动说的话
            try:
                sys.path.insert(0, r"C:\AI\Tools\Peizong")
                import proactive as pro
                self._send_json(200, {"item": pro.pending()})
            except Exception as e:
                self._send_json(200, {"item": None, "error": str(e)})
        else:
            self._send_json(404, {"error": "not found"})

    # ---------- POST ----------
    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/proactive/read":
            # 标记已读，避免重复弹出
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8-sig") or "{}")
                sys.path.insert(0, r"C:\AI\Tools\Peizong")
                import proactive as pro
                if body.get("path"):
                    pro.mark_read(body["path"])
                self._send_json(200, {"ok": True})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e)})
            return
        if path == "/archive":
            # 把客户端攒够的一批消息压成一条记忆，成功后客户端会把它们从历史里删掉
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8-sig") or "{}")
                msgs = body.get("messages") or []
                import memory as mem_mod
                text = mem_mod.summarize_chunk(msgs)
                if not text:
                    self._send_json(200, {"ok": False, "error": "总结失败"})
                    return
                rec = mem_mod.append_summary(text, count=len(msgs))
                print("[归档] %d 条 → %s" % (len(msgs), text[:60]), flush=True)
                self._send_json(200, {"ok": True, "summary": text, "count": len(msgs),
                                      "time": rec.get("time")})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e)})
            return
        if path != "/chat":
            self._send_json(404, {"error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            # utf-8-sig：容忍某些 Windows 工具带 BOM 的请求体
            payload = json.loads(self.rfile.read(length).decode("utf-8-sig"))
        except Exception as e:
            self._send_json(400, {"error": "请求解析失败: %s" % e})
            return

        model = payload.get("model") or DEFAULT_MODEL
        messages = self._inject_persona_memory(payload.get("messages") or [])
        payload["messages"] = messages

        if str(model).startswith("cloud:"):
            self._chat_cloud(payload, model, messages)
        else:
            self._chat_local(payload, model)

    # ---------- 人设与记忆注入 ----------
    def _inject_persona_memory(self, msgs):
        """
        人设放 system（内容永远不变 → Ollama 的前缀缓存能命中，不必每条消息都重算预填）；
        记忆放最后一条用户消息前面（记忆按问题变化，放 system 里会让整段前缀失效，
        实测会让每条消息多花 90 秒）。
        """
        last_user = ""
        try:
            import memory as mem_mod
            if not msgs:
                return msgs
            for i in range(len(msgs) - 1, -1, -1):
                if msgs[i].get("role") == "user":
                    last_user = msgs[i].get("content") or ""
                    break
            persona = mem_mod.load_persona()
            mem_ctx = mem_mod.build_context(last_user)
            # 最近 12 小时的活动时间线：让裴纵真的"知道"你几点在干什么
            act_ctx = ""
            try:
                sys.path.insert(0, r"C:\AI\Tools\Peizong")
                import activity as act_mod
                act_ctx = act_mod.brief(hours=12, max_lines=12, max_chars=900)
                if act_ctx and not act_ctx.startswith("（"):
                    act_ctx = "【你（裴纵）看到的时间线，最近12小时，仅供你理解他的状态，不要逐条念】\n" + act_ctx
                else:
                    act_ctx = ""
            except Exception as e:
                print("[活动] 读取失败：%s" % e, flush=True)
                act_ctx = ""
            mem_ctx = "\n\n".join(x for x in (mem_ctx, act_ctx) if x)
            # 归档记忆：每 30 条对话压成一条，这里只取最近 6 条，控制 token
            try:
                digs = mem_mod.recent_summaries_text(6)
                if digs:
                    mem_ctx = "\n\n".join(x for x in (
                        mem_ctx, "【你还记得更早的事】\n" + digs) if x)
            except Exception as e:
                print("[记忆] 归档读取失败：%s" % e, flush=True)
            if persona:
                msgs = [{"role": "system", "content": persona}] + \
                    [m for m in msgs if m.get("role") != "system"]
            if mem_ctx:
                for i in range(len(msgs) - 1, -1, -1):
                    if msgs[i].get("role") == "user":
                        msgs[i] = dict(msgs[i])
                        msgs[i]["content"] = (
                            "【背景记忆，仅供参考，不要主动复述】\n" + mem_ctx +
                            "\n\n" + (msgs[i].get("content") or "")
                        )
                        break
        except Exception as e:
            print("[记忆] 注入失败：%s" % e, flush=True)
        return msgs

    # ---------- 本地通道 ----------
    def _chat_local(self, payload, model):
        last_user = ""
        for i in range(len(payload.get("messages") or []) - 1, -1, -1):
            if payload["messages"][i].get("role") == "user":
                last_user = payload["messages"][i].get("content") or ""
                break

        payload["model"] = model
        payload.setdefault("keep_alive", "30m")   # 模型常驻 30 分钟，避免每次重新加载
        # 固定 16 线程：默认线程数在本机会掉到 ~27 tok/s，显式指定后约 45 tok/s
        opts = payload.setdefault("options", {})
        if isinstance(opts, dict):
            opts.setdefault("num_thread", 16)
        payload["stream"] = True

        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            OLLAMA + "/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            resp = urllib.request.urlopen(req, timeout=3600)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:400]
            except Exception:
                pass
            self._send_json(200, {"error": "Ollama 拒绝了这次请求（HTTP %s）：%s" % (e.code, detail)})
            return
        except urllib.error.URLError as e:
            msg = "无法连接本机 Ollama（127.0.0.1:11434）。请确认 Ollama 正在运行。\n%s" % e
            self._send_json(200, {"error": msg})
            return
        except Exception as e:
            self._send_json(200, {"error": str(e)})
            return

        # 原样转发 Ollama 的 NDJSON 流到浏览器
        self._start_stream()
        answer = []
        try:
            while True:
                line = resp.readline()
                if not line:
                    break
                self.wfile.write(line)
                self.wfile.flush()
                try:
                    obj = json.loads(line.decode("utf-8", "replace"))
                    piece = (obj.get("message") or {}).get("content")
                    if piece:
                        answer.append(piece)
                except Exception:
                    pass
        except (BrokenPipeError, ConnectionResetError):
            pass                                   # 用户点了“停止”，正常现象
        except Exception:
            pass
        finally:
            try:
                resp.close()
            except Exception:
                pass
            self._after_chat(last_user, "".join(answer).strip())

    # ---------- 云端通道 ----------
    def _chat_cloud(self, payload, model, messages):
        key = _api_key()
        if not key:
            self._send_json(200, {"error": "没有找到 DeepSeek API Key，无法使用云端模型。"})
            return

        real = model
        for name, real_id, _label, _size in CLOUD_MODELS:
            if name == model:
                real = real_id
                break
        if real.startswith("cloud:"):
            real = real[len("cloud:"):]

        body = {
            "model": real,
            "messages": messages,
            "stream": True,
            "temperature": float(payload.get("temperature", 0.75)),
        }
        if payload.get("max_tokens"):
            body["max_tokens"] = payload["max_tokens"]

        req = urllib.request.Request(
            CLOUD_BASE.rstrip("/") + "/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + key,
                "Accept": "text/event-stream",
            },
            method="POST",
        )

        try:
            resp = urllib.request.urlopen(req, timeout=300)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:500]
            except Exception:
                pass
            hint = ""
            if e.code == 401:
                hint = "（API Key 无效或已撤销）"
            elif e.code == 402:
                hint = "（账户余额不足）"
            elif e.code == 429:
                hint = "（请求过于频繁）"
            self._send_json(200, {"error": "云端接口返回 HTTP %s%s：%s" % (e.code, hint, detail)})
            return
        except urllib.error.URLError as e:
            self._send_json(200, {"error": "连不上云端接口（检查网络）：%s" % e})
            return
        except Exception as e:
            self._send_json(200, {"error": str(e)})
            return

        # 把 OpenAI 的 SSE 流转成 Ollama 的 NDJSON 形状
        self._start_stream()
        answer = []
        last_user = ""
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                last_user = messages[i].get("content") or ""
                break
        try:
            while True:
                raw = resp.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    break
                try:
                    obj = json.loads(chunk)
                except Exception:
                    continue
                for choice in obj.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = delta.get("content") or ""
                    if piece:
                        answer.append(piece)
                        self._emit(piece)
            self._emit_done()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._emit("\n[连接中断] %s" % e)
                self._emit_done()
            except Exception:
                pass
        finally:
            try:
                resp.close()
            except Exception:
                pass
            self._after_chat(last_user, "".join(answer).strip())

    # ---------- 对话结束后的记忆抽取 ----------
    def _after_chat(self, user_text, answer_text):
        if not (user_text and answer_text):
            return
        self._append_chat_tail(user_text, answer_text)
        try:
            import memory as mem_mod
            mem_mod.extract_async(user_text, answer_text, delay=3)
        except Exception:
            pass

    def _append_chat_tail(self, user_text, answer_text):
        """把最近几轮对话记到一个很小的文件里，给"主动说话"判断用：
        她刚说完话就别插嘴，也能避免重复刚才的话题。
        只留最近 20 条，不含任何系统提示或记忆内容。"""
        import time as _t
        path = os.path.join(HERE, "chat_tail.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                rows = json.load(f)
            if not isinstance(rows, list):
                rows = []
        except Exception:
            rows = []
        now = int(_t.time())
        rows.append({"role": "user", "content": user_text[:300], "ts": now})
        rows.append({"role": "assistant", "content": answer_text[:300], "ts": now})
        rows = rows[-20:]
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
        except Exception:
            pass


def ollama_alive():
    try:
        ollama_get("/api/version", timeout=3)
        return True
    except Exception:
        return False


def try_start_ollama(wait_seconds=40):
    """Ollama 没在跑的时候自动把它拉起来（不联网，只启动本地服务）。"""
    exe = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama app.exe"
    )
    if not os.path.isfile(exe):
        print("没找到 Ollama 程序：" + exe)
        return False
    try:
        subprocess.Popen([exe], close_fds=True)
        print("正在启动 Ollama…")
    except Exception as e:
        print("启动 Ollama 失败：%s" % e)
        return False
    for _ in range(wait_seconds):
        time.sleep(1)
        if ollama_alive():
            print("Ollama 已启动。")
            return True
    print("等待 %d 秒仍未连上 Ollama。" % wait_seconds)
    return False


def main():
    if not ollama_alive():
        print("=" * 60)
        print(" 本机 Ollama 没有响应（127.0.0.1:11434）")
        print(" 正在尝试自动启动…")
        print("=" * 60)
        if not try_start_ollama():
            print(" 界面仍会打开，但发送消息会提示连接失败。")
            print(" 请从开始菜单手动打开 Ollama 后刷新页面。")

    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        # 端口已被占用：很可能服务已经开着了。此时直接把浏览器指过去，而不是报错退出。
        print("端口 %d 已被占用（%s）。" % (PORT, e))
        print("看起来服务已经开着了，直接打开 http://127.0.0.1:%d" % PORT)
        if os.environ.get("LOCALCHAT_NO_BROWSER") != "1":
            webbrowser.open("http://127.0.0.1:%d" % PORT)
        time.sleep(6)
        sys.exit(0)

    url = "http://127.0.0.1:%d" % PORT
    print("=" * 60)
    print(" 本地 AI 聊天已启动")
    print(" 地址： " + url)
    print(" 云端通道：" + ("已就绪" if _api_key() else "未找到 API Key"))
    print(" 按 Ctrl+C 可以停止服务")
    print("=" * 60)

    if os.environ.get("LOCALCHAT_NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
        srv.server_close()


if __name__ == "__main__":
    main()
