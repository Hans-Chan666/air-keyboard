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
import time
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
NIM_SETVERSION = 0x04
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_HOTKEY = 0x0312
HOTKEY_ID = 1
MOD_CTRL_ALT = 0x0002 | 0x0001  # MOD_ALT | MOD_CONTROL
VK_K = 0x4B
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
        self.root.geometry("460x440")
        self.root.minsize(420, 400)
        self.root.configure(bg=BG)
        try:
            self.root.iconbitmap(os.path.join(ROOT, "launcher.ico"))
        except Exception:
            pass
        self.proc = None
        self._elev_managed = False
        self.logq = queue.Queue()
        self._restore_q = queue.Queue()
        self._quitting = False
        self.tray_ok = False
        self._last_running = None
        self._build()
        self.root.after(150, self._setup_tray)
        self.root.after(200, self._poll_logs)
        self.root.after(500, self._poll_status)

    def _build(self):
        root = self.root
        title = tk.Label(root, text="air-keyboard 启动器", bg=BG, fg=FG, font=("Segoe UI", 14, "bold"))
        title.pack(anchor="w", padx=12, pady=(10, 4))

        # 状态行：徽章 + 运行方式说明（短文案，绝不撑宽窗口——之前长状态把日志区挤成了一条竖线）
        status_row = tk.Frame(root, bg=BG)
        status_row.pack(fill="x", padx=12)
        self.status_lbl = tk.Label(status_row, text="● 未启动", bg=BG, fg=DIM, font=("Segoe UI", 11, "bold"))
        self.status_lbl.pack(side="left")
        self.mode_lbl = tk.Label(status_row, text="", bg=BG, fg=DIM, font=("Segoe UI", 10))
        self.mode_lbl.pack(side="left", padx=(8, 0))

        # 平板访问地址行
        addr_row = tk.Frame(root, bg=BG)
        addr_row.pack(fill="x", padx=12, pady=(8, 2))
        self.url_lbl = tk.Label(addr_row, text="", bg=BG, fg=FG, font=("Consolas", 11))
        self.url_lbl.pack(side="left")
        self.copy_btn = tk.Button(addr_row, text="复制平板地址", command=self.copy_url, bg=PANEL, fg=FG, relief="flat", padx=10, pady=2)
        self.copy_btn.pack(side="left", padx=8)

        # 端口
        port_row = tk.Frame(root, bg=BG)
        port_row.pack(fill="x", padx=12, pady=(2, 6))
        tk.Label(port_row, text="端口", bg=BG, fg=DIM).pack(side="left")
        self.port_var = tk.StringVar(value=DEFAULT_PORT)
        self.port_var.trace_add("write", lambda *a: self.update_url_label())
        self.port_entry = tk.Entry(port_row, textvariable=self.port_var, width=7, bg=PANEL, fg=FG, insertbackground=FG)
        self.port_entry.pack(side="left", padx=(6, 0))

        # 按钮行
        btn_row = tk.Frame(root, bg=BG)
        btn_row.pack(fill="x", padx=12, pady=(0, 6))
        self.start_btn = tk.Button(btn_row, text="启动服务", command=self.start, bg=ACCENT, fg="white", relief="flat", padx=12, pady=6)
        self.start_btn.pack(side="left")
        self.stop_btn = tk.Button(btn_row, text="停止服务", command=self.stop, bg=PANEL, fg=FG, relief="flat", padx=12, pady=6, state="disabled")
        self.stop_btn.pack(side="left", padx=(6, 0))
        self.elev_btn = tk.Button(btn_row, text="提权服务", command=self.elevate_start, bg=PANEL, fg=FG, relief="flat", padx=12, pady=6)
        self.elev_btn.pack(side="left", padx=(6, 0))
        self.quit_btn = tk.Button(btn_row, text="退出程序", command=self._quit, bg=PANEL, fg=FG, relief="flat", padx=12, pady=6)
        self.quit_btn.pack(side="right")

        # 日志区（占满剩余空间）
        self.log = tk.Text(root, height=7, bg=PANEL, fg=DIM, relief="flat", font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True, padx=12, pady=(2, 4))

        hint = tk.Label(root, text="× 最小化到托盘（服务继续运行）；Ctrl+Alt+K 或再次双击快捷方式唤回面板。游戏场景：先「提权服务」，再接平板并开「电脑输入法」。", bg=BG, fg=DIM, font=("Segoe UI", 9), wraplength=430, justify="left")
        hint.pack(anchor="w", padx=12, pady=(0, 8))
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
            messagebox.showwarning("air-keyboard", "端口 " + port + " 已被占用：可能已有服务在运行（如提权服务）。\n可点「停止服务」结束它，或直接使用现有服务。")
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

    def elevate_start(self):
        """以管理员权限启动服务（独立进程，UAC 弹窗确认）。

        原神等以 HIGH 完整性运行的游戏：UIPI 权限墙要求注入方不低于目标级别，
        普通子进程服务为 MEDIUM，注入会被系统拦截；只有提权后游戏才收得到按键。
        """
        if self.proc is not None:
            self.stop()  # 只停本面板拉起的普通子进程
        port = self.port_var.get().strip() or DEFAULT_PORT
        try:
            if port_busy(int(port)):
                messagebox.showwarning("air-keyboard", "端口 " + port + " 已有服务在运行。\n如需切换为提权服务，请先点「停止服务」再点「提权服务」。")
                return
        except ValueError:
            messagebox.showerror("air-keyboard", "端口号无效")
            return
        try:
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
            shell32.ShellExecuteW(None, "runas", sys.executable, "-m server --port " + port, ROOT, 0)
        except Exception as exc:
            messagebox.showerror("air-keyboard", "提权启动失败: " + str(exc))
            return
        self.log.insert("end", "[launcher] 已请求提权启动服务（UAC 确认后生效）；游戏场景请在网页开启「电脑输入法」\n")
        self.log.see("end")

    def _pump(self, proc):
        try:
            for line in proc.stdout:
                self.logq.put(line.rstrip("\n"))
        except ValueError:
            pass
        self.logq.put("[launcher] 服务进程退出（code " + str(proc.poll()) + ")")

    def _stop_child(self):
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

    def _listening_pid(self, port):
        """查谁在监听指定端口（netstat 解析，纯 stdlib）。"""
        try:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=5, creationflags=CREATE_NO_WINDOW).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3].upper() == "LISTENING" and parts[1].endswith(":" + str(port)):
                    try:
                        return int(parts[4])
                    except ValueError:
                        return None
        except Exception:
            pass
        return None

    def _stop_external(self):
        """停止外部/提权服务：普通权限杀不掉高完整性进程，走 UAC 提权 taskkill。"""
        port = self.port_var.get().strip() or DEFAULT_PORT
        try:
            pid = self._listening_pid(int(port))
        except ValueError:
            pid = None
        if not pid:
            self.log.insert("end", "[launcher] 没有可停止的服务\n")
            self.log.see("end")
            return
        if not messagebox.askyesno("air-keyboard", "服务由外部/提权进程运行（PID %d）。\n停止它需要管理员权限（会弹出 UAC 确认），继续？" % pid):
            return
        try:
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
            r = shell32.ShellExecuteW(None, "runas", "taskkill.exe", "/F /PID %d" % pid, None, 0)
            if r <= 32:
                messagebox.showerror("air-keyboard", "提权停止失败（可能取消了 UAC 确认）")
                return
        except Exception as exc:
            messagebox.showerror("air-keyboard", "提权停止失败: " + str(exc))
            return
        self.log.insert("end", "[launcher] 已请求管理员权限结束外部服务（PID %d）\n" % pid)
        self.log.see("end")

    def stop(self):
        if self.proc is not None:
            self._stop_child()
        else:
            self._stop_external()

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
            self._tray_log("LoadImageW hicon=%s file=%s" % (self._hicon, icon_path))
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            # uFlags 必须显式置位：缺 NIF_ICON 则图标不绘制（空白槽），
            # 缺 NIF_MESSAGE 则托盘回调不送达（点击/右键无反应）。
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = self._tray_msg
            nid.hIcon = self._hicon
            nid.szTip = "air-keyboard"
            nid.uVersion = 4
            self._nid = nid
            # Win10/11 推荐先显式设版本再添加，避免 cbSize 与 uVersion 组合歧义
            shell32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))
            add_ok = shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
            self._tray_log("NIM_ADD -> %s, hwnd=%s" % (add_ok, self._hwnd))
            if not add_ok:
                return
            self._wndproc = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_longlong)
            self._wndproc_ref = self._wndproc(self._on_wndproc)
            self._orig_proc = user32.SetWindowLongPtrW(self._hwnd, GWLP_WNDPROC, self._wndproc_ref)
            hot_ok = user32.RegisterHotKey(self._hwnd, HOTKEY_ID, MOD_CTRL_ALT, VK_K)
            self._tray_log("RegisterHotKey Ctrl+Alt+K -> %s" % hot_ok)
            self.tray_ok = True
            threading.Thread(target=self._promote_tray_icon, daemon=True).start()
        except Exception as exc:
            self.tray_ok = False
            self._tray_log("setup exception: %r" % exc)


    def _single_instance(self):
        """单实例：已有实例在跑时，通过命名事件通知它恢复面板，本进程直接退出。

        这样「再次双击桌面快捷方式」也能唤回面板，不依赖托盘图标是否可见。
        """
        try:
            k32 = ctypes.windll.kernel32
            self._mutex = k32.CreateMutexW(None, 0, "air-keyboard-launcher")
            if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                ev = k32.OpenEventW(0x0002, 0, "airk-restore")  # EVENT_MODIFY_STATE
                if ev:
                    k32.SetEvent(ev)
                return True
            self._restore_ev = k32.CreateEventW(None, 0, 0, "airk-restore")
            threading.Thread(target=self._wait_restore, daemon=True).start()
            return False
        except Exception:
            return False

    def _wait_restore(self):
        try:
            k32 = ctypes.windll.kernel32
            ev = k32.OpenEventW(0x001F0001, 0, "airk-restore")
            while not self._quitting:
                if k32.WaitForSingleObject(ev, 500) == 0:
                    # Tkinter 非线程安全：恢复动作排队到主线程轮询里执行
                    self._restore_q.put("restore")
                    k32.ResetEvent(ev)
        except Exception:
            pass
    def _tray_log(self, msg):
        try:
            path = os.path.join(os.environ.get("TEMP", "."), "airk-tray.log")
            with open(path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass

    def _promote_tray_icon(self):
        """Win11 22H2+：新托盘图标默认 IsPromoted=0（进 ^ 溢出菜单）。

        轮询 NotifyIconSettings 里 ExecutablePath 匹配本进程的子键，把 IsPromoted 置 1，
        让图标直接显示在任务栏托盘（只动自己的子键，不改全局策略）。
        shell 可能延迟创建子键（不保证 NIM_ADD 后立即可见），启动时一次性窗口不可靠，
        故改为进程存活期间低频扫描，并写日志便于诊断。
        """
        try:
            import winreg
            base = r"Control Panel\NotifyIconSettings"
            target = os.path.normcase(sys.executable)
            self._tray_log("promote start target=%r" % target)
            logged = False
            sweeps = 0
            while not self._quitting:
                matched = 0
                changed = False
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
                        names = []
                        i = 0
                        while True:
                            try:
                                names.append(winreg.EnumKey(root, i))
                                i += 1
                            except OSError:
                                break
                        if sweeps < 3:
                            self._tray_log("promote enum: %d keys" % len(names))
                        for name in names:
                            try:
                                # KEY_WRITE 不含读权限：QueryValueEx 会 Access Denied，必须同时开 KEY_READ
                                with winreg.OpenKey(root, name, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
                                    try:
                                        exe, _ = winreg.QueryValueEx(k, "ExecutablePath")
                                    except Exception as qexc:
                                        if sweeps < 6:
                                            self._tray_log("query fail %s: %r" % (name, qexc))
                                        continue
                                    if sweeps < 6 and "python" in (exe or "").lower():
                                        self._tray_log("scan %s exe=%r eq=%s" % (name, exe, os.path.normcase(exe or "") == target))
                                    if os.path.normcase(exe or "") != target:
                                        continue
                                    matched += 1
                                    try:
                                        cur, _ = winreg.QueryValueEx(k, "IsPromoted")
                                    except OSError:
                                        cur = 0
                                    if cur != 1:
                                        winreg.SetValueEx(k, "IsPromoted", 0, winreg.REG_DWORD, 1)
                                        changed = True
                                        self._tray_log("promote %s -> IsPromoted=1" % name)
                            except OSError as oexc:
                                if sweeps < 6:
                                    self._tray_log("openkey fail %s: %r" % (name, oexc))
                                continue
                except Exception as exc:
                    if sweeps < 6:
                        self._tray_log("sweep exception: %r" % exc)
                if not logged:
                    self._tray_log("promote sweep: matched=%s changed=%s" % (matched, changed))
                    logged = True
                sweeps += 1
                time.sleep(5)
        except Exception as exc:
            self._tray_log("promote thread exception: %r" % exc)
    def _on_wndproc(self, hwnd, msg, wp, lp):
        user32 = self._user32
        if msg == WM_HOTKEY and wp == HOTKEY_ID:
            self._restore()
            return 1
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
        # 菜单锚在光标处（右键图标时光标就在图标上）；写死 (0,0) 会弹到屏幕左上角
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD, pt.x, pt.y, 0, self._hwnd, None)
        user32.DestroyMenu(menu)
        if cmd == MENU_SHOW:
            self._restore()
        elif cmd == MENU_STOP:
            self.stop()
        elif cmd == MENU_EXIT:
            self._quit()

    def _quit(self):
        self._quitting = True
        if self.proc is not None:
            self._stop_child()  # 只停本面板拉起的子进程；外部/提权服务不在此处终止
        if self.tray_ok:
            try:
                self._user32.UnregisterHotKey(self._hwnd, HOTKEY_ID)
            except Exception:
                pass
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
            while self._restore_q.get_nowait() == "restore":
                self._restore()
        except queue.Empty:
            pass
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
        external = False
        if not running and self.proc is None:
            try:
                external = port_busy(int(self.port_var.get().strip() or DEFAULT_PORT))
            except ValueError:
                external = False
        if running:
            self.status_lbl.config(text="● 运行中", fg=OK)
            self.mode_lbl.config(text="本面板启动（普通权限）", fg=DIM)
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
        elif external:
            self.status_lbl.config(text="● 运行中", fg=OK)
            self.mode_lbl.config(text="外部/提权服务（非本面板拉起）", fg=DIM)
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
        else:
            if self.proc is not None:
                self.proc = None
            self.status_lbl.config(text="● 未启动", fg=DIM)
            self.mode_lbl.config(text="")
            self.start_btn.config(state="normal")
            self.stop_btn.config(state="disabled")
        if running != self._last_running:
            self._last_running = running
            self._update_tip(running)
        self.root.after(500, self._poll_status)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = Launcher()
    if app._single_instance():
        sys.exit(0)
    app.run()

