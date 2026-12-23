"use strict";

// 两个窗口共用一份样式，状态由桌宠的 Python 控制器管理。
const find = selector => document.querySelector(selector);
const kind = location.hash === "#chat" ? "chat" : "console";
const bubble = find(".xo-bubble"), panel = find(".xo-console");
bubble.hidden = kind !== "chat";
panel.hidden = kind !== "console";
const input = find(".xo-input");
const rows = [...document.querySelectorAll(".xo-row")];
const text = (selector, value) => { find(selector).textContent = value; };
function icon(selector, name) {
  find(selector + " use").setAttribute("href", "#xo-" + name);
}
const click = (selector, handler) => find(selector).addEventListener("click", handler);
let bridge, state, lastMessages = "", manager, modelCenter;
function act(action, value = "") {
  bridge.command(action, String(value));
}
function node(tag, cls, content = "") {
  const item = document.createElement(tag);
  item.className = cls;
  item.textContent = content;
  return item;
}

function renderChat(s) {
  const c = s.cloud, streaming = c.operation === "chat";
  const signature = JSON.stringify([s.messages, s.busy, c.partial, c.operation]);
  if (lastMessages !== signature) {
    lastMessages = signature;
    const area = find(".xo-chat");
    const follow = area.scrollHeight - area.scrollTop - area.clientHeight < 25;
    const wasStreaming = !!area.querySelector(".ml-stream");
    const lines = s.messages.map(([role, value]) =>
      node(role === "user" ? "div" : "p", role === "user" ? "xo-mine" : "xo-answer", value));
    if (streaming) lines.push(node("p", "xo-answer ml-stream" + (c.partial ? "" : " pending"),
      c.partial || "正在等待 " + c.label + " 回复…"));
    else if (s.busy && !c.operation) lines.push(node("p", "xo-answer pending", "让我想一想…"));
    area.replaceChildren(...lines);
    const last = area.lastElementChild;
    if (streaming || wasStreaming) {
      if (follow || !wasStreaming) area.scrollTop = area.scrollHeight;
    } else if (last) area.scrollTop = last.offsetTop - area.firstElementChild.offsetTop;
  }
  text(".ml-open", (c.provider === "chatgpt" ? "ChatGPT 套餐" : c.label) + " ⌄");
  find(".ml-open").dataset.online = String(!!c.provider);
  find(".ml-context").hidden = !c.provider;
  text(".ml-caption", c.model + " · " + (c.context ? "上下文 " + c.count + " 轮" : "仅本条"));
  find(".ml-caption").title = c.model;
  find(".ml-new").disabled = s.busy;
  find(".xo-send").disabled = (s.busy && !streaming) || !!s.loading;
  find(".xo-send").title = streaming ? "停止生成" : "发送消息";
  find(".xo-send").setAttribute("aria-label",find(".xo-send").title);
  icon(".xo-send", streaming ? "stop" : "up");
  find(".xo-private").hidden = !s.prefs.private;
  find(".xo-accept").hidden = find(".xo-decline").hidden = !s.proposal;
  find(".xo-short").hidden = find(".xo-chatmode").hidden = s.proposal;
  find(".xo-accept").disabled = find(".xo-decline").disabled = !!s.loading;
  find(".xo-pop").hidden = s.desk;
  text(".xo-short span", s.phase !== "off" ? "查看进度" :
    s.desk ? (s.minutes > 20 ? "只有 20 分钟" : "改为 40 分钟") : "我的待办");
  icon(".xo-short", s.phase !== "off" ? "clock" : s.desk ? "timer" : "note");
  text(".xo-chatmode span", s.desk ? "随便聊聊" : "任务控制台");
  icon(".xo-chatmode", s.desk ? "talk" : "zoom");
}
function drawClock(seconds) {
  const fmt = n => String(n).padStart(2, "0");
  if (state && state.phase !== "off") text(".xo-title", fmt(Math.floor(seconds / 60)) + ":" + fmt(seconds % 60));
}
function renderConsole(s) {
  const running = s.phase !== "off";
  panel.dataset.focus = running ? "on" : "off";
  text(".xo-phase", s.phase === "go" ? "正在专注" : s.phase === "pause" ? "专注已暂停" :
    s.read.length === 3 ? "全部读完啦" : "计划已就绪");
  if (running) drawClock(s.remaining);
  else text(".xo-title", "Agent 记忆阅读计划");
  text(".xo-count", running ? "阅读专注" : "3 篇论文");
  text(".xo-time", s.minutes + " 分钟");
  const managing = s.tab !== "list";
  const previous = panel.dataset.tab;
  panel.dataset.tab = s.tab;
  find(".xo-tlist").setAttribute("aria-pressed", String(!managing));
  find(".xo-tlog").setAttribute("aria-pressed", String(s.log));
  find(".xo-tmem").setAttribute("aria-pressed", String(s.tab === "memory"));
  find(".xo-tmodels").setAttribute("aria-pressed", String(s.tab === "models"));
  find(".ml-zone").hidden = s.tab !== "models";
  if(s.tab === "models") modelCenter.update(s);
  find(".xo-log").hidden = !s.log;
  find(".xo-mem").hidden = s.tab !== "memory";
  find(".xo-hero").hidden = find(".xo-foot").hidden = managing;
  find(".mm-sky").hidden = !managing;
  find(".mm-footer").hidden = !managing || s.tab === "models";
  find(".xo-detail").hidden = managing || s.paper < 0;
  find(".xo-list").hidden = managing || s.paper >= 0;
  text(".xo-tab-info", "已读 " + s.read.length + " / 3");
  find(".xo-tab-info").hidden = managing;
  rows.forEach((row, i) => {
    const done = s.read.includes(i);
    row.dataset.read = String(done);
    row.querySelector(".xo-mins").textContent = done ? "已读" : s.allocation[i] + " 分钟";
    row.querySelector(".xo-arrow use").setAttribute("href", done ? "#xo-check" : "#xo-right");
  });
  if (s.paper >= 0) {
    text(".xo-detail h3", s.title + " · " + s.allocation[s.paper] + " 分钟");
    text(".xo-detail p", s.note);
    text(".xo-read span", s.read.includes(s.paper) ? "标回未读" : "标为已读");
  }
  if (!managing || previous !== s.tab) find(".xo-content").scrollTop = 0;
  manager.update(s);
  text(".xo-store span", running ? "结束专注" : s.saved ? "已收藏" : "收藏清单");
  icon(".xo-store", running ? "stop" : "mark");
  find(".xo-store").setAttribute("aria-pressed", String(!running && s.saved));
  text(".xo-focus span", s.phase === "pause" ? "继续专注" : running ? "暂停专注" : "开始专注");
  icon(".xo-focus", s.phase === "go" ? "pause" : "play");
}
function submit() {
  const message = input.value.trim();
  if (!message || !state || state.busy || state.loading) { input.focus(); return; }
  input.value = "";
  act("send", message);
  input.focus();
}
function bindChat() {
  click(".xo-accept", () => act("accept"));
  click(".xo-decline", () => act("decline"));
  click(".xo-pop", () => act("console"));
  click(".xo-dismiss", () => act("dismiss"));
  click(".xo-chatmode", () => act(state.desk ? "chat" : "console"));
  click(".xo-short", () => {
    if (state.phase !== "off") act(state.desk ? "list" : "console");
    else if (state.desk) act("duration", state.minutes > 20 ? 20 : 40);
    else if (!state.busy) act("send", "我的待办");
  });
  click(".xo-voice", () => act("voice"));
  click(".ml-open", () => act("models"));
  click(".ml-new", () => act("ml-new"));
  click(".xo-send", () => state.cloud.operation === "chat" ? act("ml-stop") : submit());
  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      submit();
    }
  });
  bridge.point.connect((side, tip) => {
    document.body.dataset.side = side;
    bubble.style.setProperty("--tip", tip + "px");
  });
  bridge.focusField.connect(() => input.focus({preventScroll:true}));
  new ResizeObserver(() => bridge.fit(Math.ceil(bubble.getBoundingClientRect().height))).observe(bubble);
}
function bindConsole() {
  manager = setupManagement(panel, act);
  modelCenter = setupModels();
  click(".xo-tmodels", () => act("models"));
  click(".xo-fold", () => act("fold"));
  click(".xo-recall", () => act("bubble"));
  click(".xo-tlist", () => act("list"));
  click(".xo-tlog", () => act("log"));
  click(".xo-tmem", () => act("memory"));
  click(".xo-back", () => act("list"));
  click(".xo-read", () => act("read"));
  rows.forEach((r,i) => r.addEventListener("click", () => act("detail", i)));
  click(".xo-store", () => state.phase === "off" ? act("save") : act("timer", "结束专注"));
  click(".xo-focus", () => act("timer", find(".xo-focus span").textContent));
  find(".xo-head").addEventListener("pointerdown", event => {
    if (event.button === 0 && !event.target.closest("button")) act("move");
  });
  bridge.seconds.connect(drawClock);
  startOrbit(find(".xo-sun"));
}
new QWebChannel(qt.webChannelTransport, channel => {
  bridge = channel.objects.orbit;
  bridge.changed.connect(snapshot => {
    state = JSON.parse(snapshot);
    if (kind === "chat") renderChat(state);
    else renderConsole(state);
    document.body.dataset.kind = kind;
  });
  if (kind === "chat") bindChat();
  else bindConsole();
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.isComposing && !document.querySelector("dialog[open]")) {
      act(kind === "chat" ? "dismiss" : "fold");
    }
  });
  bridge.ready();
});
