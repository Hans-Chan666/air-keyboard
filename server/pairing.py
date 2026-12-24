"""配对与鉴权：短配对码换长期 token，WebSocket 首条消息必须是 auth。

状态文件 pairing.json（项目根目录，已 gitignore）：
  {"token": "<长期凭证>", "code": "<6 位配对码>", "code_until": <unix 秒>}
- token：配对成功后客户端存 localStorage，重启服务不变；删文件 = 撤销所有配对。
- code：6 位数字，10 分钟过期自动轮换；配对成功立即轮换。
- 连续猜错 MAX_FAILS 次的来源 IP 锁定 LOCK_SECONDS 秒（防暴力枚举）。
"""
import hmac
import json
import os
import secrets
import time

CODE_TTL = 600
MAX_FAILS = 5
LOCK_SECONDS = 60

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.path.join(ROOT, "pairing.json")


class Pairing:
    def __init__(self, path=STATE_PATH):
        self.path = path
        self.token = ""
        self.code = ""
        self.code_until = 0.0
        self._fails = {}  # ip -> (fail_count, locked_until)
        self._load()

    @staticmethod
    def _new_code():
        return "%06d" % secrets.randbelow(1000000)

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
        self.token = str(data.get("token") or "")
        code = str(data.get("code") or "")
        try:
            self.code_until = float(data.get("code_until") or 0)
        except (TypeError, ValueError):
            self.code_until = 0.0
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        self.code = code
        self.rotate_if_needed(force=True)  # 每次启动都换新配对码
        self._save()

    def rotate_if_needed(self, force=False, now=None):
        now = time.time() if now is None else now
        if force or now >= self.code_until:
            self.code = self._new_code()
            self.code_until = now + CODE_TTL
            return True
        return False

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"token": self.token, "code": self.code, "code_until": self.code_until}, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def check_token(self, token):
        return bool(token) and hmac.compare_digest(str(token), self.token)

    def try_pair(self, ip, code, now=None):
        """校验配对码。返回 (ok, reason)。成功会轮换配对码；token 取 self.token。"""
        now = time.time() if now is None else now
        self.rotate_if_needed(now=now)
        ip = ip or "?"
        locked_until = self._fails.get(ip, (0, 0.0))[1]
        if now < locked_until:
            return False, "locked"
        code = str(code or "").strip()
        if len(code) == 6 and code.isdigit() and hmac.compare_digest(code, self.code):
            self._fails.pop(ip, None)
            self.code = self._new_code()
            self.code_until = now + CODE_TTL
            self._save()
            return True, ""
        cnt, _ = self._fails.get(ip, (0, 0.0))
        cnt += 1
        if cnt >= MAX_FAILS:
            self._fails[ip] = (0, now + LOCK_SECONDS)
        else:
            self._fails[ip] = (cnt, 0.0)
        return False, "invalid"