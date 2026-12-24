"""提权自检（分步打印错误码）。"""
import ctypes
import os
from ctypes import wintypes

lines = []
k32 = ctypes.windll.kernel32
adv = ctypes.windll.advapi32
k32.GetCurrentProcess.restype = wintypes.HANDLE
k32.GetLastError.restype = wintypes.DWORD
h = k32.GetCurrentProcess()
lines.append("proc=%r" % h)
tok = wintypes.HANDLE()
k32.SetLastError(0)
r1 = adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok))
lines.append("OpenProcessToken=%r err=%r tok=%r" % (r1, k32.GetLastError(), tok))


class TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


elev = TOKEN_ELEVATION()
size = wintypes.DWORD()
k32.SetLastError(0)
r2 = adv.GetTokenInformation(tok, 20, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(size))
lines.append("GetTokenInformation=%r err=%r elevated=%r size=%r" % (r2, k32.GetLastError(), elev.TokenIsElevated, size.value))

out = os.path.join(os.environ.get("TEMP", "."), "elev-check.txt")
with open(out, "w") as f:
    f.write("\n".join(lines))