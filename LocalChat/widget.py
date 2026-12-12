"""
裴纵 · 桌面悬浮窗

做的事：
  1. 确保 7860 端口的聊天服务在跑（没跑就自己起一个）
  2. 开一个无边框、置顶、可拖动的 WebView2 小窗，加载聊天页面（widget=1 模式）
  3. 注册全局热键 Ctrl+Alt+空格，随时呼出 / 收起
  4. 再次双击启动脚本时，不会开第二个窗口，而是把已有窗口叫到前台

只监听 127.0.0.1，不上传任何数据。
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("LOCALCHAT_PORT", "7860"))
URL = f"http://127.0.0.1:{PORT}/?widget=1"
TITLE = "裴纵"
HOTKEY_TEXT = "Ctrl+Alt+空格"
HOTKEY_QUIT_TEXT = "Ctrl+Alt+Q"

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.FindWindowW.restype = wt.HWND

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
WM_HOTKEY = 0x0312
SW_RESTORE = 9
SW_SHOW = 5
SW_HIDE = 0

CFG_FILE = os.path.join(HERE, "widget_config.json")


def load_on_top(default=True):
    """读上次的选择：窗口是否始终置顶。文件损坏就当默认值。"""
    try:
        with open(CFG_FILE, "r", encoding="utf-8-sig") as f:
            return bool(json.load(f).get("on_top", default))
    except Exception:
        return default


def save_on_top(on_top):
    try:
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump({"on_top": bool(on_top)}, f, ensure_ascii=False)
    except Exception:
        pass


def apply_topmost(on_top, title=TITLE):
    """用 SetWindowPos 真正切换置顶。返回 True 表示设置成功。

    注意：必须给 SetWindowPos 声明 argtypes，否则 ctypes 会按 32 位 int 传
    窗口句柄，64 位下句柄被截断，函数返回 0、窗口纹丝不动（踩过这个坑）。"""
    hwnd = find_window_by_title(title)
    if not hwnd:
        return False
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wt.UINT]
    u32.SetWindowPos.restype = wt.BOOL
    HWND_TOPMOST, HWND_NOTOPMOST = wt.HWND(-1), wt.HWND(-2)
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
    ok = u32.SetWindowPos(
        hwnd,
        HWND_TOPMOST if on_top else HWND_NOTOPMOST,
        0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )
    return bool(ok)


def is_topmost(title=TITLE):
    """读窗口当前是否真的在最顶层（WS_EX_TOPMOST = 0x8）。"""
    hwnd = find_window_by_title(title)
    if not hwnd:
        return None
    ex = ctypes.WinDLL("user32").GetWindowLongW(wt.HWND(hwnd), -20)
    return bool(ex & 0x8)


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


ICON_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hero_cat.ico")


def set_window_icon(title, ico_path, tries=50):
    """给无边框窗口换任务栏/Alt+Tab 图标。

    pywebview 没有开放 icon 参数（Windows 后端），所以等窗口出现后
    用 WM_SETICON 把 .ico 塞进去。找不到窗口就隔 150ms 再试，最多约 7 秒。"""
    if not os.path.exists(ico_path):
        _trace("图标文件不存在，跳过：" + ico_path)
        return
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.LoadImageW.restype = wintypes.HANDLE
    u32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    IMAGE_ICON, LR_LOADFROMFILE, WM_SETICON = 1, 0x10, 0x80   # 0x80 = WM_SETICON

    for _ in range(tries):
        hwnd = find_window_by_title(title)
        if hwnd:
            big = u32.LoadImageW(None, ico_path, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            small = u32.LoadImageW(None, ico_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            if big:
                u32.SendMessageW(hwnd, WM_SETICON, 1, big)      # ICON_BIG
            if small:
                u32.SendMessageW(hwnd, WM_SETICON, 0, small)    # ICON_SMALL
            _trace("已设置窗口图标")
            return
        time.sleep(0.15)
    _trace("没找到窗口，图标未设置")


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
        self.top = load_on_top()

    def log(self, msg):
        """把页面发来的调试信息写进 widget.log，用于确认 JS 桥是否通。"""
        try:
            with open(os.path.join(HERE, "widget.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
        except Exception:
            pass
        return True
    def window_state(self):
        """窗口现在是"看得见"还是"收起来了"。

        为什么不让页面用 document.hidden 判断：pywebview 的 WinForms 后端在
        最小化时不一定触发 visibilitychange，页面会以为自己还露在外面，
        结果消息被默默塞进聊天框，弹窗不出来。所以问系统要答案。"""
        try:
            user32 = ctypes.windll.user32
            hwnd = find_window_by_title(TITLE)
            if not hwnd:
                return {"visible": False, "iconic": True, "found": False}
            visible = bool(user32.IsWindowVisible(wt.HWND(hwnd)))
            iconic = bool(user32.IsIconic(wt.HWND(hwnd)))
            return {"visible": visible, "iconic": iconic, "found": True}
        except Exception as e:
            _trace("window_state 失败: " + repr(e))
            return {"visible": True, "iconic": False, "found": False}

    def hide(self):
        if self.window:
            self.window.hide()

    def notify(self, text, subtitle=""):
        """在屏幕右下角弹一条仿微信的桌面通知。

        悬浮窗被收起（或最小化）时，页面会调用这里，让「他发来的消息」
        仍然能跳出来。每个通知是一个独立的小进程，出问题也只影响那一条，
        不会把悬浮窗本身拖垮。
        """
        try:
            script = r"C:\AI\Tools\Peizong\toast.py"
            if not os.path.exists(script):
                return False
            subprocess.Popen(
                [sys.executable, script, str(text)[:200], str(subtitle)[:20]],
                creationflags=0x08000000,   # CREATE_NO_WINDOW，避免闪黑框
            )
            _trace("已弹通知: " + str(text)[:24])
            return True
        except Exception as e:
            _trace("notify 失败: " + repr(e))
            return False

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

    def is_top(self):
        return self.top

    def toggle_top(self):
        """切换"始终置顶 / 允许被别的窗口盖住"。

        pywebview 的 window.on_top 在 WinForms 后端上改 True 有效、改回 False
        经常不生效（窗口还挂在 topmost 层）。所以真正的开关交给 SetWindowPos：
        HWND_TOPMOST / HWND_NOTOPMOST 是系统层面唯一权威的做法。
        选择会写进 widget_config.json，下次启动沿用。"""
        self.top = not self.top
        apply_topmost(self.top)
        save_on_top(self.top)
        _trace("置顶切换为 " + str(self.top))
        return self.top

    def quit(self):
        """关闭悬浮窗，并且保证进程真的退出。

        这里踩过一个坑：在 pywebview 的 js_api 回调线程里**直接**调用
        window.destroy()，会和 WinForms 的消息循环抢锁——表现就是
        「点了 ✕ 没反应」「要连点好几次才关得掉」，严重时窗口消失但
        pythonw 进程赖在后台。

        所以改成：先把 destroy 丢到独立线程里做，主回调立刻返回；
        再过 2.5 秒如果进程还活着，就直接强制退出（先收掉自己起的服务进程）。
        """
        if not self.window:
            return None

        def _do():
            # 先用系统接口把窗口藏起来：点 ✕ 立刻消失，不用等 destroy 走完。
            # destroy 偶尔要等一两秒（WebView 收尾），不先藏的话用户会以为点空了。
            try:
                hwnd = find_window_by_title(TITLE)
                if hwnd:
                    user32.ShowWindow(hwnd, SW_HIDE)
                    _trace("窗口已隐藏")
            except Exception:
                pass
            time.sleep(0.05)
            try:
                self.window.destroy()
                _trace("destroy() 已调用")
            except Exception as e:
                _trace("destroy() 失败: " + repr(e))
            time.sleep(2.5)
            _trace("关闭兜底：窗口没关干净，强制退出进程")
            _cleanup_and_exit(0)

        threading.Thread(target=_do, daemon=True).start()
        return True


def start_hotkey_listener(api):
    """独立线程注册全局热键并跑消息循环。

    为什么要有第二个热键：界面的 ✕ 要经过"页面 JS → pywebview 桥 → Python"
    这条链，万一界面正忙着（长回答还在流式输出、WebView 卡住），点击要排队，
    看起来就像"关不掉"。Ctrl+Alt+Q 直接在这个线程里触发退出，完全不依赖页面，
    是最后的保险。"""
    def run():
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT, 0x20):  # 0x20 = 空格
            print(f"[警告] 热键 {HOTKEY_TEXT} 注册失败（可能被别的程序占用）")
        else:
            print(f"[就绪] 全局热键 {HOTKEY_TEXT} 已注册")
        if not user32.RegisterHotKey(None, 2, MOD_CONTROL | MOD_ALT, 0x51):   # 0x51 = Q
            print(f"[警告] 热键 {HOTKEY_QUIT_TEXT} 注册失败")
        else:
            print(f"[就绪] 全局热键 {HOTKEY_QUIT_TEXT} 已注册（强制退出）")

        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0):
            if msg.message == WM_HOTKEY:
                if msg.wParam == 2:
                    _trace("热键触发强制退出")
                    try:
                        api.quit()
                    except Exception:
                        _cleanup_and_exit(0)
                    continue
                try:
                    if api.window:
                        api.window.show()
                        apply_topmost(api.top)      # 用系统接口恢复置顶状态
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


SERVER_PROC = None          # 由本进程拉起的 7860 服务；外部已在跑就是 None


def _cleanup_and_exit(code=0):
    """收掉自己拉起的服务进程，然后强制退出（不依赖 pywebview 的收尾）。"""
    global SERVER_PROC
    if SERVER_PROC is not None:
        try:
            SERVER_PROC.terminate()
            _trace("已结束本地服务进程")
        except Exception:
            pass
        SERVER_PROC = None
    os._exit(code)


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

    global SERVER_PROC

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
    SERVER_PROC = server_proc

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
        on_top=api.top,
        resizable=True,
        background_color="#f6f7f9",
    )

    start_hotkey_listener(api)
    threading.Thread(target=set_window_icon, args=(TITLE, ICON_FILE), daemon=True).start()
    print(f"[启动] 悬浮窗已打开。热键 {HOTKEY_TEXT} 呼出/收起，Esc 收起。")
    if os.environ.get("WIDGET_SELFTEST") == "1":
        threading.Thread(target=_selftest, args=(api.window,), daemon=True).start()
    _trace("准备 start()")
    webview.start(debug=False)
    _trace("start() 返回，窗口已关闭")
    # 走统一收尾：结束自己拉起的服务进程，再退出，避免 pythonw 残留
    _cleanup_and_exit(0)


if __name__ == "__main__":
    main()
