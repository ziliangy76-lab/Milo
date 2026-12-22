"""全部测试仅访问独立临时目录。"""
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRect

from companion.library import manage
from companion.panels import placement
from companion.reading import Reading, chat_request, local_intent
from memory import connect, initialize, read_items, save


def identity(item):
    return dict(id=item["id"], version=item["versions"][0]["id"])


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "personal.sqlite3"
        pipe = patch("companion.work.WORK_PIPE", "Milo.Library.UnitTest")
        pipe.start()
        self.addCleanup(pipe.stop)

    def chat(self, message):
        return chat_request(self.root, message)

    def change(self, action="load", **params):
        return manage(self.root, action, params)

    def memories(self):
        return self.change()["memories"]

    def add(self, name="学习时间", body="每周 12 小时"):
        return self.change("add", name=name, body=body, type="学习习惯")["memories"][0]

    def test_empty_and_old_database(self):
        self.assertEqual(local_intent("打开记忆库"), ("memory", ""))
        self.assertEqual(self.memories(), [])
        self.assertFalse(self.path.exists())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE entries(id INTEGER PRIMARY KEY,space TEXT,kind TEXT,key TEXT,
                                     label TEXT,body TEXT,status TEXT,created TEXT);
                INSERT INTO entries VALUES(4,'personal','memory','项目方向','项目方向','旧','active','2025-01-01');
                INSERT INTO entries VALUES(6,'personal','memory','项目方向','项目方向','新','archived','2025-01-03');
            """)
        m, = self.memories()
        self.assertFalse(m["used"])
        self.assertEqual(m["source"], "早期版本")
        self.assertEqual([v["id"] for v in m["versions"]], [6, 4])
        self.assertEqual(self.memories(), [m])
        self.assertFalse(self.chat("我的项目方向")["refs"])
        self.change("use", **identity(m), value=True)
        self.assertEqual(self.chat("我的项目方向")["refs"], [6])

    def test_rename_history_restore_and_stale_actions(self):
        m = self.add()
        self.assertIsNone(m["last"])
        result = self.chat("我的学习时间")
        self.assertEqual(result["links"], {0: [m["id"]]})
        m2, = self.change("edit", **identity(m), name="时间预算", type="长期目标", body="每周 8 小时")["memories"]
        self.assertTrue(m2["last"])
        self.assertEqual(m["id"], m2["id"])
        self.assertEqual(len(m2["versions"]), 2)
        self.assertEqual(self.chat("时间预算")["links"][0], [m["id"]])
        with self.assertRaises(ValueError):
            self.change("forget", **identity(m), confirmed=True)
        self.change("lock", **identity(m2), value=True)
        self.change("use", **identity(m2), value=False)
        restored, = self.change("restore", **identity(m2), target=identity(m)["version"])["memories"]
        self.assertEqual(restored["name"], m["name"])
        self.assertEqual(restored["type"], m["type"])
        self.assertEqual(len(restored["versions"]), 3)
        self.assertEqual(restored["versions"][0]["body"], m["versions"][0]["body"])
        self.assertTrue(restored["locked"])
        self.assertFalse(restored["used"])

    def test_no_merge_or_cross_version_restore(self):
        first = self.add("A")
        second = self.add("B")
        with self.assertRaises(ValueError):
            self.add("Ａ！")
        with self.assertRaises(ValueError):
            self.change("edit", **identity(first), name="b", type="长期目标", body="不能合并")
        with self.assertRaises(ValueError):
            self.change("restore", **identity(second), target=identity(first)["version"])
        self.assertEqual(self.memories(), [second, first])

    def test_paused_and_locked_chat_and_notes(self):
        self.chat("记住 学习时间 = 每周 7 小时")
        m, = self.memories()
        self.change("use", **identity(m), value=False)
        self.assertIn("休眠", self.chat("把学习时间改成每周 8 小时")["text"])
        self.assertFalse(self.chat("你记得什么")["refs"])
        self.assertNotIn("8 小时", self.chat("生成便签")["text"])
        m, = self.memories()
        self.change("lock", **identity(m), value=True)
        with self.assertRaisesRegex(ValueError, "锁定"):
            self.chat("把学习时间改成每周 10 小时")
        self.change("use", **identity(m), value=True)
        self.assertIn("8 小时", self.chat("我的学习时间")["text"])
        self.change("edit", **identity(m), name=m["name"], body="仅手动更正", type=m["type"])
        self.assertIn("仅手动更正", self.chat("我的学习时间")["text"])

    def test_private_mode_and_consent(self):
        proposal = self.chat("我喜欢蓝色")["proposal"]
        self.assertFalse(self.memories())
        self.change("suggestions", value=False)
        self.assertNotIn("proposal", self.chat("我喜欢蓝色"))
        chat_request(self.root, "", confirm=proposal)
        self.assertFalse(self.memories())
        self.change("suggestions", value=True)
        chat_request(self.root, "", confirm=proposal)
        before = self.memories()
        self.assertEqual(len(before), 1)
        self.change("private", value=True)
        self.assertTrue(self.change()["prefs"]["private"])
        self.assertIn("无痕", self.chat("我的个人偏好")["text"])
        self.assertIn("无痕", self.chat("记住 学习时间 = 周末")["text"])
        self.assertNotIn("proposal", self.chat("我叫小星"))
        self.chat("添加任务 复习 = 阅读")
        self.assertIn("阅读", self.chat("我的待办")["text"])
        self.assertNotIn("蓝色", self.chat("生成便签")["text"])
        self.assertEqual(self.memories(), before)
        self.change("private", value=False)
        self.assertIn("蓝色", self.chat("我的个人偏好")["text"])

    def test_forget_all_versions_preserves_other_records(self):
        initialize(self.path, seed_demo=False)
        with closing(connect(self.path)) as db, db:
            save(db, "demo", "memory", "方向", "演示")
            save(db, "personal", "task", "方向", "任务")
        self.add("方向", "版本一")
        self.chat("把方向改成版本二")
        m, = self.memories()
        with self.assertRaises(ValueError):
            self.change("forget", **identity(m))
        self.change("forget", **identity(m), confirmed=True)
        self.assertFalse(self.memories())
        with closing(connect(self.path)) as db:
            self.assertEqual(read_items(db, "personal")[0]["body"], "任务")
            self.assertEqual(read_items(db, "demo")[0]["body"], "演示")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 2)
            self.assertFalse(db.execute("SELECT * FROM memory_meta WHERE uid=?", (m["id"],)).fetchone())
        replacement = self.add("方向")
        self.assertNotEqual(replacement["id"], m["id"])
        self.assertEqual(len(replacement["versions"]), 1)
        with self.assertRaises(ValueError):
            self.change("forget", **identity(m), confirmed=True)

    def test_execution_record_identity_and_unlink(self):
        plan = Reading(self.root)
        self.add()
        self.chat("添加任务 读书 = 摘要")
        for _ in range(30):
            plan.record("临时任务")
        self.assertEqual(len(plan.events), 24)
        ids = [e["id"] for e in plan.events]
        plan.record("使用记忆", "2 条", ["a", "b"])
        with self.assertRaises(ValueError):
            plan.remove_events(ids)
        plan.unlink("b")
        self.assertEqual(plan.events[0]["refs"], ["a"])
        self.assertTrue(plan.events[0]["redacted"])
        plan.remove_events([plan.events[1]["id"]])
        ids = [e["id"] for e in plan.events]
        plan.record("刚完成的计时")
        plan.remove_events(ids)
        self.assertEqual([e["name"] for e in plan.events], ["刚完成的计时"])
        self.assertIn("12 小时", self.chat("我的学习时间")["text"])
        self.assertIn("摘要", self.chat("我的待办")["text"])

    def test_links_only_refer_to_used_memories(self):
        m = self.add("项目方向", "桌宠")
        self.add("学习时间", "研究项目方向的安排")
        self.chat("添加任务 学习 = 摘要")
        self.assertEqual(self.chat("我的待办")["links"], {})
        self.assertEqual(self.chat("我的项目方向")["links"], {0: [m["id"]]})
        self.assertEqual(len(self.chat("生成便签")["links"][1]), 2)

    def test_management_layout(self):
        for width in (720, 800, 1024, 1366, 1920):
            for x in (-width, -width//2, -230):
                display = QRect(-width, 0, width, 672)
                for manual in (None, QPoint(x, 120)):
                    chat, desk, _, _ = placement(display, QRect(x, 300, 220, 220), 330,
                                                 manual, management=True)
                    self.assertTrue(display.contains(chat) and display.contains(desk))
                    self.assertFalse(chat.intersects(desk))
