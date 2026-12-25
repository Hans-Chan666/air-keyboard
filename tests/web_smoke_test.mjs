// air-keyboard 网页端烟测：在 Node 的 DOM 桩环境里运行 web/app.js，
// 验证键盘构建、按键事件到 WebSocket 消息的映射、回显条、心跳与自动重连、触控板手势。
// 运行：node tests/web_smoke_test.mjs
import vm from "node:vm";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const code = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");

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
for (const id of ["conn-state", "latency", "host-input", "connect-btn", "echo-text", "keyboard", "ime-btn", "compose-input", "compose-send", "pair-overlay", "pair-code", "pair-btn", "pair-msg", "win-app", "win-title"]) {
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

// ---------- 7. 回显条 ----------
ptr(findKey("KeyH"), "pointerdown"); ptr(findKey("KeyH"), "pointerup");
ptr(findKey("KeyI"), "pointerdown"); ptr(findKey("KeyI"), "pointerup");
// 注意：回显自测试 4 起已累积 q/A/c，此处断言累积后的完整内容
check("回显条累积字符", byId["echo-text"].textContent === "qAchi", JSON.stringify(byId["echo-text"].textContent));
ptr(findKey("Backspace"), "pointerdown"); ptr(findKey("Backspace"), "pointerup");
check("Backspace 回显删一字", byId["echo-text"].textContent === "qAch", JSON.stringify(byId["echo-text"].textContent));
ptr(findKey("Enter"), "pointerdown"); ptr(findKey("Enter"), "pointerup");
check("Enter 回显换行", byId["echo-text"].textContent === "qAch\n", JSON.stringify(byId["echo-text"].textContent));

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

// ---------- 13.5 前台窗口标题回传显示 ----------
const winAppEl = byId["win-app"];
const winTitleEl = byId["win-title"];
check("旧服务 welcome 没有 window 字段时提示重启服务", winTitleEl.textContent.indexOf("重启电脑端服务") >= 0 && winTitleEl.classList.contains("empty"), winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "welcome", version: 1, phase: 1, caps: false, window: { title: "无标题 - 记事本", app: "notepad" } }) });
check("welcome.window 显示程序名（去掉 hidden）", winAppEl.textContent === "notepad" && !winAppEl.classList.contains("hidden"), winAppEl.textContent);
check("welcome.window 显示窗口标题（去掉 empty）", winTitleEl.textContent === "无标题 - 记事本" && !winTitleEl.classList.contains("empty"), winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "window", title: "项目计划 - 记事本", app: "notepad" }) });
check("window 消息更新标题", winTitleEl.textContent === "项目计划 - 记事本", winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "window", title: "", app: "WeChat" }) });
check("有程序名但无标题时显示（无标题窗口）", winAppEl.textContent === "WeChat" && !winAppEl.classList.contains("hidden") && winTitleEl.textContent === "（无标题窗口）" && winTitleEl.classList.contains("empty"), winAppEl.textContent + " / " + winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "window", title: "", app: "" }) });
check("窗口信息全空时显示未获取到前台窗口并隐藏程序名", winTitleEl.textContent === "未获取到前台窗口" && winTitleEl.classList.contains("empty") && winAppEl.classList.contains("hidden") && winAppEl.textContent === "", winTitleEl.textContent);
const rawTitle = "<img src=x onerror=alert(1)> - 记事本";
ws3.onmessage({ data: JSON.stringify({ type: "window", title: rawTitle, app: "notepad" }) });
check("窗口标题按纯文本显示（不解析 HTML）", winTitleEl.textContent === rawTitle && winAppEl.textContent === "notepad" && winTitleEl.innerHTML === undefined, winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "window", title: "新标题", app: "chrome" }) });
check("window 消息同时更新程序名", winAppEl.textContent === "chrome" && winTitleEl.textContent === "新标题", winAppEl.textContent + " / " + winTitleEl.textContent);
ws3.onmessage({ data: JSON.stringify({ type: "window", title: 123, app: null }) });
check("window 字段类型异常按空值处理且不抛错", winTitleEl.textContent === "未获取到前台窗口" && winAppEl.classList.contains("hidden"), winTitleEl.textContent);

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

// ---------- 16. 断线后窗口条状态 ----------
ws3.onmessage({ data: JSON.stringify({ type: "window", title: "恢复显示的标题", app: "notepad" }) });
ws3.close();
check("断线后当前窗口条显示未连接并隐藏程序名", winTitleEl.textContent === "未连接" && winTitleEl.classList.contains("empty") && winAppEl.classList.contains("hidden"), winTitleEl.textContent);

console.log("RESULT: " + passed + "/" + (passed + failed) + " passed");
process.exit(failed === 0 ? 0 : 1);
