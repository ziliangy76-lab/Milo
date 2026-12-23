"""控制器验收，使用临时 Windows 凭证库，不创建窗口或访问真实服务。"""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject

from companion.model_panel import ModelPanel
from tests.test_api_profiles import simulated_service


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class ModelPanelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ui = ui = QObject()
        ui.directory, ui.tab, ui.desk = Path(tmp.name), "models", True
        ui.loading = ui.busy = ui.closing = False
        ui.prefs = {"private": False}
        ui.console, ui.bubble, ui.reading = Mock(), None, Mock()
        ui.refresh, ui.reply = Mock(), Mock()
        ui.pool = Mock()
        ui.pool.start.side_effect = lambda fn: fn()
        self.panel = ModelPanel(ui)
        self.panel.handle("models", "")
        self.data = dict(name="本机甲", protocol="chat", base_url="https://example.invalid/v1",
                         model="org/demo:latest")

    def action(self, action):
        self.panel.handle("ml-" + action, json.dumps(dict(self.data, id=self.panel.selected)))

    def enter_key(self, text):
        with patch("companion.model_panel.QInputDialog.getText", return_value=(text, True)):
            self.action("key")
        self.assertNotIn(text, json.dumps(self.panel.snapshot("console")))

    def test_add_rename_duplicate_replace_remove(self):
        p = self.panel
        self.enter_key("test-key-1")
        self.action("save")
        first = p.selected
        self.assertTrue(first.startswith("api_"), p.notice)
        self.action("use")
        self.assertEqual(p.active, first)
        p.history = [("旧对话", "旧回复")]
        self.data["name"] = "重命名"
        self.action("save")
        self.assertEqual(p.name(first), "重命名")
        self.assertEqual(p.vault.load(first)["key"], "test-key-1")
        self.assertTrue(p.history)
        p.handle("ml-select", "new")
        self.enter_key("test-key-2")
        self.action("save")
        self.assertTrue(p.failed)
        self.data["name"] = "本机乙"
        self.action("save")
        second = p.selected
        self.assertNotEqual(first, second)
        self.action("use")
        self.assertEqual(p.active, second)
        self.assertFalse(p.history)
        self.assertEqual(p.vault.load(second)["key"], "test-key-2")
        self.assertNotIn("test-key", json.dumps(p.snapshot("console")))
        self.data["base_url"] = "https://another.invalid/v1"
        with patch("companion.model_http.Transfer.fetch") as fetch:
            self.action("refresh")
            self.assertTrue(p.failed)
            fetch.assert_not_called()
        self.action("save")
        self.assertTrue(p.failed)
        self.enter_key("replacement-value")
        with patch.object(p, "confirm", return_value=False):
            self.action("save")
            self.action("disconnect")
            self.assertEqual(p.vault.load(second)["key"], "test-key-2")
        with patch.object(p, "confirm", return_value=True):
            self.action("save")
            self.assertFalse(p.active)
            self.assertEqual(p.vault.load(second)["key"], "replacement-value")
            self.action("disconnect")
        self.assertEqual(p.vault.profiles(), [first])
        again = ModelPanel(self.ui)
        again.inspect()
        self.assertFalse(again.active)
        self.assertEqual(again.name(first), "重命名")

    def test_draft_key_is_scoped(self):
        p = self.panel
        self.enter_key("only-for-chat")
        self.data["protocol"] = "responses"
        self.action("save")
        self.assertTrue(p.failed)
        p.handle("ml-select", "chatgpt")
        self.assertIsNone(p.pending)
        p.handle("ml-select", "new")
        self.data["protocol"] = "chat"
        self.action("save")
        self.assertTrue(p.failed)
        self.assertFalse(p.vault.profiles())
        self.assertNotIn("only-for-chat", json.dumps(p.snapshot("console")))

    def test_private_draft_never_sent(self):
        self.ui.prefs["private"] = True
        with patch("companion.model_http.Transfer.fetch") as fetch, \
                patch("companion.model_http.Transfer.stream") as stream:
            for action in ("key", "refresh", "test", "save", "use"):
                self.action(action)
                self.assertTrue(self.panel.failed)
            fetch.assert_not_called()
            stream.assert_not_called()

    def test_fetch_test_save_activate_and_switch(self):
        p = self.panel
        with simulated_service() as (base, requests):
            self.data.update(base_url=base + "/v1", model="org/project:latest")
            self.action("refresh")
            self.assertEqual(len(p.fetched[1]), 2, p.notice)
            with patch.object(p, "confirm", return_value=True):
                self.action("test")
            self.assertIn("通过", p.notice)
            self.assertEqual(requests[-1][2]["messages"][-1]["content"], "只回复 OK")
            self.assertFalse(p.vault.profiles())
            self.action("save")
            self.action("use")
            self.assertTrue(p.active)
            p.send("第一条")
            p.send("再说一次")
            self.assertEqual(len(p.history), 2)
            self.assertEqual(len(requests[-1][2]["messages"]), 4)
            p.handle("ml-local", "")
            self.assertFalse(p.history)
            self.assertFalse(p.active)
            self.assertEqual(len(requests), 4)

    def test_legacy_service_is_not_rewritten_on_inspection(self):
        p = self.panel
        p.vault.save("gemini", dict(key="legacy-key", models={"gemini-t": "Demo"}, model="gemini-t"))
        original = p.vault.path("gemini").read_bytes()
        p.inspect()
        self.assertEqual(p.cards["gemini"]["protocol"], "gemini")
        self.assertEqual(original, p.vault.path("gemini").read_bytes())
        self.assertNotIn("legacy-key", json.dumps(p.snapshot("console")))
