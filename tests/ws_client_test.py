"""air-keyboard 回环端到端测试（纯 stdlib WebSocket 客户端，模拟平板端）。

前置条件：
  1) 项目根目录启动服务：python -m server
  2) 启动目标窗口：python tests/target_window.py
本脚本发送按键/鼠标消息，断言目标窗口落盘内容。
"""
import asyncio
import base64
import ctypes
import json
import os
import struct
import sys
import time

HOST = "127.0.0.1"
PORT = 8765
OUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "target_content.txt")
PAIR_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pairing.json")


def read_token():
    """从服务端写的 pairing.json 读长期配对 token（自测本机场景）。"""
    with open(PAIR_FILE, "r", encoding="utf-8") as f:
        return json.load(f)["token"]

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name} {detail}", flush=True)


async def ws_connect():
    reader, writer = await asyncio.open_connection(HOST, PORT)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET /ws HTTP/1.1\r\n"
        f"Host: {HOST}:{PORT}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    writer.write(req.encode())
    await writer.drain()
    while True:
        line = await reader.readline()
        if not line or line in (b"\r\n", b"\n"):
            break
    return reader, writer


def encode_frame(opcode: int, payload: bytes) -> bytes:
    mask = os.urandom(4)
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    n = len(payload)
    head = bytearray([0x80 | opcode])
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack(">H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack(">Q", n)
    return bytes(head) + mask + masked


async def send_json(writer, obj):
    writer.write(encode_frame(0x1, json.dumps(obj).encode("utf-8")))
    await writer.drain()


async def recv_frame(reader):
    head = await reader.readexactly(2)
    opcode = head[0] & 0x0F
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack(">H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack(">Q", await reader.readexactly(8))[0]
    payload = await reader.readexactly(length) if length else b""
    return opcode, payload


def read_target():
    try:
        with open(OUT_FILE, "r", encoding="utf-8") as f:
            return f.read().replace("\r\n", "\n")
    except OSError:
        return None


async def wait_target(predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        content = read_target()
        if content is not None and predicate(content):
            return content
        await asyncio.sleep(0.1)
    return read_target()


CHAR_CODES = {
    " ": "Space",
    ",": "Comma",
    ".": "Period",
    "-": "Minus",
    ";": "Semicolon",
    "/": "Slash",
    "'": "Quote",
}


def code_for_char(ch):
    if ch.isascii() and ch.isalpha():
        return f"Key{ch.upper()}"
    if ch.isdigit():
        return f"Digit{ch}"
    return CHAR_CODES.get(ch)


async def type_text(writer, s, delay=0.03):
    for ch in s:
        code = code_for_char(ch)
        if code is None:
            raise ValueError(f"no code mapping for {ch!r}")
        await send_json(writer, {"type": "key_down", "code": code, "char": ch})
        await asyncio.sleep(delay)
        await send_json(writer, {"type": "key_up", "code": code})
        await asyncio.sleep(delay)


def cursor_pos():
    p = (ctypes.c_long * 2)()
    ctypes.windll.user32.GetCursorPos(p)
    return p[0], p[1]


def system_dpi():
    # 与服务端 inject.get_system_dpi 同逻辑：感知前后 GetSystemMetrics 比值。
    # 内部会 SetProcessDPIAware，之后本进程的 GetCursorPos 即返回物理像素。
    u = ctypes.windll.user32
    before = u.GetSystemMetrics(0)
    u.SetProcessDPIAware()
    after = u.GetSystemMetrics(0)
    if before and after and after >= before:
        return int(round(96.0 * after / before))
    return 96


async def main():
    if os.path.exists(OUT_FILE):
        os.remove(OUT_FILE)
    reader, writer = await ws_connect()
    token = read_token()
    await send_json(writer, {"type": "auth", "token": token})  # 首条消息必须是 auth
    opcode, payload = await recv_frame(reader)
    welcome = json.loads(payload)
    check("welcome 消息", opcode == 0x1 and welcome.get("type") == "welcome", str(welcome))

    await type_text(writer, "Hello, World")
    content = await wait_target(lambda c: c == "Hello, World")
    check("英文字符注入", content == "Hello, World", repr(content))

    for _ in range(5):
        await send_json(writer, {"type": "key_down", "code": "Backspace"})
        await asyncio.sleep(0.03)
        await send_json(writer, {"type": "key_up", "code": "Backspace"})
        await asyncio.sleep(0.03)
    content = await wait_target(lambda c: c == "Hello, ")
    check("Backspace 退格", content == "Hello, ", repr(content))

    await type_text(writer, "air-keyboard")
    content = await wait_target(lambda c: c == "Hello, air-keyboard")
    check("连字符与连续输入", content == "Hello, air-keyboard", repr(content))

    await send_json(writer, {"type": "key_down", "code": "KeyA", "mods": ["ControlLeft"]})
    await asyncio.sleep(0.05)
    await send_json(writer, {"type": "key_up", "code": "KeyA"})
    await asyncio.sleep(0.05)
    await type_text(writer, "X")
    content = await wait_target(lambda c: c == "X")
    check("Ctrl+A 组合键+替换", content == "X", repr(content))

    await send_json(writer, {"type": "key_down", "code": "Enter"})
    await asyncio.sleep(0.03)
    await send_json(writer, {"type": "key_up", "code": "Enter"})
    await asyncio.sleep(0.05)
    await type_text(writer, "second line")
    content = await wait_target(lambda c: c == "X\nsecond line")
    check("Enter 换行", content == "X\nsecond line", repr(content))

    await send_json(writer, {"type": "text_input", "text": "你好，世界"})
    content = await wait_target(lambda c: c.endswith("你好，世界"))
    check("中文 Unicode 直注", content == "X\nsecond line你好，世界", repr(content))

    # 鼠标相对移动：期望位移 = dx * dpi/96（与服务端 MOUSE_SCALE 一致）
    dpi = system_dpi()
    scale = dpi / 96.0
    x0, y0 = cursor_pos()
    await send_json(writer, {"type": "mouse_move", "dx": 60, "dy": 40})
    await asyncio.sleep(0.3)
    x1, y1 = cursor_pos()
    exp_dx, exp_dy = int(round(60 * scale)), int(round(40 * scale))
    check("鼠标相对移动", (x1 - x0, y1 - y0) == (exp_dx, exp_dy),
          f"实际 ({x1-x0},{y1-y0}) 期望 ({exp_dx},{exp_dy}) dpi={dpi}")

    # 应用层 ping/pong（服务端可能穿插 WS ping 帧，循环读取直到收到 pong）
    await send_json(writer, {"type": "ping", "t": 123})
    got_pong = False
    deadline = time.time() + 3
    while time.time() < deadline and not got_pong:
        opcode, payload = await recv_frame(reader)
        if opcode == 0x1:
            msg = json.loads(payload)
            if msg.get("type") == "pong" and msg.get("t") == 123:
                got_pong = True
    check("ping/pong 心跳", got_pong)

    writer.close()
    await asyncio.sleep(0.3)

    # 断线重连
    reader2, writer2 = await ws_connect()
    await send_json(writer2, {"type": "auth", "token": token})
    await recv_frame(reader2)  # welcome
    await type_text(writer2, "OK")
    content = await wait_target(lambda c: c == "X\nsecond line你好，世界OK")
    check("断线重连后输入", content == "X\nsecond line你好，世界OK", repr(content))
    writer2.close()

    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"RESULT: {passed}/{len(RESULTS)} passed", flush=True)
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    asyncio.run(main())
