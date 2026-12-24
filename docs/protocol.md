# air-keyboard 通信协议（阶段一）

传输层：WebSocket over TCP，明文 JSON（局域网内可接受）。
默认端口 8765。页面 http://<电脑IP>:8765/，WebSocket ws://<电脑IP>:8765/ws。
心跳：客户端每 5 秒发应用层 ping，服务端回 pong（带原 t 时间戳）；服务端另每 5 秒发 WS 层 Ping。

## 客户端 -> 服务端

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
{ "type": "welcome", "version": 1, "phase": 1 }

### pong
{ "type": "pong", "t": <ping 原时间戳> }

## 备注

- 阶段一无配对校验：局域网内能访问端口即可连接（阶段三加配对码 + token）。
- 未知消息类型与非法 JSON 一律忽略。
- 鼠标消息（mouse_move/mouse_click/mouse_scroll）服务端保留支持；网页端触控板已按用户要求移除（用户用物理鼠标），网页端不再发送这三类消息。
- 注入目标为电脑当前焦点窗口，与物理键盘行为一致；窗口标题回传见阶段二。
