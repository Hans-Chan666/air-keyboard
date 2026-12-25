"""air-keyboard 服务端主体：HTTP 静态页面 + 配对 API + WebSocket 消息分发 + 注入调度。

协议（详见 docs/protocol.md）：
  配对：POST /api/pair {"code":"123456"} → {"ok":true,"token":"..."}
  WebSocket 首条消息必须是 {"type":"auth","token":"..."}；失败回 {"type":"auth_failed"} 并关闭
  客户端->服务端：auth / key_down / key_up / text_input / mouse_move / mouse_click / mouse_scroll / ping
  服务端->客户端：pong / welcome / auth_failed
"""
import asyncio
import json
import os
from urllib.parse import unquote, urlparse

from . import inject, keymap, pairing, wsproto

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}

HEARTBEAT_SECONDS = 5.0
WINDOW_POLL_SECONDS = 0.8  # 前台窗口轮询间隔：只在标题/进程变化时推送

PAIR = None  # run_server 里初始化的 pairing.Pairing 实例


def log(msg: str):
    print(f"[air-keyboard] {msg}", flush=True)


async def _send_http(writer, status: int, ctype: str, body: bytes):
    reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 429: "Too Many Requests"}.get(status, "OK")
    head = (
        f"HTTP/1.1 {status} {reason}\r\n"
        f"Content-Type: {ctype}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n"
    ).encode("latin-1")
    writer.write(head + body)
    await writer.drain()


async def serve_static(path: str, writer) -> None:
    """从 web/ 目录提供静态文件。"""
    parsed = urlparse(path)
    rel = unquote(parsed.path)
    if rel in ("", "/"):
        rel = "/index.html"
    rel = os.path.normpath(rel).lstrip("/\\").replace("\\", "/")
    if rel.startswith("..") or os.path.isabs(rel):
        await _send_http(writer, 403, "text/plain; charset=utf-8", b"forbidden")
        return
    full = os.path.join(WEB_DIR, rel.replace("/", os.sep))
    if not os.path.isfile(full):
        await _send_http(writer, 404, "text/plain; charset=utf-8", b"not found")
        return
    ext = os.path.splitext(full)[1].lower()
    ctype = MIME.get(ext, "application/octet-stream")
    with open(full, "rb") as f:
        data = f.read()
    await _send_http(writer, 200, ctype, data)


class KeyState:
    """每连接的按键状态：记录哪些键以按下语义挂起（等待 key_up）。

    游戏模式（msg["game"]=true）：所有键走 PostMessage VK 路径并保留按住/抬起语义——
    游戏/反作弊丢弃 SendInput 注入事件但读取窗口消息队列（实测原神 2026-12-24）。
    """

    def __init__(self):
        self.vk_held = set()

    def key_down(self, msg: dict):
        game = bool(msg.get("game"))
        code = msg.get("code", "")
        vk = keymap.VK_CODE_MAP.get(code)
        ext = code in keymap.EXTENDED_KEYS
        if game:
            if vk is None or code in self.vk_held:
                return
            hwnd = inject.get_foreground_hwnd()
            if hwnd:
                inject.post_message_key(hwnd, vk, False, ext)
            self.vk_held.add(code)
            return
        char = msg.get("char")
        mods = [m for m in (msg.get("mods") or []) if m in keymap.MODIFIER_CODES]
        if vk is None:
            return
        # 纯修饰键：真实 VK 按下并记录，供后续组合键与 key_up 使用
        if code in keymap.MODIFIER_CODES:
            if code not in self.vk_held:
                inject.key_event(vk, False, extended=ext)
                self.vk_held.add(code)
            return
        # 字符键且不带 Ctrl/Alt/Win：Unicode 直注（绕过输入法，中英混输同一通道）
        if char and not any(m in keymap.CTRL_ALT_MODS for m in mods):
            inject.text_inject(char)
            return
        # 其余走 VK。无修饰键用按住语义：按下发 down、松手发 up；按住期间客户端
        # repeat 消息只补 down（模拟物理键盘自动重复）。游戏读「按住状态」，
        # burst 对会让角色抽搐（2026-12-24 实测）。带修饰组合键保持一次性 burst。
        new_mods = [m for m in mods if m not in self.vk_held]
        if not new_mods:
            inject.key_event(vk, False, extended=ext)
            self.vk_held.add(code)
            return
        for m in new_mods:
            inject.key_event(keymap.VK_CODE_MAP[m], False, extended=m in keymap.EXTENDED_KEYS)
        inject.key_event(vk, False, extended=ext)
        inject.key_event(vk, True, extended=ext)
        for m in reversed(new_mods):
            inject.key_event(keymap.VK_CODE_MAP[m], True)

    def key_up(self, msg: dict):
        game = bool(msg.get("game"))
        code = msg.get("code", "")
        if code not in self.vk_held:
            return
        vk = keymap.VK_CODE_MAP.get(code)
        self.vk_held.discard(code)
        if vk is None:
            return
        if game:
            hwnd = inject.get_foreground_hwnd()
            if hwnd:
                inject.post_message_key(hwnd, vk, True, code in keymap.EXTENDED_KEYS)
        else:
            inject.key_event(vk, True, extended=code in keymap.EXTENDED_KEYS)

    def reset(self):
        """连接断开/重置时补发 key_up，防止游戏侧按键卡住。"""
        for code in list(self.vk_held):
            vk = keymap.VK_CODE_MAP.get(code)
            if vk is not None:
                inject.key_event(vk, True, extended=code in keymap.EXTENDED_KEYS)
        self.vk_held.clear()


