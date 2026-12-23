"use strict";

// 密钥只在原生对话框输入。网页只能看到是否绑定了当前地址与协议。
function setupModels() {
  const el = key => find(".ml-" + key);
  const value = key => el(key).value.trim();
  const labels = {chat:"Chat Completions", responses:"Responses", gemini:"Gemini Native"};
  const progress = {
    login:"请在浏览器中完成登录并授权，完成后会自动获取模型列表…",
    refresh:"正在获取模型列表…", fetch:"正在向当前服务请求模型列表…",
    chat:"正在生成回复…", test:"正在测试模型回复…", disconnect:"正在断开连接…"
  };
  const preset = el("preset"), select = el("model"), custom = el("custom");
  let revision = "", listSignature = "", choiceSignature = "", manual = false, edited = false;
  const identifier = () => state.cloud.selected;
  const binding = () => {
    const url = value("url").replace(/\/+$/, "").replace(/\/(chat\/completions|responses|models|interactions)$/, "");
    return [url.replace(/^https?:\/\/[^/]+/i, host => host.toLowerCase()), value("protocol")];
  };
  const matches = tuple => tuple && tuple.every((v, i) => binding()[i] === v);
  const isLocal = () => /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(\/|$)/i.test(value("url"));
  function request(action) {
    const details = {id:identifier(), model:manual ? value("custom") : value("model")};
    if (details.id !== "chatgpt") {
      Object.assign(details, {name:value("alias"), protocol:value("protocol"), base_url:value("url")});
    }
    edited = false;
    act("ml-" + action, JSON.stringify(details));
  }
  click(".ml-add", () => act("ml-select", "new"));
  click(".ml-connect", () => request("login"));
  for (const key of ["disconnect","key","refresh","save","test","use","usage"]) {
    click(".ml-" + key, () => request(key));
  }
  click(".ml-cancel", () => act("ml-stop"));
  click(".ml-local", () => act("ml-local"));
  click(".ml-toggle", () => act("ml-context", state.cloud.context ? "no" : "yes"));
  click(".ml-edit", () => {
    manual = !manual;
    if (manual) custom.value = select.value;
    edited = true;
    update(state);
    (manual ? custom : select).focus();
  });
  function choosePreset(id) {
    const [name, protocol, base] = state.cloud.presets[id];
    el("alias").value = id === "custom" ? "" : name;
    el("protocol").value = protocol;
    el("url").value = base;
    custom.value = "";
    choiceSignature = "";
    edited = true;
    update(state);
  }
  preset.addEventListener("change", () => choosePreset(preset.value));
  for (const id of ["alias", "url", "protocol", "custom", "model"]) {
    el(id).addEventListener(id === "model" || id === "protocol" ? "change" : "input", () => {
      if (id === "url" || id === "protocol") {
        preset.value = "custom";
        custom.value = "";
      }
      edited = true;
      update(state);
    });
  }
  function renderList(c) {
    const entries = Object.entries(c.cards);
    const sig = JSON.stringify([entries.map(([id,v]) => [id,v.name,v.saved,v.protocol]), c.selected,c.provider]);
    if (listSignature === sig) return;
    listSignature = sig;
    text(".ml-count", String(entries.filter(([,v]) => v.saved).length));
    el("add").setAttribute("aria-pressed", String(c.selected === "new"));
    const buttons = entries.map(([id, item]) => {
      const button = node("button", "ml-entry");
      button.type = "button";
      button.dataset.model = id;
      button.title = item.name;
      button.setAttribute("aria-pressed", String(c.selected === id));
      button.classList.toggle("connected", id === c.provider);
      button.append(node("strong", "", item.name),
        node("small", "", id === "chatgpt" ? "订阅登录" : labels[item.protocol] || "无法解锁"));
      button.addEventListener("click", () => {
        if (identifier() !== id) act("ml-select", id);
      });
      return button;
    });
    el("providers").replaceChildren(...buttons);
    const active = buttons.find(b => b.dataset.model === c.selected);
    if (active) el("providers").scrollTop = active.offsetTop - el("providers").offsetTop;
  }
  function update(s) {
    const c = s.cloud, id = c.selected, item = c.cards[id] || {};
    const fresh = id === "new", plan = id === "chatgpt", paused = s.prefs.private;
    const blocked = s.busy || !!s.loading, active = id === c.provider;
    renderList(c);
    const stamp = JSON.stringify([id,c.generation,item.saved,item.model]);
    if (revision !== stamp) {
      revision = stamp;
      edited = manual = false;
      choiceSignature = "";
      preset.replaceChildren(...Object.entries(c.presets).map(([k,v]) => new Option(v[0],k)));
      preset.value = Object.keys(c.presets).find(key => c.presets[key][2] === item.base_url &&
        c.presets[key][1] === item.protocol) || "custom";
      el("alias").value = plan ? "" : item.name || "";
      el("protocol").value = item.protocol || "chat";
      el("url").value = item.base_url || "";
      custom.value = item.model || "";
    }
    const savedBinding = matches([item.base_url,item.protocol]), pending = matches(c.pending);
    const fetched = c.fetched && matches(c.fetched[0]) ? c.fetched[1] : null;
    const choices = Object.entries(fetched || ((plan || (savedBinding && !pending)) && item.choices) || {});
    const sig = JSON.stringify([choices,binding(),!!fetched]);
    if (choiceSignature !== sig) {
      choiceSignature = sig;
      const preferred = custom.value || item.model;
      select.replaceChildren(...choices.map(([key,label]) => new Option(label,key)));
      const known = choices.some(([key]) => key === preferred);
      select.value = known ? preferred : (choices[0]?.[0] || "");
      manual = !plan && (!choices.length || (!!preferred && !known && !fetched && savedBinding));
      if (manual && !custom.value && savedBinding) custom.value = item.model || "";
    }
    const changed = !plan && (fresh || pending || !savedBinding || value("alias") !== item.name);
    const label = c.provider === "chatgpt" ? "使用 ChatGPT 套餐" : c.label;
    text(".ml-title", c.provider ? label + "  ·  " + c.model : paused ? "无痕聊天 · 仅本机" : "当前使用本机指令");
    el("title").title = el("title").textContent;
    el("dot").dataset.active = String(!!c.provider);
    el("local").hidden = !c.provider;
    text(".ml-name", plan ? "ChatGPT" : fresh ? "新建 API 服务" : "编辑 API 服务");
    text(".ml-saved", item.error ? "不可用" : plan && !item.saved ? "未连接" :
      changed ? "待保存" : active ? "正在使用" : "已保存");
    el("saved").dataset.pending = String(!!changed);
    el("usage").hidden = !plan && !(savedBinding && item.saved &&
      [c.presets.openai[2], c.presets.gemini[2]].includes(item.base_url));
    el("plan").hidden = !plan;
    el("api").hidden = plan;
    el("disconnect").hidden = !item.saved;
    text(".ml-disconnect", plan ? "断开连接" : "删除");
    text(".ml-connect", item.saved ? "重新登录" : "使用 ChatGPT 登录");
    const haveKey = savedBinding && item.keyed;
    text(".ml-key span", pending ? "已输入 · 待保存" : haveKey ? "已加密 · 更换" :
      isLocal() ? "本机可选填" : "输入密钥");
    el("key").classList.toggle("ready", !!(pending || haveKey));
    el("fields").hidden = el("buttons").hidden = plan && !item.saved;
    el("edit").hidden = plan || !choices.length;
    text(".ml-edit", manual ? "返回列表" : "手填 ID");
    custom.hidden = !manual;
    select.hidden = manual;
    select.title = select.value;
    el("save").hidden = plan;
    el("toggle").setAttribute("aria-checked", String(c.context));
    el("cancel").hidden = !c.operation || c.operation === "disconnect";
    document.querySelectorAll(".ml-zone button, .ml-zone input, .ml-zone select").forEach(b => {
      if (b !== el("cancel")) b.disabled = blocked ||
        (paused && !b.matches(".ml-disconnect, .ml-entry, .ml-add, .ml-usage"));
    });
    el("use").disabled ||= !!changed || !!item.error;
    el("use").title = changed ? "请先保存当前配置" : "使用这个模型对话";
    const info = el("info");
    const hint = plan ? "授权后可查看账号可用的模型。启用后才发送聊天。" :
      preset.value === "gemini" ? "使用 Gemini 免费服务时，请勿提交个人、敏感或机密信息。" :
      preset.value === "qwen" ? "已填入北京公共地址。请按所在地域和工作空间调整 Base URL。" :
      isLocal() ? "请先启动本机模型服务。没有密钥时可以留空。" :
      !fresh && !savedBinding ? "地址或协议已更改，原密钥不会转发。请重新输入密钥。" :
      "仅连接可信地址。可手填模型 ID，保存后点击「启用」。";
    info.classList.toggle("error", !!item.error || (!edited && c.failed));
    info.textContent = progress[c.operation] || item.error || (paused ? "请先在记忆设置中关闭无痕聊天。" :
      (!edited && c.notice) || hint);
  }
  return {update};
}
