# 发布文章草稿（air-keyboard）

> 使用说明：主文章适合掘金 / 知乎 / 少数派 / 博客；短版适合即刻 / 小红书 / 微博 / 朋友圈。发布前请按平台调性删改，配图可用 `docs/images/launcher.png`（启动器面板）和 `docs/images/tablet-ui.jpg`（平板端页面）。

---

## 主文章版

### 把吃灰的平板变成电脑键盘：一个「平板零安装」的开源方案

深夜在宿舍打字，机械键盘一响室友就要翻身。想找一块安静的「键盘」——手机当键盘的 App 试过，屏幕太小；手里的几台设备又都是鸿蒙，装不了那些 Android App。

后来想通了一件事：平板自带浏览器，为什么不让浏览器当键盘？

于是我折腾出了 **air-keyboard**：电脑端跑一个 Python 服务，平板浏览器打开网页就能用。同一 WiFi、平板零安装、电脑端零第三方依赖。

开源地址：<https://github.com/Hans-Chan666/air-keyboard>（MIT）

![启动器面板](images/launcher.png)

![平板端页面](images/tablet-ui.jpg)

#### 它能做什么

- **ANSI 全尺寸虚拟键盘**：按我自己的实体键盘排的版，Fn 可以呼出 F1–F12，Esc / 编辑键 / 方向键有独立导航行，支持修饰键组合和长按自动重复
- **中文双通道**：
  - 「可编辑输入区」——调起**平板自己的输入法**组字（候选词在平板上，不用盯着电脑屏幕），整段 Unicode 直传电脑；
  - 「电脑输入法」开关——字符键走 VK 键码，交给电脑输入法处理；
- **游戏可用**：启动器以管理员权限起服务后，原神里能按住 W 走路；
- **配对码 + token 鉴权**：6 位配对码 10 分钟轮换，配对一次长期有效；
- **系统托盘启动器**：面板上显示访问地址和配对码，支持最小化到托盘、Ctrl+Alt+K 唤回、单实例；
- **PWA**：浏览器「添加到桌面」后是独立窗口。

#### 怎么用

环境：Windows 10/11 + Python 3.9+（官方安装包自带 tkinter）。

```powershell
git clone https://github.com/Hans-Chan666/air-keyboard.git
cd air-keyboard
python launcher.py
```

1. 点启动器面板的「启动服务」（会弹一次 UAC，管理员权限是为了游戏兼容）；
2. 面板上会出现平板访问地址和 6 位配对码；
3. 平板连同一 WiFi，浏览器打开 `http://<电脑IP>:8765/`，输入配对码；
4. 开打。

#### 踩过的坑（我觉得这部分最值得看）

**1. 中文输入：两条路，不是二选一**

一开始只做了「Unicode 直注」——把字符直接塞进焦点窗口，绕过输入法。英文很稳，但中文得靠平板输入法：网页里没有输入源，平板打出的汉字要怎么到电脑？

解法是两条通道并存：可编辑输入区 + 平板输入法整段直传（Unicode），和「电脑输入法」开关（VK 键码交电脑 IME）。前者解决「候选词在平板上」，后者解决「游戏只认按键事件」。

**2. 原神里为什么完全没反应：两道墙**

这是整个项目最折腾的部分：

- **第一道墙 UIPI**：游戏以高完整性级别（管理员）运行，普通权限的服务进程发过去的 SendInput 被系统直接拦掉。所以服务必须提权运行。
- **第二道墙：游戏读的是「按住状态」**。一开始我用「按下-抬起」成对重复来模拟长按，结果角色一直抽搐——游戏看到的是每秒 16 次快速点击。改成：按下发一条 down，按住期间只补 down 不发 up，松手才发 up——这才是物理键盘自动重复的语义，角色终于平滑地走了。
- 中间还试过 PostMessage 直发窗口消息：能绕过钩子，但游戏侧状态机很诡异（按一下变按住、再按失效），最后定位为实验性路径，没有采用。

**3. Win11 托盘：一个空白槽位引发的连环 bug**

- `NOTIFYICONDATAW.uFlags` 忘了置位（NIF_MESSAGE | NIF_ICON | NIF_TIP）→ 图标不画、点击无反应，但 `Shell_NotifyIcon` 依然返回成功，极具迷惑性；
- Pillow 存的 `.ico` 全是 PNG 条目 → 托盘小尺寸不渲染，改成手写 DIB 条目；
- Win11 22H2 新图标默认进 `^` 溢出菜单，要把 `NotifyIconSettings` 里自己的 `IsPromoted` 置 1——而这个注册表子键必须用 `KEY_READ | KEY_WRITE` 打开（KEY_WRITE 不含读权限，`QueryValueEx` 会被 Access Denied 静默吞掉）；
- `TrackPopupMenu` 坐标写死 (0,0) → 右键菜单飞到屏幕左上角，改成 `GetCursorPos`。

**4. 其他小坑**

- Tkinter 非线程安全：单实例唤醒在后台线程调 Tk 把主实例搞崩，改成队列回主线程；
- `tk.Button` 不认 `title=` 选项，加了直接启动崩溃；
- 判断是否提权用 token API 在本机误报，换成 `shell32.IsUserAnAdmin`；
- 服务端写配对状态文件 pairing.json，删除即撤销全部已配对设备。

#### 技术栈

- 电脑端：Python 标准库（自写最小 RFC6455 WebSocket、ctypes 调 Win32 SendInput、ctypes 实现托盘 Shell_NotifyIcon、Tkinter 面板）——**零第三方依赖**；
- 平板端：纯静态 HTML/CSS/JS，无构建；
- 安全：配对码 + token 鉴权、WebSocket 首条消息必须 auth、同 IP 连错 5 次锁 60 秒。

#### 已知限制

- 需要手输电脑 IP（mDNS 自动发现还没做）；
- 仅 Windows 10/11；
- 局域网明文 HTTP/WebSocket（无 TLS），只在可信网络用；
- 可编辑输入区的换行在部分目标输入框会丢失；
- 反作弊严格的游戏可能仍不接受注入，请自行确认目标游戏的使用条款。

#### 最后

项目是 MIT 开源的，欢迎试用、提 issue、PR，或者点个 star：<https://github.com/Hans-Chan666/air-keyboard>

如果你也在用鸿蒙设备、也想让吃灰平板发挥点余热，欢迎告诉我你的场景。

---

## 短版（即刻 / 小红书 / 微博）

**标题：把吃灰平板变成电脑键盘：一个平板零安装的浏览器方案（开源）**

宿舍深夜打字不想吵室友，手机当键盘又太小，手里的鸿蒙设备也装不了那些 Android 键盘 App。干脆自己写了一个：电脑跑 Python 服务，平板浏览器打开就用，同一 WiFi，平板零安装、电脑端无第三方依赖。

- ANSI 全尺寸键盘 + Fn F1–F12 + 长按自动重复
- 中文：可编辑输入区（平板自己的输入法整段直传）+ 电脑输入法开关
- 提权后原神里也能用（按住 W 走路）
- 配对码 + token 鉴权；托盘启动器；PWA

几个踩坑：UIPI 权限墙、游戏的「按住状态」vs「连点」（角色抽搐）、Win11 托盘 uFlags/IsPromoted/KEY_READ 连环坑……细节都写在 README 和 CHANGELOG 里了。

开源（MIT）：<https://github.com/Hans-Chan666/air-keyboard>

Windows 10/11 + Python 3.9+，`python launcher.py` → 启动服务 → 平板输配对码就行。欢迎拍砖 / 提 issue / star。
