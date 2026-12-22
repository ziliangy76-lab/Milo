"""小型透明顶层窗口。Qt 负责输入和移动，Canvas 负责角色绘制。"""
import json
import random
from functools import lru_cache
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QPoint, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor, QIcon, QImage, QRegion
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from .activity import idle_seconds
from .behavior import Bounds, Companion, Flight, WANDER_AFTER

ART = Path(__file__).with_name("art")
SIZES = {160: "小巧", 224: "标准", 304: "放大"}
POSES = {None: "智能陪伴", "happy": "休闲互动", "think": "工作思考", "sleep": "小憩", "orb": "光球"}
CHARACTERS = {"milo": "黑金御姐", "snow": "白毛甜妹"}
OUTFITS = {"auto": "随状态换装", "tech": "锁定科技装"}
STYLE = """
QMenu {
    color: #fff4df; background: #281b22; border: 1px solid #77503e;
    padding: 5px; font: 10pt 'Microsoft YaHei UI';
}
QMenu::item { padding: 7px 28px 7px 25px; border-radius: 5px; }
QMenu::item:selected { background: #543133; color: #ffdf9b; }
QMenu::item:disabled { color: #e5ba7e; }
QMenu::separator { height: 1px; background: #55373a; margin: 4px 8px; }
"""


@lru_cache(maxsize=3)
def sheet_image(sheet):
    return QImage(str(ART / (sheet + ".png")))


@lru_cache(maxsize=48)
def pet_region(size, pose, sheet="milo"):
    """Windows 上透明 WebEngine 仍可能截获点击，用原画的 alpha 计算窗口形状。"""
    if pose == "orb":
        margin = round(size * .105)
        return QRegion(margin, margin, size - 2*margin, size - 2*margin, QRegion.Ellipse)
    image = sheet_image(sheet)
    if image.isNull():
        return QRegion(0, 0, size, size)
    # 两个逻辑像素取一个样本。预留发梢、眨眼时的星光和上下悬浮空间。
    col, row = {"idle": (0, 0), "happy": (1, 0), "think": (0, 1), "sleep": (1, 1)}[pose]
    cell = image.width() // 2
    offset = round(size * .075)
    width = size - 2 * offset
    pad = max(4, round(size * .037))
    region = QRegion()
    for y in range(0, width, 2):
        sy = row * cell + y * cell // width
        start = None
        for x in range(0, width + 2, 2):
            sx = col * cell + x * cell // width
            if x < width and image.pixelColor(sx, sy).alpha() > 12:
                if start is None:
                    start = x
            elif start is not None:
                left = pad * 2 if start < .25 * width else pad
                region |= QRegion(offset + start - left, offset + y - pad,
                                  x - start + left + pad, 2 + 2 * pad)
                start = None
    return region


class DesktopBridge(QObject):
    position = Signal(float, float, float)
    behavior = Signal(str, bool)
    appearance = Signal(str)
    connected = Signal()

    @Slot()
    def ready(self):
        self.connected.emit()


