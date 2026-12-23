"""模型中心。只向网页传递连接元数据，密钥由原生输入框和本机凭证库管理。"""
import json
import uuid
from time import monotonic

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMessageBox

from .api_profiles import (MODEL_ID, PRESETS, Endpoint, ModelError, api_config,
                           binding, safe_models, validate_key)
from .model_auth import Vault, disconnect
from .model_http import RequestError, Transfer, Stopped
from .models import catalogue, connect, recent, stream_text


class ModelPanel(QObject):
    fragment = Signal(object, str)
    finished = Signal(object, object)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.vault = Vault(owner.directory)
        self.active = self.model = self.selected = ""
        self.job = None
        self.operation = self.target = ""
        self.notice = self.partial = ""
        self.failed = False
        self.history = []
        self.context = True
        self.cards = {}
        self.generation = 0
        self.reset_editor()
        self.fragment.connect(self.on_fragment)
        self.finished.connect(self.on_finished)

    def reset_editor(self):
        self.pending = self.fetched = None
        self.generation += 1
        self.notice, self.failed = "", False

    def inspect(self):
        cards = {}
        for identifier in ["chatgpt", *self.vault.profiles()]:
            try:
                data = self.vault.load(identifier)
                if identifier == "chatgpt":
                    cards[identifier] = dict(name="ChatGPT", saved=bool(data.get("refresh_token")),
                                             model=data.get("model", ""), choices=data.get("models", {}))
                elif data:
                    metadata = api_config(identifier, data)
                    key = data.get("key", "")
                    cards[identifier] = dict(metadata, saved=True, keyed=bool(key),
                                             choices=safe_models(data.get("models", {}), key))
            except ModelError as exc:
                cards[identifier] = dict(name="ChatGPT" if identifier == "chatgpt" else "无法解锁的连接",
                                         saved=False, error=str(exc), model="", choices={})
        self.cards = cards
        if self.selected not in cards and self.selected != "new":
            self.selected = (self.active or ("chatgpt" if cards["chatgpt"]["saved"] else
                             next((k for k in cards if k != "chatgpt"), "new")))

    def name(self, identifier):
        return self.cards.get(identifier, {}).get("name", "API 服务" if identifier else "本机")

    def snapshot(self, kind):
        result = dict(provider=self.active, model=self.model, label=self.name(self.active),
                      operation=self.operation, context=self.context, count=len(self.history))
        if kind == "chat":
            result["partial"] = self.partial
        elif self.owner.tab == "models":
            result.update(cards=self.cards, notice=self.notice, failed=self.failed, target=self.target,
                          selected=self.selected, generation=self.generation, presets=PRESETS,
                          pending=self.pending[0] if self.pending else None, fetched=self.fetched)
        return result

    def local(self):
        self.active = self.model = ""
        self.history.clear()

    def message(self, text, error=False):
        self.notice, self.failed = text, error
        self.owner.refresh()

    def confirm(self, title, prompt):
        return QMessageBox.question(self.owner.console, title, prompt,
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def handle(self, action, value):
        ui = self.owner
        if action == "models":
            if not ui.busy:
                self.inspect()
            ui.tab, ui.paper, ui.desk, ui.memories = "models", -1, True, []
            ui.refresh()
            ui.console.raise_()
            return
        if action == "ml-stop" and self.job and self.operation != "disconnect":
            self.job.cancel()
            return
        if ui.busy or ui.loading:
            return
        if action == "ml-new" and self.active:
            self.history.clear()
            ui.reply("已开始新对话。之前的消息不会再发给模型。")
            ui.refresh()
            return
        if action == "ml-local":
            self.local()
            self.message("已切换到本机。不会向模型发送消息。")
            return
        if not ui.desk or ui.tab != "models" or not ui.console:
            return
        if action == "ml-select":
            if value in self.cards or value == "new":
                self.selected = value
                self.reset_editor()
                ui.refresh()
            return
        if action == "ml-context":
            self.context = value == "yes"
            self.history.clear()
            self.message("将从下一条消息开始连续对话。" if self.context else "每次只发送当前消息。")
            return
        try:
            fields = json.loads(value)
            if not isinstance(fields, dict) or fields.get("id") != self.selected:
                return
            if action == "ml-usage":
                url = {"chatgpt": "https://chatgpt.com/settings/usage",
                       PRESETS["openai"][2]: "https://platform.openai.com/usage",
                       PRESETS["gemini"][2]: "https://aistudio.google.com/usage"}.get(
                           self.cards.get(self.selected, {}).get("base_url", self.selected))
                if url:
                    QDesktopServices.openUrl(QUrl(url))
            elif action == "ml-disconnect":
                self.remove(self.selected)
            elif ui.prefs.get("private"):
                self.message("请先在记忆设置中关闭无痕聊天。", True)
            elif self.selected == "chatgpt":
                self.plan_action(action, fields)
            else:
                self.api_action(action, self.selected, fields)
        except ModelError as exc:
            self.message(str(exc), True)
        except (ValueError, TypeError, RecursionError):
            self.message("配置格式异常，请重新检查。", True)

    def remove(self, identifier):
        if identifier not in self.cards or not self.cards[identifier]["saved"]:
            return
        if identifier == "chatgpt":
            if self.confirm("断开 ChatGPT", "将退出本机登录并尝试撤销此会话。确认断开吗？"):
                if self.active == identifier:
                    self.local()
                self.start("disconnect", identifier, lambda t: disconnect(t, self.vault, identifier))
            return
        if self.confirm("删除 API 服务", f"确认删除「{self.name(identifier)}」及其本机密钥吗？\n"
                        "此操作无法撤销。服务商平台的密钥仍然有效。"):
            self.vault.remove_profile(identifier)
            if self.active == identifier:
                self.local()
            self.selected = self.active or "new"
            self.reset_editor()
            self.inspect()
            self.message("已删除该服务和本机凭证。")

    def plan_action(self, action, fields):
        if action in ("ml-login", "ml-refresh"):
            login = action == "ml-login"
            if login and self.active == "chatgpt":
                self.local()
            self.start("login" if login else "refresh", "chatgpt",
                       lambda t: connect(t, self.vault, "chatgpt", login=login))
        elif action in ("ml-use", "ml-test"):
            item = self.vault.load("chatgpt")
            model = fields.get("model", "")
            if not item.get("refresh_token") or model not in item.get("models", {}):
                raise ModelError("请登录 ChatGPT 并选择可用的模型。")
            if action == "ml-test":
                self.test_model("chatgpt", model, "ChatGPT 套餐")
                return
            if not item.get("plan_seen"):
                if not self.confirm("使用 ChatGPT 套餐",
                        "启用后，Milo 的云端对话会使用你授权的 ChatGPT 套餐用量或点数。\n"
                        "可在模型中心点击「管理用量」查看和调整限额。现在启用吗？"):
                    return
                item["plan_seen"] = True
            self.enable("chatgpt", dict(item, model=model))

    def api_action(self, action, identifier, fields):
        if action not in ("ml-key", "ml-refresh", "ml-save", "ml-test", "ml-use"):
            return
        if identifier != "new" and not self.cards.get(identifier, {}).get("saved"):
            raise ModelError("该服务不可用，请添加新的服务。")
        data = api_config(identifier, fields)
        endpoint = Endpoint.parse(data["base_url"], data["protocol"])
        lock = binding(data)
        if action == "ml-key":
            key, ok = QInputDialog.getText(
                self.owner.console, "配置 API Key",
                f"请确认接收密钥的地址\n{endpoint.url}\n\n"
                "仅在点击获取列表、测试或发起对话时使用。保存后由 Windows 加密。"
                + ("\n本机服务无需密钥时可留空。" if endpoint.local else ""), QLineEdit.Password)
            if ok:
                key = key.strip()
                validate_key(endpoint, key)
                self.pending, self.fetched = (lock, key), None
                self.message("密钥待保存。可以先获取模型列表或测试。")
            return

        previous = {} if identifier == "new" else self.vault.load(identifier)
        matched = bool(previous) and binding(api_config(identifier, previous)) == lock
        replacing = self.pending is not None and self.pending[0] == lock
        if replacing:
            key = self.pending[1]
        elif matched:
            key = previous.get("key", "")
        elif endpoint.local:
            key = ""
        else:
            raise ModelError("请为当前地址和协议输入密钥。其他连接的密钥不会自动复用。")
        validate_key(endpoint, key)
        if key and len(key) >= 8 and any(key in value for value in data.values()):
            raise ModelError("请只在专用输入框中填写密钥。")
        data["key"] = key
        if action == "ml-refresh":
            self.start("fetch", identifier, lambda t: (lock, catalogue(t, identifier, data)))
            return
        choices = previous.get("models", {}) if matched and not replacing else {}
        if self.fetched and self.fetched[0] == lock:
            choices = self.fetched[1]
        data["models"] = choices
        if action == "ml-save":
            if any(v["name"].casefold() == data["name"].casefold() for k, v in self.cards.items()
                   if k != identifier):
                raise ModelError("已有同名服务，换个名称便于区分。")
            if previous and previous.get("key") and (not matched or key != previous["key"]):
                if not self.confirm("更新连接", f"保存将替换「{self.name(identifier)}」原来的本机密钥和配置。\n"
                                    f"新地址为 {endpoint.url}\n确认保存吗？"):
                    return
            if identifier == "new":
                identifier = "api_" + uuid.uuid4().hex
            self.vault.save(identifier, data)
            if self.active == identifier and (not matched or key != previous.get("key")
                                              or data["model"] != self.model):
                self.local()
            self.selected = identifier
            self.reset_editor()
            self.inspect()
            self.message("连接已保存。" if self.active == identifier else "已保存在本机。选择模型后点击「启用」。")
            return
        if not MODEL_ID.fullmatch(data["model"]):
            raise ModelError("请从列表选择模型，或手填模型 ID。")
        if action == "ml-test":
            self.test_model(identifier, data["model"], endpoint.url, data)
        elif not matched or replacing or data["name"] != api_config(identifier, previous)["name"]:
            raise ModelError("请先保存连接配置，再启用。")
        else:
            self.enable(identifier, data)

    def enable(self, identifier, item):
        self.vault.save(identifier, item)
        self.inspect()
        model, name = item["model"], self.name(identifier)
        if (identifier, model) != (self.active, self.model):
            self.history.clear()
            self.owner.reply(f"已切换到 {name} · {model}。我们从这里开始聊吧。")
        self.active, self.model = identifier, model
        self.owner.chat = True
        self.message("本次运行已启用 " + name + "。本地指令仍由 Milo 处理。")

    def test_model(self, identifier, model, destination, draft=None):
        if not self.confirm("测试连接", f"向 {destination}\n使用 {model} 发送「只回复 OK」。\n"
                            "可能消耗额度，不附带真实对话或个人记忆。继续吗？"):
            return

        def probe(transfer):
            stream_text(transfer, self.vault, identifier, model, [], "只回复 OK", lambda _: None, draft=draft)
            return "测试通过，已收到 " + model + " 的回复。"

        self.start("test", identifier, probe)

    def send(self, message):
        provider, model = self.active, self.model
        turns = list(self.history) if self.context else []

        def run(transfer):
            last, buffer = 0, []

            def output(piece):
                nonlocal last
                buffer.append(piece)
                if monotonic() - last >= .045:
                    self.fragment.emit(transfer, "".join(buffer))
                    buffer.clear()
                    last = monotonic()

            return stream_text(transfer, self.vault, provider, model, turns, message, output)

        self.question = message
        self.start("chat", provider, run)

    def start(self, operation, provider, work):
        if self.job is not None or self.owner.busy:
            return
        transfer = Transfer()
        self.operation, self.target, self.job = operation, provider, transfer
        self.partial = self.notice = ""
        self.failed = False
        self.owner.busy = True
        self.owner.refresh()

        def run():
            try:
                value = work(transfer)
                if operation not in ("disconnect", "key", "login", "refresh"):
                    transfer.check()
                result = value, False
            except RequestError as exc:
                result = str(exc), True
                if provider == "chatgpt" and exc.status == 429:
                    result = "已达到 ChatGPT 用量或频率限制。请在模型中心点「管理用量」查看。", True
            except ModelError as exc:
                result = str(exc), True
            except Exception:
                # 客户端、系统或协议异常的原文可能包含请求细节。
                result = "模型连接异常，请检查网络及模型配置后重试。", True
            self.finished.emit(transfer, result)

        self.owner.pool.start(run)

    @Slot(object, str)
    def on_fragment(self, transfer, text):
        if transfer != self.job or self.owner.closing or transfer.stop.is_set():
            return
        self.partial += text
        window = self.owner.bubble
        if self.owner.chat and window and window.loaded:
            window.bridge.changed.emit(self.owner.snapshot("chat"))

    @Slot(object, object)
    def on_finished(self, transfer, result):
        ui = self.owner
        if ui.closing or self.job != transfer:
            return
        answer, failed = result
        operation, self.operation, self.job = self.operation, "", None
        ui.busy = False
        if operation == "chat":
            if transfer.stop.is_set():
                answer, failed = str(Stopped()), True
            if not failed and self.context:
                self.history = recent(self.history + [(self.question, answer)])
            self.question = ""
            if failed and self.partial:
                answer = self.partial + "\n\n" + answer
            self.partial = ""
            ui.reply(answer)
            status = "已停止" if transfer.stop.is_set() else "未完成" if failed else "已回复"
            ui.reading.record("云端对话", self.name(self.target) + " · " + status)
        elif operation == "fetch" and not failed:
            self.fetched = answer
            n = len(answer[1])
            self.notice = f"已获取 {n} 个模型，请选择模型 ID。" if n else "没有可用的列表，请手填模型 ID。"
        else:
            self.inspect()
            if operation == "fetch" and failed:
                answer += " 也可手填模型 ID。"
            if transfer.stop.is_set() and failed:
                answer = "操作已取消。"
            self.notice, self.failed = answer, failed
        if ui.desk and ui.tab in ("memory", "log"):
            ui.load_library()
            return
        ui.refresh()
