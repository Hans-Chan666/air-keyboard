"use strict";

// ---------- 状态 ----------
let ws = null;
let connected = false;
let heartbeatTimer = null;
let reconnectTimer = null;
let reconnectDelay = 1000;
const modState = { shift: false, ctrl: false, alt: false, meta: false };
let wsToken = "";      // 长期配对 token（localStorage: airk-token）
let pairNeeded = false; // 未配对/鉴权失败：不自动重连，显示配对浮层

// ---------- DOM ----------
const connStateEl = document.getElementById("conn-state");
const latencyEl = document.getElementById("latency");
const hostInput = document.getElementById("host-input");
const connectBtn = document.getElementById("connect-btn");
const keyboardEl = document.getElementById("keyboard");
const touchpadEl = document.getElementById("touchpad");
const composeInput = document.getElementById("compose-input");
const composeSend = document.getElementById("compose-send");
const pairOverlay = document.getElementById("pair-overlay");
const pairCodeInput = document.getElementById("pair-code");
const pairBtn = document.getElementById("pair-btn");
const pairMsg = document.getElementById("pair-msg");

// 屏蔽浏览器/系统级长按弹窗：长按修饰键再按其他键时出现过「后退/刷新/另存为」二级快捷栏（用户反馈 2026-12-24）
document.addEventListener("contextmenu", (e) => { if (e.target === composeInput) return; e.preventDefault(); });
document.addEventListener("selectstart", (e) => { if (e.target === composeInput) return; e.preventDefault(); });

// ---------- 发送 ----------
function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  }
}

function sendKey(code, type) {
  send({ type: type, code: code });
}

// ---------- 连接 ----------
function setConn(cls, text) {
  connStateEl.className = "badge " + cls;
  connStateEl.textContent = text;
}

function wsUrl(host) {
  const port = location.port || "8765";
  return "ws://" + host + ":" + port + "/ws";
}

function connect() {
  const host = hostInput.value.trim();
  if (!host) {
    setConn("err", "请先输入电脑 IP");
    return;
  }
  localStorage.setItem("airk-host", host);
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  reconnectDelay = 1000;
  if (!wsToken) { setConn("disconnected", "未配对"); showPairOverlay(); return; }
  if (ws) {
    ws.onclose = null;
    try { ws.close(); } catch (e) { /* ignore */ }
  }
  setConn("disconnected", "连接中…");
  try {
    ws = new WebSocket(wsUrl(host));
  } catch (e) {
    setConn("err", "地址无效");
    return;
  }
  ws.onopen = () => {
    // 服务器要求首条消息必须是 auth；收到 welcome 才算连上
    setConn("disconnected", "鉴权中…");
    try { ws.send(JSON.stringify({ type: "auth", token: wsToken })); } catch (e) { /* ignore */ }
  };
  ws.onmessage = (ev) => {
    try {
      const m = JSON.parse(ev.data);
      if (m.type === "pong" && typeof m.t === "number") {
        latencyEl.textContent = Math.round(performance.now() - m.t) + " ms";
        if (typeof m.caps === "boolean") setCaps(m.caps);
      } else if (m.type === "welcome") {
        connected = true;
        reconnectDelay = 1000;
        setConn("ok", "已连接");
        if (typeof m.caps === "boolean") setCaps(m.caps);
        startHeartbeat();
      } else if (m.type === "auth_failed") {
        onAuthFailed();
      }
    } catch (e) { /* ignore */ }
  };
  ws.onclose = () => {
    connected = false;
    stopHeartbeat();
    latencyEl.textContent = "";
    if (pairNeeded) return; // 未配对：不自动重连，等用户输入配对码
    setConn("err", "已断开，重试中…");
    scheduleReconnect();
  };
  ws.onerror = () => { /* onclose 会跟随触发 */ };
}

function onAuthFailed() {
  wsToken = "";
  try { localStorage.removeItem("airk-token"); } catch (e) { /* ignore */ }
  pairNeeded = true;
  connected = false;
  stopHeartbeat();
  setConn("err", "未配对");
  showPairOverlay("配对已失效，请输入电脑上的新配对码");
}

