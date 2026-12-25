# air-keyboard 通信协议

传输层：WebSocket over TCP，明文 JSON（局域网内可接受）。
默认端口 8765。页面 http://<电脑IP>:8765/，WebSocket ws://<电脑IP>:8765/ws。
心跳：客户端每 5 秒发应用层 ping，服务端回 pong（带原 t 时间戳 + 电脑真实 Caps 状态）；服务端另每 5 秒发 WS 层 Ping。前台窗口约每 0.8 秒检查一次，变化时推 `window`。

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

- 相对移动，CSS 像素；服务端按 dpi/96 换算物理像素后 SendInput。

### mouse_click
{ "type": "mouse_click", "button": "left" | "right" | "middle" }

### mouse_scroll
{ "type": "mouse_scroll", "delta": <int> }

- delta > 0 向上滚动（滚轮远离用户方向），1 = 一格（WHEEL_DELTA=120）。

### ping
{ "type": "ping", "t": <客户端时间戳 ms> }

## 服务端 -> 客户端

### welcome
{ "type": "welcome", "version": 1, "phase": 1, "elevated": true|false, "caps": true|false, "window": { "title": "<前台窗口标题>", "app": "<进程展示名>" } }

- 鉴权通过后发送；elevated 表示服务是否以管理员权限运行。
- caps：电脑当前 Caps Lock 是否开启（`GetKeyState(VK_CAPITAL)` 的 toggle 位），网页端据此校准 Caps 键指示灯。
- window：发送 welcome 时的前台窗口信息，见下方 `window` 消息；读不到时 title/app 为空串。

### auth_failed
{ "type": "auth_failed" }

- 鉴权未通过（首条非 auth、token 不对、超时）；发送后服务端关闭连接。

### pong
{ "type": "pong", "t": <ping 原时间戳>, "caps": true|false }

- caps 为电脑当前 Caps Lock 状态，每次心跳校准一次平板上的指示灯。

### window（服务端主动推送）
{ "type": "window", "title": "无标题 - 记事本", "app": "notepad" }

- 服务端约每 0.8 秒读取一次电脑当前前台窗口，只有 title 或 app 变化时才推送（不会刷屏）。网页端欢迎消息里已带一份初始值，之后由本消息更新。
- title：前台窗口标题，空白（换行/制表/连续空格）折叠为单个空格，最长 120 字符，超长截断并以 `…` 结尾。
- app：前台窗口所属进程的可执行文件名（去掉目录与 `.exe`，保留原大小写，如 `notepad`、`WeChat`、`chrome`）。
- 锁屏、桌面、受保护进程等读不到时 title/app 为空串；网页端显示「未获取到前台窗口」，不影响按键注入。标题可能包含文档名等内容，仅在已鉴权的 WebSocket 内发送。

## 备注

- 已有配对码 + token 鉴权（见上）；静态页面本身公开可访问（不含机密），但没有 token 无法建立可用的 WebSocket 会话。
- 未知消息类型与非法 JSON 一律忽略。
- 鼠标消息（mouse_move/mouse_click/mouse_scroll）服务端保留支持；网页端触控板已按用户要求移除（用户用物理鼠标），网页端不再发送这三类消息。
- 注入目标为电脑当前焦点窗口，与物理键盘行为一致；平板上的「当前窗口」条由 welcome.window 与 window 推送驱动。
