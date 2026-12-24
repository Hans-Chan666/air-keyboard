"""游戏内输入兼容性实验：按时间序列用不同方式注入按键，打印每步时间戳。

用法：python tools/game_input_test.py            # 注入序列（游戏需在前台）
      python tools/game_input_test.py --il <pid>  # 对比本进程与目标进程的完整性级别

序列（启动后秒数 → 动作，观察游戏内对应反应）：
  t+1  SendInput 虚拟键 W（向前走）
  t+3  SendInput 扫描码 S（向后走）
  t+5  PostMessage WM_KEYDOWN/UP 到前台窗口 D（向右平移）
  t+7  SendInput Win 键（应弹开始菜单=OS 热键能过）
  t+9  SendInput 左方向键（向左平移）
"""
import ctypes
import sys
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
ULONG_PTR = ctypes.c_ulonglong


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class INPUT(ctypes.Structure):
    class _INPUT(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]
    _fields_ = [("type", wintypes.DWORD), ("_pad", wintypes.DWORD), ("_anonymous", _INPUT)]

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_EXTENDEDKEY = 0x0001
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101

SCAN = {ord("W"): 0x11, ord("S"): 0x1F, ord("D"): 0x20}


def send_vk(vk, scan=0, flags=0, up=0):
    ki = KEYBDINPUT(vk, scan, flags | up, 0, 0)
    arr = (INPUT * 1)()
    arr[0].type = 1
    arr[0]._anonymous.ki = ki
    user32.SendInput(1, arr, ctypes.sizeof(INPUT))


def tap_vk(vk, scan=0, flags=0):
    send_vk(vk, scan, flags)
    time.sleep(0.05)
    send_vk(vk, scan, flags, up=KEYEVENTF_KEYUP)


def post_key(hwnd, vk):
    user32.PostMessageW(hwnd, WM_KEYDOWN, vk, 1)
    time.sleep(0.05)
    user32.PostMessageW(hwnd, WM_KEYUP, vk, 0xC0010001)


def integrity_level(pid=None):
    """返回完整性级别 RID（medium=8192 high=12288）；拿不到返回 None。"""
    k32 = ctypes.windll.kernel32
    if pid is None:
        hproc = k32.GetCurrentProcess()
        opened = False
    else:
        hproc = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        opened = bool(hproc)
    if not hproc:
        return None
    adv0 = ctypes.windll.advapi32
    tok = wintypes.HANDLE()
    if not adv0.OpenProcessToken(hproc, 0x0008, ctypes.byref(tok)):  # TOKEN_QUERY
        if opened:
            k32.CloseHandle(hproc)
        return None
    buf = ctypes.create_string_buffer(64)
    ret = wintypes.DWORD()
    ok = adv0.GetTokenInformation(tok, 25, buf, 64, ctypes.byref(ret))  # TokenIntegrityLevel
    if opened:
        k32.CloseHandle(hproc)
    k32.CloseHandle(tok)
    if not ok:
        return None
    # TOKEN_MANDATORY_LABEL: 缓冲开头是 PSID，SID 内嵌在缓冲里；用 advapi32 读末位子机构 RID
    adv = ctypes.windll.advapi32
    sid_ptr = ctypes.c_uint64.from_buffer(buf, 0).value
    if not sid_ptr:
        return None
    sid = ctypes.c_void_p(sid_ptr)
    adv.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    adv.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    adv.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    adv.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    cnt_p = adv.GetSidSubAuthorityCount(sid)
    if not cnt_p:
        return None
    cnt = cnt_p[0]
    sub_p = adv.GetSidSubAuthority(sid, cnt - 1)
    return sub_p[0] if sub_p else None


def il_name(v):
    return {0: "untrusted", 4096: "low", 8192: "medium", 8448: "medium+", 12288: "high", 16384: "system"}.get(v, str(v))


def activate(pid):
    """用 AttachThreadInput 技巧把目标进程窗口抢到前台（普通 SetForegroundWindow 会被前台锁挡住）。"""
    k32 = ctypes.windll.kernel32
    found = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lp):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(proc(cb), 0)
    if not found:
        print("activate: no visible window for pid", pid)
        return None
    hwnd = found[0]
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    my_tid = k32.GetCurrentThreadId()
    user32.AttachThreadInput(my_tid, fg_tid, True)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    user32.AttachThreadInput(my_tid, fg_tid, False)
    cur = user32.GetForegroundWindow()
    print("activate: hwnd=%s fg_now=%s ok=%s" % (hwnd, cur, cur == hwnd))
    return hwnd


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--il":
        pid = int(sys.argv[2])
        own = integrity_level(None)
        tgt = integrity_level(pid)
        print("own IL:", own, il_name(own))
        print("pid", pid, "IL:", tgt, il_name(tgt))
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "--fg":
        activate(int(sys.argv[2]))
    t0 = time.time()
    def at(sec):
        d = t0 + sec - time.time()
        if d > 0:
            time.sleep(d)
    def mark(sec, what):
        print("[t+%.1fs] %s" % (time.time() - t0, what), flush=True)
    at(1)
    mark(1, "SendInput VK W（向前走）")
    tap_vk(ord("W"))
    at(3)
    mark(3, "SendInput 扫描码 S（向后走）")
    tap_vk(0, scan=SCAN[ord("S")], flags=KEYEVENTF_SCANCODE)
    at(5)
    hwnd = user32.GetForegroundWindow()
    mark(5, "PostMessage WM_KEYDOWN/UP D 到前台窗口 hwnd=%s（向右平移）" % hwnd)
    post_key(hwnd, ord("D"))
    at(7)
    mark(7, "SendInput Win 键（观察是否弹开始菜单）")
    tap_vk(0x5B)
    at(9)
    mark(9, "SendInput VK 左方向键（向左平移）")
    tap_vk(0x25)
    print("done", flush=True)


if __name__ == "__main__":
    main()