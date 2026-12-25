// air-keyboard 网页端烟测：在 Node 的 DOM 桩环境里运行 web/app.js，
// 验证键盘构建与比例、按键事件到 WebSocket 消息的映射、敲击反馈与 Caps 灯、触控板手势、整段直传、配对、心跳与自动重连。
// 运行：node tests/web_smoke_test.mjs
import vm from "node:vm";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const code = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const htmlCode = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");
const cssCode = fs.readFileSync(path.join(root, "web", "style.css"), "utf8");

let passed = 0;
let failed = 0;
function check(name, cond, detail = "") {
  if (cond) { passed++; console.log("[PASS] " + name); }
  else { failed++; console.log("[FAIL] " + name + (detail ? " " + detail : "")); }
}

// ---------- 最小 DOM 桩 ----------
class ClassList {
  constructor(el) { this.el = el; this.set = new Set(); }
  sync() { this.el._className = [...this.set].join(" "); }
  add(...c) { c.forEach((x) => this.set.add(x)); this.sync(); }
  remove(...c) { c.forEach((x) => this.set.delete(x)); this.sync(); }
  toggle(c, force) { const want = force === undefined ? !this.set.has(c) : force; if (want) this.set.add(c); else this.set.delete(c); this.sync(); }
  contains(c) { return this.set.has(c); }
}
class El {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.listeners = {};
    this._className = "";
    this._text = "";
    this.dataset = {};
    this.value = "";
    this.id = "";
    this.style = {};
    this.classList = new ClassList(this);
  }
  get className() { return this._className; }
  set className(v) {
    this._className = String(v);
    this.classList.set = new Set(this._className.split(/\s+/).filter(Boolean));
  }
  get textContent() { return this._text; }
  set textContent(v) { this._text = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, ev) { (this.listeners[type] || []).forEach((fn) => fn(ev)); }
  setPointerCapture() {}
}
const allEls = [];
const byId = {};
for (const id of ["conn-state", "latency", "host-input", "connect-btn", "keyboard", "touchpad", "ime-btn", "compose-input", "compose-send", "pair-overlay", "pair-code", "pair-btn", "pair-msg"]) {
  const el = new El("div");
  el.id = id;
  byId[id] = el;
  allEls.push(el);
}
const documentStub = {
  _listeners: {},
  addEventListener(type, fn) { (this._listeners[type] ||= []).push(fn); },
  getElementById(id) { return allEls.find((e) => e.id === id) || null; },
  createElement(tag) { const el = new El(tag); allEls.push(el); return el; },
};

// ---------- WebSocket / 存储 / 位置 / 定时器桩 ----------
class FakeWS {
  static instances = [];
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 0; this.sent = []; FakeWS.instances.push(this); }
  send(data) { this.sent.push(JSON.parse(data)); }
  open() { this.readyState = 1; if (this.onopen) this.onopen(); }
  close() { this.readyState = 3; if (this.onclose) this.onclose(); }
}
const localStorageStub = {
  _m: {},
  getItem(k) { return Object.prototype.hasOwnProperty.call(this._m, k) ? this._m[k] : null; },
  setItem(k, v) { this._m[k] = String(v); },
  removeItem(k) { delete this._m[k]; },
};
// 预置已配对 token：页面加载应带 token 自动连接
localStorageStub._m["airk-token"] = "tkn-test";
const locationStub = { port: "8765", hostname: "127.0.0.1" };
const timers = { intervals: [], timeouts: [] };
const performanceStub = { now: () => Date.now() };

const sandbox = {
  document: documentStub,
  localStorage: localStorageStub,
  location: locationStub,
  WebSocket: FakeWS,
  performance: performanceStub,
  console,
  setInterval: (fn, ms) => { const t = { fn, ms }; timers.intervals.push(t); return t; },
  clearInterval: (t) => { const i = timers.intervals.indexOf(t); if (i >= 0) timers.intervals.splice(i, 1); },
  setTimeout: (fn, ms) => { const t = { fn, ms }; timers.timeouts.push(t); return t; },
  clearTimeout: (t) => { const i = timers.timeouts.indexOf(t); if (i >= 0) timers.timeouts.splice(i, 1); },
};

