import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psxconnect import wiimote


def make_input(root: Path, name: str, event: str = "") -> Path:
    dev = root / f"input{len(list(root.glob('input*')))}"
    dev.mkdir(parents=True)
    (dev / "name").write_text(name + "\n")
    if event:
        (dev / event).write_text("")
    return dev


class DetectTests(unittest.TestCase):
    def test_detect_main_remote_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bluetooth" / "hci0"
            root.mkdir(parents=True)
            make_input(root, "Nintendo Wii Remote", "event3")
            make_input(root, "Nintendo Wii Remote Accelerometer", "event4")
            make_input(root, "Nintendo Wii Remote Nunchuk", "event5")
            make_input(root, "Wireless Controller", "event6")
            devices = wiimote.detect(root)
            self.assertEqual([d.name for d in devices],
                             ["Nintendo Wii Remote"])
            events = wiimote.event_devices(root)
            self.assertEqual([d.path for d in events],
                             ["/dev/input/event3"])

    def test_detect_pro_controller(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bluetooth" / "hci0"
            root.mkdir(parents=True)
            make_input(root, "Nintendo Wii Remote Pro Controller", "event1")
            self.assertEqual(
                [d.name for d in wiimote.detect(root)],
                ["Nintendo Wii Remote Pro Controller"])

    def test_virtual_input_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "virtual" / "input"
            root.mkdir(parents=True)
            make_input(root, "Nintendo Wii Remote", "event1")
            self.assertEqual(wiimote.detect(root), [])

    def test_driver_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(wiimote.driver_available(root, "7.2.10"))
            hid = root / "7.2.10" / "kernel" / "drivers" / "hid"
            hid.mkdir(parents=True)
            (hid / "hid-wiimote.ko.zst").write_text("")
            self.assertTrue(wiimote.driver_available(root, "7.2.10"))

    def test_battery_percent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(wiimote, "POWER_SUPPLY", root):
                self.assertIsNone(wiimote.battery_percent())
                bat = root / "wiimote_battery_08:02:41:80:12:33"
                bat.mkdir()
                (bat / "capacity").write_text("73\n")
                # Con una sola bateria se usa aunque el nombre no lleve MAC
                # (algunos kernels no la incluyen).
                self.assertEqual(wiimote.battery_percent(), 73)
                self.assertEqual(
                    wiimote.battery_percent("08:02:41:80:12:33"), 73)
                other = root / "wiimote_battery_AA:BB:CC:DD:EE:FF"
                other.mkdir()
                (other / "capacity").write_text("40\n")
                # Con varias, la MAC decide; una desconocida no adivina.
                self.assertEqual(
                    wiimote.battery_percent("08:02:41:80:12:33"), 73)
                self.assertEqual(
                    wiimote.battery_percent("AA:BB:CC:DD:EE:FF"), 40)
                self.assertIsNone(
                    wiimote.battery_percent("11:22:33:44:55:66"))


class ConnectTests(unittest.TestCase):
    def _stateful(self, paired: bool = False, connected: bool = False,
                  ready: bool | None = None):
        state = {"paired": paired, "connected": connected,
                 "ready": connected if ready is None else ready}
        calls: list[list[str]] = []

        def fake_run(args, timeout=20):
            calls.append(args)
            if "disconnect" in args:
                state["connected"] = False
                state["ready"] = False
            elif "pair" in args:
                state["paired"] = True
            elif "connect" in args:
                state["connected"] = True
                state["ready"] = True
            if "pair" in args:
                return "Pairing successful"
            return ""

        def fake_is_connected(_mac):
            return state["connected"]

        def fake_is_paired(_mac):
            return state["paired"]

        def fake_input_present(*_args, **_kwargs):
            return state["ready"]

        patches = [
            mock.patch.object(wiimote.bluetooth, "run", side_effect=fake_run),
            mock.patch.object(wiimote.bluetooth, "is_connected",
                              side_effect=fake_is_connected),
            mock.patch.object(wiimote.bluetooth, "is_paired",
                              side_effect=fake_is_paired),
            mock.patch.object(wiimote.inputdev, "wiimote_input_present",
                              side_effect=fake_input_present),
            mock.patch.object(wiimote.time, "sleep"),
        ]
        return state, calls, patches

    def test_connect_pairs_then_connects(self):
        _state, calls, patches = self._stateful()
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.assertTrue(wiimote.connect("00:17:AB:12:34:56", seconds=1))
        verbs = [args[1] if args[1] != "--agent" else "pair"
                 for args in calls if len(args) > 1]
        pair_args = [args for args in calls if "pair" in args]
        self.assertEqual(len(pair_args), 1)
        self.assertIn("--agent", pair_args[0])
        self.assertIn("NoInputNoOutput", pair_args[0])
        self.assertIn("trust", verbs)
        self.assertIn("connect", verbs)
        self.assertLess(verbs.index("pair"), verbs.index("connect"))

    def test_connect_already_paired_skips_pair(self):
        _state, calls, patches = self._stateful(paired=True)
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.assertTrue(wiimote.connect("00:17:AB:12:34:56", seconds=1))
        verbs = [args[1] for args in calls if len(args) > 1]
        self.assertNotIn("pair", verbs)
        self.assertIn("trust", verbs)
        self.assertIn("connect", verbs)

    def test_connect_already_ready_does_nothing(self):
        with mock.patch.object(wiimote.bluetooth, "is_connected",
                               return_value=True), \
                mock.patch.object(wiimote.inputdev,
                                  "wiimote_input_present",
                                  return_value=True), \
                mock.patch.object(wiimote.bluetooth, "run") as run:
            self.assertTrue(wiimote.connect("00:17:AB:12:34:56"))
        run.assert_not_called()

    def test_connect_cuts_unpaired_link_before_pair(self):
        # Enlace ACL abierto sin emparejar (p. ej. tras 1+2): BlueZ daria
        # InProgress al emparejar, asi que primero hay que desconectar.
        _state, calls, patches = self._stateful(paired=False, connected=True,
                                                ready=False)
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.assertTrue(wiimote.connect("00:17:AB:12:34:56", seconds=1))
        flat = [verb for args in calls for verb in args]
        self.assertIn("disconnect", flat)
        self.assertLess(flat.index("disconnect"), flat.index("pair"))

    def test_connect_timeout(self):
        with mock.patch.object(wiimote.bluetooth, "is_connected",
                               return_value=False), \
                mock.patch.object(wiimote.bluetooth, "is_paired",
                                  return_value=False), \
                mock.patch.object(wiimote.inputdev,
                                  "wiimote_input_present",
                                  return_value=False), \
                mock.patch.object(wiimote.bluetooth, "run",
                                  return_value=""), \
                mock.patch.object(wiimote.time, "sleep"), \
                mock.patch.object(wiimote.time, "monotonic",
                                  side_effect=[0.0, 0.0, 1.0]):
            self.assertFalse(wiimote.connect("00:17:AB:12:34:56",
                                             seconds=0.5))

    def test_pair_uses_autopair_and_no_input_agent(self):
        with mock.patch.object(wiimote.bluetooth, "is_paired",
                               return_value=False), \
                mock.patch.object(wiimote.bluetooth, "run",
                                  return_value="Pairing successful") as run:
            self.assertTrue(wiimote.pair("00:17:AB:12:34:56", seconds=5))
        args = run.call_args.args[0]
        self.assertIn("NoInputNoOutput", args)
        self.assertIn("pair", args)

    def test_pair_failure(self):
        with mock.patch.object(wiimote.bluetooth, "is_paired",
                               return_value=False), \
                mock.patch.object(wiimote.bluetooth, "run",
                                  return_value=""):
            self.assertFalse(wiimote.pair("00:17:AB:12:34:56", seconds=5))


if __name__ == "__main__":
    unittest.main()
