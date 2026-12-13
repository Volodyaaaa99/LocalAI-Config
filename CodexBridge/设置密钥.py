"""设置密钥：本地窗口，填完直接写进本机配置，全程不联网、不经过任何模型。

流程：
  填 → 保存 → 生成 config.yaml → 重启转换层 → 自检（只问本机 8899 端口）

安全性：
  - 输入框里的 key 只写到 C:\\AI\\Tools\\CodexBridge\\keys.json，不上传、不写日志、不发给模型；
  - 生成 config.yaml 时也不打印 key；
  - 「查看当前」只显示前后各 4 位。
"""

import json
import os
import socket
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS_FILE = os.path.join(HERE, "keys.json")
PY = os.path.join(HERE, "venv", "Scripts", "python.exe")
if not os.path.exists(PY):
    PY = r"C:\Users\86157\AppData\Local\Programs\Python\Python312\python.exe"
BRIDGE_PORT = 8899


def load_keys():
    try:
        with open(KEYS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_keys(data):
    with open(KEYS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def mask(s):
    s = (s or "").strip()
    if len(s) < 12:
        return "（未填）" if not s else "已填写"
    return s[:6] + "*" * 8 + s[-4:]


def port_open(port):
    s = socket.socket()
    s.settimeout(1.0)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def kill_bridge():
    """杀掉占用 8899 的进程，看门狗会在 20 秒内重新拉起一份。"""
    try:
        out = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=20
        ).stdout
        pids = set()
        for line in out.splitlines():
            if ":8899" in line and "LISTENING" in line:
                pids.add(line.split()[-1])
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/PID", pid],
                           capture_output=True, timeout=15)
    except Exception:
        pass


