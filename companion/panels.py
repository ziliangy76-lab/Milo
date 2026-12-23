"""独立的气泡与任务窗口。两者共享控制器，记忆详情只发给管理页面。"""
import json
import sqlite3
from pathlib import Path

from PySide6.QtCore import (QObject, QRect, QRectF, QThreadPool, QTimer,
                            Qt, QUrl, Signal, Slot)
from PySide6.QtGui import QColor, QPainterPath, QRegion
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QWidget

from memory import settings
from .api_profiles import SECRET
from .library import manage
from .model_panel import ModelPanel
from .models import local_only
from .reading import NOTES, PAPERS, Reading, chat_request, local_intent

HTML = Path(__file__).with_name("art") / "panels.html"
TIP = 19


def placement(bounds, pet, body_height, manual=None, *, together=True, management=False):
    """所有尺寸均为 Qt 逻辑像素。给屏幕左、右或上方的副屏保留负坐标。"""
    area = bounds.adjusted(8, 8, -8, -8)
    cw = min(350, max(300, area.width() - 380), area.width())
    dw = min(696 if management else 454, max(332, area.width() - (cw + 18 if together else 0)), area.width())
    if together and area.width() < cw + dw + 8 and area.width() >= 614:
        cw = area.width() - dw - 8
    dh = min(632 if management else 506, area.height())
    height = min(body_height + TIP, area.height())

    def box(x, y, width, h):
        x = max(area.left(), min(int(x), area.right() + 1 - width))
        y = max(area.top(), min(int(y), area.bottom() + 1 - h))
        return QRect(x, y, width, h)

    center = pet.center()
    left = center.x() - int(cw * .69)
    if pet.top() + 8 - height >= area.top():
        side = "above"
        chat = box(left, pet.top() + 8 - height, cw, height)
    elif pet.bottom() - 8 + height <= area.bottom():
        side = "below"
        chat = box(left, pet.bottom() - 8, cw, height)
    else:
        side = "side"
        left = pet.left()-cw-4 if center.x() > area.center().x() else pet.right()+5
        chat = box(left, center.y()-height//2, cw, height-TIP)

    # 优先把控制台放在气泡旁边，窄屏时把两者分到桌宠两侧。
    y = max(chat.bottom(), pet.bottom()) - dh + 1
    choices = [box(min(chat.left(), pet.left())-dw-22, y, dw, dh),
               box(max(chat.right(), pet.right())+23, y, dw, dh),
               box(area.left(), area.top(), dw, dh),
               box(area.right()-dw+1, area.top(), dw, dh)]
    if manual is not None:
        desk = box(manual.x(), manual.y(), dw, dh)
        # 手动拖动过窄版控制台后，展开管理页也要给气泡留出空间。
        if together and desk.intersects(chat) and area.width() >= dw + cw + 8:
            if chat.center().x() > area.center().x():
                desk = box(min(desk.left(), chat.left()-dw-8), desk.top(), dw, dh)
                chat = box(max(chat.left(), desk.right()+9), chat.top(), cw, chat.height())
            else:
                desk = box(max(desk.left(), chat.right()+9), desk.top(), dw, dh)
                chat = box(min(chat.left(), desk.left()-cw-8), chat.top(), cw, chat.height())
    else:
        def overlap(first, second):
            hit = first.intersected(second)
            return 0 if hit.isEmpty() else hit.width()*hit.height()
        desk = min(choices, key=lambda r: (overlap(r, chat), overlap(r, pet)))
        if together and desk.intersects(chat) and area.width() >= dw + cw + 8:
            x = desk.right()+9 if desk.center().x() < chat.center().x() else desk.left()-cw-8
            chat = box(x, chat.y(), cw, chat.height())
    tip = max(42, min(cw-42, center.x()-chat.x()))
    return chat, desk, side, tip


class PanelBridge(QObject):
    changed = Signal(str)
    point = Signal(str, int)
    seconds = Signal(int)
    focusField = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    @Slot()
    def ready(self):
        self.window.loaded = True
        self.window.controller.refresh()
        self.window.focus_input()

    @Slot(int)
    def fit(self, height):
        owner = self.window.controller
        if self.window.kind == "chat" and 150 <= height <= 560 and height != owner.body_height:
            owner.body_height = height
            owner.layout()

    @Slot(str, str)
    def command(self, action, value):
        if action.startswith("ml-") and action not in ("ml-new", "ml-local", "ml-stop") and self.window.kind != "console":
            return
        if action == "manage":
            if self.window.kind == "console" and self.window.isVisible() and len(value) <= 4096:
                self.window.controller.management(value)
        elif len(value) <= 1500 and self.window.isVisible():
            self.window.controller.dispatch(action, value)


class Panel(QWidget):
    def __init__(self, controller, kind):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.controller = controller
        self.kind = kind
        self.loaded = self.want_focus = False
        self.shape = None
        self.setWindowTitle("Milo · " + ("聊天气泡" if kind == "chat" else "任务控制台"))
        self.setWindowIcon(controller.pet.icon)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.web = QWebEngineView(self)
        self.web.setAttribute(Qt.WA_TranslucentBackground)
        self.web.setAcceptDrops(False)
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.web.page().setBackgroundColor(QColor(Qt.transparent))
        self.web.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        self.web.settings().setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, False)
        self.web.settings().setAttribute(QWebEngineSettings.NavigateOnDropEnabled, False)
        self.channel = QWebChannel(self.web.page())
        self.bridge = PanelBridge(self)
        self.channel.registerObject("orbit", self.bridge)
        self.web.page().setWebChannel(self.channel)
        url = QUrl.fromLocalFile(str(HTML))
        url.setFragment(kind)
        self.web.load(url)

    def place(self, bounds, side="side", tip=0):
        if bounds != self.geometry():
            self.setGeometry(bounds)
            self.web.setGeometry(self.rect())
        # 透明四角和两窗口之间的桌面仍交给下面的应用。
        shape = (bounds.size(), side, tip)
        if self.shape != shape:
            self.shape = shape
            margin = TIP if side != "side" else 0
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, margin if side == "below" else 0,
                                       self.width(), self.height()-margin), 23, 23)
            mask = QRegion(path.toFillPolygon().toPolygon())
            if margin:
                y = self.height()-margin if side == "above" else 0
                mask |= QRegion(tip-14, y, 28, margin)
            self.setMask(mask)
        if self.kind == "chat" and self.loaded:
            self.bridge.point.emit(side, tip)

    def focus_input(self):
        if self.want_focus and self.isVisible() and self.loaded:
            self.want_focus = False
            self.raise_()
            self.activateWindow()
            self.web.setFocus(Qt.OtherFocusReason)
            self.bridge.focusField.emit()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.kind == "console" and self.controller.manual is not None:
            self.controller.manual = self.pos()

    def closeEvent(self, event):
        event.ignore()
        self.controller.dispatch("dismiss" if self.kind == "chat" else "fold")

    def dispose(self):
        self.hide()
        self.web.page().setWebChannel(None)
        self.deleteLater()


