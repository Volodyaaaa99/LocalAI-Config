"""
本地 AI 助手 · 桌面悬浮窗

做的事：
  1. 确保 7860 端口的聊天服务在跑（没跑就自己起一个）
  2. 开一个无边框、置顶、可拖动的 WebView2 小窗，加载聊天页面（widget=1 模式）
  3. 注册全局热键 Ctrl+Alt+空格，随时呼出 / 收起
  4. 再次双击启动脚本时，不会开第二个窗口，而是把已有窗口叫到前台

只监听 127.0.0.1，不上传任何数据。
"""
import ctypes
import ctypes.wintypes as wt
import os
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("LOCALCHAT_PORT", "7860"))
URL = f"http://127.0.0.1:{PORT}/?widget=1"
TITLE = "本地AI助手"
HOTKEY_TEXT = "Ctrl+Alt+空格"

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.FindWindowW.restype = wt.HWND

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
WM_HOTKEY = 0x0312
SW_RESTORE = 9
SW_SHOW = 5


def port_open(port, host="127.0.0.1", timeout=0.4):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_server():
    """服务没在跑就作为子进程拉起，等它真正能响应再返回。"""
    if port_open(PORT):
        return None
    env = os.environ.copy()
    env["LOCALCHAT_NO_BROWSER"] = "1"
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "server.py")],
        cwd=HERE,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    for _ in range(80):          # 最多等 20 秒
        if port_open(PORT):
            return proc
        time.sleep(0.25)
    raise RuntimeError("本地服务启动超时（7860 端口没有响应）")


def find_window_by_title(title):
    """按窗口标题枚举查找（pywebview 6 在 Windows 上用的是 WinForms 窗口，
    FindWindowW 对无边框窗口不一定命中，所以用 EnumWindows 逐个比对）。
    2026-12-10：改用 ctypes 实现——pywin32 的 EnumWindows 回调在本机会报
    (126, 'EnumWindows', '找不到指定的模块。')，ctypes 版本稳定可用。"""
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowTextW.restype = ctypes.c_int
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.IsWindowVisible.restype = wintypes.BOOL

    hits = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, buf, 256)
        if buf.value == title:
            hits.append(hwnd)
            return False          # 找到就停止枚举
        return True

    u32.EnumWindows(proto(_cb), 0)
    return hits[0] if hits else 0


def bring_existing_to_front():
    """已经有一个窗口时，把它叫到前台，不开新的。"""
    hwnd = find_window_by_title(TITLE) or user32.FindWindowW(None, TITLE)
    if hwnd:
        _trace("发现已有窗口，直接退出")
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        return True
    return False


class Api:
    """暴露给页面 JS 的少量接口。"""

    def __init__(self):
        self.window = None
        self.top = True

    def log(self, msg):
        """把页面发来的调试信息写进 widget.log，用于确认 JS 桥是否通。"""
        try:
            with open(os.path.join(HERE, "widget.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
        except Exception:
            pass
        return True
    def hide(self):
        if self.window:
            self.window.hide()

    def minimize(self):
        """最小化到任务栏（点任务栏图标可恢复）。"""
        if not self.window:
            return None
        try:
            self.window.minimize()
            return True
        except Exception:
            # 个别 pywebview 版本没有 minimize，退化成 hide
            try:
                self.window.hide()
                return False
            except Exception:
                return None

    def toggle_top(self):
        self.top = not self.top
        try:
            self.window.on_top = self.top
        except Exception:
            pass
        return self.top

    def quit(self):
        if self.window:
            self.window.destroy()


def start_hotkey_listener(api):
    """独立线程注册全局热键并跑消息循环。"""
    def run():
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT, 0x20):  # 0x20 = 空格
            print(f"[警告] 热键 {HOTKEY_TEXT} 注册失败（可能被别的程序占用）")
            return
        print(f"[就绪] 全局热键 {HOTKEY_TEXT} 已注册")
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0):
            if msg.message == WM_HOTKEY:
                try:
                    if api.window:
                        api.window.show()
                        api.window.on_top = api.top
                except Exception as e:
                    print("[热键] 显示窗口失败:", e)

    threading.Thread(target=run, daemon=True).start()


def _trace(msg):
    """把启动过程写进 widget.log，便于判断是哪一次启动、卡在哪一步。"""
    try:
        with open(os.path.join(HERE, "widget.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "[py] " + str(msg) + "\n")
    except Exception:
        pass


def _selftest(win):
    """自检：用 JS 直接触发按钮，验证「按钮 → JS → Python」这条链路是通的。

    只有设置环境变量 WIDGET_SELFTEST=1 时才运行，平时不影响使用。
    """
    time.sleep(8)
    try:
        _trace("自检：触发最小化按钮")
        win.evaluate_js("document.getElementById('minBtn').click()")
        time.sleep(2)
        hwnd = find_window_by_title(TITLE)
        try:
            iconic = bool(user32.IsIconic(hwnd)) if hwnd else None
        except Exception:
            iconic = "无法读取"
        _trace("自检：最小化后 IsIconic=" + str(iconic))
        if hwnd:
            user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(2)
        _trace("自检：触发关闭按钮")
        win.evaluate_js("document.getElementById('hideBtn').click()")
    except Exception as e:
        _trace("自检出错: " + repr(e))


def main():
    import webview

    _trace("进入 main()，进程 " + str(os.getpid()))

    # 只按「窗口标题」判断是否已经在运行。
    # 不能用 port_open(7860) 判断——那是服务端口，服务开着不代表窗口开着，
    # 旧逻辑会因此误报「窗口已经在运行」而直接退出，窗口永远不出现。
    hwnd = find_window_by_title(TITLE)
    if hwnd:
        _trace("发现已有窗口，直接退出")
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        print("窗口已经在运行，已叫到前台。")
        return

    try:
        server_proc = ensure_server()
    except Exception as e:
        print(f"[错误] {e}")
        input("按回车退出…")
        return

    api = Api()

    # 放到屏幕右下角
    sw = user32.GetSystemMetrics(0)
    sh = user32.GetSystemMetrics(1)
    w, h = 470, 700
    x = max(0, sw - w - 28)
    y = max(0, sh - h - 90)

    webview.settings["DRAG_REGION_SELECTOR"] = ".pywebview-drag-region"

    api.window = webview.create_window(
        TITLE,
        URL,
        js_api=api,
        width=w,
        height=h,
        x=x,
        y=y,
        min_size=(360, 480),
        frameless=True,
        easy_drag=False,
        on_top=True,
        resizable=True,
        background_color="#f6f7f9",
    )

    start_hotkey_listener(api)
    print(f"[启动] 悬浮窗已打开。热键 {HOTKEY_TEXT} 呼出/收起，Esc 收起。")
    if os.environ.get("WIDGET_SELFTEST") == "1":
        threading.Thread(target=_selftest, args=(api.window,), daemon=True).start()
    _trace("准备 start()")
    webview.start(debug=False)
    _trace("start() 返回，窗口已关闭")

    if server_proc is not None:
        try:
            server_proc.terminate()
        except Exception:
            pass


if __name__ == "__main__":
    main()
