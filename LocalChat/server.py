#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地 AI 聊天服务（完全离线，只连本机 Ollama）

作用：
  1. 在 http://127.0.0.1:7860 提供一个网页聊天界面
  2. 把网页里的对话转发给本机 Ollama（127.0.0.1:11434）
  3. 支持流式输出（一个字一个字往外蹦，不用等整段生成完）

安全说明：
  - 只监听 127.0.0.1，局域网里的其它设备访问不到
  - 不访问任何外网地址
  - 不写数据库，聊天记录只存在浏览器本地
"""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

OLLAMA = os.environ.get("OLLAMA_BASE", "http://127.0.0.1:11434")
PORT = int(os.environ.get("LOCALCHAT_PORT", "7860"))
ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL = os.environ.get("LOCALCHAT_MODEL", "qwen3:4b-instruct-2507-q4_K_M")


def ollama_get(path, timeout=10):
    req = urllib.request.Request(OLLAMA + path, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"          # 用连接关闭来界定响应长度，便于流式输出
    server_version = "LocalChat/1.0"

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

    # ---------- GET ----------
    def do_GET(self):
        # 只取路径部分，忽略 ?widget=1 之类的查询参数
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._send_file("index.html", "text/html; charset=utf-8")
        elif path == "/api/tags":
            try:
                self._send_json(200, json.loads(ollama_get("/api/tags")))
            except Exception as e:
                self._send_json(200, {"models": [], "error": str(e)})
        elif path == "/api/ps":
            try:
                self._send_json(200, json.loads(ollama_get("/api/ps")))
            except Exception as e:
                self._send_json(200, {"models": [], "error": str(e)})
        elif path == "/health":
            self._send_json(200, {"ok": True, "ollama": OLLAMA})
        else:
            self._send_json(404, {"error": "not found"})

    # ---------- POST ----------
    def do_POST(self):
        if urlsplit(self.path).path != "/chat":
            self._send_json(404, {"error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            # utf-8-sig：容忍某些 Windows 工具带 BOM 的请求体
            payload = json.loads(self.rfile.read(length).decode("utf-8-sig"))
        except Exception as e:
            self._send_json(400, {"error": "请求解析失败: %s" % e})
            return

        payload.setdefault("model", DEFAULT_MODEL)
        payload["stream"] = True

        # 注入人设与记忆：把 memory.system_prompt 作为第一条 system 消息
        last_user = ""
        try:
            import memory as mem_mod
            msgs = payload.get("messages") or []
            if msgs:
                for m in reversed(msgs):
                    if m.get("role") == "user":
                        last_user = m.get("content") or ""
                        break
                persona = mem_mod.system_prompt(last_user)
                if persona:
                    msgs = [{"role": "system", "content": persona}] + \
                        [m for m in msgs if m.get("role") != "system"]
                    payload["messages"] = msgs
        except Exception as e:
            print("[记忆] 注入失败：%s" % e, flush=True)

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
        self.close_connection = True          # 关键：靠关闭连接来结束流式响应，浏览器才能正常收尾
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        try:
            answer = []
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
            # 结束后台抽取记忆（延迟，避免和用户下一次提问抢 CPU）
            try:
                import memory as mem_mod2
                text = "".join(answer).strip()
                if text and last_user:
                    mem_mod2.extract_async(last_user, text, delay=3)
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
