# air-keyboard（阶段一原型）

把平板/手机变成 Windows 11 电脑的键盘：电脑端跑一个轻量服务，平板端浏览器打开网页，
按键经 WebSocket 注入电脑当前焦点窗口。面向「宿舍半夜打字不吵室友」等场景。

> 需求与整体规划见项目交接文档《平板/手机当电脑键盘（Windows 11 端）v2》（2026-12-16）。本目录是阶段一实现。

## 功能（阶段一）

- 虚拟键盘敲击：英文字符/数字/符号走 Unicode 直注（绕过输入法）；可开「电脑输入法」开关让字符键交给电脑输入法处理
- 可编辑输入区（平板输入法整段直传）：点输入框用平板自己的输入法组字（候选在平板上），点「发送」或 Ctrl+Enter 整段送进电脑焦点窗口（Unicode 直注，不经过电脑 IME）
- 功能键：Enter、Backspace、Tab、Esc、方向键、Del、F1-F12（折叠面板）
- 修饰键：Shift/Ctrl/Alt/Win，支持组合键（如 Ctrl+C）
- 长按自动重复：任意键按住 500ms 后每 60ms 补发一次按下（松手才发抬起），模拟物理键盘自动重复；短按=单次
- 「电脑输入法」开关：开 = 字符键发原始键码，交给电脑输入法处理（候选窗在电脑屏幕上，用鼠标点选或发空格/数字键选词）；关 = Unicode 直注绕过输入法（默认，英文/混输即用）。中文整句输入用上方的可编辑输入区更顺手
- 状态条：连接状态、延迟毫秒、电脑输入法开关；只读回显条（显示虚拟键盘敲击的字符）
- 断线自动重连（1s 起指数退避，上限 5s）

## 目录结构

- server/  电脑端服务（Python，零第三方依赖：stdlib + ctypes SendInput）
- web/     平板端页面（静态 HTML+CSS+JS，零构建）
- docs/    协议文档（protocol.md）
- tests/   回环端到端测试

## 运行（电脑端）

需要 Python 3.9+。推荐入口：双击桌面快捷方式「air-keyboard 启动器」打开面板（launcher.py）→ 点「启动服务」（始终以管理员权限启动，会弹 UAC 确认；这样普通应用与提权运行的游戏都能注入）；点右上角 × 最小化到系统托盘（服务继续运行），托盘图标右键菜单：显示面板 / 停止服务 / 退出（托盘为纯 ctypes Win32 Shell_NotifyIcon 实现，零依赖）。也可双击 start-server.cmd 无界面启动，或手动在项目根目录执行：

    python -m server

默认监听 0.0.0.0:8765。首次运行 Windows 防火墙会弹窗，请勾选「专用网络」并允许。
也可用管理员 PowerShell 预先加规则：

    netsh advfirewall firewall add rule name="air-keyboard" dir=in action=allow protocol=TCP localport=8765

## 连接（平板端）

1. 平板与电脑连同一 WiFi（宿舍网络；扫不到/连不上先怀疑路由器 AP 隔离）。
2. 华为浏览器打开 http://<电脑IP>:8765/（电脑 IP 用 ipconfig 查看，如 192.168.1.100）。
3. 页面会记住上次 IP 并自动连接；首次手输 IP 后点「连接」。
4. **配对**：首次连接会弹出配对浮层，输入电脑启动器面板上显示的 6 位配对码（10 分钟轮换），配对成功后平板会记住长期 token，以后自动连接。
5. 建议用浏览器菜单「添加至桌面」，以后点图标直达（页面带 manifest.json，支持独立窗口/横屏显示）。
6. 更换电脑 / 删过 pairing.json 后需要重新配对（网页收到 auth_failed 会自动弹配对浮层）。

## 自测

    python -m server
    python tests/target_window.py   # 另开一个终端：打开测试目标窗口
    python tests/ws_client_test.py  # 再开一个终端：模拟平板，10 项断言
    node tests/web_smoke_test.mjs   # 网页端 DOM 桩烟测（54 项断言，需 Node）
    python tests/pairing_test.py 8766  # 配对/鉴权端到端（先临时起一个 python -m server --port 8766）

## 阶段一已知限制

- 无 mDNS 自动发现，需手输 IP → 阶段三
- 无窗口标题回传、无 Caps Lock 指示灯 → 阶段二
- 中文无候选词联想（刻意绕过输入法；远程 IME 为阶段二可选项）

## 许可

[MIT License](LICENSE) © 2026 Hans-Chan666
