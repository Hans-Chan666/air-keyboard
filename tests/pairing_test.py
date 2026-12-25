"""配对/鉴权端到端测试（需先启动测试服务：python -m server --port 8766）。

用法：python tests/pairing_test.py 8766
"""
import asyncio
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import ws_client_test as t  # 复用 ws 连接/帧工具
from server import pairing as pairing_mod

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
t.PORT = PORT
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("[PASS] " if ok else "[FAIL] ") + name + (("  " + str(detail)) if detail and not ok else ""), flush=True)


def state():
    with open(os.path.join(ROOT, "pairing.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def http_post(path, obj):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=json.dumps(obj).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


async def ws_first(msg):
    reader, writer = await t.ws_connect()
    await t.send_json(writer, msg)
    opcode, payload = await t.recv_frame(reader)
    writer.close()
    return json.loads(payload)


async def main():
    st = state()
    token, code = st["token"], st["code"]
    check("pairing.json 含 token 与 6 位配对码", bool(token) and len(token) >= 32 and len(code) == 6 and code.isdigit())

    with urllib.request.urlopen("http://127.0.0.1:%d/" % PORT, timeout=5) as r:
        html = r.read().decode("utf-8", errors="replace")
    check("页面含配对浮层（pair-overlay）", "pair-overlay" in html and "pair-code" in html)

    status, body = http_post("/api/pair", {"code": "000000" if code != "000000" else "111111"})
    check("错误配对码被拒（403 invalid）", status == 403 and body.get("ok") is False and body.get("error") == "invalid", str((status, body)))

    status, body = http_post("/api/pair", {"code": code})
    check("正确配对码换到 token", status == 200 and body.get("ok") is True and body.get("token") == token, str((status, body)))
    st2 = state()
    check("配对成功后配对码立即轮换", st2["code"] != code and st2["token"] == token)

    m = await ws_first({"type": "auth", "token": "wrong-token"})
    check("WS 错误 token → auth_failed", m.get("type") == "auth_failed", str(m))
    m = await ws_first({"type": "ping", "t": 1})
    check("WS 首条非 auth → auth_failed", m.get("type") == "auth_failed", str(m))
    m = await ws_first({"type": "auth", "token": token})
    check("WS 正确 token → welcome", m.get("type") == "welcome" and "elevated" in m, str(m))
    win = m.get("window")
    check("welcome 带当前前台窗口 {title, app} 字符串",
          isinstance(win, dict) and isinstance(win.get("title"), str) and isinstance(win.get("app"), str), str(win))
    check("welcome 带 caps 布尔（Caps 指示灯校准）", isinstance(m.get("caps"), bool), str(m.get("caps")))

    # 配对码速率限制（单元级，用独立临时文件，不污染线上状态）
    tmp = os.path.join(tempfile.gettempdir(), "airk-pair-test-%d.json" % os.getpid())
    p = pairing_mod.Pairing(tmp)
    c0 = p.code
    wrong = "000000" if c0 != "000000" else "111111"
    r = [p.try_pair("1.2.3.4", wrong) for _ in range(pairing_mod.MAX_FAILS)]
    ok_locked, reason = p.try_pair("1.2.3.4", p.code)
    check("连续猜错 MAX_FAILS 次后被锁定（正确码也暂拒）", all(not x[0] for x in r) and ok_locked is False and reason == "locked", str((r, ok_locked, reason)))
    ok_other_ip, _ = p.try_pair("5.6.7.8", p.code)
    check("其他 IP 不受该 IP 锁定影响", ok_other_ip is True)
    try:
        os.remove(tmp)
    except OSError:
        pass

    passed = sum(1 for _, ok in RESULTS if ok)
    print("RESULT: %d/%d passed" % (passed, len(RESULTS)), flush=True)
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    asyncio.run(main())