// ---------- 配对浮层：输入电脑启动器面板上的 6 位配对码，换长期 token ----------
function showPairOverlay(msg) {
  pairNeeded = true;
  if (pairOverlay) pairOverlay.classList.remove("hidden");
  if (pairMsg) pairMsg.textContent = msg || "";
  if (pairCodeInput && pairCodeInput.focus) pairCodeInput.focus();
}
function hidePairOverlay() {
  pairNeeded = false;
  if (pairOverlay) pairOverlay.classList.add("hidden");
}
function submitPair() {
  const host = hostInput.value.trim();
  const code = ((pairCodeInput && pairCodeInput.value) || "").replace(/\D/g, "");
  if (!host) { if (pairMsg) pairMsg.textContent = "请先填写电脑 IP"; return; }
  if (code.length !== 6) { if (pairMsg) pairMsg.textContent = "配对码是电脑面板上的 6 位数字"; return; }
  if (typeof fetch !== "function") { if (pairMsg) pairMsg.textContent = "当前环境不支持配对请求"; return; }
  if (pairMsg) pairMsg.textContent = "配对中…";
  const port = location.port || "8765";
  fetch("http://" + host + ":" + port + "/api/pair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: code }),
  }).then((r) => r.json()).then((data) => {
    if (data && data.ok && data.token) {
      wsToken = data.token;
      try { localStorage.setItem("airk-token", wsToken); } catch (e) { /* ignore */ }
      if (pairCodeInput) pairCodeInput.value = "";
      hidePairOverlay();
      connect();
    } else if (data && data.error === "locked") {
      if (pairMsg) pairMsg.textContent = "错误次数过多，请 1 分钟后再试";
    } else {
      if (pairMsg) pairMsg.textContent = "配对码不对，再看一眼电脑启动器上的数字";
    }
  }).catch(() => {
    if (pairMsg) pairMsg.textContent = "连不上电脑服务，请检查 IP 和同一 WiFi";
  });
}
if (pairBtn) pairBtn.addEventListener("click", submitPair);
if (pairCodeInput) pairCodeInput.addEventListener("keydown", (e) => { if (e.key === "Enter") submitPair(); });

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, reconnectDelay);
  reconnectDelay = Math.min(reconnectDelay * 2, 5000);
}

function startHeartbeat() {
  stopHeartbeat();
  heartbeatTimer = setInterval(() => {
    send({ type: "ping", t: performance.now() });
  }, 5000);
}

function stopHeartbeat() {
  if (heartbeatTimer) { clearInterval(heartbeatTimer); heartbeatTimer = null; }
}

connectBtn.addEventListener("click", connect);
hostInput.addEventListener("keydown", (e) => { if (e.key === "Enter") connect(); });
const imeBtn = document.getElementById("ime-btn");
if (imeBtn) {
  imeBtn.addEventListener("click", () => {
    imeMode = !imeMode;
    imeBtn.classList.toggle("on", imeMode);
  });
}


// ---------- 可编辑输入区：平板输入法整段直传 ----------
// 点输入框弹出平板自己的输入法（候选在平板上，不用盯电脑屏幕），组好的整段文本
// 点「发送」一次性走 Unicode 直注送进电脑焦点窗口（不经过电脑 IME）。
function sendCompose() {
  if (!composeInput) return;
  const text = composeInput.value;
  if (!text) return;
  send({ type: "text_input", text: text });
  composeInput.value = "";
  updateComposeHeight();
}
function updateComposeHeight() {
  if (!composeInput || !composeInput.style) return;
  composeInput.style.height = "auto";
  if (typeof composeInput.scrollHeight === "number") {
    composeInput.style.height = Math.min(composeInput.scrollHeight, 120) + "px";
  }
}
if (composeSend) composeSend.addEventListener("click", sendCompose);
if (composeInput) {
  composeInput.addEventListener("input", updateComposeHeight);
  composeInput.addEventListener("keydown", (e) => {
    // Ctrl+Enter 也可发送
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendCompose(); }
  });
}

