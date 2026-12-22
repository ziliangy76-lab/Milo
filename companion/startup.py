"""当前 Windows 账户的启动文件夹。只管理指向本程序的那一个快捷方式。"""
import ctypes
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QFile, QFileInfo

LINK_NAME = "Milo 桌面伙伴.lnk"


def startup_folder():
    # CSIDL_STARTUP 会跟随用户重定向后的启动文件夹。
    buf = ctypes.create_unicode_buffer(260)
    result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0007, None, 0, buf)
    if result != 0 or not buf.value:
        raise OSError("Windows 启动文件夹不可用。")
    return Path(buf.value)


@dataclass(frozen=True)
class LoginShortcut:
    executable: Path
    folder: Path

    @property
    def path(self):
        return self.folder / LINK_NAME

    def enabled(self):
        info = QFileInfo(str(self.path))
        return info.isShortcut() and Path(info.symLinkTarget()) == self.executable

    def set_enabled(self, enable):
        if self.enabled():
            if not enable:
                # 仅用户手动关闭自启时移除这个快捷方式，不影响应用或其他项目。
                self.path.unlink()
            return
        if not enable:
            return
        if self.path.exists() or self.path.is_symlink():
            raise FileExistsError("启动文件夹里有同名文件，已保留原文件。")
        if not self.executable.is_file():
            raise FileNotFoundError("找不到 Milo.exe。")
        if not QFile.link(str(self.executable), str(self.path)) or not self.enabled():
            raise OSError("无法创建或确认 Milo 的启动快捷方式。")
