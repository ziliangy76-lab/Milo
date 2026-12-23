"""启动桌宠。再次启动会唤回同一只 Milo。"""
import sys
from pathlib import Path

from PySide6.QtCore import QDir, QIODevice, QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from companion.startup import LoginShortcut, startup_folder
from companion.panels import CompanionUI
from companion.window import Pet
from companion.work import INSTANCE, ROOT, WORK_PIPE


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Milo")
    app.setQuitOnLastWindowClosed(False)

    # 登录和手动双击可能同时发生。先占用本机锁，再创建窗口。
    lock = QLockFile(QDir.temp().filePath(INSTANCE + ".lock"))
    primary = lock.tryLock(0)
    # 本地管道只作唤回信号，不接收命令、文件或任何会话内容。
    previous = QLocalSocket()
    previous.connectToServer(INSTANCE, QIODevice.WriteOnly)
    if previous.waitForConnected(450):
        previous.disconnectFromServer()
        return 0
    if not primary:
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(INSTANCE)
    login = None
    executable = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else ROOT / "Milo.exe"
    if sys.platform == "win32" and executable.is_file():
        try:
            login = LoginShortcut(executable, startup_folder())
        except OSError:
            pass  # 启动文件夹不可用时，桌宠仍可手动运行。
    pet = Pet(ROOT / ".milo" / "window.json", login_shortcut=login)
    panels = CompanionUI(pet, ROOT / ".milo")
    pet.watch_agent(WORK_PIPE)

    def recall():
        while server.hasPendingConnections():
            client = server.nextPendingConnection()
            client.close()
            client.deleteLater()
        pet.restore_pet()

    server.newConnection.connect(recall)
    if server.hasPendingConnections():
        recall()
    pet.show()
    if "--models" in sys.argv:
        panels.dispatch("models")
    elif "--console" in sys.argv:
        panels.open(console=True, focus=False)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
