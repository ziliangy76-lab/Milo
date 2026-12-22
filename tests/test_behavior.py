import unittest

from companion.behavior import Bounds, Companion, Flight, SLEEP_AFTER, WANDER_AFTER


class BehaviorTests(unittest.TestCase):
    def test_work_takes_priority_over_sleep_and_wander_but_not_manual(self):
        brain = Companion()
        self.assertEqual(brain.tick(305, 305).pose, "sleep")
        self.assertEqual(brain.tick(310, 310, busy=True).pose, "think")
        self.assertFalse(brain.tick(313, 70, busy=True).wander)
        self.assertEqual(brain.tick(320, 0).pose, "idle")
        brain.choose("orb")
        self.assertEqual(brain.tick(500, 105, busy=True).pose, "orb")

    def test_typing_stays_quiet(self):
        brain = Companion()
        for second in range(900):
            self.assertEqual(brain.tick(second, .2).pose, "idle")
            self.assertFalse(brain.tick(second, .2).wander)

    def test_idle_then_resume(self):
        brain = Companion()
        self.assertEqual(brain.tick(21, 21).pose, "think")
        self.assertTrue(brain.tick(45, WANDER_AFTER).wander)
        self.assertFalse(brain.tick(46, WANDER_AFTER + 1).wander)
        self.assertTrue(brain.tick(125, 125).wander)
        self.assertEqual(brain.tick(310, SLEEP_AFTER).pose, "sleep")
        self.assertEqual(brain.tick(323, 0).pose, "happy")
        self.assertEqual(brain.tick(325, 2).pose, "idle")
        self.assertTrue(brain.tick(375, 52).wander)

    def test_no_input_info_never_starts_roaming(self):
        brain = Companion()
        for t in [0, 400, 8000]:
            self.assertFalse(brain.tick(t, None).wander)

    def test_fixed_still_observes_and_sleeps(self):
        brain = Companion()
        self.assertFalse(brain.tick(80, 80, fixed=True).wander)
        self.assertEqual(brain.tick(800, 800, fixed=True).pose, "sleep")

    def test_hover_only_once_until_pointer_leaves(self):
        brain = Companion()
        self.assertEqual(brain.tick(10, 0, hovering=True).pose, "idle")
        self.assertEqual(brain.tick(12, 0, hovering=True).pose, "happy")
        self.assertEqual(brain.tick(90, 0, hovering=True).pose, "idle")
        brain.tick(98, 0)
        brain.tick(99, 0, hovering=True)
        self.assertEqual(brain.tick(101, 0, hovering=True).pose, "happy")

    def test_manual_poses(self):
        brain = Companion()
        for pose in ["sleep", "think", "orb"]:
            brain.choose(pose)
            self.assertEqual(brain.tick(500, 500).pose, pose)
            self.assertFalse(brain.tick(550, 50).wander)
        brain.choose(None)
        self.assertEqual(brain.tick(590, 1).pose, "idle")


class GeometryTests(unittest.TestCase):
    def test_secondary_display_negative_coordinates(self):
        area = Bounds.screen(-1920, -120, 1920, 1040, 224)
        self.assertEqual(area.clamp(0, 1000), (-224, 696))
        self.assertEqual(area.clamp(-3000, -200), (-1920, -120))
        self.assertEqual(area.destination(-225, 352, 200), (-425, 696))

    def test_tiny_display(self):
        self.assertEqual(Bounds.screen(10, 20, 132, 100, 160).home(), (10, 20))

    def test_smooth_flight_stays_on_screen(self):
        area = Bounds.screen(0, 0, 1536, 824, 224)
        start = area.home()
        target = area.destination(*start, 300)
        flight = Flight(start, target, 25, True, area)
        self.assertEqual(flight.at(24), (start, False))
        self.assertEqual(flight.at(33), (target, True))
        middle = flight.at(25 + flight.duration / 2)[0]
        self.assertLess(middle[1], min(start[1], target[1]))
        for frame in range(180):
            xy, _ = flight.at(25 + frame / 30)
            self.assertEqual(xy, area.clamp(*xy))


if __name__ == "__main__":
    unittest.main()
