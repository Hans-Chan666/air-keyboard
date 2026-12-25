# Changelog

本项目的显著变更都记录在这里（格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本）。

## [Unreleased]

### 新增
- 虚拟键盘：所有键（字母 / 数字 / 符号 / 空格等）按下时都有高亮 + 轻微下沉的敲击反馈（原来只有修饰键有）；Caps 键右上角新增指示灯，显示电脑实际 Caps Lock 状态（服务端 welcome/pong 下发 `caps`，5 秒心跳校准）。

### 移除
- 平板端旧的只读「回显条」（绿色闪烁光标那一条）：只在关闭「电脑输入法」时才有内容，只是本地近似记录、会与电脑实际编辑框不同步，却固定占 15% 高度；移除后纵向空间全部还给键盘，可编辑输入区与整段直传保留。

### 修复
- 键盘事件从「只带虚拟键码的 SendInput」改为**扫描码注入**（`KEYEVENTF_SCANCODE` + `MapVirtualKeyW`；Pause 等无映射的键回退 VK），并给 `MetaLeft/MetaRight` 补上扩展键标记。修复绝区零（只认扫描码）里 Esc / Alt / WASD 完全无响应的问题；原神、崩坏：星穹铁道回归正常（2026-12-26 实测）。

## [v0.1.0] - 2026-12-24

首个公开版本。

### 新增
- 平板浏览器零安装虚拟键盘：ANSI 全尺寸布局、Esc/编辑导航行、Fn 呼出 F1–F12、修饰键组合、长按自动重复（模拟物理键盘的 down 重复语义）
- 中文双通道：可编辑输入区（平板输入法整段直传，Unicode 直注）+「电脑输入法」开关（VK 键码交电脑 IME）
- 游戏兼容：管理员权限服务 + SendInput 按住语义（实测原神等提权运行的游戏）
- 配对码 + token 鉴权：6 位配对码 10 分钟轮换、`POST /api/pair`、WebSocket 首条消息必须 `auth`、同 IP 连续错 5 次锁 60 秒
- 启动器面板：系统托盘（纯 ctypes Shell_NotifyIcon）、Ctrl+Alt+K 唤回、单实例、显示访问地址与配对码、UAC 提权启停服务
- PWA manifest + 图标（添加到桌面、独立窗口 / 横屏）
- 自动化测试：网页 DOM 桩烟测 54 项、配对鉴权 e2e 10 项、注入回环 10 项

### 安全
- 无 token 的 WebSocket 连接收到 `auth_failed` 并断开；静态页公开但不含机密
- 删除 `pairing.json` 可撤销全部已配对设备

### 已知限制
- 需要手输电脑 IP（无 mDNS 自动发现）
- 仅 Windows 10/11；局域网明文 HTTP/WebSocket，仅限可信网络
- 可编辑输入区的换行在部分目标输入框会丢失
- 反作弊严格的游戏可能仍不接受注入

[v0.1.0]: https://github.com/Hans-Chan666/air-keyboard/releases/tag/v0.1.0
