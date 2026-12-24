"""连接本地服务（带 pairing.json 里的 token 鉴权），打印 welcome 消息。"""
import asyncio
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ws_client_test as t


async def main():
    with open(os.path.join(ROOT, "pairing.json"), "r", encoding="utf-8") as f:
        token = json.load(f)["token"]
    reader, writer = await t.ws_connect()
    await t.send_json(writer, {"type": "auth", "token": token})
    opcode, payload = await t.recv_frame(reader)
    print(json.loads(payload))
    writer.close()


if __name__ == "__main__":
    asyncio.run(main())