vm.runInNewContext(code, sandbox);

// ---------- 辅助 ----------
function findKey(code) { return allEls.find((e) => e.dataset && e.dataset.code === code); }
function ptr(el, type, extra = {}) {
  el.dispatch(type, Object.assign({ preventDefault() {}, currentTarget: el, target: el, pointerId: 1 }, extra));
}
function lastSent() {
  const ws = FakeWS.instances[FakeWS.instances.length - 1];
  return ws.sent[ws.sent.length - 1];
}
function sameMsg(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

// ---------- 1. 键盘构建 ----------
const keyboard = byId["keyboard"];
check("键盘区构建（导航行 + F 行 + 5 行）", keyboard.children.length === 7, "实际 " + keyboard.children.length);
check("F1-F12 折叠行存在", !!documentStub.getElementById("frow"));
check("按键元素 >= 60 个", allEls.filter((e) => e.dataset && e.dataset.code).length >= 60);
check("全局 contextmenu/selectstart 屏蔽已登记", !!(documentStub._listeners.contextmenu && documentStub._listeners.selectstart));
check("旧只读回显条已从页面/样式/脚本中移除",
  !htmlCode.includes("id=\"echo\"") && !htmlCode.includes("echo-caret") && !cssCode.includes("#echo") && !cssCode.includes("@keyframes blink") && !code.includes("echoBuffer") && !code.includes("renderEcho"));
check("可编辑输入区仍然保留（整段直传入口未受影响）", htmlCode.includes("id=\"compose-input\"") && code.includes("function sendCompose("));
const navRowBuilt = keyboard.children[0];
const fRowBuilt = documentStub.getElementById("frow");
check("顶部导航行：10 个导航键 + 右侧触控板，无空白占位", navRowBuilt.children.length === 11 && navRowBuilt.children.slice(0, 10).every((c) => c.dataset && c.dataset.code) && navRowBuilt.children[10] === byId["touchpad"], "实际 " + navRowBuilt.children.length);
check("F 行铺满：Esc + F1-F12 共 13 键、无占位空白", fRowBuilt.children.length === 13 && fRowBuilt.children.every((c) => c.dataset && c.dataset.code), "实际 " + fRowBuilt.children.length);
check("键帽行高设上限（行宽:行高 = 16:1，宽≥高）且多出的高度均匀分到行间距",
  cssCode.includes("max-height: calc((100vw - 12px) / 16)") && /#keyboard \{[^}]*justify-content: space-between/s.test(cssCode) && !cssCode.includes("aspect-ratio: 20 / 1"));
check("键帽字号放大一档（字母/数字 18px、修饰键 14px）",
  /\.key \{[^}]*font-size: 18px/s.test(cssCode) && /\.key\.mod \{[^}]*font-size: 14px/s.test(cssCode));
check("触控板位于顶行右侧而非空格键下方（导航键 10 份 + 触控板 5 份）",
  !!byId["touchpad"] && /#touchpad \{[^}]*flex: 5 1 0/s.test(cssCode) && !/#touchpad \{[^}]*flex: 1 1 auto/s.test(cssCode) && htmlCode.includes("不占键盘下方，敲空格不会碰到"));
check("触控板提示标明 ×4 灵敏度与手势", htmlCode.includes("触控板 ×4") && htmlCode.includes("单指移动") && htmlCode.includes("双指右键/滚动"));
// ANSI 结构断言（对齐用户物理键盘排版）
const krows = keyboard.children.slice(2);
check("ANSI：数字行尾 Backspace", krows[0].children[krows[0].children.length - 1].dataset.code === "Backspace");
check("ANSI：第二行行首 Tab", krows[1].children[0].dataset.code === "Tab");
check("ANSI：第三行行尾 Enter", krows[2].children[krows[2].children.length - 1].dataset.code === "Enter");
check("ANSI：第四行双 Shift", krows[3].children[0].dataset.code === "ShiftLeft" && krows[3].children[krows[3].children.length - 1].dataset.code === "ShiftRight");
check("ANSI：底行含 Fn 呼出键", krows[4].children.some((c) => c.dataset.code === "FTOGGLE"));

// ---------- 2. 自动连接 ----------
check("按页面主机名自动连接", FakeWS.instances.length === 1 && FakeWS.instances[0].url === "ws://127.0.0.1:8765/ws",
  FakeWS.instances.length ? FakeWS.instances[0].url : "无实例");
const ws = FakeWS.instances[0];
ws.open();
check("open 后首条发 auth(token)", sameMsg(lastSent(), { type: "auth", token: "tkn-test" }), JSON.stringify(lastSent()));
check("welcome 前尚未标记已连接", byId["conn-state"].textContent !== "已连接");
ws.onmessage({ data: JSON.stringify({ type: "welcome", version: 1, phase: 1, elevated: true }) });
check("welcome 后状态条显示已连接", byId["conn-state"].textContent === "已连接" && byId["conn-state"].classList.contains("ok"));

// ---------- 3. 心跳与延迟 ----------
check("心跳定时器已启动", timers.intervals.length === 1);
timers.intervals[0].fn();
check("心跳发送 ping", lastSent() && lastSent().type === "ping" && typeof lastSent().t === "number");
ws.onmessage({ data: JSON.stringify({ type: "pong", t: performanceStub.now() - 42 }) });
check("延迟显示", /ms$/.test(byId["latency"].textContent), byId["latency"].textContent);

// ---------- 4. 字符键 ----------
ptr(findKey("KeyQ"), "pointerdown");
check("key_down 携带 char", sameMsg(lastSent(), { type: "key_down", code: "KeyQ", char: "q" }), JSON.stringify(lastSent()));
ptr(findKey("KeyQ"), "pointerup");
check("key_up 跟随", sameMsg(lastSent(), { type: "key_up", code: "KeyQ" }));

// ---------- 5. Shift 大写 ----------
ptr(findKey("ShiftLeft"), "pointerdown");
check("修饰键按下发 VK", sameMsg(lastSent(), { type: "key_down", code: "ShiftLeft" }));
ptr(findKey("KeyA"), "pointerdown");
check("Shift+A -> 大写 A 且带 mods", sameMsg(lastSent(), { type: "key_down", code: "KeyA", char: "A", mods: ["ShiftLeft"] }), JSON.stringify(lastSent()));
ptr(findKey("KeyA"), "pointerup");
ptr(findKey("ShiftLeft"), "pointerup");
check("Shift 抬起发 key_up", sameMsg(lastSent(), { type: "key_up", code: "ShiftLeft" }));

// ---------- 6. Ctrl 组合键 ----------
ptr(findKey("ControlLeft"), "pointerdown");
ptr(findKey("KeyC"), "pointerdown");
check("Ctrl+C -> mods 携带 ControlLeft", sameMsg(lastSent(), { type: "key_down", code: "KeyC", char: "c", mods: ["ControlLeft"] }), JSON.stringify(lastSent()));
ptr(findKey("KeyC"), "pointerup");
ptr(findKey("ControlLeft"), "pointerup");

// ---------- 8. F 行开关 ----------
const frow = documentStub.getElementById("frow");
const navrowEl = documentStub.getElementById("navrow");
ptr(findKey("FTOGGLE"), "pointerdown");
check("Fn 呼出：F 行展开且导航行隐藏", frow.classList.contains("visible") && navrowEl.classList.contains("hidden"));
ptr(findKey("FTOGGLE"), "pointerdown");
check("Fn 收起：F 行隐藏且导航行恢复", !frow.classList.contains("visible") && !navrowEl.classList.contains("hidden"));
// ---------- 9. 断线与自动重连 ----------
ws.close();
check("断线安排重试定时器", timers.timeouts.length === 1);
timers.timeouts[0].fn();
check("自动重连创建新连接", FakeWS.instances.length === 2);
const ws2 = FakeWS.instances[1];
ws2.open();
check("重连后发出 auth", sameMsg(lastSent(), { type: "auth", token: "tkn-test" }), JSON.stringify(lastSent()));
ws2.onmessage({ data: JSON.stringify({ type: "welcome", version: 1, phase: 1 }) });
check("重连后状态恢复", byId["conn-state"].textContent === "已连接");

// ---------- 10. 长按重复 ----------
ptr(findKey("Backspace"), "pointerdown");
check("Backspace 首按发 key_down", sameMsg(lastSent(), { type: "key_down", code: "Backspace" }), JSON.stringify(lastSent()));
const repTimerIdx = timers.timeouts.length - 1;
check("长按延迟定时器已登记（500ms）", timers.timeouts[repTimerIdx] && timers.timeouts[repTimerIdx].ms === 500);
timers.timeouts[repTimerIdx].fn();
const repIntIdx = timers.intervals.length - 1;
check("重复间隔定时器已登记（60ms）", timers.intervals[repIntIdx] && timers.intervals[repIntIdx].ms === 60);
timers.intervals[repIntIdx].fn();
timers.intervals[repIntIdx].fn();
check("按住重复只补 key_down(repeat 标记)", sameMsg(ws2.sent.slice(-2), [
  { type: "key_down", code: "Backspace", repeat: true },
  { type: "key_down", code: "Backspace", repeat: true },
]), JSON.stringify(ws2.sent.slice(-2)));
ptr(findKey("Backspace"), "pointerup");
check("抬起停止重复并发 key_up", sameMsg(lastSent(), { type: "key_up", code: "Backspace" }) && timers.intervals.length === repIntIdx);

// ---------- 11. 中文（IME）开关 ----------
const imeBtnEl = byId["ime-btn"];
imeBtnEl.dispatch("click", {});
check("IME 开关打开有高亮", imeBtnEl.classList.contains("on"));
ptr(findKey("KeyQ"), "pointerdown");
check("IME 模式字符键不带 char", sameMsg(lastSent(), { type: "key_down", code: "KeyQ" }), JSON.stringify(lastSent()));
ptr(findKey("KeyQ"), "pointerup");
imeBtnEl.dispatch("click", {});
ptr(findKey("KeyQ"), "pointerdown");
check("关闭后恢复带 char", sameMsg(lastSent(), { type: "key_down", code: "KeyQ", char: "q" }), JSON.stringify(lastSent()));
ptr(findKey("KeyQ"), "pointerup");

// ---------- 12. 可编辑输入区（平板输入法整段直传） ----------
const composeEl = byId["compose-input"];
const composeSendEl = byId["compose-send"];
check("可编辑输入区元素存在", !!composeEl && !!composeSendEl);
composeEl.value = "你好，世界";
composeSendEl.dispatch("click", {});
check("整段发送 text_input", sameMsg(lastSent(), { type: "text_input", text: "你好，世界" }), JSON.stringify(lastSent()));
check("发送后输入框清空", composeEl.value === "");
composeEl.value = "abc";
composeSendEl.dispatch("click", {});
check("纯英文也走 text_input 整段", sameMsg(lastSent(), { type: "text_input", text: "abc" }), JSON.stringify(lastSent()));
const beforeEmpty = ws2.sent.length;
composeEl.value = "";
composeSendEl.dispatch("click", {});
check("空文本不发送", ws2.sent.length === beforeEmpty);
composeEl.value = "ctrl-enter测试";
composeEl.dispatch("keydown", { key: "Enter", ctrlKey: true, metaKey: false, preventDefault() {} });
check("Ctrl+Enter 也可发送", sameMsg(lastSent(), { type: "text_input", text: "ctrl-enter测试" }) && composeEl.value === "", JSON.stringify(lastSent()));

// ---------- 13. 鉴权失败与配对 ----------
ws2.onmessage({ data: JSON.stringify({ type: "auth_failed" }) });
check("auth_failed 清空 token", localStorageStub._m["airk-token"] === undefined);
check("auth_failed 显示配对浮层", !byId["pair-overlay"].classList.contains("hidden"));
check("auth_failed 状态为未配对", byId["conn-state"].textContent === "未配对", byId["conn-state"].textContent);
const beforeCloseTimeouts = timers.timeouts.length;
ws2.close();
check("未配对后不自动重连", timers.timeouts.length === beforeCloseTimeouts && FakeWS.instances.length === 2);
byId["pair-code"].value = "123456";
let fetchReq = null;
sandbox.fetch = (url, opts) => { fetchReq = { url: url, opts: opts }; return Promise.resolve({ json: () => Promise.resolve({ ok: true, token: "tkn-new" }) }); };
byId["pair-btn"].dispatch("click", {});
await new Promise((r) => setImmediate(r));
await new Promise((r) => setImmediate(r));
check("配对请求 POST /api/pair 带配对码", !!fetchReq && /\/api\/pair$/.test(fetchReq.url) && fetchReq.opts.method === "POST" && JSON.parse(fetchReq.opts.body).code === "123456", fetchReq ? fetchReq.url : "no fetch");
check("配对成功保存 token 并隐藏浮层", localStorageStub._m["airk-token"] === "tkn-new" && byId["pair-overlay"].classList.contains("hidden"));
check("配对成功后立即新建连接", FakeWS.instances.length === 3);
const ws3 = FakeWS.instances[2];
ws3.open();
check("新连接用新 token 发 auth", sameMsg(lastSent(), { type: "auth", token: "tkn-new" }), JSON.stringify(lastSent()));
ws3.onmessage({ data: JSON.stringify({ type: "welcome", version: 1, phase: 1 }) });
check("新 token 连接后恢复已连接", byId["conn-state"].textContent === "已连接");

// ---------- 14. 敲击反馈：所有键按下高亮、抬起熄灭 ----------
const qEl = findKey("KeyQ");
ptr(qEl, "pointerdown");
check("字母键按下点亮 active", qEl.classList.contains("active"));
ptr(qEl, "pointerup");
check("字母键抬起熄灭 active", !qEl.classList.contains("active"));
const d5 = findKey("Digit5");
ptr(d5, "pointerdown");
check("数字键按下点亮 active", d5.classList.contains("active"));
ptr(d5, "pointerup");
check("数字键抬起熄灭 active", !d5.classList.contains("active"));
const sp = findKey("Space");
ptr(sp, "pointerdown");
check("空格按下点亮 active", sp.classList.contains("active"));
ptr(sp, "pointerup");
check("空格抬起熄灭 active", !sp.classList.contains("active"));
const sh = findKey("ShiftLeft");
ptr(sh, "pointerdown");
check("修饰键按下仍点亮 active", sh.classList.contains("active"));
ptr(sh, "pointerup");
check("修饰键抬起熄灭 active", !sh.classList.contains("active"));
// 长按期间高亮保持，松手熄灭
const wEl = findKey("KeyW");
ptr(wEl, "pointerdown");
const wDelayIdx = timers.timeouts.length - 1;
check("字母键长按等待期间保持高亮", wEl.classList.contains("active") && timers.timeouts[wDelayIdx] && timers.timeouts[wDelayIdx].ms === 500);
timers.timeouts[wDelayIdx].fn();
const wIntIdx = timers.intervals.length - 1;
timers.intervals[wIntIdx].fn();
check("长按重复期间仍保持高亮", wEl.classList.contains("active"));
ptr(wEl, "pointerup");
check("字母键抬起熄灭高亮并停止重复", !wEl.classList.contains("active") && timers.intervals.length === wIntIdx);
// pointercancel 也要清除高亮（防止卡住）
const eEl = findKey("KeyE");
ptr(eEl, "pointerdown");
ptr(eEl, "pointercancel");
check("pointercancel 清除高亮", !eEl.classList.contains("active"));

// ---------- 15. Caps Lock 指示灯与状态同步 ----------
const capsEl = findKey("CapsLock");
check("Caps 初始灯灭", !capsEl.classList.contains("caps-on"));
ptr(capsEl, "pointerdown");
check("Caps 按下点亮指示灯并高亮", capsEl.classList.contains("caps-on") && capsEl.classList.contains("active"));
ptr(capsEl, "pointerup");
check("Caps 抬起灯保持亮、高亮熄灭", capsEl.classList.contains("caps-on") && !capsEl.classList.contains("active"));
ws3.onmessage({ data: JSON.stringify({ type: "pong", t: performanceStub.now() - 10, caps: false }) });
check("pong 的 caps:false 校准灯灭", !capsEl.classList.contains("caps-on"));
ws3.onmessage({ data: JSON.stringify({ type: "pong", t: performanceStub.now() - 10, caps: true }) });
check("pong 的 caps:true 校准灯亮", capsEl.classList.contains("caps-on"));
ws3.onmessage({ data: JSON.stringify({ type: "welcome", version: 1, phase: 1, caps: false }) });
check("welcome 的 caps 校准灯灭", !capsEl.classList.contains("caps-on"));
ptr(capsEl, "pointerdown");
check("再次点 Caps 本地先行翻转亮", capsEl.classList.contains("caps-on"));
ptr(capsEl, "pointerup");

// Caps Lock 对直输字符的实际影响（物理键盘行为：Caps 只作用于字母，Shift 在 Caps 开时反转字母大小写）
ptr(findKey("KeyA"), "pointerdown");
check("Caps 开启时直输 A -> 大写字符 A", sameMsg(lastSent(), { type: "key_down", code: "KeyA", char: "A" }), JSON.stringify(lastSent()));
ptr(findKey("KeyA"), "pointerup");
ptr(findKey("ShiftLeft"), "pointerdown");
ptr(findKey("KeyA"), "pointerdown");
check("Caps 开启 + Shift 按 A -> 小写 a（Shift 反转）", sameMsg(lastSent(), { type: "key_down", code: "KeyA", char: "a", mods: ["ShiftLeft"] }), JSON.stringify(lastSent()));
ptr(findKey("KeyA"), "pointerup");
ptr(findKey("ShiftLeft"), "pointerup");
ptr(findKey("Digit1"), "pointerdown");
check("Caps 开启不影响数字键（1）", sameMsg(lastSent(), { type: "key_down", code: "Digit1", char: "1" }), JSON.stringify(lastSent()));
ptr(findKey("Digit1"), "pointerup");
ptr(findKey("ShiftLeft"), "pointerdown");
ptr(findKey("Digit1"), "pointerdown");
check("Caps 开启时 Shift+1 仍是 !（符号不受 Caps 影响）", sameMsg(lastSent(), { type: "key_down", code: "Digit1", char: "!", mods: ["ShiftLeft"] }), JSON.stringify(lastSent()));
ptr(findKey("Digit1"), "pointerup");
ptr(findKey("ShiftLeft"), "pointerup");
ptr(capsEl, "pointerdown"); ptr(capsEl, "pointerup");
check("再点一次 Caps 灯灭", !capsEl.classList.contains("caps-on"));
ptr(findKey("KeyA"), "pointerdown");
check("Caps 关闭后 A 恢复小写 a", sameMsg(lastSent(), { type: "key_down", code: "KeyA", char: "a" }), JSON.stringify(lastSent()));
ptr(findKey("KeyA"), "pointerup");

// ---------- 16. 触控板回归：单指移动/轻点、双指右键/滚动、取消不误触 ----------
const tp = byId["touchpad"];
const countClicks = () => ws3.sent.filter((m) => m.type === "mouse_click").length;
// 单指拖动：发相对位移，结束后不算轻点
const clicksBeforeDrag = countClicks();
ptr(tp, "pointerdown", { clientX: 100, clientY: 100 });
check("触控板按下进入触摸态（边框高亮）", tp.classList.contains("pad-touch"));
ptr(tp, "pointermove", { clientX: 110, clientY: 105 });
check("单指拖动 10,5 经 ×4 增益发 mouse_move(40, 20)", sameMsg(lastSent(), { type: "mouse_move", dx: 40, dy: 20 }), JSON.stringify(lastSent()));
ptr(tp, "pointermove", { clientX: 120, clientY: 100 });
check("继续拖动发增量位移(40, -20)", sameMsg(lastSent(), { type: "mouse_move", dx: 40, dy: -20 }), JSON.stringify(lastSent()));
ptr(tp, "pointermove", { clientX: 121.4, clientY: 99.6 });
check("小步拖动也放大并四舍五入（1.4,-0.4 → 6,-2）", sameMsg(lastSent(), { type: "mouse_move", dx: 6, dy: -2 }), JSON.stringify(lastSent()));
ptr(tp, "pointerup", { clientX: 120, clientY: 100 });
check("拖动结束不触发点击且退出触摸态", countClicks() === clicksBeforeDrag && !tp.classList.contains("pad-touch"));
// 单指轻点 -> 左键
const clicksBeforeTap = countClicks();
ptr(tp, "pointerdown", { clientX: 200, clientY: 200 });
ptr(tp, "pointerup", { clientX: 200, clientY: 200 });
check("单指轻点 -> 左键（只发一次）", countClicks() === clicksBeforeTap + 1 && sameMsg(lastSent(), { type: "mouse_click", button: "left" }), JSON.stringify(lastSent()));
// 双指轻点 -> 右键（等两指都抬起才判定，不会先发左键）
const clicksBeforeRight = countClicks();
ptr(tp, "pointerdown", { pointerId: 11, clientX: 300, clientY: 300 });
ptr(tp, "pointerdown", { pointerId: 12, clientX: 350, clientY: 300 });
ptr(tp, "pointerup", { pointerId: 11, clientX: 300, clientY: 300 });
check("双指只抬起一指时还不触发点击", countClicks() === clicksBeforeRight);
ptr(tp, "pointerup", { pointerId: 12, clientX: 350, clientY: 300 });
check("双指轻点 -> 右键（只发一次，无左键误触）", countClicks() === clicksBeforeRight + 1 && sameMsg(lastSent(), { type: "mouse_click", button: "right" }), JSON.stringify(lastSent()));
// 双指滑动滚动：每 40px 一格，向上滑为负
ptr(tp, "pointerdown", { pointerId: 21, clientX: 400, clientY: 400 });
ptr(tp, "pointerdown", { pointerId: 22, clientX: 450, clientY: 400 });
const sentBeforeScroll = ws3.sent.length;
ptr(tp, "pointermove", { pointerId: 21, clientX: 400, clientY: 380 });
check("双指小幅滑动（累计 20px 未到阈值）不滚动", ws3.sent.length === sentBeforeScroll);
ptr(tp, "pointermove", { pointerId: 21, clientX: 400, clientY: 355 });
check("双指上滑累计 45px -> 滚动 delta 为 -1", sameMsg(lastSent(), { type: "mouse_scroll", delta: -1 }), JSON.stringify(lastSent()));
ptr(tp, "pointerup", { pointerId: 21, clientX: 400, clientY: 355 });
ptr(tp, "pointerup", { pointerId: 22, clientX: 450, clientY: 400 });
check("双指滚动结束不触发点击并退出触摸态", ws3.sent.length === sentBeforeScroll + 1 && !tp.classList.contains("pad-touch"));
ptr(tp, "pointerdown", { pointerId: 31, clientX: 500, clientY: 500 });
ptr(tp, "pointerup", { pointerId: 31, clientX: 500, clientY: 500 });
check("滚动结束后手势状态重置：再轻点恢复左键", sameMsg(lastSent(), { type: "mouse_click", button: "left" }), JSON.stringify(lastSent()));
// pointercancel 不应误触点击
ptr(tp, "pointerdown", { pointerId: 41, clientX: 600, clientY: 600 });
const sentBeforeCancel = ws3.sent.length;
ptr(tp, "pointercancel", { pointerId: 41, clientX: 600, clientY: 600 });
check("pointercancel 取消轻点、不发点击并退出触摸态", ws3.sent.length === sentBeforeCancel && !tp.classList.contains("pad-touch"));

console.log("RESULT: " + passed + "/" + (passed + failed) + " passed");
process.exit(failed === 0 ? 0 : 1);
