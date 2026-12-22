"""在隔离的 Qt WebEngine 窗口中验证记忆操作、确认框和跨页联动。"""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from companion.library import manage
from companion.panels import CompanionUI, Panel
from companion.window import Pet
from tests.smoke_desktop import evaluate, preview
from tests.smoke_panels import control, until


class TestPanel(Panel):
    def __init__(self, *args):
        super().__init__(*args)
        self.setAttribute(Qt.WA_DontShowOnScreen)


def smoke(ui):
    ui.pet.setAttribute(Qt.WA_DontShowOnScreen)
    ui.pet.show()
    ui.open(console=True, focus=False)
    desk, chat = ui.console, ui.bubble
    until(lambda: ui.pet.loaded and desk.loaded and chat.loaded, "Window not loaded")
    QTest.qWait(300)

    def wait():
        QTest.qWait(70)
        until(lambda: not ui.busy and not ui.loading, "Request timed out")
        QTest.qWait(85)

    def button(selector):
        assert evaluate(desk, f"!!document.querySelector('{selector}')"), selector
        control(desk, selector)
        wait()

    def op(action):
        button(f"[data-do={action}]")

    def send(message):
        control(chat, ".xo-input", "value=" + json.dumps(message))
        control(chat, ".xo-send")
        wait()
        return ui.messages[-1][1]

    def show():
        if "--preview" in sys.argv:
            QTest.qWait(250)
            preview(desk)

    def field(name, value):
        control(desk, f"[name={name}]", "value=" + json.dumps(value))

    def title():
        return control(desk, ".mm-detail h1", "textContent")

    def count():
        return len(manage(ui.directory)["memories"])

    button(".xo-tmem")
    assert not ui.memories and "还没有" in control(desk, ".xo-mem", "textContent")
    assert not (ui.directory / "personal.sqlite3").exists()
    op("add")
    op("confirm")
    assert control(desk, ".mm-dialog [role=alert]", "textContent")
    field("nickname", "技术背景")
    field("type", "技术背景")
    field("description", "Python <script> & NLP")
    op("confirm")
    assert title() == "技术背景"
    assert control(desk, ".mm-body", "textContent") == "Python <script> & NLP"
    button("[data-change=use]")
    assert not ui.memories[0]["used"]
    assert "Python" not in send("我的技术背景")
    assert "记住" in send("记住 桌宠穿搭 = 白色科技装")
    assert "记住" in send("记住 求职方向 = Agent 算法")
    assert "记住" in send("记住 学习时间 = 每周 10 小时")
    send("把学习时间改成每周 12 小时")
    assert "12 小时" in send("我的学习时间")
    assert count() == 4
    button(".mm-choice:nth-of-type(2)")
    button("[data-change=lock]")
    assert "锁定" in send("把求职方向改成其他")
    button(".mm-choice")
    assert title() == "学习时间"
    print("Geometry", chat.geometry(), desk.geometry(), ui.manual, ui.pet.frameGeometry(), flush=True)
    assert "memories" not in json.loads(ui.snapshot("chat"))
    show()
    assert not chat.geometry().intersects(desk.geometry())
    op("source")
    assert "聊天中确认" in control(desk, ".mm-dialog", "textContent")
    op("versions")
    op("restore")
    op("confirm")
    assert "10 小时" in control(desk, ".mm-body", "textContent")
    op("edit")
    field("nickname", "求职方向")
    op("confirm")
    assert "同名" in control(desk, "[role=alert]", "textContent")
    field("nickname", "复习时间")
    field("description", "每周 14 小时")
    show()
    op("confirm")
    assert title() == "复习时间"
    op("jump")
    assert ui.tab == "log"
    assert "复习时间" in control(desk, ".mm-ref", "textContent")
    show()
    op("go-memory")
    assert title() == "复习时间"
    op("forget")
    op("cancel")
    assert count() == 4
    op("forget")
    show()
    op("confirm")
    assert count() == 3
    button(".xo-tlog")
    assert "复习时间" not in control(desk, ".xo-log", "textContent")
    assert any(e.get("redacted") for e in ui.reading.events)
    length = len(ui.reading.events)
    op("delete")
    op("confirm")
    assert len(ui.reading.events) == length-1
    op("purge")
    show()
    op("confirm")
    assert not ui.reading.events and count() == 3
    assert "暂无" in control(desk, ".xo-log", "textContent")
    op("to-mem")
    op("settings")
    button("[data-change=private]")
    assert ui.prefs["private"]
    assert not control(chat, ".xo-private", "hidden")
    button(".mm-actions [data-do=cancel]")
    assert "无痕" in send("记住 偏好 = 烤面包")
    assert count() == 3
    assert "无痕" in send("我的桌宠穿搭")
    op("settings")
    button("[data-change=private]")
    button(".mm-actions [data-do=cancel]")
    send("我喜欢蓝色")
    assert count() == 3 and not control(chat, ".xo-accept", "hidden")
    control(chat, ".xo-decline")
    wait()
    assert count() == 3
    send("我喜欢蓝色")
    control(chat, ".xo-accept")
    wait()
    assert count() == 4
    op("settings")
    QTest.keyClick(desk.web.focusProxy() or desk.web, Qt.Key_Escape)
    wait()
    assert ui.desk and not control(desk, ".mm-dialog", "open")
    button(".xo-tlist")
    assert not control(desk, ".xo-hero", "hidden")
    send("记忆库")
    assert ui.tab == "memory"
    button(".xo-fold")
    assert not ui.desk and not ui.memories
    print("Memory, version restore, links, sleep, lock, delete, privacy and consent passed", flush=True)


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    pet = Pet(activity=lambda: 0, tray=False)
    with TemporaryDirectory(prefix="Milo-Library-") as tmp, patch("companion.work.WORK_PIPE", "Milo.Library.Test"):
        ui = CompanionUI(pet, Path(tmp))
        try:
            with patch("companion.panels.Panel", TestPanel):
                smoke(ui)
        finally:
            pet.shutdown()
            QTest.qWait(180)


if __name__ == "__main__":
    main()
