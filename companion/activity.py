"""只读取当前 Windows 会话的最后输入时间，不注册键盘或鼠标钩子。"""
import ctypes
import sys
from ctypes import wintypes


class LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


if sys.platform == "win32":
    _get_last_input = ctypes.windll.user32.GetLastInputInfo
    _get_last_input.argtypes = [ctypes.POINTER(LastInputInfo)]
    _get_last_input.restype = wintypes.BOOL
    _ticks = ctypes.windll.kernel32.GetTickCount
    _ticks.restype = wintypes.DWORD


def idle_seconds():
    if sys.platform != "win32":
        return 0.0
    info = LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    if not _get_last_input(ctypes.byref(info)):
        return 0.0
    # 两个时间均为 32 位毫秒数，约每 49.7 天回绕。
    delta = (_ticks() - info.dwTime) & 0xFFFFFFFF
    return delta / 1000 if delta < 0x80000000 else 0.0
