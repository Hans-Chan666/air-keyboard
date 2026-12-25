"""Windows 输入注入：Win32 SendInput（ctypes 实现，零第三方依赖）。

约定：
- 字符输入（含中文）走 KEYEVENTF_UNICODE 逐字符投递，绕过输入法，实现中英混输；
  每字符之间 sleep(char_interval) 防丢字（交接文档风险 3）。
- 功能键/组合键走虚拟键码（VK）路径。
- 本模块为同步阻塞实现；异步服务端请用 asyncio.to_thread 包裹调用。
"""
import ctypes
import os
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

ULONG_PTR = ctypes.c_ulonglong


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000

WHEEL_DELTA = 120

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

# 相对鼠标移动的 CSS px -> 物理像素换算系数。
# 进程已 SetProcessDPIAware，SendInput 相对移动按物理像素解释；
# 网页端 dx/dy 是 CSS 像素（1/96 英寸），系统缩放 >100% 时需乘 dpi/96。
MOUSE_SCALE = 1.0


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    n = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if n != len(inputs):
        raise OSError(f"SendInput failed: injected {n}/{len(inputs)}")


user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT

_SCAN_CACHE = {}


def _vk_to_scan(vk: int) -> int:
    """VK → 扫描码（set 1）；MapVirtualKey 映射不到返回 0。"""
    scan = _SCAN_CACHE.get(vk)
    if scan is None:
        scan = int(user32.MapVirtualKeyW(vk, 0))  # MAPVK_VK_TO_VSC
        _SCAN_CACHE[vk] = scan
    return scan


def key_event(vk: int, up: bool = False, extended: bool = False):
    """按扫描码发键盘事件（KEYEVENTF_SCANCODE）。

    2026-12-26：绝区零这类游戏读的是硬件扫描码，只带虚拟键码（wVk、wScan=0）的
    SendInput 会被无视（Esc/Alt/WASD 全没反应；原神则吃 VK）。扫描码走的是和物理
    键盘相同的路径，普通应用、原神、绝区零都认。MapVirtualKey 映射不到的个别键
    （如 Pause）回退到 VK 方式。
    """
    scan = _vk_to_scan(vk)
    flags = 0
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    if scan:
        inp.union.ki.wScan = scan
        flags |= KEYEVENTF_SCANCODE
    else:
        inp.union.ki.wVk = vk
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    inp.union.ki.dwFlags = flags
    _send([inp])


def _key_unicode(scan: int, up: bool):
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0)
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = 0
    inp.union.ki.wScan = scan
    inp.union.ki.dwFlags = flags
    _send([inp])


def text_inject(text: str, char_interval: float = 0.005):
    """KEYEVENTF_UNICODE 逐字符注入，绕过输入法（中英混输同一通道）。

    char_interval：每字符间隔秒数，默认 5ms，防 Electron 类应用丢字（交接文档风险 3）。
    传 0 关闭间隔（仅限本地回环测试等可信场景）。
    """
    for ch in text:
        code = ord(ch)
        if code > 0xFFFF:  # BMP 外字符拆代理对
            high = 0xD800 + ((code - 0x10000) >> 10)
            low = 0xDC00 + ((code - 0x10000) & 0x3FF)
            _key_unicode(high, False)
            _key_unicode(low, False)
            _key_unicode(low, True)
            _key_unicode(high, True)
        else:
            _key_unicode(code, False)
            _key_unicode(code, True)
        if char_interval > 0:
            time.sleep(char_interval)


_SM_XV = 76  # SM_XVIRTUALSCREEN
_SM_YV = 77
_SM_CXV = 78
_SM_CYV = 79


def mouse_move(dx: int, dy: int):
    """相对移动，用绝对定位实现：绕开系统鼠标加速与 DPI 单位歧义。
    dx/dy 为 CSS 像素，先乘 MOUSE_SCALE 换算物理像素，叠加到当前光标位置，
    再按虚拟桌面归一化（0..65535）发送 MOUSEEVENTF_MOVE|ABSOLUTE。"""
    x, y = get_cursor_pos()
    nx = x + int(round(dx * MOUSE_SCALE))
    ny = y + int(round(dy * MOUSE_SCALE))
    vx = user32.GetSystemMetrics(_SM_XV)
    vy = user32.GetSystemMetrics(_SM_YV)
    vw = max(user32.GetSystemMetrics(_SM_CXV) - 1, 1)
    vh = max(user32.GetSystemMetrics(_SM_CYV) - 1, 1)
    ax = int((nx - vx) * 65535 / vw)
    ay = int((ny - vy) * 65535 / vh)
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = min(max(ax, 0), 65535)
    inp.union.mi.dy = min(max(ay, 0), 65535)
    inp.union.mi.dwFlags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE
    _send([inp])


_CLICK_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def mouse_click(button: str = "left"):
    down_flag, up_flag = _CLICK_FLAGS.get(button)
    if down_flag is None:
        raise ValueError(f"unknown mouse button: {button}")
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dwFlags = down_flag
    _send([inp])
    inp2 = INPUT()
    inp2.type = INPUT_MOUSE
    inp2.union.mi.dwFlags = up_flag
    _send([inp2])


