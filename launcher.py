"""air-keyboard 启动器面板：管理电脑端服务子进程的生命周期。

用法：双击桌面快捷方式，或 python launcher.py。
面板里点「启动服务」拉起 WebSocket 服务；关闭面板即停止服务。
"""
import os
import queue
import socket
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PORT = "8765"
CREATE_NO_WINDOW = 0x08000000

BG = "#16181d"
PANEL = "#1e2128"
FG = "#e8eaed"
DIM = "#9aa0aa"
OK = "#7ce38b"
ACCENT = "#2d5fa8"


def lan_ip() -> str:
    """本机局域网 IP（UDP 路由探测，离线时回退 hostname 解析）。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def port_busy(port: int) -> bool:
    """探测端口是否已被监听（服务可能已在别处运行）。"""
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=0.3)
        s.close()
        return True
    except OSError:
        return False


class Launcher:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("air-keyboard 启动器")
        self.root.geometry("440x380")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.proc = None
        self.logq = queue.Queue()
        self._build()
        self.root.after(200, self._poll_logs)
        self.root.after(500, self._poll_status)

    def _build(self):
        title = tk.Label(self.root, text="air-keyboard 启动器", bg=BG, fg=FG, font=("Segoe UI", 14, "bold"))
        title.pack(anchor="w", padx=10, pady=(8, 2))
        self.status_lbl = tk.Label(self.root, text="● 未启动", bg=BG, fg=DIM, font=("Segoe UI", 11))
        self.status_lbl.pack(anchor="w", padx=10)
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x", padx=10, pady=4)
        self.url_lbl = tk.Label(row, text="", bg=BG, fg=FG, font=("Consolas", 11))
        self.url_lbl.pack(side="left")
        copy_btn = tk.Button(row, text="复制平板地址", command=self.copy_url, bg=PANEL, fg=FG, relief="flat", padx=8)
        copy_btn.pack(side="left", padx=8)
        port_row = tk.Frame(self.root, bg=BG)
        port_row.pack(fill="x", padx=10)
        tk.Label(port_row, text="端口:", bg=BG, fg=DIM).pack(side="left")
        self.port_var = tk.StringVar(value=DEFAULT_PORT)
        self.port_var.trace_add("write", lambda *a: self.update_url_label())
        tk.Entry(port_row, textvariable=self.port_var, width=8, bg=PANEL, fg=FG, insertbackground=FG).pack(side="left", padx=4)
        self.start_btn = tk.Button(self.root, text="启动服务", command=self.start, bg=ACCENT, fg="white", relief="flat", padx=16, pady=6)
        self.start_btn.pack(side="left", padx=10, pady=6)
        self.stop_btn = tk.Button(self.root, text="停止服务", command=self.stop, bg=PANEL, fg=FG, relief="flat", padx=16, pady=6, state="disabled")
        self.stop_btn.pack(side="left", padx=6, pady=6)
        self.log = tk.Text(self.root, height=8, bg=PANEL, fg=DIM, relief="flat", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=10, pady=4)
        hint = tk.Label(self.root, text="提示：关闭本面板会停止服务；平板需与电脑同一 WiFi，地址见上方。", bg=BG, fg=DIM, font=("Segoe UI", 9), wraplength=410, justify="left")
        hint.pack(anchor="w", padx=10, pady=(0, 6))
        self.update_url_label()

    def update_url_label(self):
        port = self.port_var.get().strip() or DEFAULT_PORT
        self.url_lbl.config(text="http://" + lan_ip() + ":" + port + "/")

    def copy_url(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url_lbl.cget("text"))

    def start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        port = self.port_var.get().strip() or DEFAULT_PORT
        if port_busy(int(port)):
            messagebox.showwarning("air-keyboard", "端口 " + port + " 已被占用：服务可能已在别处运行。")
            return
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        flags = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "server", "--port", port],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                env=env, creationflags=flags,
            )
        except OSError as e:
            messagebox.showerror("air-keyboard", "启动服务失败: " + str(e))
            return
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        self.stop_btn.config(state="normal")
        self.log.insert("end", "[launcher] 启动服务（端口 " + port + "）…\n")
        self.log.see("end")

    def _pump(self, proc):
        try:
            for line in proc.stdout:
                self.logq.put(line.rstrip("\n"))
        except ValueError:
            pass
        self.logq.put("[launcher] 服务进程退出（code " + str(proc.poll()) + ")")

    def stop(self):
        proc = self.proc
        self.proc = None
        self.stop_btn.config(state="disabled")
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.log.insert("end", "[launcher] 服务已停止\n")
        self.log.see("end")

    def on_close(self):
        self.stop()
        self.root.destroy()

    def _poll_logs(self):
        try:
            while True:
                line = self.logq.get_nowait()
                self.log.insert("end", line + "\n")
                self.log.see("end")
        except queue.Empty:
            pass
        self.root.after(200, self._poll_logs)

    def _poll_status(self):
        running = self.proc is not None and self.proc.poll() is None
        if running:
            self.status_lbl.config(text="● 运行中  " + self.url_lbl.cget("text"), fg=OK)
        else:
            if self.proc is not None:
                self.proc = None
                self.stop_btn.config(state="disabled")
            self.status_lbl.config(text="● 未启动", fg=DIM)
        self.root.after(500, self._poll_status)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    Launcher().run()

