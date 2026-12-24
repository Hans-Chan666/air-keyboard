"""极简 WebSocket（RFC 6455）服务端实现，仅用标准库。

只覆盖 air-keyboard 所需子集：
- HTTP Upgrade 握手（Sec-WebSocket-Key -> Sec-WebSocket-Accept）
- 文本帧（支持分片续传）、Ping/Pong、Close
- 服务端->客户端帧不掩码；客户端帧按规范必须掩码（未掩码也宽容接受）
"""
import base64
import hashlib
import struct
from typing import Optional, Tuple

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BIN = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

MAX_FRAME_BYTES = 4 * 1024 * 1024


def compute_accept(key: str) -> str:
    digest = hashlib.sha1((key.strip() + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


async def read_request(reader) -> Tuple[str, str, dict]:
    """读取 HTTP 请求行与头部。返回 (method, path, headers)，头部键小写。"""
    line = await reader.readline()
    if not line:
        raise ConnectionError("client closed before request")
    parts = line.decode("latin-1").split()
    method = parts[0] if len(parts) > 0 else ""
    path = parts[1] if len(parts) > 1 else "/"
    headers = {}
    while True:
        hline = await reader.readline()
        if not hline or hline in (b"\r\n", b"\n"):
            break
        text = hline.decode("latin-1")
        name, _, value = text.partition(":")
        if name:
            headers[name.strip().lower()] = value.strip()
    return method, path, headers


async def read_frame(reader) -> Tuple[bool, int, bytes]:
    """读取一帧。返回 (fin, opcode, payload)，payload 已解掩码。"""
    head = await reader.readexactly(2)
    b0, b1 = head[0], head[1]
    fin = bool(b0 & 0x80)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    if length == 126:
        length = struct.unpack(">H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack(">Q", await reader.readexactly(8))[0]
    if length > MAX_FRAME_BYTES:
        raise ConnectionError("websocket frame too large")
    mask = await reader.readexactly(4) if masked else None
    payload = await reader.readexactly(length) if length else b""
    if mask:
        payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    return fin, opcode, payload


def encode_frame(opcode: int, payload: bytes = b"") -> bytes:
    n = len(payload)
    out = bytearray([0x80 | opcode])
    if n < 126:
        out.append(n)
    elif n < 65536:
        out.append(126)
        out += struct.pack(">H", n)
    else:
        out.append(127)
        out += struct.pack(">Q", n)
    out += payload
    return bytes(out)


class WSConnection:
    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer
        self.closed = False
        self._frag_opcode: Optional[int] = None
        self._frag_buf = bytearray()

    async def send(self, opcode: int, payload: bytes = b""):
        if self.closed:
            return
        try:
            self.writer.write(encode_frame(opcode, payload))
            await self.writer.drain()
        except (ConnectionError, OSError):
            self.closed = True

    async def send_text(self, text: str):
        await self.send(OP_TEXT, text.encode("utf-8"))

    async def recv_message(self) -> Optional[str]:
        """返回下一条完整文本消息；连接关闭返回 None。控制帧在内部处理。"""
        while True:
            fin, opcode, payload = await read_frame(self.reader)
            if opcode == OP_CLOSE:
                await self.send(OP_CLOSE)
                self.closed = True
                return None
            if opcode == OP_PING:
                await self.send(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_BIN:
                continue  # 本项目不用二进制帧
            if opcode in (OP_TEXT, OP_CONT):
                if opcode == OP_TEXT:
                    if self._frag_opcode is not None:
                        await self.send(OP_CLOSE, b"protocol error")
                        self.closed = True
                        return None
                    self._frag_opcode = OP_TEXT
                    self._frag_buf = bytearray(payload)
                else:
                    if self._frag_opcode is None:
                        await self.send(OP_CLOSE, b"protocol error")
                        self.closed = True
                        return None
                    self._frag_buf += payload
                if fin:
                    data = bytes(self._frag_buf)
                    self._frag_buf = bytearray()
                    self._frag_opcode = None
                    return data.decode("utf-8", errors="replace")

    def close(self):
        self.closed = True
        try:
            self.writer.close()
        except Exception:
            pass