// ---------- 键盘布局（ANSI 全尺寸横屏，按用户物理键盘排版；F 行可呼出） ----------
// key(label, code, char, shiftChar, cls, widthUnit)
function key(label, code, char, shift, cls, w) {
  return { label: label, code: code, char: char || null, shift: shift || null, cls: cls || "", w: w || 1 };
}

const NAV_KEYS = [ // 折叠态顶行：Esc 常驻 + 编辑导航键（写提示词常用）
  key("Esc", "Escape", null, null, "mod", 1),
  key("Del", "Delete", null, null, "mod", 1),
  key("Home", "Home", null, null, "mod", 1),
  key("End", "End", null, null, "mod", 1),
  key("PgUp", "PageUp", null, null, "mod", 1),
  key("PgDn", "PageDown", null, null, "mod", 1),
  key("←", "ArrowLeft", null, null, "mod", 1),
  key("↑", "ArrowUp", null, null, "mod", 1),
  key("↓", "ArrowDown", null, null, "mod", 1),
  key("→", "ArrowRight", null, null, "mod", 1),
];

const ROWS = [
  [ // 第 1 行：数字与符号 + Backspace
    key("`", "Backquote", "`", "~"),
    key("1", "Digit1", "1", "!"),
    key("2", "Digit2", "2", "@"),
    key("3", "Digit3", "3", "#"),
    key("4", "Digit4", "4", "$"),
    key("5", "Digit5", "5", "%"),
    key("6", "Digit6", "6", "^"),
    key("7", "Digit7", "7", "&"),
    key("8", "Digit8", "8", "*"),
    key("9", "Digit9", "9", "("),
    key("0", "Digit0", "0", ")"),
    key("-", "Minus", "-", "_"),
    key("=", "Equal", "=", "+"),
    key("Backspace", "Backspace", null, null, "mod wider", 2),
  ],
  [ // 第 2 行：Tab + QWERTY
    key("Tab", "Tab", null, null, "mod", 1.5),
    key("Q", "KeyQ", "q", "Q"),
    key("W", "KeyW", "w", "W"),
    key("E", "KeyE", "e", "E"),
    key("R", "KeyR", "r", "R"),
    key("T", "KeyT", "t", "T"),
    key("Y", "KeyY", "y", "Y"),
    key("U", "KeyU", "u", "U"),
    key("I", "KeyI", "i", "I"),
    key("O", "KeyO", "o", "O"),
    key("P", "KeyP", "p", "P"),
    key("[", "BracketLeft", "[", "{"),
    key("]", "BracketRight", "]", "}"),
    key("\\", "Backslash", "\\", "|", "mod", 1.5),
  ],
  [ // 第 3 行：Caps + Home 行字母 + Enter
    key("Caps", "CapsLock", null, null, "mod", 1.75),
    key("A", "KeyA", "a", "A"),
    key("S", "KeyS", "s", "S"),
    key("D", "KeyD", "d", "D"),
    key("F", "KeyF", "f", "F"),
    key("G", "KeyG", "g", "G"),
    key("H", "KeyH", "h", "H"),
    key("J", "KeyJ", "j", "J"),
    key("K", "KeyK", "k", "K"),
    key("L", "KeyL", "l", "L"),
    key(";", "Semicolon", ";", ":"),
    key("'", "Quote", "'", "\"", "mod", 1),
    key("Enter", "Enter", null, null, "mod wider", 2.25),
  ],
  [ // 第 4 行：双 Shift + ZXCV 行
    key("Left Shift", "ShiftLeft", null, null, "mod", 2.25),
    key("Z", "KeyZ", "z", "Z"),
    key("X", "KeyX", "x", "X"),
    key("C", "KeyC", "c", "C"),
    key("V", "KeyV", "v", "V"),
    key("B", "KeyB", "b", "B"),
    key("N", "KeyN", "n", "N"),
    key("M", "KeyM", "m", "M"),
    key(",", "Comma", ",", "<"),
    key(".", "Period", ".", ">"),
    key("/", "Slash", "/", "?", "mod", 1),
    key("Right Shift", "ShiftRight", null, null, "mod", 2.75),
  ],
  [ // 第 5 行：修饰键 + 空格 + Fn 呼出 F 行
    key("Left Ctrl", "ControlLeft", null, null, "mod", 1.25),
    key("Left Win", "MetaLeft", null, null, "mod", 1.25),
    key("Left Alt", "AltLeft", null, null, "mod", 1.25),
    key("Space", "Space", " ", null, "space", 4.75),
    key("Right Alt", "AltRight", null, null, "mod", 1.25),
    key("Right Win", "MetaRight", null, null, "mod", 1.25),
    key("Menu", "ContextMenu", null, null, "mod", 1.25),
    key("Right Ctrl", "ControlRight", null, null, "mod", 1.25),
    key("Fn", "FTOGGLE", null, null, "mod fn", 1.5),
  ],
];

