import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QRect

from companion.panels import placement
from companion.reading import Reading, chat_request, local_intent
from memory import connect, read_items


class ReadingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = 100
        self.plan = Reading(self.root, clock=lambda: self.now)

    def test_opening_windows_does_not_create_user_data(self):
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.plan.allocation(), [10, 15, 15])

    def test_reading_commands_do_not_intercept_memory(self):
        for sentence, minutes in [("我有 25 分钟", 25), ("今晚只有20分钟", 20),
                                  ("半小时", 30), ("我有一小时", 60), ("两小时", 120)]:
            self.assertEqual(local_intent(sentence), ("duration", minutes))
        self.assertEqual(local_intent("打开第二篇"), ("detail", 1))
        self.assertIsNone(local_intent("记住 我的习惯 = 睡前阅读 20 分钟"))
        self.assertIsNone(local_intent("把学习时间改成 30 分钟"))
        self.assertIsNone(local_intent("添加任务 学习 = 看 20 分钟论文"))

    def test_allocations_and_bounds(self):
        for duration in range(5, 121):
            self.plan.minutes = duration
            times = self.plan.allocation()
            self.assertEqual(sum(times), duration)
            self.assertGreater(min(times), 0)
        for invalid in (-1, 4, 121):
            self.plan.change("duration", invalid)
        self.assertEqual(self.plan.minutes, 120)

    def test_state_round_trip(self):
        self.plan.change("read", 2)
        self.plan.change("duration", 35)
        self.plan.change("save")
        self.plan.timer("开始专注")
        new = Reading(self.root)
        self.assertEqual(new.read, {2})
        self.assertEqual(new.minutes, 35)
        self.assertTrue(new.saved)
        self.assertEqual(new.phase, "off")
        new.change("read", 2)
        self.assertEqual(Reading(self.root).read, set())

    def test_invalid_state_does_not_break_startup(self):
        self.plan.path.write_text('{"read":[true,-1,4],"minutes":200,"saved":"1"}', encoding="utf-8")
        new = Reading(self.root)
        self.assertFalse(new.read or new.saved)
        self.assertEqual(new.minutes, 40)
        self.plan.path.write_text("{", encoding="utf-8")
        self.assertEqual(Reading(self.root).minutes, 40)

    def test_countdown_does_not_drift_or_notify_twice(self):
        self.plan.timer("开始专注")
        self.now += 45
        self.plan.change("duration", 15)
        self.assertEqual(self.plan.minutes, 40)
        self.plan.timer("暂停专注")
        self.now += 3000
        self.assertEqual(self.plan.remaining(), 2355)
        self.assertFalse(self.plan.finish_if_due())
        self.plan.timer("继续专注")
        self.now += 2354
        self.assertEqual(self.plan.remaining(), 1)
        self.now += 5
        self.assertTrue(self.plan.finish_if_due())
        self.assertFalse(self.plan.finish_if_due())
        self.assertEqual(self.plan.phase, "off")

    @patch("companion.work.WORK_PIPE", "Milo.TestIsolatedReading")
    def test_real_tools_commit_to_personal_space_only(self):
        chat_request(self.root, "记住 方向 = 工程")
        chat_request(self.root, "把方向改成算法")
        self.assertIn("算法", chat_request(self.root, "我的方向是什么")["text"])
        chat_request(self.root, "添加任务 学习 = 读摘要")
        self.assertIn("学习", chat_request(self.root, "任务有哪些")["text"])
        with closing(connect(self.root / "personal.sqlite3")) as db:
            self.assertEqual(read_items(db, "demo"), [])
            self.assertEqual(len(read_items(db, "personal")), 2)


class PlacementTests(unittest.TestCase):
    def test_edges_and_negative_coordinates(self):
        for size in (160, 224, 304):
            for display in [QRect(-1920, -120, 1920, 1032), QRect(0, 0, 1280, 688),
                            QRect(8, 8, 800, 560), QRect(-720, 0, 720, 540)]:
                for x in (display.left(), display.right() - size, display.center().x()-size//2):
                    for y in (display.top(), display.bottom()-size, display.center().y()-size//2):
                        for height in (234, 334):
                            chat, desk, side, tip = placement(display, QRect(x,y,size,size), height)
                            self.assertTrue(display.contains(chat))
                            self.assertTrue(display.contains(desk))
                            self.assertFalse(chat.intersects(desk))
                            self.assertTrue(0 < tip < chat.width())
                            self.assertIn(side, ("above", "below", "side"))
