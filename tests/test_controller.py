import unittest

try:
    from evdev import ecodes as e
    from psxconnect import controller_view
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

    def test_axis_normalization_xbox(self):
        ranges = {e.ABS_X: (-32768, 32767), e.ABS_RX: (-32768, 32767)}
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_X, 0,
                                    ranges=ranges)
        self.assertEqual(self.state.lx, 128)
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_X, 32767,
                                    ranges=ranges)
        self.assertEqual(self.state.lx, 255)
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_X, -32768,
                                    ranges=ranges)
        self.assertEqual(self.state.lx, 0)
        # Los gatillos 0..255 se quedan igual.
        controller_view.apply_event(self.state, e.EV_ABS, e.ABS_RZ, 90,
                                    ranges={e.ABS_RZ: (0, 255)})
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

    def test_xbox_face_layout(self):
        # xpad usa BTN_X (alias de NORTH) y BTN_Y (alias de WEST): el mapeo
        # posicional del DS4 ya es el correcto, sin intercambio.
        controller_view.apply_event(
            self.state, e.EV_KEY, e.BTN_NORTH, 1, layout="xbox")
        controller_view.apply_event(
            self.state, e.EV_KEY, e.BTN_WEST, 1, layout="xbox")
        self.assertIn("square", self.state.buttons)
        self.assertIn("triangle", self.state.buttons)

    def test_ps4_face_layout(self):
        controller_view.apply_event(self.state, e.EV_KEY, e.BTN_NORTH, 1)
        controller_view.apply_event(self.state, e.EV_KEY, e.BTN_WEST, 1)
        self.assertIn("square", self.state.buttons)
        self.assertIn("triangle", self.state.buttons)


if __name__ == "__main__":
    unittest.main()
