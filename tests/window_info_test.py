"""air-keyboard 前台窗口信息测试（纯 stdlib，不需要启动服务或操作桌面）。

覆盖：标题清洗/截断、进程展示名、本机读取返回结构，以及 _window_watch 只在变化时推送。
运行：python tests/window_info_test.py
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from server import app, inject

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("[PASS] " if ok else "[FAIL] ") + name + (("  " + str(detail)) if detail and not ok else ""), flush=True)


class FakeConn:
    """假连接：收到带标题 C 的消息后把自己标记为已关闭，让 _window_watch 自然结束。"""

    def __init__(self):
        self.closed = False
        self.sent = []

    async def send_text(self, text):
        import json
        msg = json.loads(text)
        self.sent.append(msg)
        if msg.get("title") == "C":
            self.closed = True


async def test_window_watch():
    seq = [
        {"title": "A", "app": "a"},
        {"title": "A", "app": "a"},
        {"title": "B", "app": "a"},
        {"title": "B", "app": "a"},
        {"title": "B", "app": "a"},
        {"title": "C", "app": "c"},
    ]
    calls = {"i": 0}

    def fake_info():
        i = min(calls["i"], len(seq) - 1)
        calls["i"] += 1
        return dict(seq[i])

    conn = FakeConn()
    await asyncio.wait_for(
        app._window_watch(conn, {"title": "A", "app": "a"}, interval=0.003, get_info=fake_info),
        timeout=3.0,
    )
    expected = [
        {"type": "window", "title": "B", "app": "a"},
        {"type": "window", "title": "C", "app": "c"},
    ]
    check("_window_watch 只在窗口变化时推送（相同标题不重复发）", conn.sent == expected, str(conn.sent))


def main():
    check("clean_window_title 折叠换行/制表/连续空白并去首尾",
          inject.clean_window_title("  标题  一\t二\n三  ") == "标题 一 二 三",
          repr(inject.clean_window_title("  标题  一\t二\n三  ")))
    check("clean_window_title 空值->空串", inject.clean_window_title(None) == "" and inject.clean_window_title("   ") == "")
    cleaned = inject.clean_window_title("长" * 300)
    check("超长标题截断到 MAX_TITLE_CHARS 且以省略号结尾",
          len(cleaned) == inject.MAX_TITLE_CHARS and cleaned.endswith("…"), len(cleaned))
    check("clean_window_title limit 参数生效", inject.clean_window_title("abcdefgh", 5) == "abcd…", repr(inject.clean_window_title("abcdefgh", 5)))
    check("app_display_name 去目录与 .exe（保留大小写）",
          inject.app_display_name(r"C:\Program Files\App\Code.EXE") == "Code",
          repr(inject.app_display_name(r"C:\Program Files\App\Code.EXE")))
    check("app_display_name 无后缀原样、空值为空",
          inject.app_display_name("notepad.exe") == "notepad" and inject.app_display_name("") == "" and inject.app_display_name(None) == "")

    info = inject.get_foreground_info()
    check("get_foreground_info 返回 {title, app} 两个字符串",
          isinstance(info, dict) and set(info.keys()) == {"title", "app"}
          and isinstance(info.get("title"), str) and isinstance(info.get("app"), str), repr(info))
    check("get_foreground_info 标题长度不超过上限且无换行",
          len(info["title"]) <= inject.MAX_TITLE_CHARS and "\n" not in info["title"] and "\t" not in info["title"], repr(info))
    print("  当前前台窗口（仅供参考）:", repr(info), flush=True)

    asyncio.run(test_window_watch())

    passed = sum(1 for _, ok in RESULTS if ok)
    print("RESULT: %d/%d passed" % (passed, len(RESULTS)), flush=True)
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
