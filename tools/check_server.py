"""连接本地服务，打印 welcome 消息（验证服务版本与提权状态）。"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
import ws_client_test as t


async def main():
    reader, writer = await t.ws_connect()
    opcode, payload = await t.recv_frame(reader)
    print(json.loads(payload))
    writer.close()


if __name__ == "__main__":
    asyncio.run(main())