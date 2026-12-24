"""air-keyboard 启动器面板：管理电脑端服务子进程的生命周期。

用法：双击桌面快捷方式，或 python launcher.py。
面板里点「启动服务」拉起 WebSocket 服务；关闭面板即停止服务。
"""
import ctypes
import os
import queue
import socket
import subprocess
import sys
import threading
import tkinter as tk
from ctypes import wintypes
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

# ---- 系统托盘（Win32 Shell_NotifyIcon，零第三方依赖） ----
NIM_ADD = 0x00
NIM_MODIFY = 0x01
NIM_DELETE = 0x02
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
GWLP_WNDPROC = -4
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
MF_STRING = 0x0000
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
MENU_SHOW = 101
MENU_STOP = 102
MENU_EXIT = 103


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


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
        self.proc = None
        self.logq = queue.Queue()
        self._quitting = False
        self.tray_ok = False
        self._last_running = None
        self._build()
        self.root.after(150, self._setup_tray)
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
        hint = tk.Label(self.root, text="提示：点右上角 × 最小化到托盘（服务继续运行）；托盘图标右键菜单可显示/停止/退出；平板需与电脑同一 WiFi。", bg=BG, fg=DIM, font=("Segoe UI", 9), wraplength=410, justify="left")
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

    # ---- 系统托盘 ----
    def _setup_tray(self):
        try:
            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32
            self._shell32 = shell32
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT
            user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
            user32.LoadImageW.restype = wintypes.HICON
            shell32.Shell_NotifyIconW.argtypes = [wintypes.UINT, ctypes.POINTER(NOTIFYICONDATAW)]
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_longlong]
            user32.CallWindowProcW.restype = ctypes.c_long
            user32.CreatePopupMenu.restype = wintypes.HMENU
            user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT, wintypes.LPCWSTR]
            user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
            user32.TrackPopupMenu.restype = ctypes.c_int
            self._user32 = user32
            self._hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            self._tray_msg = user32.RegisterWindowMessageW("AirKeyboardTrayIcon")
            icon_path = os.path.join(ROOT, "launcher.ico")
            self._hicon = user32.LoadImageW(None, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            nid.uCallbackMessage = self._tray_msg
            nid.hIcon = self._hicon
            nid.szTip = "air-keyboard"
            nid.uVersion = 3
            self._nid = nid
            if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
                return
            self._wndproc = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_longlong)
            self._wndproc_ref = self._wndproc(self._on_wndproc)
            self._orig_proc = user32.SetWindowLongPtrW(self._hwnd, GWLP_WNDPROC, self._wndproc_ref)
            self.tray_ok = True
        except Exception:
            self.tray_ok = False

    def _on_wndproc(self, hwnd, msg, wp, lp):
        user32 = self._user32
        if msg == self._tray_msg:
            if lp == WM_RBUTTONUP:
                self._show_menu()
            elif lp in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                self._restore()
            return 1
        if msg == WM_CLOSE and not self._quitting:
            if self.tray_ok:
                self.root.withdraw()
                return 0
            self.stop()
        return user32.CallWindowProcW(self._orig_proc, hwnd, msg, wp, lp)

    def _restore(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _show_menu(self):
        user32 = self._user32
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        user32.AppendMenuW(menu, MF_STRING, MENU_SHOW, "显示面板")
        user32.AppendMenuW(menu, MF_STRING, MENU_STOP, "停止服务")
        user32.AppendMenuW(menu, MF_STRING, MENU_EXIT, "退出")
        user32.SetForegroundWindow(self._hwnd)
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD, 0, 0, 0, self._hwnd, None)
        user32.DestroyMenu(menu)
        if cmd == MENU_SHOW:
            self._restore()
        elif cmd == MENU_STOP:
            self.stop()
        elif cmd == MENU_EXIT:
            self._quit()

    def _quit(self):
        self._quitting = True
        self.stop()
        if self.tray_ok:
            try:
                self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            except Exception:
                pass
        self.root.destroy()

    def _update_tip(self, running):
        if not self.tray_ok:
            return
        try:
            self._nid.szTip = "air-keyboard：运行中" if running else "air-keyboard：未启动"
            self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
        except Exception:
            pass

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
        if running != self._last_running:
            self._last_running = running
            self._update_tip(running)
        self.root.after(500, self._poll_status)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    Launcher().run()

