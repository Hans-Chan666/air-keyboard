"use strict";

// ---------- 状态 ----------
let ws = null;
let connected = false;
let heartbeatTimer = null;
let reconnectTimer = null;
let reconnectDelay = 1000;
const modState = { shift: false, ctrl: false, alt: false, meta: false };
let echoBuffer = "";

// ---------- DOM ----------
const connStateEl = document.getElementById("conn-state");
const latencyEl = document.getElementById("latency");
const hostInput = document.getElementById("host-input");
const connectBtn = document.getElementById("connect-btn");
const echoTextEl = document.getElementById("echo-text");
const keyboardEl = document.getElementById("keyboard");
const touchpadEl = document.getElementById("touchpad");

// ---------- 发送 ----------
function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  }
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
    connected = true;
    reconnectDelay = 1000;
    setConn("ok", "已连接");
    startHeartbeat();
  };
  ws.onmessage = (ev) => {
    try {
      const m = JSON.parse(ev.data);
      if (m.type === "pong" && typeof m.t === "number") {
        latencyEl.textContent = Math.round(performance.now() - m.t) + " ms";
      }
    } catch (e) { /* ignore */ }
  };
  ws.onclose = () => {
    connected = false;
    stopHeartbeat();
    latencyEl.textContent = "";
    setConn("err", "已断开，重试中…");
    scheduleReconnect();
  };
  ws.onerror = () => { /* onclose 会跟随触发 */ };
}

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
// ---------- 键盘布局（横屏六行，按交接文档分区） ----------
// key(label, code, char, shiftChar, cls)
function key(label, code, char, shift, cls) {
  return { label: label, code: code, char: char || null, shift: shift || null, cls: cls || "" };
}