// ---------- 构建键盘 DOM ----------
const keyEls = new Map();
const keyByCode = new Map();

function makeKeyEl(k) {
  const el = document.createElement("div");
  el.className = ("key " + k.cls).trim();
  el.textContent = k.label;
  el.dataset.code = k.code;
  if (el.style) el.style.flexGrow = String(k.w);
  keyEls.set(k.code, el);
  keyByCode.set(k.code, k);
  el.addEventListener("pointerdown", (e) => onKeyPointerDown(e, k));
  el.addEventListener("pointerup", (e) => onKeyPointerUp(e, k));
  el.addEventListener("pointercancel", (e) => onKeyPointerUp(e, k));
  // 按键元素上拦截 touchstart，阻断浏览器长按手势识别（二级快捷栏来源之一）
  el.addEventListener("touchstart", (e) => e.preventDefault(), { passive: false });
  return el;
}

function buildKeyboard() {
  // 顶行两态：折叠态 = 导航行（Esc 常驻 + 编辑键）；Fn 呼出后 = Esc + F1-F12
  const navrow = document.createElement("div");
  navrow.id = "navrow";
  navrow.className = "krow";
  for (const k of NAV_KEYS) navrow.appendChild(makeKeyEl(k));
  // 把触控板放到顶行右侧原来空着的三分之一：导航键 10 份 + 触控板 5 份；按 Fn 时随导航行一起隐藏
  if (touchpadEl) navrow.appendChild(touchpadEl);
  keyboardEl.appendChild(navrow);

  const frow = document.createElement("div");
  frow.id = "frow";
  frow.appendChild(makeKeyEl(key("Esc", "Escape", null, null, "mod")));
  for (let i = 1; i <= 12; i++) {
    const cls = i === 5 || i === 9 ? "mod fgroup" : "mod";
    frow.appendChild(makeKeyEl(key("F" + i, "F" + i, null, null, cls)));
  }
  keyboardEl.appendChild(frow);

  for (const row of ROWS) {
    const rowEl = document.createElement("div");
    rowEl.className = "krow";
    for (const k of row) rowEl.appendChild(makeKeyEl(k));
    keyboardEl.appendChild(rowEl);
  }
}

function toggleFRow() {
  const frow = document.getElementById("frow");
  const navrow = document.getElementById("navrow");
  if (frow) frow.classList.toggle("visible");
  if (navrow) navrow.classList.toggle("hidden");
}

// Caps Lock 指示灯：给 Caps 键加/去 caps-on 类（CSS 画右上角小灯）
function setCaps(on) {
  capsOn = !!on;
  const el = keyEls.get("CapsLock");
  if (el) el.classList.toggle("caps-on", capsOn);
}

// ---------- 按键事件 ----------
const MOD_CODES = {
  ShiftLeft: "shift", ShiftRight: "shift",
  ControlLeft: "ctrl", ControlRight: "ctrl",
  AltLeft: "alt", AltRight: "alt",
  MetaLeft: "meta", MetaRight: "meta",
};

function currentMods() {
  const mods = [];
  if (modState.shift) mods.push("ShiftLeft");
  if (modState.ctrl) mods.push("ControlLeft");
  if (modState.alt) mods.push("AltLeft");
  if (modState.meta) mods.push("MetaLeft");
  return mods;
}