async def handle_ws_message(conn: wsproto.WSConnection, state: KeyState, raw: str):
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        return
    if not isinstance(msg, dict):
        return
    mtype = msg.get("type")
    if mtype == "ping":
        await conn.send_text(json.dumps({"type": "pong", "t": msg.get("t"), "caps": inject.caps_lock_on()}))
    elif mtype == "key_down":
        await asyncio.to_thread(state.key_down, msg)
    elif mtype == "key_up":
        await asyncio.to_thread(state.key_up, msg)
    elif mtype == "text_input":
        text = msg.get("text")
        if isinstance(text, str) and text:
            if msg.get("game"):
                hwnd = inject.get_foreground_hwnd()
                if hwnd:
                    await asyncio.to_thread(inject.post_message_text, hwnd, text)
            else:
                await asyncio.to_thread(inject.text_inject, text)
    elif mtype == "mouse_move":
        try:
            inject.mouse_move(int(msg.get("dx", 0)), int(msg.get("dy", 0)))
        except (TypeError, ValueError):
            pass
    elif mtype == "mouse_click":
        await asyncio.to_thread(inject.mouse_click, msg.get("button", "left"))
    elif mtype == "mouse_scroll":
        try:
            inject.mouse_scroll(int(msg.get("delta", 0)))
        except (TypeError, ValueError):
            pass
    # 未知类型忽略


async def handle_connection(reader, writer):
    peer = writer.get_extra_info("peername")
    try:
        method, path, headers = await asyncio.wait_for(wsproto.read_request(reader), timeout=10)
    except Exception:
        try:
            writer.close()
        except Exception:
            pass
        return
    path_only = path.split("?")[0]
    if method == "POST" and path_only == "/api/pair":
        await _handle_pair(reader, writer, headers, peer)
        return
    upgrade = headers.get("upgrade", "").lower()
    if method == "GET" and path_only == "/ws" and upgrade == "websocket":
        key = headers.get("sec-websocket-key", "")
        if not key:
            await _send_http(writer, 400, "text/plain", b"missing sec-websocket-key")
            writer.close()
            return
        accept = wsproto.compute_accept(key)
        response = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("latin-1")
        writer.write(response)
        await writer.drain()
        conn = wsproto.WSConnection(reader, writer)
        state = KeyState()
        lock = asyncio.Lock()
        log(f"ws connected: {peer}")
        # 鉴权：首条消息必须是 {"type":"auth","token":...}（10 秒内）
        authed = False
        try:
            first = await asyncio.wait_for(conn.recv_message(), timeout=10)
        except Exception:
            first = None
        if first is not None and PAIR is not None:
            try:
                m = json.loads(first)
            except ValueError:
                m = None
            if isinstance(m, dict) and m.get("type") == "auth" and PAIR.check_token(m.get("token", "")):
                authed = True
        if not authed:
            try:
                await conn.send_text(json.dumps({"type": "auth_failed"}))
            except Exception:
                pass
            conn.close()
            log(f"ws auth failed: {peer}")
            return
        win = await asyncio.to_thread(inject.get_foreground_info)
        await conn.send_text(json.dumps({"type": "welcome", "version": 1, "phase": 1, "elevated": inject.is_elevated(), "caps": inject.caps_lock_on(), "window": win}, ensure_ascii=False))
        log(f"client connected: {peer}")
        heartbeat = asyncio.create_task(_heartbeat(conn))
        window_task = asyncio.create_task(_window_watch(conn, win))
        try:
            while not conn.closed:
                raw = await conn.recv_message()
                if raw is None:
                    break
                async with lock:
                    try:
                        await handle_ws_message(conn, state, raw)
                    except Exception as exc:
                        log(f"message error: {exc!r}")
        except (ConnectionError, asyncio.IncompleteReadError, OSError):
            pass
        finally:
            heartbeat.cancel()
            window_task.cancel()
            try:
                state.reset()
            except Exception:
                pass
            conn.close()
            log(f"client disconnected: {peer}")
        return
    # 非 WebSocket：静态页面
    if method != "GET":
        await _send_http(writer, 405, "text/plain; charset=utf-8", "method not allowed".encode())
    else:
        await serve_static(path, writer)
    try:
        writer.close()
    except Exception:
        pass


