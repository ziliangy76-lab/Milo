"""Windows 真窗口验收。只向测试窗口发送 Qt 事件，不移动真实光标。"""
import base64
import ctypes
import json
import sys
from ctypes import wintypes
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from uuid import uuid4

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from companion.window import Pet
from companion.startup import LoginShortcut
from companion import work
from agent import ask


def hit(pet, u, v):
    """按本机物理像素检查系统的命中测试，不发送系统输入。"""
    user = ctypes.windll.user32
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.WindowFromPoint.argtypes = [wintypes.POINT]
    user.WindowFromPoint.restype = wintypes.HWND
    user.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
    user.IsChild.restype = wintypes.BOOL
    width = pet.width() * pet.devicePixelRatioF()
    point = wintypes.POINT(round(u * width), round(v * width))
    handle = int(pet.winId())
    user.ClientToScreen(handle, ctypes.byref(point))
    owner = user.WindowFromPoint(point)
    return owner == handle or bool(user.IsChild(handle, owner))


def evaluate(pet, script):
    results = []
    pet.web.page().runJavaScript(script, 0, results.append)
    for _ in range(40):
        if results:
            return results[0]
        QTest.qWait(25)
    raise AssertionError("The local WebEngine page did not respond")


def wait_pose(pet, expected):
    for _ in range(25):
        current = evaluate(pet, "document.body.dataset.pose")
        if current == expected:
            return
        QTest.qWait(20)
    raise AssertionError(f"Expected {expected}, Python selected {pet.pose}, renderer reported {current}")


def check_gaze(pet):
    # 通过桌面坐标入口驱动真实渲染，比较暖色虹膜像素的中心位置。
    sample = """
    (()=>{
      const c=document.querySelector('.mi-live');
      const pixels=c.getContext('2d').getImageData(240,222,200,76).data;
      let n=0,sx=0,sy=0;
      for(let i=0;i<pixels.length;i+=4){
        const [red,green,blue]=[pixels[i],pixels[i+1],pixels[i+2]];
        if(red>92 && green<100 && red-green>65 && blue-green>12){
          n++; sx+=i/4%200; sy+=Math.floor(i/800);
        }
      }
      return JSON.stringify([n, n?sx/n:0, n?sy/n:0]);
    })()
    """
    with patch("companion.window.QCursor") as cursor:
        def look(dx, dy):
            cursor.pos.return_value = pet.mapToGlobal(QPoint(dx, dy))
            pet.update_pet()
            QTest.qWait(280)
            for _ in range(7):
                n, x, y = json.loads(evaluate(pet, sample))
                if n>300:
                    return (x, y)
                QTest.qWait(60)
            raise AssertionError(f"No iris detected ({n} red pixels)")
        left = look(-1000, 90)
        right = look(1600, 90)
        up = look(112, -800)
        down = look(112, 900)
        print("eye displacement", right[0] - left[0], down[1] - up[1], flush=True)
        assert right[0] > left[0] + 4
        assert down[1] > up[1] + 1


def press(pet, kind, point, buttons):
    button = Qt.NoButton if kind == QMouseEvent.MouseMove else Qt.LeftButton
    event = QMouseEvent(kind, QPointF(pet.mapFromGlobal(point)), QPointF(point),
                        button, buttons, Qt.NoModifier)
    QApplication.sendEvent(pet.windowHandle(), event)


def preview(pet):
    image = pet.grab().toImage()
    if "--preview" in sys.argv:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        image.save(buf, "PNG")
        print(base64.b64encode(buf.data()).decode("ascii"))
    return image


def check_wardrobe(pet):
    def select(group, name, expected):
        pet.build_menu()
        menu = next(a.menu() for a in pet.menu.actions() if a.text() == group)
        next(a for a in menu.actions() if a.text().endswith(name)).trigger()
        QTest.qWait(170)
        assert pet.sheet == expected
        assert evaluate(pet, "document.body.dataset.sheet") == expected

    prefs = MagicMock()
    pet.preferences = prefs
    old_dock = pet.dock
    pet.move(pet.x() - 40, pet.y() - 40)
    assert pet.sheet == "snow"
    select("白毛穿搭", "锁定科技装", "snow-tech")
    saved = prefs.write_text.call_args.args[0]
    assert json.loads(saved)["outfit"] == "tech"
    assert json.loads(saved)["x"] == old_dock.x()
    select("切换角色", "黑金御姐", "milo")
    QTest.qWait(510)
    check_gaze(pet)
    select("切换角色", "白毛甜妹", "snow-tech")
    QTest.qWait(510)
    check_gaze(pet)
    pet.toggle_pause()
    select("白毛穿搭", "随状态换装", "snow")
    assert pet.paused
    pet.toggle_pause()
    prefs.read_text.return_value = saved
    pet.load_preferences()
    assert pet.outfit == "tech" and pet.character == "snow"
    pet.preferences = None
    for outfit, key in [("tech", "snow-tech"), ("auto", "snow")]:
        pet.dress("snow", outfit)
        for mode in (None, "happy", "think", "sleep"):
            pet.choose(mode)
            wait_pose(pet, mode or "idle")
            QTest.qWait(650 if "--looks" in sys.argv else 130)
            assert evaluate(pet, "document.body.dataset.sheet") == key
            assert evaluate(pet, "document.querySelector('.mi-frames').classList.contains('mi-ready')")
            assert hit(pet, .5, .33) and not hit(pet, .01, .01)
            if "--looks" in sys.argv:
                preview(pet)
    pet.choose(None)
    wait_pose(pet, "idle")
    print("Wardrobe passed", flush=True)


