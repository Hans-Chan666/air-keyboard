"usage: python -m server [--host 0.0.0.0] [--port 8765]"
import argparse
import asyncio

from .app import run_server


def main():
    parser = argparse.ArgumentParser(prog="air-keyboard server", description="air-keyboard 电脑端服务（阶段一）")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址，默认 0.0.0.0（局域网可访问）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口，默认 8765")
    args = parser.parse_args()
    try:
        asyncio.run(run_server(args.host, args.port))
    except KeyboardInterrupt:
        print("[air-keyboard] interrupted", flush=True)


if __name__ == "__main__":
    main()