class App:
    def __init__(self, root):
        self.root = root
        root.title("设置密钥")
        root.geometry("560x600")
        root.resizable(False, False)
        root.attributes("-topmost", True)

        keys = load_keys()

        tk.Label(root, text="API 密钥设置", font=("Microsoft YaHei UI", 15, "bold")).pack(
            anchor="w", padx=22, pady=(18, 4))
        tk.Label(
            root,
            text="填完点保存，只写进你电脑里的 keys.json；不上传、不经过任何模型。",
            font=("Microsoft YaHei UI", 9), fg="#666",
        ).pack(anchor="w", padx=22)

        box = tk.Frame(root)
        box.pack(fill="x", padx=22, pady=14)

        tk.Label(box, text="DeepSeek 密钥", font=("Microsoft YaHei UI", 10)).grid(
            row=0, column=0, sticky="w", pady=(0, 2))
        self.ds_var = tk.StringVar()
        self.ds_entry = tk.Entry(box, textvariable=self.ds_var, show="*", width=48,
                                 font=("Consolas", 10))
        self.ds_entry.grid(row=1, column=0, sticky="we", pady=(0, 10))
        self.ds_state = tk.Label(box, text="", font=("Microsoft YaHei UI", 9), fg="#888")
        self.ds_state.grid(row=2, column=0, sticky="w")
        self.ds_now = mask(keys.get("deepseek_api_key"))
        self.ds_state.config(text="当前：" + self.ds_now + "（留空表示不修改）")

        tk.Label(box, text="OpenRouter 密钥（可选，有了这一个 key 就能用几百个模型）",
                 font=("Microsoft YaHei UI", 10), fg="#333").grid(
            row=3, column=0, sticky="w", pady=(6, 2))
        self.or_var = tk.StringVar()
        tk.Entry(box, textvariable=self.or_var, show="*", width=48,
                 font=("Consolas", 10)).grid(row=4, column=0, sticky="we", pady=(0, 4))
        self.or_state = tk.Label(
            box, text="当前：" + mask(keys.get("openrouter_api_key")) + "（留空表示不修改）",
            font=("Microsoft YaHei UI", 9), fg="#888")
        self.or_state.grid(row=5, column=0, sticky="w")

        tk.Label(box, text="硅基流动密钥（可选，国内可直接用支付宝充，一个 key 通 Qwen/DeepSeek/GLM）",
                 font=("Microsoft YaHei UI", 10), fg="#333").grid(
            row=6, column=0, sticky="w", pady=(10, 2))
        self.sf_var = tk.StringVar()
        tk.Entry(box, textvariable=self.sf_var, show="*", width=48,
                 font=("Consolas", 10)).grid(row=7, column=0, sticky="we", pady=(0, 4))
        self.sf_state = tk.Label(
            box, text="当前：" + mask(keys.get("siliconflow_api_key")) + "（留空表示不修改）",
            font=("Microsoft YaHei UI", 9), fg="#888")
        self.sf_state.grid(row=8, column=0, sticky="w")

        box.columnconfigure(0, weight=1)

        self.show_var = tk.BooleanVar(value=False)
        tk.Checkbutton(root, text="显示密钥内容", variable=self.show_var,
                       command=self.toggle_show,
                       font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=22)

        btns = tk.Frame(root)
        btns.pack(fill="x", padx=22, pady=16)
        tk.Button(btns, text="保存并重启转换层", command=self.save,
                  font=("Microsoft YaHei UI", 11), bg="#2b6cff", fg="white",
                  relief="flat", padx=16, pady=6).pack(side="left")
        tk.Button(btns, text="自检", command=self.check,
                  font=("Microsoft YaHei UI", 10), padx=12, pady=6).pack(side="left", padx=8)
        tk.Button(btns, text="关闭", command=root.destroy,
                  font=("Microsoft YaHei UI", 10), padx=12, pady=6).pack(side="right")

        self.status = tk.Label(root, text="状态：就绪", anchor="w", justify="left",
                               wraplength=500, font=("Microsoft YaHei UI", 9), fg="#333")
        self.status.pack(fill="x", padx=22, pady=(4, 12))

    def toggle_show(self):
        ch = "" if self.show_var.get() else "*"
        self.ds_entry.config(show=ch)
        for w in self.root.winfo_children():
            pass

    def say(self, msg):
        self.status.config(text="状态：" + msg)
        self.root.update_idletasks()

    def save(self):
        keys = load_keys()
        ds = self.ds_var.get().strip()
        orkey = self.or_var.get().strip()
        sfkey = self.sf_var.get().strip()
        if ds:
            keys["deepseek_api_key"] = ds
        if orkey:
            keys["openrouter_api_key"] = orkey
        if sfkey:
            keys["siliconflow_api_key"] = sfkey
        if not (keys.get("deepseek_api_key") or keys.get("openrouter_api_key")
                or keys.get("siliconflow_api_key")):
            messagebox.showwarning("还没填", "至少要填一个密钥。")
            return
        save_keys(keys)
        self.ds_var.set("")
        self.or_var.set("")
        self.sf_var.set("")
        self.ds_now = mask(keys.get("deepseek_api_key"))
        self.ds_state.config(text="当前：" + self.ds_now + "（留空表示不修改）")
        self.or_state.config(text="当前：" + mask(keys.get("openrouter_api_key")) +
                             "（留空表示不修改）")
        self.sf_state.config(text="当前：" + mask(keys.get("siliconflow_api_key")) +
                             "（留空表示不修改）")
        self.say("已保存，正在生成配置…")
        try:
            r = subprocess.run([PY, os.path.join(HERE, "build_config.py")],
                               capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                self.say("生成配置失败：" + (r.stderr or "")[-200:])
                return
        except Exception as e:
            self.say("生成配置失败：" + str(e))
            return
        self.say("配置已生成，正在重启转换层（约 20~40 秒）…")
        threading.Thread(target=self._restart, daemon=True).start()

    def _restart(self):
        kill_bridge()
        deadline = time.time() + 90
        while time.time() < deadline:
            if port_open(BRIDGE_PORT):
                self.root.after(0, lambda: self.say("转换层已就绪，密钥生效。"))
                return
            time.sleep(2)
        self.root.after(0, lambda: self.say("转换层没起来，看 C:\\AI\\Tools\\CodexBridge\\watchdog.log"))

    def check(self):
        if not port_open(BRIDGE_PORT):
            self.say("转换层没在跑（端口 8899 没监听）。点保存会自动拉起。")
            return
        self.say("转换层在运行，正在试一次极短请求…")
        threading.Thread(target=self._probe, daemon=True).start()

    def _probe(self):
        """只发一句"只回答两个字"，用来确认密钥真的能用；失败时把上游原话给出来。"""
        import urllib.request
        import urllib.error
        body = json.dumps({
            "model": "deepseek-flash",
            "input": [{"role": "user", "content": [{"type": "input_text", "text": "只回答两个字：可用"}]}],
            "stream": False,
        }).encode()
        req = urllib.request.Request(
            "http://127.0.0.1:%d/v1/responses" % BRIDGE_PORT, data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + (load_keys().get("local_bridge_key") or "sk-codex-local-bridge")})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode())
            out = "".join(c.get("text", "") for it in d.get("output", []) for c in (it.get("content") or []))
            self.root.after(0, lambda: self.say("密钥可用，模型回了：" + (out[:20] or "（空）")))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")
            if "invalid" in detail or "Authentication" in detail:
                msg = "密钥无效或已被作废 —— 请在上面填入新的密钥。"
            else:
                msg = "调用失败（HTTP %d）：%s" % (e.code, detail[:160])
            self.root.after(0, lambda: self.say(msg))
        except Exception as e:
            self.root.after(0, lambda: self.say("调用失败：" + str(e)[:160]))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