// 字母键判定：k.char 是小写字母且 k.shift 是对应大写字母（数字/符号/Caps 不影响）
function isLetterKey(k) {
  return typeof k.char === "string" && k.char.length === 1 && k.char >= "a" && k.char <= "z"
    && typeof k.shift === "string" && k.shift.length === 1 && k.shift >= "A" && k.shift <= "Z";
}

function charOf(k) {
  if (!k.char) return null;
  // 直输模式下 Caps 对字母生效：Caps 开 → 大写，Shift 临时反转成小写；数字/符号仍只由 Shift 决定
  const upper = isLetterKey(k) ? (capsOn !== !!modState.shift) : !!modState.shift;
  return (upper && k.shift) ? k.shift : k.char;
}

// 中文开关：开 = 字符键发原始键码（电脑输入法出候选，候选窗在电脑端）；关 = Unicode 直注绕过输入法
let imeMode = false;
// Caps Lock 指示灯状态（以服务端 welcome/pong 下发的电脑真实状态为准；点按 Caps 时本地先翻转）
let capsOn = false;

// 长按重复：退格/删除/方向/编辑键按住后先延迟再连续发完整按下-抬起对
const REPEAT_CODES = new Set([
  "Backspace", "Delete", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown",
  "Home", "End", "PageUp", "PageDown",
]);
const REPEAT_DELAY = 500;
const REPEAT_INTERVAL = 60;
const repeatState = new Map();

// 按住自动重复：模拟物理键盘行为——短按=单次，按住 ≥400ms 后每 60ms 发一对
// 完整按下-抬起（burst 对）。文本应用与游戏都按按键事件消费 burst。
// 注意：不要用「重发 down 不抬 up」的模型——慢按（>延迟阈值）会多注一个字符
// （2026-12-24 用户实测聊天框字符翻倍）。
function startRepeat(k) {
  stopRepeat(k);
  const st = { delayTimer: null, intervalTimer: null, active: false };
  repeatState.set(k.code, st);
  st.delayTimer = setTimeout(() => {
    st.active = true;
    st.intervalTimer = setInterval(() => {
      // 物理键盘自动重复语义：按住期间只补 down，up 只在松手发一次
      send({ type: "key_down", code: k.code, repeat: true });
    }, REPEAT_INTERVAL);
  }, REPEAT_DELAY);
}

function stopRepeat(k) {
  const st = repeatState.get(k.code);
  if (!st) return;
  if (st.delayTimer) clearTimeout(st.delayTimer);
  if (st.intervalTimer) clearInterval(st.intervalTimer);
  repeatState.delete(k.code);
}