const ROWS = [
  [ // 第 1 行：数字与符号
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
  ],
  [ // 第 2-4 行：QWERTY 字母
    key("q", "KeyQ", "q", "Q"),
    key("w", "KeyW", "w", "W"),
    key("e", "KeyE", "e", "E"),
    key("r", "KeyR", "r", "R"),
    key("t", "KeyT", "t", "T"),
    key("y", "KeyY", "y", "Y"),
    key("u", "KeyU", "u", "U"),
    key("i", "KeyI", "i", "I"),
    key("o", "KeyO", "o", "O"),
    key("p", "KeyP", "p", "P"),
    key("[", "BracketLeft", "[", "{"),
    key("]", "BracketRight", "]", "}"),
    key("\\", "Backslash", "\\", "|"),
  ],
  [
    key("Caps", "CapsLock", null, null, "mod wide"),
    key("a", "KeyA", "a", "A"),
    key("s", "KeyS", "s", "S"),
    key("d", "KeyD", "d", "D"),
    key("f", "KeyF", "f", "F"),
    key("g", "KeyG", "g", "G"),
    key("h", "KeyH", "h", "H"),
    key("j", "KeyJ", "j", "J"),
    key("k", "KeyK", "k", "K"),
    key("l", "KeyL", "l", "L"),
    key(";", "Semicolon", ";", ":"),
    key("'", "Quote", "'", "\"", "wide"),
  ],
  [
    key("Shift", "ShiftLeft", null, null, "mod wide"),
    key("z", "KeyZ", "z", "Z"),
    key("x", "KeyX", "x", "X"),
    key("c", "KeyC", "c", "C"),
    key("v", "KeyV", "v", "V"),
    key("b", "KeyB", "b", "B"),
    key("n", "KeyN", "n", "N"),
    key("m", "KeyM", "m", "M"),
    key(",", "Comma", ",", "<"),
    key(".", "Period", ".", ">"),
    key("/", "Slash", "/", "?", "wide"),
  ],
  [ // 第 5 行：修饰键、空格、方向键
    key("Ctrl", "ControlLeft", null, null, "mod wide"),
    key("Win", "MetaLeft", null, null, "mod wide"),
    key("Alt", "AltLeft", null, null, "mod wide"),
    key("空格", "Space", " ", null, "space"),
    key("←", "ArrowLeft", null, null, "mod"),
    key("↑", "ArrowUp", null, null, "mod"),
    key("↓", "ArrowDown", null, null, "mod"),
    key("→", "ArrowRight", null, null, "mod"),
  ],
  [ // 第 6 行：功能键区
    key("Esc", "Escape", null, null, "mod"),
    key("Tab", "Tab", null, null, "mod"),
    key("F1-F12", "FTOGGLE", null, null, "mod wider"),
    key("Backspace", "Backspace", null, null, "mod wider"),
    key("Enter", "Enter", null, null, "mod wider"),
    key("Del", "Delete", null, null, "mod"),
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
  keyEls.set(k.code, el);
  keyByCode.set(k.code, k);
  return el;
}

function buildKeyboard() {
  const frow = document.createElement("div");
  frow.id = "frow";
  for (let i = 1; i <= 12; i++) {
    frow.appendChild(makeKeyEl(key("F" + i, "F" + i, null, null, "mod")));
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
  if (frow) frow.classList.toggle("visible");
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

function charOf(k) {
  if (!k.char) return null;
  return (modState.shift && k.shift) ? k.shift : k.char;
}

function onKeyPointerDown(e, k) {
  e.preventDefault();
  try { e.currentTarget.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  if (k.code === "FTOGGLE") { toggleFRow(); return; }
  const modName = MOD_CODES[k.code];
  if (modName) {
    modState[modName] = true;
    e.currentTarget.classList.add("active");
    send({ type: "key_down", code: k.code });
    return;
  }
  const ch = charOf(k);
  const msg = { type: "key_down", code: k.code };
  if (ch) {
    msg.char = ch;
    const mods = currentMods();
    if (mods.length) msg.mods = mods;
    echoAppend(ch);
  } else if (k.code === "Backspace") {
    echoBackspace();
  } else if (k.code === "Enter") {
    echoAppend("\n");
  }
  send(msg);
}

function onKeyPointerUp(e, k) {
  e.preventDefault();
  if (k.code === "FTOGGLE") return;
  const modName = MOD_CODES[k.code];
  if (modName) {
    modState[modName] = false;
    const el = keyEls.get(k.code);
    if (el) el.classList.remove("active");
    send({ type: "key_up", code: k.code });
    return;
  }
  send({ type: "key_up", code: k.code });
}

function bindKeys() {
  for (const [code, el] of keyEls) {
    const k = keyByCode.get(code);
    el.addEventListener("pointerdown", (e) => onKeyPointerDown(e, k));
    el.addEventListener("pointerup", (e) => onKeyPointerUp(e, k));
    el.addEventListener("pointercancel", (e) => onKeyPointerUp(e, k));
  }
}

// ---------- 回显显示条（阶段一只读；阶段三升级为可编辑输入框） ----------
function echoAppend(ch) {
  echoBuffer += ch;
  renderEcho();
}

function echoBackspace() {
  echoBuffer = echoBuffer.slice(0, -1);
  renderEcho();
}

function renderEcho() {
  echoTextEl.textContent = echoBuffer;
}

// ---------- 触控板 ----------
const padPointers = new Map();
let scrollAccum = 0;
let tapInfo = null;

function padReset() {
  padPointers.clear();
  scrollAccum = 0;
  tapInfo = null;
}

touchpadEl.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  try { touchpadEl.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  if (padPointers.size === 0) {
    tapInfo = { count: 1, start: performance.now(), moved: false };
  } else if (padPointers.size === 1 && tapInfo) {
    tapInfo.count = 2;
  }
  padPointers.set(e.pointerId, {
    startX: e.clientX, startY: e.clientY,
    lastX: e.clientX, lastY: e.clientY,
    moved: false,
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
  if (Math.abs(e.clientX - p.startX) > 6 || Math.abs(e.clientY - p.startY) > 6) {
    p.moved = true;
    if (tapInfo) tapInfo.moved = true;
  }
  if (padPointers.size === 1) {
    if (dx !== 0 || dy !== 0) {
      send({ type: "mouse_move", dx: Math.round(dx), dy: Math.round(dy) });
    }
  } else if (padPointers.size === 2) {
    scrollAccum += dy;
    if (Math.abs(scrollAccum) >= 40) {
      const steps = Math.trunc(scrollAccum / 40);
      scrollAccum -= steps * 40;
      if (steps !== 0) send({ type: "mouse_scroll", delta: steps });
    }
  }
});

function padEnd(e) {
  if (!padPointers.has(e.pointerId)) return;
  padPointers.delete(e.pointerId);
  // 还有手指按着：等全部抬起再统一判定（多指手势的 count 取手势期间最大值）
  if (padPointers.size > 0) return;
  if (tapInfo && !tapInfo.moved && performance.now() - tapInfo.start < 350) {
    send({ type: "mouse_click", button: tapInfo.count >= 2 ? "right" : "left" });
  }
  padReset();
}

touchpadEl.addEventListener("pointerup", padEnd);
touchpadEl.addEventListener("pointercancel", padEnd);
touchpadEl.addEventListener("contextmenu", (e) => e.preventDefault());

// ---------- 启动 ----------
buildKeyboard();
bindKeys();

(function init() {
  const saved = localStorage.getItem("airk-host");
  hostInput.value = saved || location.hostname || "";
  if (hostInput.value) connect();
})();



