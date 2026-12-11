import unittest

try:
    from evdev import ecodes as e
    from ps4connect import controller_view
    HAS_EVDEV = True
except ImportError:  # pragma: no cover
    HAS_EVDEV = False


@unittest.skipUnless(HAS_EVDEV, "python3-evdev no disponible")
class ControllerStateTests(unittest.TestCase):
    def setUp(self):
        self.state = controller_view.ControllerState()

    def test_buttons(self):
        self.assertTrue(controller_view.apply_event(
            self.state, e.EV_KEY, e.BTN_SOUTH, 1))
        self.assertIn("cross", self.state.buttons)
        self.assertTrue(controller_view.apply_event(
            self.state, e.EV_KEY, e.BTN_SOUTH, 0))
        self.assertNotIn("cross", self.state.buttons)

    def test_no_change_is_false(self):
        controller_view.apply_event(self.state, e.EV_KEY, e.BTN_EAST, 1)
        self.assertFalse(controller_view.apply_event(
            self.state, e.EV_KEY, e.BTN_EAST, 1))

    def test_axes(self):
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_X, 200)
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_RZ, 90)
        self.assertEqual(self.state.lx, 200)
        self.assertEqual(self.state.r2, 90)

    def test_hat(self):
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_HAT0X, -1)
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_HAT0Y, 1)
        self.assertEqual(self.state.hat, (-1, 1))

    def test_unknown_event(self):
        self.assertFalse(controller_view.apply_event(
            self.state, e.EV_SYN, 0, 0))

    def test_drift_offsets(self):
        samples = [controller_view.ControllerState(lx=130, ly=126, rx=128,
                                                   ry=140)] * 3
        offsets = controller_view.drift_offsets(samples)
        self.assertAlmostEqual(offsets["lx"], 2.0)
        self.assertAlmostEqual(offsets["ly"], -2.0)
        self.assertAlmostEqual(offsets["rx"], 0.0)
        self.assertAlmostEqual(offsets["ry"], 12.0)
        self.assertIsNone(controller_view.drift_offsets([]))

    def test_snapshot_is_independent(self):
        controller_view.apply_event(self.state, e.EV_KEY, e.BTN_SOUTH, 1)
        copy = self.state.snapshot()
        controller_view.apply_event(self.state, e.EV_KEY, e.BTN_EAST, 1)
        self.assertNotIn("east", copy.buttons)
        self.assertNotIn("circle", copy.buttons)


if __name__ == "__main__":
    unittest.main()
