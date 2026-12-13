# -*- coding: utf-8 -*-
"""Codex ↔ DeepSeek 转换层的看门狗。

作用：让转换层变成"装一次、以后不用管"的东西。
  · 开机（登录）自动起来；
  · 挂了 30 秒内自动重新拉起；
  · 全程无窗口，不会在任务栏留一个黑框。

由 HKCU\...\Run 里的 CodexBridge 项用 pythonw.exe 启动（无控制台）。
手动看状态：Get-Content C:\AI\Tools\CodexBridge\watchdog.log -Tail 20
"""
import os
import socket
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
LITELLM = os.path.join(BASE, "venv", "Scripts", "litellm.exe")
CONFIG = os.path.join(BASE, "config.yaml")
LOG = os.path.join(BASE, "watchdog.log")
PORT = 8899
CHECK_EVERY = 30          # 秒
START_WAIT = 20           # 启动后等它监听端口的时间
CREATE_NO_WINDOW = 0x08000000

_proc = None


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def port_open(port=PORT, timeout=0.6):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def start_bridge():
    global _proc
    log("转换层没在跑，启动中…")
    out = open(os.path.join(BASE, "bridge.log"), "a", encoding="utf-8", errors="replace")
    err = open(os.path.join(BASE, "bridge.err.log"), "a", encoding="utf-8", errors="replace")
    try:
        _proc = subprocess.Popen(
            [LITELLM, "--config", CONFIG, "--port", str(PORT), "--host", "127.0.0.1"],
            cwd=BASE, stdout=out, stderr=err,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception as e:
        log("启动失败：%s" % e)
        return False

    for _ in range(START_WAIT * 2):
        time.sleep(0.5)
        if port_open():
            log("转换层已就绪（pid=%s）" % _proc.pid)
            return True
    log("启动后 %d 秒仍未监听端口，下一轮再试" % START_WAIT)
    return False


def main():
    log("看门狗启动，每 %d 秒检查一次 127.0.0.1:%d" % (CHECK_EVERY, PORT))
    while True:
        if port_open():
            # 端口通着就够了，不必确认是不是自己的进程
            pass
        else:
            start_bridge()
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log("异常退出：%s" % e)
        sys.exit(1)
