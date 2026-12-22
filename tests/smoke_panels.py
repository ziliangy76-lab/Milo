"""Milo 的真实窗口交互验收。用临时数据库和模拟时钟，不操作用户的真实窗口。"""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from companion.panels import CompanionUI
from companion.window import Pet
from tests.smoke_desktop import evaluate, press, preview


def until(fn, message, attempts=120):
    for i in range(attempts):
        if fn():
            return
        QTest.qWait(50)
    raise AssertionError(message)


def control(window, selector, command="click()"):
    return evaluate(window, f"document.querySelector('{selector}').{command}")


def smoke(ui):
    pet = ui.pet
    pet.show()
    until(lambda: pet.loaded, "Pet did not load")
    point = pet.mapToGlobal(QPoint(112, 82))
    press(pet, QMouseEvent.MouseButtonPress, point, Qt.LeftButton)
    press(pet, QMouseEvent.MouseButtonRelease, point, Qt.NoButton)
    chat = ui.bubble
    assert chat and ui.chat and not ui.desk
    until(lambda: chat.loaded, "Bubble did not connect")
    QTest.qWait(300)
    assert evaluate(chat, "document.body.dataset.kind") == "chat"
    assert evaluate(chat, "document.activeElement.classList.contains('xo-input')")
    assert not chat.mask().contains(QPoint(0, 0))
    print("Chat ready", chat.geometry(), flush=True)
    control(chat, ".xo-chatmode")
    desk = ui.console
    until(lambda: desk and desk.loaded, "Console did not connect")
    QTest.qWait(490)
    assert chat.isVisible() and desk.isVisible()
    assert not desk.geometry().intersects(chat.geometry())
    assert evaluate(desk, "document.body.dataset.kind") == "console"
    assert pet.pose == "think"
    for window in (chat, desk):
        image = preview(window)
        if window is chat:
            dpr = chat.devicePixelRatioF()
            tail_row = round((chat.height()-10)*dpr)
            tail = sum(image.pixelColor(x,tail_row).alpha()>100 for x in range(image.width()))
            print("Bubble tail width at mid-height:",tail,flush=True)
            assert 2 <= tail <= 30*dpr
        print("Panel", window.kind, window.geometry(), "alpha", image.pixelColor(1, 1).alpha(),
              image.pixelColor(image.width()//2, image.height()//2).alpha(), flush=True)
        assert image.pixelColor(1, 1).alpha() == 0
        assert image.pixelColor(image.width()//2, image.height()//2).alpha() > 200
    control(chat, ".xo-short")
    QTest.qWait(130)
    assert ui.reading.minutes == 20 and "20" in control(desk, ".xo-time", "textContent")
    # 直接向测试窗口的 Chromium 输入组件发送按键，验证真实键盘和回车路径。
    web_input = chat.web.focusProxy() or chat.web
    QTest.keyClicks(web_input, "25 min")
    QTest.keyClick(web_input, Qt.Key_Return)
    until(lambda: ui.reading.minutes == 25, "Keyboard delivery")

    def send(message):
        evaluate(chat, "document.querySelector('.xo-input').value = " + json.dumps(message))
        control(chat, ".xo-send")
        until(lambda: not ui.busy, "Local request timed out")
        QTest.qWait(130)
        return ui.messages[-1][1]

    send("我有 30 分钟")
    assert ui.reading.minutes == 30 and "30" in control(desk, ".xo-time", "textContent")
    send("打开第二篇")
    assert "MemGPT" in control(desk, ".xo-detail h3", "textContent")
    control(desk, ".xo-read")
    control(desk, ".xo-store")
    assert ui.reading.saved and 1 in ui.reading.read
    assert "记住" in send("记住 学习时间 = 每天 20 分钟")
    assert ui.reading.minutes == 30
    assert "每天 20 分钟" in send("我的学习时间是多少？")
    send("添加任务 复习 = 读摘要")
    assert "复习" in send("我的待办")
    control(desk, ".xo-tlog")
    QTest.qWait(170)
    assert "读取待办" in control(desk, ".xo-log", "textContent")
    assert evaluate(chat, "document.querySelector('.xo-chat').scrollTop>0")
    if "--looks" in sys.argv:
        preview(chat)
        preview(desk)
    control(desk, ".xo-tlist")
    clock = [1.]
    ui.reading.clock = lambda: clock[0]
    control(desk, ".xo-focus")
    QTest.qWait(120)
    assert ui.reading.phase == "go"
    clock[0] += 18
    ui.tick()
    QTest.qWait(150)
    assert control(desk, ".xo-title", "textContent") == "29:42"
    control(desk, ".xo-focus")
    QTest.qWait(120)
    assert ui.reading.phase == "pause"
    control(desk, ".xo-focus")
    control(desk, ".xo-fold")
    QTest.qWait(100)
    assert not desk.isVisible() and chat.isVisible() and ui.reading.phase == "go"
    control(chat, ".xo-dismiss")
    assert not ui.visible
    clock[0] += 1800
    ui.tick()
    assert ui.reading.phase == "off" and ui.chat
    assert "时间到" in ui.messages[-1][1]
    pet.move(pet.bounds().left+5, pet.bounds().top+5)
    QTest.qWait(130)
    assert chat.geometry().top() > pet.geometry().top()
    assert evaluate(chat, "document.body.dataset.side") == "below"
    pet.build_menu()
    next(a for a in pet.menu.actions() if a.text().endswith("任务控制台")).trigger()
    QTest.qWait(240)
    assert desk.isVisible() and not chat.geometry().intersects(desk.geometry())
    pet.hide()
    assert not chat.isVisible() and not desk.isVisible()
    print("Chat, reading, SQLite, logs, focus, layout and tray passed", flush=True)


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    pet = Pet(activity=lambda: 0, tray=False)
    with TemporaryDirectory(prefix="Milo-UI-") as test_dir, patch("companion.work.WORK_PIPE", "Milo.unittest"):
        ui = CompanionUI(pet, Path(test_dir))
        try:
            smoke(ui)
        finally:
            pet.shutdown()
            QTest.qWait(180)


if __name__ == "__main__":
    main()