function onKeyPointerDown(e, k) {
  e.preventDefault();
  try { e.currentTarget.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  // 所有实体键按下都亮起 active（字母/数字/空格等以前没有反馈）；松手或 pointercancel 时移除
  e.currentTarget.classList.add("active");
  if (k.code === "FTOGGLE") { toggleFRow(); return; }
  const modName = MOD_CODES[k.code];
  if (modName) {
    modState[modName] = true;
    sendKey(k.code, "key_down");
    return;
  }
  if (k.code === "CapsLock") setCaps(!capsOn); // 电脑真实状态随后由 pong 校准
  const ch = charOf(k);
  const msg = { type: "key_down", code: k.code };
  // 电脑输入法开或非字符键：不带 char，服务端走 VK 路径
  if (ch && !imeMode) msg.char = ch;
  const mods = currentMods();
  if (mods.length) msg.mods = mods;
  startRepeat(k);
  send(msg);
}

function onKeyPointerUp(e, k) {
  e.preventDefault();
  stopRepeat(k);
  const el = keyEls.get(k.code) || e.currentTarget;
  if (el && el.classList) el.classList.remove("active");
  if (k.code === "FTOGGLE") return;
  const modName = MOD_CODES[k.code];
  if (modName) {
    modState[modName] = false;
    sendKey(k.code, "key_up");
    return;
  }
  sendKey(k.code, "key_up");
}


// ---------- 触控板（位于键盘下方）：单指滑动移动光标、单指轻点左键、双指轻点右键、双指滑动滚动 ----------
const PAD_TAP_MS = 350;        // 按下到抬起短于此值且位移很小才算轻点
const PAD_TAP_SLOP = 6;        // 累计位移超过此值视为滑动，不再当轻点
const PAD_SCROLL_STEP = 40;    // 双指滑动累计 40px 发一格滚轮
const TOUCHPAD_GAIN = 4;       // 小触控板增益：手指移动 1 CSS px → 指针位移 4 CSS px（服务端再按系统 DPI 换算）
const padPointers = new Map();
let padScrollAccum = 0;
let padTap = null;

function padReset() {
  padPointers.clear();
  padScrollAccum = 0;
  padTap = null;
  if (touchpadEl) touchpadEl.classList.remove("pad-touch");
}

if (touchpadEl) {
  touchpadEl.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { touchpadEl.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    touchpadEl.classList.add("pad-touch");
    if (padPointers.size === 0) {
      padTap = { count: 1, start: performance.now(), moved: false };
    } else if (padPointers.size === 1 && padTap) {
      padTap.count = 2; // 两指落下再一起抬起 = 右键
    }
    padPointers.set(e.pointerId, {
      startX: e.clientX, startY: e.clientY,
      lastX: e.clientX, lastY: e.clientY,
    });
  });

  touchpadEl.addEventListener("pointermove", (e) => {
    const p = padPointers.get(e.pointerId);
    if (!p) return;
    e.preventDefault();
    const dx = e.clientX - p.lastX;
    const dy = e.clientY - p.lastY;
    p.lastX = e.clientX;
    p.lastY = e.clientY;
    if (Math.abs(e.clientX - p.startX) > PAD_TAP_SLOP || Math.abs(e.clientY - p.startY) > PAD_TAP_SLOP) {
      if (padTap) padTap.moved = true;
    }
    if (padPointers.size === 1) {
      // 单指：发送放大后的相对位移（CSS 像素；服务端再按系统 DPI 换算成物理像素）
      const mx = Math.round(dx * TOUCHPAD_GAIN);
      const my = Math.round(dy * TOUCHPAD_GAIN);
      if (mx !== 0 || my !== 0) send({ type: "mouse_move", dx: mx, dy: my });
    } else if (padPointers.size === 2) {
      // 双指：只取竖直方向累计滚动；向上滑为负（内容向下滚，同旧版与常见触控板）
      padScrollAccum += dy;
      if (Math.abs(padScrollAccum) >= PAD_SCROLL_STEP) {
        const steps = Math.trunc(padScrollAccum / PAD_SCROLL_STEP);
        padScrollAccum -= steps * PAD_SCROLL_STEP;
        if (steps !== 0) send({ type: "mouse_scroll", delta: steps });
      }
    }
  });

  function padEnd(e, cancelled) {
    if (!padPointers.has(e.pointerId)) return;
    padPointers.delete(e.pointerId);
    if (cancelled && padTap) padTap.moved = true; // 被系统手势取消不算轻点
    // 还有手指按着：等全部抬起再统一判定（多指手势的 count 取手势期间最大值）
    if (padPointers.size > 0) return;
    if (padTap && !padTap.moved && performance.now() - padTap.start < PAD_TAP_MS) {
      send({ type: "mouse_click", button: padTap.count >= 2 ? "right" : "left" });
    }
    padReset();
  }
  touchpadEl.addEventListener("pointerup", (e) => padEnd(e, false));
  touchpadEl.addEventListener("pointercancel", (e) => padEnd(e, true));
  touchpadEl.addEventListener("contextmenu", (e) => e.preventDefault());
}

// ---------- 启动 ----------
buildKeyboard();

(function init() {
  const saved = localStorage.getItem("airk-host");
  wsToken = localStorage.getItem("airk-token") || "";
  hostInput.value = saved || location.hostname || "";
  if (hostInput.value) connect();
})();