def mouse_scroll(delta: int):
    """delta > 0 向上滚动（滚轮远离用户方向），单位：格（1 格 = WHEEL_DELTA）。"""
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.mouseData = (delta * WHEEL_DELTA) & 0xFFFFFFFF
    inp.union.mi.dwFlags = MOUSEEVENTF_WHEEL
    _send([inp])


def caps_lock_on() -> bool:
    """Caps Lock 当前是否开启（GetKeyState 的 toggle 位；VK_CAPITAL = 0x14）。"""
    return bool(user32.GetKeyState(0x14) & 1)


# ---- 前台窗口信息（窗口标题回传） ----
# 平板看不到电脑屏幕，不知道按键会落进哪个窗口。这里读取当前前台窗口的标题和
# 进程名，由 app.py 随 welcome 下发并在变化时主动推送，供平板显示「当前窗口」。
MAX_TITLE_CHARS = 120

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def clean_window_title(title: str, limit: int = MAX_TITLE_CHARS) -> str:
    """折叠标题里的换行/制表/连续空白，过长则截断并加省略号（纯函数）。"""
    text = " ".join(str(title or "").split())
    if limit and len(text) > limit:
        text = text[: max(limit - 1, 0)].rstrip() + "…"
    return text


def app_display_name(path: str) -> str:
    """进程可执行文件路径 -> 展示名：去掉目录与 .exe 后缀（保留原大小写）。"""
    name = os.path.basename(str(path or "").strip().strip('"'))
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name


def _process_name_for_window(hwnd) -> str:
    """前台窗口所属进程名（如 notepad / WeChat）。受保护进程读不到时返回空串。"""
    pid = wintypes.DWORD(0)
    try:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    except Exception:
        return ""
    if not pid.value:
        return ""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return app_display_name(buf.value)
    except Exception:
        pass
    finally:
        _kernel32.CloseHandle(handle)
    return ""


def get_foreground_info() -> dict:
    """读当前前台窗口：{"title": 窗口标题, "app": 进程展示名}。

    平板据此显示「现在打字会进哪个窗口」。读取失败（锁屏、桌面、受保护进程、
    无权限等）返回空串而不抛异常，绝不影响键盘注入主流程。标题只用于展示，
    已折叠空白并截断到 MAX_TITLE_CHARS 个字符。
    """
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return {"title": "", "app": ""}
        length = int(user32.GetWindowTextLengthW(hwnd))
        title = ""
        if length > 0:
            n = min(length, 4096) + 2
            buf = ctypes.create_unicode_buffer(n)
            user32.GetWindowTextW(hwnd, buf, n)
            title = clean_window_title(buf.value)
        return {"title": title, "app": _process_name_for_window(hwnd)}
    except Exception:
        return {"title": "", "app": ""}


def get_cursor_pos():
    p = (ctypes.c_long * 2)()
    user32.GetCursorPos(p)
    return p[0], p[1]


def get_system_dpi() -> int:
    """实测系统 DPI（96 = 100% 缩放）。

    进程启动时未感知 DPI：GetSystemMetrics 返回虚拟化宽度；SetProcessDPIAware
    之后返回物理宽度，两者比值即真实缩放（dpi = 96 × 比值）。比 shcore
    （部分环境缺 GetDpiForSystem 导出）和注册表 AppliedDPI（可能过期）可靠。
    注意：本函数内部会调用 SetProcessDPIAware，应在进程获得感知前调用。
    """
    try:
        before = user32.GetSystemMetrics(0)
        user32.SetProcessDPIAware()
        after = user32.GetSystemMetrics(0)
        if before and after and after >= before:
            return int(round(96.0 * after / before))
    except Exception:
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop\WindowMetrics") as k:
            return int(winreg.QueryValueEx(k, "AppliedDPI")[0]) or 96
    except Exception:
        return 96


# ---- 游戏模式：PostMessage 直发窗口消息队列 ----
# 实测（2026-12-24 原神）：SendInput 的注入事件会被游戏/反作弊按注入标志丢弃（提权也丢），
# 但 PostMessage 直发 WM_KEYDOWN/WM_KEYUP 能绕过该钩子，游戏消息循环照常消费。
# 另：UIPI 权限墙要求本进程不低于目标窗口完整性级别（原神以 HIGH 运行 → 服务需提权）。
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102

user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_longlong]
user32.PostMessageW.restype = wintypes.BOOL


def get_foreground_hwnd():
    return user32.GetForegroundWindow()


def post_message_key(hwnd, vk, up=False, extended=False):
    lp = 1  # 重复计数
    if extended:
        lp |= 1 << 24
    if up:
        lp |= 1 << 30  # transition state
    user32.PostMessageW(hwnd, WM_KEYUP if up else WM_KEYDOWN, vk, lp)


def post_message_text(hwnd, text, char_interval=0.005):
    for ch in text:
        user32.PostMessageW(hwnd, WM_CHAR, ord(ch), 1)
        if char_interval > 0:
            time.sleep(char_interval)


class TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


def is_elevated() -> bool:
    """进程是否以管理员权限运行（UIPI 判定用：低完整性进程无法注入高完整性窗口）。

    用 shell32.IsUserAnAdmin：UAC 受限令牌不含 Administrators 组，提权后才有；
    比自拼 token API 稳（token 路线在本机环境出现过提权仍误报 False）。
    """
    try:
        shell32 = ctypes.windll.shell32
        shell32.IsUserAnAdmin.restype = wintypes.BOOL
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False
