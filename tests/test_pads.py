import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psxconnect import pads

MAC = "DB:12:A7:9D:F8:1F"


class PadsRegistryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(pads, "PADS_FILE", base / "pads.json"),
            mock.patch.object(pads, "COMMANDS_DIR", base / "commands"),
            mock.patch.object(pads, "BATTERY_FILE", base / "battery.json"),
        ]
        for patch in self._patches:
            patch.start()

    def tearDown(self):
        for patch in self._patches:
            patch.stop()
        self._tmp.cleanup()

    def test_register_list_unregister(self):
        self.assertEqual(pads.list_pads(), {})
        pads.register(MAC, "/dev/input/event20")
        self.assertEqual(pads.list_pads(), {MAC: "/dev/input/event20"})
        pads.register("aa:bb:cc:dd:ee:ff", "/dev/input/event21")
        self.assertEqual(len(pads.list_pads()), 2)
        pads.unregister(MAC)
        self.assertEqual(list(pads.list_pads()),
                         ["AA:BB:CC:DD:EE:FF"])

    def test_commands(self):
        self.assertEqual(pads.take_command(MAC), "")
        pads.send_command(MAC, "rumble 180 180 1000")
        self.assertEqual(pads.take_command(MAC), "rumble 180 180 1000")
        self.assertEqual(pads.take_command(MAC), "")

    def test_corrupt_file_is_ignored(self):
        pads.PADS_FILE.write_text("no es json")
        self.assertEqual(pads.list_pads(), {})

    def test_broadcast_command(self):
        pads.register(MAC, "/dev/input/event20")
        pads.register("aa:bb:cc:dd:ee:ff", "/dev/input/event21")
        self.assertEqual(pads.broadcast_command("led preview 00FF00"), 2)
        self.assertEqual(pads.take_command(MAC), "led preview 00FF00")
        self.assertEqual(pads.take_command("AA:BB:CC:DD:EE:FF"),
                         "led preview 00FF00")

    def test_battery_roundtrip(self):
        self.assertIsNone(pads.get_battery(MAC))
        pads.set_battery(MAC, 55, "discharging")
        self.assertEqual(pads.get_battery(MAC), (55, "discharging"))
        pads.set_battery("aa:bb:cc:dd:ee:ff", 100, "full")
        self.assertEqual(pads.get_battery("AA:BB:CC:DD:EE:FF"), (100, "full"))


if __name__ == "__main__":
    unittest.main()
