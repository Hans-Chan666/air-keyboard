# air-keyboard

[![Release](https://img.shields.io/github/v/release/Hans-Chan666/air-keyboard?color=2d5fa8)](https://github.com/Hans-Chan666/air-keyboard/releases)
[![CI](https://github.com/Hans-Chan666/air-keyboard/actions/workflows/ci.yml/badge.svg)](https://github.com/Hans-Chan666/air-keyboard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-ffd166.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-555.svg)](#环境要求)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)](#环境要求)

把平板（或手机）变成 Windows 电脑的无线键盘：电脑上跑一个轻量 Python 服务，平板打开浏览器就能用——**平板端零安装**，同一局域网直连。

中文可以用平板自己的输入法整段直传，也可以切到电脑输入法；服务以管理员权限运行后，连原神这类以管理员权限运行的游戏也能注入输入。

![启动器面板](docs/images/launcher.png)

平板端页面（浏览器打开即用，零安装）：

![平板端页面](docs/images/tablet-ui.jpg)

## 特点

- **平板零安装**：只用浏览器（HarmonyOS / Android / iOS 都行），无需装 App；可「添加到桌面」当独立窗口用
- **电脑端零第三方依赖**：Python 标准库 + ctypes（Win32 SendInput），不用 pip install
- **ANSI 全尺寸虚拟键盘**：Esc/编辑导航行、Fn 呼出 F1–F12、修饰键与组合键、长按自动重复；行高上限按屏宽定（键宽:键高 ≈ 1.03:1，接近方形/略宽），多出的高度均匀分成行间距，键帽不会被拉长
- **触控板（高灵敏 ×4）**：嵌在顶行右侧原空白三分之一（导航键右边，与顶行同高）——单指滑动移动光标（位移 ×4）、单指轻点左键、双指轻点右键、双指滑动滚动；不占空格键下方空间，盲打不易误触；Fn 展开 F 行时随导航行暂时隐藏
- **中文双通道**：可编辑输入区 + 平板自己的输入法整段直传（候选在平板上）；也可开「电脑输入法」让字符键走电脑 IME
- **游戏可用**：管理员权限服务 + 扫描码注入 + 按住语义（模拟物理键盘自动重复），提权运行的游戏也能收到按键（原神 / 崩坏：星穹铁道 / 绝区零实测）
- **配对码 + token 鉴权**：同一局域网里没有配对码连不上；配对一次长期有效
- **系统托盘启动器**：显示访问地址与配对码，可最小化到托盘、Ctrl+Alt+K 唤回、单实例

## 环境要求

- Windows 10 / 11（依赖 Win32 SendInput 与托盘 API）
- Python 3.9+（官方安装包自带 tkinter）
- 平板与电脑在同一局域网（同一 WiFi）
- 只在可信局域网使用（见「安全说明」）

## 快速开始

### 1. 电脑端

在项目目录执行：

    python launcher.py

（也可以直接双击 `start-server.cmd`，以普通权限无托盘控制台方式启动；玩提权游戏请用启动器）

1. 在启动器面板点「**启动服务**」→ 弹 UAC 确认 → 服务以管理员权限启动。服务是独立进程：关面板、退出启动器都不影响它，只有点「停止服务」或重启电脑才停。
2. 面板会显示平板访问地址 `http://<电脑IP>:8765/` 和 **6 位配对码**（10 分钟自动轮换）。
3. 首次启动如果 Windows 防火墙弹窗，请允许「专用网络」；也可以管理员 PowerShell 预先加规则：

    netsh advfirewall firewall add rule name="air-keyboard" dir=in action=allow protocol=TCP localport=8765

### 2. 平板端

1. 平板连同一个 WiFi，浏览器打开 `http://<电脑IP>:8765/`（电脑 IP 用 `ipconfig` 查）。
2. 页面会记住上次 IP 自动连接；首次手输 IP 后点「连接」。
3. 首次会弹「配对这台电脑」浮层 → 输入电脑启动器面板上的 6 位配对码 → 配对成功，以后自动连接。
4. 浏览器菜单「添加到桌面」可当图标用（页面带 `manifest.json`，支持独立窗口 / 横屏）。

## 使用说明

- **虚拟键盘**：点键帽＝敲键。短按＝单次；按住 ≥500ms 开始自动重复（模拟物理键盘），松手停止。
- **可编辑输入区（平板输入法整段直传）**：点输入框调起平板自己的输入法，组好中文后点「发送」（或 Ctrl+Enter），整段注入电脑焦点窗口，不经过电脑 IME。
- **「电脑输入法」开关**：关（默认）＝键帽字符走 Unicode 直注，不经过输入法；开＝字符键发原始键码交给电脑输入法处理（候选窗在电脑屏幕上；**游戏必须开这个**）。
- **敲击反馈**：所有按键按下时高亮并轻微下沉（字母/数字等以前没有反馈），松手或 pointercancel 时熄灭。
- **触控板（位于顶行右侧，高灵敏 ×4）**：Esc 等导航键右边那一小块。单指滑动＝移动光标，手指每移动 1px 指针走 4px（服务端再按系统 DPI 换算成物理像素）；单指轻点＝左键；双指轻点＝右键；双指上下滑动＝滚动（约 40px 一格）；触摸时边框微亮。它不在空格键下方，敲空格不会碰到。按 Fn 展开 F 行时导航行连同触控板暂时隐藏，再按 Fn 切回。
- **键盘比例与字号**：行高上限由屏宽决定（行宽:行高 = 16:1，字母键宽:高约 1.03:1，接近方形略宽），多出的纵向高度均匀分到行间距，屏幕铺满且键帽不会被拉长；屏幕较矮（例如输入区唤起平板键盘）时行会自动收缩、不裁切。字母/数字 18px、修饰键 14px、空格 15px。
- **界面精简**：已移除旧的只读回显条（绿色闪烁光标那一条，只在关闭电脑输入法时才有内容）——它只是本地近似记录，光标移动/选中/快捷键后会与电脑实际内容不同步，却长期占 15% 高度。腾出的纵向空间用于让键帽保持常见比例并铺满屏幕，触控板嵌到顶行右侧原空白处；可编辑输入区（平板输入法整段直传）保留不变。
- **Caps 指示灯与大写**：Caps 键右上角小圆灯，亮绿 = 大写开启；状态与电脑实际 Caps Lock 同步（welcome/pong 下发，心跳校准）。直输模式下 Caps 开时字母输出大写，按住 Shift 临时输出小写；数字/符号仍只由 Shift 决定（与物理键盘一致）。
- **Fn**：展开 / 收起 F1–F12 行（展开时顶行导航键连同右侧触控板暂时隐藏，再按一次切回）。
- **状态条**：连接状态、延迟毫秒。
- **托盘**：点 × 最小化到托盘（服务继续运行）；托盘图标右键菜单：显示面板 / 停止服务 / 退出；Ctrl+Alt+K 或再次双击快捷方式唤回面板。

## 游戏兼容（原神 / 崩坏：星穹铁道 / 绝区零）

1. 用启动器「启动服务」→ 服务以管理员权限运行。游戏（原神 / 崩铁 / 绝区零）以高完整性级别运行，普通权限进程无法向它注入输入（Windows UIPI）。
2. 网页上打开「**电脑输入法**」开关（字符键走键码而不是 Unicode），保持游戏在前台。
3. 按住 W 等键会自动重复（模拟物理键盘的自动重复），角色连续移动。

键盘事件按**扫描码**注入（`KEYEVENTF_SCANCODE`，等同于物理键盘走的路）。原神、崩铁吃虚拟键码，绝区零只认扫描码——统一用扫描码后三种游戏都正常（2026-12-26 实测）。

注意：
- 游戏场景不要用「可编辑输入区」整段直传（那是 Unicode 直注，游戏不认）。
- 普通权限服务对普通应用打字没问题，但游戏里会完全没反应。
- 如果游戏里字母键（WASD）没反应而 Esc / Alt 正常：先看看 Windows 输入法是不是中文模式（中文模式会把字母键拦成 `VK_PROCESSKEY`），按 Shift 或 Win+空格 切到英文模式再试。
- 本工具的注入方式与 AutoHotkey 等自动化工具相同；部分游戏 / 反作弊可能限制第三方输入工具，请自行确认目标游戏的使用条款。

## 安全说明

- 服务监听 `0.0.0.0:8765`（局域网可达）；**必须持有配对 token 才能建立可用的 WebSocket 会话**，没有 token 只能拿到静态页面。
- 配对码为 6 位数字，10 分钟自动轮换、配对成功立即换新；同一 IP 连续错 5 次锁定 60 秒。
- token 保存在电脑项目根目录的 `pairing.json`（已 gitignore，不随仓库分发）；平板端存在浏览器 localStorage。
- **撤销所有已配对设备**：删除 `pairing.json`，然后「停止服务」→「启动服务」即可（平板下次会被要求重新配对）。
- 传输是局域网明文 HTTP / WebSocket（无 TLS）——请只在可信的家庭 / 个人局域网使用，不要在公共 WiFi 上开服务，也不要把端口暴露到公网。
- 服务以管理员权限运行，能向任意窗口注入输入，请知悉这一点。

## 目录结构

    server/    电脑端服务（Python 标准库）
      app.py       HTTP 静态 + 配对 API + WebSocket 分发
      pairing.py   配对码 / token / 限速
      inject.py    Win32 SendInput 注入 + PostMessage + 提权检测
      keymap.py    JS KeyboardEvent.code → Windows VK
      wsproto.py   最小 RFC6455 WebSocket 实现
    web/       平板端页面（纯静态 HTML/CSS/JS，无构建）
    launcher.py  启动器面板 + 系统托盘（Tkinter，纯 ctypes 实现托盘）
    docs/      协议文档 protocol.md、截图
    tests/     自动化测试（回环注入、DOM 桩烟测、配对鉴权）
    tools/     辅助自检脚本（图标生成、截屏等）

## 开发与自测

    python -m py_compile launcher.py server/*.py     # 语法检查
    node tests/web_smoke_test.mjs                     # 网页端 DOM 桩烟测（97 项断言）
    python tests/pairing_test.py 8766                 # 配对/鉴权端到端（先临时起 python -m server --port 8766）

回环注入端到端（会向当前前台窗口注入输入，请先聚焦测试目标窗口）：

    python -m server
    python tests/target_window.py     # 另开一个终端：测试目标窗口
    python tests/ws_client_test.py    # 再开一个终端：模拟平板，带 token 鉴权

协议细节见 [docs/protocol.md](docs/protocol.md)。

## 已知限制

- 需要手输电脑 IP，没有 mDNS 自动发现
- 不提供输入预测、联想或自动纠错：直输模式打什么就是什么（大小写由 Shift + Caps 决定）；中文候选与联想请走「电脑输入法」或可编辑输入区用平板自己的输入法
- 输入区换行在部分目标输入框里会丢失（Windows 只认 CR；未做 \n→\r 映射）
- 仅 Windows；仅局域网明文
- 游戏兼容依赖管理员权限服务 + 电脑输入法开关；反作弊严格的游戏可能仍不接受注入

## 许可

[MIT License](LICENSE)