async def _handle_pair(reader, writer, headers, peer):
    """POST /api/pair {"code":"123456"} → {"ok":true,"token":"..."}（配对码换长期 token）。"""
    status = 400
    body = b'{"ok":false,"error":"bad request"}'
    try:
        length = int(headers.get("content-length", "0") or "0")
    except ValueError:
        length = 0
    if 0 < length <= 4096:
        try:
            raw = await asyncio.wait_for(reader.readexactly(length), timeout=5)
            data = json.loads(raw.decode("utf-8", errors="replace"))
            code = str(data.get("code", "")) if isinstance(data, dict) else ""
        except Exception:
            code = ""
        ip = (peer[0] if peer else "?")
        ok, reason = PAIR.try_pair(ip, code) if PAIR is not None else (False, "unavailable")
        if ok:
            status, body = 200, json.dumps({"ok": True, "token": PAIR.token}).encode()
            log(f"pairing ok from {ip}")
        else:
            status = 429 if reason == "locked" else 403
            body = json.dumps({"ok": False, "error": reason}).encode()
            log(f"pairing failed from {ip}: {reason}")
    await _send_http(writer, status, "application/json; charset=utf-8", body)
    try:
        writer.close()
    except Exception:
        pass


async def _code_rotation(pair):
    """配对码每 CODE_TTL 秒自动轮换，保持 pairing.json 最新供启动器面板显示。"""
    while True:
        await asyncio.sleep(30)
        try:
            if pair.rotate_if_needed():
                pair._save()
                log("配对码已轮换")
        except Exception:
            pass


async def _heartbeat(conn: wsproto.WSConnection):
    try:
        while not conn.closed:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await conn.send(wsproto.OP_PING)
    except asyncio.CancelledError:
        raise
    except Exception:
        pass


async def _window_watch(conn: wsproto.WSConnection, last: dict, interval: float = WINDOW_POLL_SECONDS, get_info=None):
    """前台窗口标题回传：轮询前台窗口，只在变化时主动推 window 消息（避免刷屏）。

    interval / get_info 仅测试时注入；正常路径用 WINDOW_POLL_SECONDS 与 inject.get_foreground_info。
    """
    get_info = get_info or inject.get_foreground_info
    try:
        while not conn.closed:
            await asyncio.sleep(interval)
            info = await asyncio.to_thread(get_info)
            if info != last:
                await conn.send_text(json.dumps({"type": "window", **info}, ensure_ascii=False))
                last = info
    except asyncio.CancelledError:
        raise
    except Exception:
        pass


async def run_server(host: str, port: int):
    global PAIR
    PAIR = pairing.Pairing()
    # DPI 感知与缩放系数实测（get_system_dpi 内部完成 SetProcessDPIAware）
    dpi = inject.get_system_dpi()
    inject.MOUSE_SCALE = dpi / 96.0
    server = await asyncio.start_server(handle_connection, host, port)
    log(f"listening on http://{host}:{port}/  (websocket: ws://{host}:{port}/ws)")
    log(f"system DPI {dpi} -> mouse scale {inject.MOUSE_SCALE:.3f}")
    log("elevated: %s（管理员权限让提权运行的游戏也能接收注入）" % inject.is_elevated())
    log(f"配对码：{PAIR.code}（{pairing.CODE_TTL // 60} 分钟内有效；在平板页面输入）")
    asyncio.create_task(_code_rotation(PAIR))
    async with server:
        await server.serve_forever()