class Pet(QWidget):
    def __init__(self, preferences=None, *, clock=monotonic, activity=idle_seconds, tray=True,
                 login_shortcut=None):
        flags = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                 Qt.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Milo · 桌面伙伴")
        self.icon = QIcon(str(ART / "star.svg"))
        self.setWindowIcon(self.icon)
        self.clock, self.activity = clock, activity
        self.preferences = preferences
        self.login_shortcut = login_shortcut
        self.brain = Companion()
        self.assistant = None
        self.workers = set()
        self.work_until = 0.0
        self.pose = "idle"
        self.flight = None
        self.paused = self.through = self.loaded = False
        self.press = self.last_pointer = None
        self.dragged = False
        self.previous_x = None
        self.menu = QMenu()
        self.menu.setStyleSheet(STYLE)
        self.menu.aboutToShow.connect(self.build_menu)
        self.tray = None
        # 登录时 Explorer 可能尚未就绪。先注册图标，等托盘可用后让 Qt 显示它。
        if tray:
            self.tray = QSystemTrayIcon(self.icon, self)
            self.tray.setToolTip("Milo · 单击唤回 / 右键菜单")
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self.tray_click)
            self.tray.show()

        self.web = QWebEngineView(self)
        self.web.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.web.setAttribute(Qt.WA_TranslucentBackground)
        self.web.setFocusPolicy(Qt.NoFocus)
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.web.page().setBackgroundColor(QColor(Qt.transparent))
        self.web.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        self.web.settings().setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, False)
        self.channel = QWebChannel(self.web.page())
        self.bridge = DesktopBridge(self)
        self.bridge.connected.connect(self.on_ready)
        self.channel.registerObject("desktop", self.bridge)
        self.web.page().setWebChannel(self.channel)
        self.load_preferences()
        self.dock = self.pos()
        self.update_mask()
        self.web.setGeometry(self.rect())
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.update_pet)
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.timeout.connect(self.on_load_timeout)
        self.watchdog.start(20000)
        self.web.load(QUrl.fromLocalFile(str(ART / "index.html")))

        app = QApplication.instance()
        for display in app.screens():
            display.availableGeometryChanged.connect(self.keep_visible)
        app.screenAdded.connect(self.screen_added)
        app.screenRemoved.connect(self.keep_visible)
        app.aboutToQuit.connect(self.shutdown)

    def watch_agent(self, name):
        # 只观察同一用户的本机连接；不解析消息，也不执行远程指令。
        self.monitor = QLocalServer(self)
        self.monitor.setSocketOptions(QLocalServer.UserAccessOption)
        self.monitor.newConnection.connect(self.accept_work)
        return self.monitor.listen(name)

    def accept_work(self):
        while self.monitor.hasPendingConnections():
            worker = self.monitor.nextPendingConnection()
            self.work_until = self.clock() + 1.5  # 短查询也有足够时间看清动作。
            if worker.state() == QLocalSocket.ConnectedState:
                self.workers.add(worker)
                worker.disconnected.connect(self.finish_work)
                worker.readyRead.connect(worker.abort)
            else:
                worker.deleteLater()

    @Slot()
    def finish_work(self):
        worker = self.sender()
        self.workers.discard(worker)
        worker.deleteLater()

    def on_ready(self):
        self.loaded = True
        self.watchdog.stop()
        self.last_pointer = None
        self.bridge.appearance.emit(self.sheet)
        self.bridge.behavior.emit(self.pose, self.paused)
        self.timer.start()
        self.update_pet()

    def on_load_timeout(self):
        if not self.loaded:
            QMessageBox.warning(None, "Milo", "角色加载失败。请检查 companion/art 内的文件及 Qt WebEngine 依赖。")
            QApplication.exit(1)

    def screen_added(self, screen):
        screen.availableGeometryChanged.connect(self.keep_visible)

    def bounds(self, screen=None):
        display = screen or QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        rect = display.availableGeometry()
        return Bounds.screen(rect.x(), rect.y(), rect.width(), rect.height(), self.width())

    def keep_visible(self, *_):
        self.flight = None
        if QApplication.primaryScreen() is not None:
            self.move(*self.bounds().clamp(self.x(), self.y()))
            if self.assistant:
                self.assistant.layout()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.assistant:
            self.assistant.layout()

    def hideEvent(self, event):
        if self.assistant:
            self.assistant.hide_all()
        super().hideEvent(event)

    def load_preferences(self):
        saved = {}
        if self.preferences:
            try:
                saved = json.loads(self.preferences.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        if not isinstance(saved, dict):
            saved = {}
        self.fixed = saved.get("fixed") is True
        self.character = saved.get("character")
        if not isinstance(self.character, str) or self.character not in CHARACTERS:
            self.character = "snow"
        self.outfit = saved.get("outfit")
        if not isinstance(self.outfit, str) or self.outfit not in OUTFITS:
            self.outfit = "auto"
        size = saved.get("size")
        size = size if type(size) is int and size in SIZES else 224
        self.setFixedSize(size, size)
        x, y = saved.get("x"), saved.get("y")
        if all(type(v) is int and abs(v) < 1000000 for v in (x, y)):
            display = QApplication.screenAt(QPoint(x + size // 2, y + size // 2))
            if display:
                self.move(*self.bounds(display).clamp(x, y))
                return
        self.move(*self.bounds(QApplication.primaryScreen()).home())

    @property
    def sheet(self):
        if self.character == "snow" and self.outfit == "tech":
            return "snow-tech"
        return self.character

    def update_mask(self):
        self.setMask(pet_region(self.width(), self.pose, self.sheet))

    def dress(self, character, outfit=None):
        if character not in CHARACTERS or (outfit is not None and outfit not in OUTFITS):
            raise ValueError("未知角色或穿搭")
        self.character = character
        if outfit is not None:
            self.outfit = outfit
        self.update_mask()
        self.bridge.appearance.emit(self.sheet)
        self.last_pointer = None
        self.save_preferences(keep_dock=True)

    def save_preferences(self, *, keep_dock=False):
        if not keep_dock:
            self.dock = self.pos()
        if not self.preferences:
            return
        # 只保留用户选择的停靠点，不把自主漫游的中途坐标当成新家。
        data = dict(x=self.dock.x(), y=self.dock.y(), size=self.width(), fixed=self.fixed,
                    character=self.character, outfit=self.outfit)
        try:
            self.preferences.parent.mkdir(parents=True, exist_ok=True)
            self.preferences.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            if self.tray:
                self.tray.setToolTip("Milo · 此次未能保存窗口偏好")

    def resize_pet(self, side):
        self.flight = None
        old = self.frameGeometry()
        display = QApplication.screenAt(old.center())
        self.setFixedSize(side, side)
        self.update_mask()
        self.web.setGeometry(self.rect())
        self.move(*self.bounds(display).clamp(old.center().x() - side // 2, old.bottom() + 1 - side))
        self.last_pointer = self.previous_x = None
        self.save_preferences()

    def home(self):
        self.flight = None
        self.move(*self.bounds().home())
        self.save_preferences()

    def start_flight(self, automatic=False):
        if self.paused or self.press is not None or (automatic and self.fixed):
            return
        if not automatic:
            self.brain.choose(None)
        area = self.bounds()
        target = area.destination(self.x(), self.y(), random.randint(180, 340))
        self.flight = Flight((self.x(), self.y()), target, self.clock(), automatic, area)

    def agent_busy(self):
        return bool(self.workers) or self.clock() < self.work_until

    def update_pet(self):
        if self.paused or not self.loaded or not self.isVisible():
            return
        now = self.clock()
        cursor = QCursor.pos()
        local = self.mapFromGlobal(cursor)
        if self.press is None and not self.menu.isVisible():
            idle = self.activity()
            hovering = (not self.through and
                        .25 < local.x() / self.width() < .72 and
                        .13 < local.y() / self.height() < .45)
            interacting = bool(self.assistant and self.assistant.visible)
            busy = self.agent_busy() or bool(self.assistant and (self.assistant.desk or self.assistant.busy))
            # 输入时留在用户身边，防止拖着输入框漫游。
            action = self.brain.tick(now, 0 if interacting else idle, hovering=hovering,
                                     fixed=self.fixed or interacting, busy=busy)
            if action.wander:
                self.start_flight(automatic=True)
            if self.flight and self.flight.automatic and (busy or idle < WANDER_AFTER or action.pose == "sleep"):
                self.flight = None
            if self.flight:
                xy, done = self.flight.at(now)
                self.move(*xy)
                local = self.mapFromGlobal(cursor)
                if done:
                    self.flight = None
            self.show_pose(action.pose)

        # Qt 的桌面和窗口都用逻辑像素。负坐标是正常的，不能截到窗口边缘。
        travel = self.x() - self.previous_x if self.previous_x is not None else 0
        self.previous_x = self.x()
        if local != self.last_pointer or travel:
            self.last_pointer = local
            self.bridge.position.emit(float(local.x()), float(local.y()), float(travel))

    def show_pose(self, name):
        if name != self.pose:
            self.pose = name
            self.update_mask()
            self.bridge.behavior.emit(name, self.paused)

    def choose(self, name):
        self.flight = None
        self.brain.choose(name)
        self.last_pointer = None
        self.show_pose(name or ("think" if self.agent_busy() else "idle"))

    def greet(self):
        self.flight = None
        if self.pose in ("sleep", "orb") or self.agent_busy():
            self.choose(None)
        else:
            self.brain.choose(None)
            self.brain.greet(self.clock())
            self.show_pose("happy")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.flight = None
            self.press = event.globalPosition().toPoint()
            self.offset = self.press - self.pos()
            self.dragged = False
            event.accept()
        elif event.button() == Qt.RightButton:
            self.flight = None
            self.menu.popup(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.press is None or not event.buttons() & Qt.LeftButton:
            return
        point = event.globalPosition().toPoint()
        if (point - self.press).manhattanLength() >= QApplication.startDragDistance():
            self.dragged = True
        if self.dragged:
            desired = point - self.offset
            self.move(*self.bounds(QApplication.screenAt(point)).clamp(desired.x(), desired.y()))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.press is None:
            return
        self.press = None
        if self.dragged:
            self.save_preferences()
        elif not self.paused:
            self.greet()
            if self.assistant:
                self.assistant.open()
        self.dragged = False

    def toggle_pause(self):
        self.paused = not self.paused
        self.flight = None
        self.last_pointer = self.previous_x = None
        self.bridge.behavior.emit(self.pose, self.paused)
        if self.paused:
            self.timer.stop()
        elif self.loaded:
            self.timer.start()
            self.update_pet()

    def toggle_fixed(self):
        self.fixed = not self.fixed
        self.flight = None
        self.save_preferences()

    def toggle_through(self):
        self.through = not self.through
        self.press = None
        self.setWindowFlag(Qt.WindowTransparentForInput, self.through)
        self.show()
        if self.tray:
            self.tray.setToolTip("Milo · 单击恢复交互" if self.through else "Milo · 单击唤回 / 右键菜单")

    def restore_pet(self):
        if self.through:
            self.toggle_through()
        self.keep_visible()
        self.show()
        self.raise_()
        self.last_pointer = None

    def tray_click(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.restore_pet()

    def toggle_startup(self):
        try:
            self.login_shortcut.set_enabled(not self.login_shortcut.enabled())
        except OSError as error:
            QMessageBox.warning(None, "Milo · 开机自启", f"无法更改开机自启。\n{error}")

    def build_menu(self):
        self.menu.clear()
        self.flight = None
        def option(menu, title, callback, active=False, enabled=True):
            item = menu.addAction(("✓  " if active else "") + title)
            item.setEnabled(enabled)
            item.triggered.connect(lambda checked=False: callback())
            return item

        name = "已暂停" if self.paused else POSES[self.brain.manual]
        self.menu.addAction(f"Milo   ·   {CHARACTERS[self.character]}   ·   {name}").setEnabled(False)
        self.menu.addSeparator()
        if self.assistant:
            option(self.menu, "聊天气泡", self.assistant.open, self.assistant.chat)
            option(self.menu, "任务控制台", lambda: self.assistant.open(console=True), self.assistant.desk)
            if self.assistant.visible:
                option(self.menu, "收起对话窗口", self.assistant.hide_all)
            self.menu.addSeparator()
        roles = self.menu.addMenu("切换角色")
        for key, label in CHARACTERS.items():
            option(roles, label, lambda k=key: self.dress(k), self.character == key)
        if self.character == "snow":
            wardrobe = self.menu.addMenu("白毛穿搭")
            for key, label in OUTFITS.items():
                option(wardrobe, label, lambda k=key: self.dress("snow", k), self.outfit == key)
        self.menu.addSeparator()
        option(self.menu, "现在逛逛", self.start_flight, enabled=not self.paused and self.isVisible())
        option(self.menu, "回到右下角", self.home)
        modes = self.menu.addMenu("切换状态")
        modes.setEnabled(not self.paused)
        for key, label in POSES.items():
            option(modes, label, lambda k=key: self.choose(k), self.brain.manual == key)
        sizes = self.menu.addMenu("角色大小")
        for size, label in SIZES.items():
            option(sizes, label, lambda s=size: self.resize_pet(s), self.width() == size)
        self.menu.addSeparator()
        option(self.menu, "固定位置", self.toggle_fixed, self.fixed)
        option(self.menu, "继续活动" if self.paused else "暂停活动", self.toggle_pause)
        if self.tray and QSystemTrayIcon.isSystemTrayAvailable():
            option(self.menu, "鼠标穿透", self.toggle_through, self.through)
            option(self.menu, "隐藏角色" if self.isVisible() else "显示角色",
                   self.hide if self.isVisible() else self.restore_pet)
        self.menu.addSeparator()
        if self.login_shortcut is not None:
            option(self.menu, "开机自启", self.toggle_startup, self.login_shortcut.enabled())
        option(self.menu, "退出 Milo", QApplication.quit)

    def shutdown(self):
        self.timer.stop()
        self.watchdog.stop()
        if self.assistant:
            self.assistant.shutdown()
        if self.tray:
            self.tray.hide()
        self.hide()
        self.menu.close()
        self.web.page().setWebChannel(None)
        self.deleteLater()
