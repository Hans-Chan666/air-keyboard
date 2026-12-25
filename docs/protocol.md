# air-keyboard 通信协议

传输层：WebSocket over TCP，明文 JSON（局域网内可接受）。
默认端口 8765。页面 http://<电脑IP>:8765/，WebSocket ws://<电脑IP>:8765/ws。
心跳：客户端每 5 秒发应用层 ping，服务端回 pong（带原 t 时间戳）；服务端另每 5 秒发 WS 层 Ping。

## 配对与鉴权（2026-12-24 加入）

- 服务端启动时写 `pairing.json`（项目根目录，已 gitignore）：`{"token": "<长期 token>", "code": "<6 位配对码>", "code_until": <unix 秒>}`。token 重启不变，删文件 = 撤销全部配对。配对码 10 分钟过期自动轮换，配对成功立即轮换。
- 启动器面板从 `pairing.json` 读取并显示当前配对码。
- 配对接口：`POST /api/pair`，body `{"code":"123456"}` →
  - 200 `{"ok":true,"token":"<token>"}`
  - 403 `{"ok":false,"error":"invalid"}`
  - 429 `{"ok":false,"error":"locked"}`（同一 IP 连续错 5 次，锁 60 秒）
- WebSocket 握手成功后，客户端**首条消息必须是** `{"type":"auth","token":"<token>"}`；通过则服务端回 `welcome`，否则回 `auth_failed` 并关闭连接。
- 网页端把 token 存 localStorage（键 `airk-token`），之后自动带 token 连接；收到 `auth_failed` 会清 token 并弹出配对浮层。

## 客户端 -> 服务端

### auth（必须首条）
{ "type": "auth", "token": "<长期配对 token>" }

### key_down
{ "type": "key_down", "code": "<KeyboardEvent.code>", "char": "<可选，目标字符>", "mods": ["<其余修饰键 code>"] }

- code 采用 JS KeyboardEvent.code 命名（KeyA、Digit1、Enter、ShiftLeft、ArrowLeft、F1…）。
- char：存在且不含 Ctrl/Alt/Win 修饰时，服务端走 KEYEVENTF_UNICODE 直注（绕过输入法，中英混输同一通道）；否则走 VK 路径。
- char 由网页端按键 + Shift 决定；直输模式下 Caps Lock 只影响字母（Caps 开 → 大写，Shift 临时反转；数字/符号只受 Shift 影响，与物理键盘一致）。
- mods：平板端当前按下的其余修饰键（如 ["ControlLeft"]）。
- 纯修饰键按下（如单独 Shift）只发 code 不带 char，服务端以真实 VK 按住并记录，供组合键与 key_up 使用。

### key_up
{ "type": "key_up", "code": "<code>" }

- 仅对服务端以 VK 按住的键（功能键、修饰键）生效；字符键的 Unicode 路径已自带抬起，忽略。

### text_input
{ "type": "text_input", "text": "<整段文本>" }

- 服务端逐字符 Unicode 注入，字符间隔默认 5ms 防丢字（阶段二中文整段直传走此通道）。

### mouse_move
{ "type": "mouse_move", "dx": <int>, "dy": <int> }

- 相对移动，CSS 像素；服务端按 dpi/96 换算物理像素后 SendInput。网页端顶行触控板单指滑动时发送相邻 pointermove 的坐标差 ×4 增益（`TOUCHPAD_GAIN = 4`，四舍五入取整）：手指移动 1 CSS px → dx=4（服务端再乘 dpi/96）。

### mouse_click
{ "type": "mouse_click", "button": "left" | "right" | "middle" }

- 网页端触控板：单指轻点 → left；双指轻点 → right（两指都抬起才判定，不先发左键）；不发送 middle。

### mouse_scroll
{ "type": "mouse_scroll", "delta": <int> }

- delta > 0 向上滚动（滚轮远离用户方向），1 = 一格（WHEEL_DELTA=120）。网页端触控板双指上滑发送负值（内容向下滚），约每累计 40 CSS px 发一格。

### ping
{ "type": "ping", "t": <客户端时间戳 ms> }

## 服务端 -> 客户端

### welcome
{ "type": "welcome", "version": 1, "phase": 1, "elevated": true|false }

- 鉴权通过后发送；elevated 表示服务是否以管理员权限运行。

### auth_failed
{ "type": "auth_failed" }

- 鉴权未通过（首条非 auth、token 不对、超时）；发送后服务端关闭连接。

### pong
{ "type": "pong", "t": <ping 原时间戳> }

## 备注

- 已有配对码 + token 鉴权（见上）；静态页面本身公开可访问（不含机密），但没有 token 无法建立可用的 WebSocket 会话。
- 未知消息类型与非法 JSON 一律忽略。
- 鼠标消息（mouse_move/mouse_click/mouse_scroll）由网页端顶行右侧的高灵敏触控板发送（2026-12-26 重新加回并移到顶行原空白三分之一，×4 增益；不在空格键下方以免误触）。
- 注入目标为电脑当前焦点窗口，与物理键盘行为一致。
