"""桌宠存在时，借用本地连接的存续时间表示一次 ask。Agent 本身不依赖 Qt。"""
import sys
from contextlib import contextmanager, suppress
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

# 打包后 __file__ 位于运行库内。以主程序所在目录为准，和源码共用偏好及通知管道。
ROOT = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent)
INSTANCE = "Milo.Desktop." + uuid5(NAMESPACE_URL, ROOT.as_uri().casefold()).hex
WORK_PIPE = INSTANCE + ".Busy"


@contextmanager
def report_work():
    # 不写请求、回复、模型名或其他数据。未启动桌宠时仍可独立使用 Agent。
    pipe = None
    if sys.platform == "win32":
        with suppress(OSError):
            pipe = open(r"\\.\pipe" + "\\" + WORK_PIPE, "r+b", buffering=0)
    try:
        yield
    finally:
        if pipe is not None:
            with suppress(OSError):
                pipe.close()