def check_startup(pet):
    # 使用隔离的临时文件夹验证菜单状态和点击效果。
    with TemporaryDirectory(prefix="Milo 预览 ") as scratch:
        folder = Path(scratch)
        target = folder / "Milo.exe"
        target.touch()
        pet.login_shortcut = LoginShortcut(target, folder)
        for enabled in (False, True):
            pet.build_menu()
            item = next(a for a in pet.menu.actions() if a.text().endswith("开机自启"))
            assert item.text().startswith("✓") == enabled
            item.trigger()
            assert pet.login_shortcut.enabled() != enabled
        assert not pet.login_shortcut.path.exists() and target.exists()
        pet.login_shortcut = None
    print("Startup menu passed", flush=True)


def check_agent(pet):
    name = "Milo.Test." + uuid4().hex
    assert pet.watch_agent(name)
    with patch.object(work, "WORK_PIPE", name):
        with work.report_work():
            QTest.qWait(100)
            wait_pose(pet, "think")
            assert len(pet.workers) == 1
            pet.greet()
            assert pet.pose == "think"
            pet.choose("sleep")
            wait_pose(pet, "sleep")
            pet.choose(None)
            assert pet.pose == "think"
            with work.report_work():
                QTest.qWait(120)
                assert len(pet.workers) == 2
            QTest.qWait(130)
            assert len(pet.workers) == 1
            pet.work_until = 0
            wait_pose(pet, "think")
        QTest.qWait(120)
        assert not pet.workers
        wait_pose(pet, "idle")
        # 不接触用户数据库或模型。一次只读的真实 ask 请求。
        with patch("agent.read_items", return_value=[]):
            assert ask(None, "demo", "帮助")["text"]
        wait_pose(pet, "think")
        QTest.qWait(150)
        assert not pet.workers
        pet.work_until = 0
        wait_pose(pet, "idle")
    print("Agent lifecycle passed", flush=True)


def smoke(pet, idle):
    pet.show()
    for _ in range(200):
        if pet.loaded:
            break
        QTest.qWait(50)
    assert pet.loaded, "No WebChannel handshake"
    QTest.qWait(500)
    image = preview(pet)
    w = image.width()
    print("window", w, "dpi", pet.devicePixelRatioF(), "corner and face alpha",
          image.pixelColor(1, 1).alpha(), image.pixelColor(w//2, w//3).alpha(), flush=True)
    print("hit center / corner", hit(pet, .5, .33), hit(pet, .01, .01), flush=True)
    assert image.pixelColor(1, 1).alpha() == 0
    assert image.pixelColor(w//2, w//3).alpha() > 180
    assert hit(pet, .5, .33) and not hit(pet, .01, .01)
    wait_pose(pet, "idle")
    check_gaze(pet)
    pet.toggle_through()
    QTest.qWait(220)
    print("hit passthrough", hit(pet, .5, .33), flush=True)
    assert not hit(pet, .5, .33)
    pet.restore_pet()
    QTest.qWait(180)
    assert hit(pet, .5, .33)
    assert not hit(pet, .01, .01)
    pet.resize_pet(160)
    QTest.qWait(140)
    assert pet.web.width() == pet.width() == 160
    pet.resize_pet(224)
    pet.home()
    point = pet.mapToGlobal(QPoint(112, 82))
    press(pet, QMouseEvent.MouseButtonPress, point, Qt.LeftButton)
    press(pet, QMouseEvent.MouseButtonRelease, point, Qt.NoButton)
    QTest.qWait(120)
    wait_pose(pet, "happy")
    start = pet.pos()
    press(pet, QMouseEvent.MouseButtonPress, point, Qt.LeftButton)
    press(pet, QMouseEvent.MouseMove, point - QPoint(80, 30), Qt.LeftButton)
    press(pet, QMouseEvent.MouseButtonRelease, point - QPoint(80, 30), Qt.NoButton)
    assert pet.pos() == start - QPoint(80, 30)
    pet.choose(None)
    idle[0] = 21
    QTest.qWait(130)
    wait_pose(pet, "think")
    idle[0] = 47
    QTest.qWait(350)
    assert pet.flight and pet.flight.automatic
    idle[0] = .3
    QTest.qWait(130)
    assert pet.flight is None
    idle[0] = 305
    QTest.qWait(160)
    wait_pose(pet, "sleep")
    idle[0] = 0
    QTest.qWait(140)
    wait_pose(pet, "happy")
    pet.choose("orb")
    QTest.qWait(190)
    wait_pose(pet, "orb")
    pet.toggle_pause()
    assert not pet.timer.isActive()
    pet.toggle_pause()
    pet.choose(None)
    position = pet.mapToGlobal(QPoint(110, 85))
    click = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(110, 85), QPointF(position),
                        Qt.RightButton, Qt.RightButton, Qt.NoModifier)
    QApplication.sendEvent(pet.windowHandle(), click)
    QTest.qWait(160)
    assert pet.menu.isVisible() and not pet.menu.isEmpty()
    preview(pet.menu)
    pet.menu.close()
    check_startup(pet)
    check_wardrobe(pet)
    check_agent(pet)
    assert pet.loaded and pet.timer.isActive()
    print("Desktop smoke passed", flush=True)


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    idle = [0.0]
    pet = Pet(activity=lambda: idle[0], tray=True)
    print("system tray", pet.tray is not None and pet.tray.isVisible() and not pet.icon.isNull())
    try:
        with patch("companion.window.QCursor") as cursor:
            cursor.pos.return_value = QPoint(-80, -90)
            smoke(pet, idle)
    finally:
        pet.shutdown()
        QTest.qWait(150)


if __name__ == "__main__":
    main()
