import tempfile
import unittest
from pathlib import Path

from psxconnect import inputdev

MAC = "DB:12:A7:9D:F8:1F"


def make_input(root: Path, name: str, uniq: str = "") -> Path:
    dev = root / f"input{len(list(root.glob('input*')))}"
    dev.mkdir(parents=True)
    (dev / "name").write_text(name + "\n")
    if uniq:
        (dev / "uniq").write_text(uniq + "\n")
    return dev


class InputPresenceTests(unittest.TestCase):
    def test_kernel_controller_by_uniq(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_input(root, "Wireless Controller", MAC)
            self.assertTrue(inputdev.ps4_input_present(MAC, root))
            self.assertTrue(inputdev.ps4_input_present("", root))
            self.assertFalse(inputdev.ps4_input_present("AA:BB:CC:DD:EE:FF", root))

    def test_virtual_bridge_pad(self):
        with tempfile.TemporaryDirectory() as tmp:
            # El pad virtual cuelga de .../virtual/input/...
            root = Path(tmp) / "virtual" / "input"
            root.mkdir(parents=True)
            make_input(root, "Microsoft X-Box 360 pad")
            self.assertTrue(inputdev.ps4_input_present(MAC, root))

    def test_real_xbox_pad_is_not_the_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "devices" / "usb"
            root.mkdir(parents=True)
            make_input(root, "Microsoft X-Box 360 pad")
            self.assertFalse(inputdev.ps4_input_present(MAC, root))

    def test_kernel_xbox_pad_with_mac_is_operational(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bluetooth" / "hci0"
            root.mkdir(parents=True)
            make_input(root, "Microsoft X-Box 360 pad", MAC)
            # Aunque el nombre no sea de PS4, el kernel ya creo su entrada:
            # el puente no debe abrir los canales HID.
            self.assertTrue(inputdev.ps4_input_present(
                MAC, root, bluetooth_only=True))

    def test_usb_xbox_pad_with_mac_ignored_for_bluetooth(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "usb1"
            root.mkdir(parents=True)
            make_input(root, "Microsoft X-Box 360 pad", MAC)
            self.assertFalse(inputdev.ps4_input_present(
                MAC, root, bluetooth_only=True))

    def test_usb_controller_ignored_when_bluetooth_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "usb1"
            root.mkdir(parents=True)
            make_input(root, "Wireless Controller", MAC)
            self.assertTrue(inputdev.ps4_input_present(MAC, root))
            self.assertFalse(inputdev.ps4_input_present(
                MAC, root, bluetooth_only=True))

    def test_bluetooth_controller_kept_when_bluetooth_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bluetooth"
            root.mkdir(parents=True)
            make_input(root, "Wireless Controller", MAC)
            self.assertTrue(inputdev.ps4_input_present(
                MAC, root, bluetooth_only=True))

    def test_nothing_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(inputdev.ps4_input_present(MAC, Path(tmp)))


if __name__ == "__main__":
    unittest.main()
