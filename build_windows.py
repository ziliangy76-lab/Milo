"""构建便携的 Milo.exe 和相邻的 Milo.runtime 目录。仅打包桌宠资源。"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent
ART = ROOT / "companion" / "art"
ASSETS = ("index.html", "pet.css", "pet.js", "snow.js", "star.svg",
          "panels.html", "panels.css", "panels.js", "orbit.js",
          "management.css", "management.js",
          "models.css", "models.js",
          "milo.png", "snow.png", "snow-tech.png")
RUNTIME = "Milo.runtime"


def build_icon(path):
    """把已有托盘矢量图标按 Windows 常用尺寸编译进同一个 ICO。"""
    svg = QSvgRenderer(str(ART / "star.svg"))
    if not svg.isValid():
        raise ValueError("无效的 star.svg")
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    header = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    data = bytearray()
    for size in sizes:
        image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        svg.render(painter)
        painter.end()
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        if not image.save(buf, "PNG"):
            raise RuntimeError("图标编码失败")
        png = bytes(buf.data())
        offset = 6 + 16 * len(sizes) + len(data)
        header.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset))
        data.extend(png)
    path.write_bytes(header + data)


def build():
    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="win-", dir=work))
    build_icon(out / "star.ico")
    command = [
        sys.executable, "-m", "PyInstaller", "--name", "Milo", "--windowed",
        "--onedir", "--contents-directory", RUNTIME, "--noupx",
        "--icon", str(out / "star.ico"), "--version-file", str(ROOT / "windows_version.txt"),
        "--distpath", str(out / "dist"), "--workpath", str(out / "work"),
        "--specpath", str(out),
    ]
    for file in ASSETS:
        command.extend(["--add-data", f"{ART / file}{os.pathsep}companion/art"])
    command.append(str(ROOT / "desktop.py"))
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"))
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    bundle = out / "dist" / "Milo"
    for file in ASSETS:
        if not (bundle / RUNTIME / "companion" / "art" / file).is_file():
            raise FileNotFoundError(file)
    if not (bundle / RUNTIME / "PySide6" / "QtWebEngineProcess.exe").is_file():
        raise FileNotFoundError("QtWebEngineProcess.exe")
    return bundle


def install(bundle):
    """首次部署到源码旁边。已有成品保留，避免覆盖运行中的桌宠。"""
    targets = (RUNTIME, "Milo.exe")
    if any((ROOT / name).exists() for name in targets):
        raise FileExistsError("已存在 Milo.exe 或 Milo.runtime，已保留现有版本。")
    for name in targets:
        (bundle / name).rename(ROOT / name)


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("需要在 Windows 上构建。")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="首次将成品放到项目根目录")
    args = parser.parse_args()
    package = build()
    print("Bundle:", package, flush=True)
    if args.install:
        install(package)
        print("Installed:", ROOT / "Milo.exe")