class CompanionUI(QObject):
    """本地控制器。聊天和执行记录仅保留在内存，计时不依赖网页动画。"""
    completed = Signal(object)
    library_ready = Signal(object)

    def __init__(self, pet, directory):
        super().__init__(pet)
        self.pet, self.directory = pet, directory
        self.reading = Reading(directory)
        self.bubble = self.console = None
        self.chat = self.desk = self.busy = False
        self.tab = "list"
        self.proposal = None
        self.prefs = dict(private=False, suggestions=True)
        path = directory / "personal.sqlite3"
        if path.is_file():
            try:
                # 首次打开气泡时只读取开关。旧库等到查询或打开记忆库时再迁移。
                db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.1)
                try:
                    db.row_factory = sqlite3.Row
                    self.prefs = settings(db, "personal")
                finally:
                    db.close()
            except sqlite3.Error:
                pass
        self.memories = []
        self.loading = ""
        self.response = None
        self.library_error = ""
        self.paper = -1
        self.body_height = 233
        self.manual = None
        self.messages = [("assistant", "我在。想接着做手上的事，还是打开阅读清单？")]
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.cloud = ModelPanel(self)
        self.completed.connect(self.on_result)
        self.library_ready.connect(self.on_library)
        self.ticker = QTimer(self)
        self.ticker.setInterval(250)
        self.ticker.timeout.connect(self.tick)
        self.last_second = -1
        self.closing = False
        pet.assistant = self

    @property
    def visible(self):
        return self.chat or self.desk

    def reply(self, message):
        self.proposal = None
        self.messages.append(("assistant", message))
        self.messages = self.messages[-16:]

    def snapshot(self, kind="console"):
        plan = self.reading
        data = dict(
            cloud=self.cloud.snapshot(kind),
            desk=self.desk, busy=self.busy, log=self.tab == "log", tab=self.tab,
            minutes=plan.minutes, saved=plan.saved, read=sorted(plan.read),
            allocation=plan.allocation(), phase=plan.phase, remaining=plan.remaining(),
            paper=self.paper, prefs=self.prefs, loading=self.loading,
            title=PAPERS[self.paper] if self.paper >= 0 else "",
            note=NOTES[self.paper] if self.paper >= 0 else "",
        )
        if kind == "chat":
            data.update(messages=self.messages, proposal=bool(self.proposal))
        else:
            data.update(events=plan.events, response=self.response, error=self.library_error)
            if self.desk and self.tab == "memory":
                data["memories"] = self.memories
            elif self.desk and self.tab == "log":
                linked = {uid for event in plan.events for uid in event["refs"]}
                data["memories"] = [{k: m[k] for k in ("id", "name", "used")}
                                    for m in self.memories if m["id"] in linked]
        return json.dumps(data, ensure_ascii=False)

    def layout(self, *_):
        if self.closing or not self.visible:
            return
        anchor = self.pet.frameGeometry()
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        if not screen:
            return
        chat, desk, side, tip = placement(screen.availableGeometry(), anchor, self.body_height,
                                         self.manual, together=self.chat and self.desk,
                                         management=self.tab != "list")
        if self.bubble and self.chat:
            self.bubble.place(chat, side, tip)
        if self.console and self.desk:
            self.console.place(desk)

    def refresh(self):
        if self.closing:
            return
        if self.chat and not self.bubble:
            self.bubble = Panel(self, "chat")
        if self.desk and not self.console:
            self.console = Panel(self, "console")
        self.layout()
        for window, visible in ((self.console, self.desk), (self.bubble, self.chat)):
            if not window:
                continue
            if window.loaded:
                window.bridge.changed.emit(self.snapshot(window.kind))
            if visible != window.isVisible():
                window.setVisible(visible)
        if self.visible:
            self.pet.flight = None
        self.pet.update_pet()

    def open(self, console=False, *, focus=True):
        if self.pet.through or not self.pet.isVisible():
            self.pet.restore_pet()
        self.chat = True
        if console:
            if not self.desk:
                self.manual = None
                self.tab, self.paper = "list", -1
            self.desk = True
            if len(self.messages) == 1:
                self.messages[0] = ("assistant", "先去 AI 小镇逛逛吧！看看那里的居民是怎么记住彼此的。")
        self.refresh()
        if console:
            self.console.raise_()
        self.bubble.raise_()
        self.bubble.want_focus = focus
        self.bubble.focus_input()

    def hide_all(self):
        self.cloud.reset_editor()
        self.chat = self.desk = False
        self.memories = []
        if self.console and self.console.loaded:
            self.console.bridge.changed.emit(self.snapshot())
        for window in (self.bubble, self.console):
            if window:
                window.hide()

    def dispatch(self, action, value=""):
        if self.closing:
            return
        if self.tab == "models" and action in ("chat", "fold", "memory", "log", "list", "detail"):
            self.cloud.reset_editor()
        if action == "models" or action.startswith("ml-"):
            self.cloud.handle(action, value)
            return
        if action == "send":
            self.send(value)
            return
        if action in ("accept", "decline") and self.proposal and not self.busy and not self.loading:
            proposal, self.proposal = self.proposal, None
            if action == "accept":
                self.query("", confirm=proposal)
            else:
                self.reply("好，这次不保存。")
                self.refresh()
            return
        if action == "move":
            if self.console and self.desk:
                self.manual = self.console.pos()
                self.console.windowHandle().startSystemMove()
            return
        if action == "bubble":
            self.open(focus=True)
            return
        if action == "console":
            self.open(console=True)
            return
        if action == "dismiss":
            self.chat = False
        elif action in ("fold", "chat"):
            self.desk, self.chat = False, True
            self.memories = []
            if action == "chat":
                self.reply("今天过得怎么样？想和我分享一件小事吗？")
        elif action in ("log", "list", "memory"):
            self.tab = action
            self.paper = -1
            if action != "list" and not self.loading and not self.busy:
                self.load_library()
                return
        elif action == "detail" and str(value) in ("0", "1", "2"):
            self.tab, self.paper, self.desk = "list", int(value), True
        elif action == "duration" and str(value).isdecimal() and len(str(value)) <= 4:
            self.reply(self.reading.change("duration", int(value)))
            self.tab, self.paper, self.desk = "list", -1, True
        elif action == "save":
            self.reply(self.reading.change("save"))
        elif action == "read" and self.paper >= 0:
            self.reply(self.reading.change("read", self.paper))
            self.paper = -1
        elif action == "timer":
            if value not in ("开始专注", "暂停专注", "继续专注", "结束专注"):
                return
            self.reply(self.reading.timer(value))
            if self.reading.phase == "go":
                self.ticker.start()
            else:
                self.ticker.stop()
        elif action == "voice":
            self.reply("语音功能还没接入。先打字给我吧。")
        elif action == "reply":
            self.reply(value)
        else:
            return
        self.refresh()
        if action == "chat":
            self.bubble.want_focus = True
            self.bubble.focus_input()

    def send(self, raw):
        message = raw.strip()
        if not message or self.busy or self.loading or len(message) > 1500:
            return
        if SECRET.search(message):
            self.reply("消息里可能有密钥，已拦截。请在「模型中心」的专用输入框中配置。")
            self.refresh()
            return
        self.proposal = None
        self.messages.append(("user", message))
        if message in ("模型中心", "模型设置", "切换模型"):
            self.dispatch("models")
            return
        intent = local_intent(message)
        cloud = self.cloud.active and not self.prefs["private"]
        # 问候和闲聊可交给所选模型。帮助、控制台和计时仍由本地处理。
        if cloud and intent and intent[0] == "reply" and not local_only(message):
            intent = None
        if intent:
            action, value = intent
            if action == "console":
                self.tab, self.paper = "list", -1
            if action in ("log", "memory", "detail", "timer", "console"):
                self.desk = True
                if action in ("log", "memory", "detail", "console"):
                    self.reply({"log": "这里是本次运行中的实际操作。",
                                "memory": "打开记忆库了。你可以决定哪些记忆允许我使用。",
                                "detail": "已展开阅读重点。",
                                "console": "打开了，点任意一篇可以看阅读重点。"}[action])
            self.dispatch(action, value)
            return
        if cloud and not local_only(message):
            self.cloud.send(message)
            return
        self.query(message)

    def query(self, message, *, confirm=None):
        self.busy = True
        self.refresh()

        def query():
            try:
                result = chat_request(self.directory, message, confirm=confirm)
            except ValueError as error:
                result = dict(text=str(error), trace=[])
            except (sqlite3.Error, OSError):
                result = dict(text="本地记忆库暂时无法读写。请检查 .milo 目录后再试。", trace=[])
            self.completed.emit(result)
        self.pool.start(query)

    @Slot(object)
    def on_result(self, result):
        if self.closing:
            return
        self.busy = False
        self.reply(result["text"])
        self.proposal = result.get("proposal")
        self.prefs = result.get("prefs", self.prefs)
        if self.prefs["private"]:
            self.cloud.local()
        if self.desk and self.tab == "models" and not self.cloud.cards:
            self.cloud.inspect()
        for index, item in enumerate(result["trace"]):
            title, _, detail = item.partition(" · ")
            self.reading.record(title, detail, result.get("links", {}).get(index, ()),
                                used_at=result.get("used_at"), saved_uid=result.get("saved_uid"))
        if self.desk and self.tab in ("memory", "log"):
            self.load_library()
            return
        self.refresh()

    def management(self, value):
        if self.closing or not self.desk or self.tab not in ("memory", "log"):
            return
        try:
            data = json.loads(value)
            if not isinstance(data, dict):
                return
            action = data.get("action")
            if self.busy or self.loading:
                self.report(dict(error="当前操作尚未完成，请稍后再试。"))
                return
            if action == "remove":
                if self.tab != "log" or data.get("confirmed") is not True:
                    return
                self.reading.remove_events(data.get("ids"))
                self.report(dict(done=action, notice="记录已删除 · 记忆已保留"))
            elif action in ("load", "private", "suggestions") or (
                    self.tab == "memory" and action in ("use", "lock", "add", "edit", "forget", "restore")):
                self.load_library(action, data)
        except (ValueError, RecursionError) as error:
            self.report(dict(error=str(error) if type(error) is ValueError else "无效的管理操作。"))

    def report(self, response):
        self.response = response
        self.refresh()
        self.response = None

    def load_library(self, action="load", data=None):
        self.loading = action
        self.refresh()

        def run():
            try:
                result = manage(self.directory, action, data)
            except ValueError as error:
                result = dict(error=str(error))
            except (sqlite3.Error, OSError):
                result = dict(error="记忆库暂时无法读写，请检查本机存储后重试。")
            self.library_ready.emit(result)
        self.pool.start(run)

    @Slot(object)
    def on_library(self, result):
        if self.closing:
            return
        action, self.loading = self.loading, ""
        if "error" in result:
            if action == "load":
                self.memories = []
                self.library_error = result["error"]
            self.report(result)
            return
        self.library_error = ""
        memories = result.pop("memories")
        self.memories = memories if self.desk and self.tab in ("memory", "log") else []
        self.prefs = result.pop("prefs")
        if self.prefs["private"]:
            self.cloud.local()
        if result.get("forgot"):
            self.reading.unlink(result["forgot"])
        if result.get("selected") and result.get("changed"):
            self.reading.record("保存长期记忆", result["changed"], saved_uid=result["selected"])
        if self.prefs["private"] or not self.prefs["suggestions"] or action != "load":
            self.proposal = None
        self.report(dict(done=action, **result))

    def tick(self):
        seconds = self.reading.remaining()
        if self.reading.finish_if_due():
            self.ticker.stop()
            self.reply("时间到啦。先让眼睛休息一下，再和我聊聊刚读到的内容吧。")
            if self.pet.isVisible() and not self.pet.through:
                self.open(focus=False)
            elif self.pet.tray:
                self.pet.tray.showMessage("Milo", "专注时间到了，休息一下吧。")
        elif self.console and self.desk and seconds != self.last_second:
            self.console.bridge.seconds.emit(seconds)
        self.last_second = seconds

    def shutdown(self):
        self.closing = True
        self.ticker.stop()
        if self.cloud.job:
            self.cloud.job.cancel()
        self.pool.waitForDone()
        for window in (self.bubble, self.console):
            if window:
                window.dispose()
