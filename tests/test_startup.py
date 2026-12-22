"""在独立临时目录测试快捷方式，不触碰 Windows 的实际启动目录。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from companion.startup import LoginShortcut


@unittest.skipUnless(sys.platform == "win32", "仅支持 Windows 快捷方式")
class StartupTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="Milo 启动测试 ")
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.app = self.folder / "Milo.exe"
        self.app.touch()
        self.shortcut = LoginShortcut(self.app, self.folder)

    def test_enable_twice_then_disable(self):
        self.assertFalse(self.shortcut.enabled())
        self.shortcut.set_enabled(True)
        self.assertTrue(self.shortcut.enabled())
        stamp = self.shortcut.path.stat().st_mtime_ns
        self.shortcut.set_enabled(True)
        self.assertEqual(self.shortcut.path.stat().st_mtime_ns, stamp)
        self.shortcut.set_enabled(False)
        self.shortcut.set_enabled(False)
        self.assertFalse(self.shortcut.path.exists())
        self.assertTrue(self.app.is_file())

    def test_unrelated_shortcut_is_preserved(self):
        other = self.folder / "other.exe"
        other.touch()
        foreign = LoginShortcut(other, self.folder)
        foreign.set_enabled(True)
        self.assertFalse(self.shortcut.enabled())
        with self.assertRaises(FileExistsError):
            self.shortcut.set_enabled(True)
        self.shortcut.set_enabled(False)
        self.assertTrue(foreign.enabled())

    def test_missing_executable_creates_no_entry(self):
        missing = LoginShortcut(self.folder / "absent.exe", self.folder)
        with self.assertRaises(FileNotFoundError):
            missing.set_enabled(True)
        self.assertFalse(missing.path.exists())
