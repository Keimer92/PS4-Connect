import tempfile
import unittest
from pathlib import Path

from psxconnect import xbox


def make_input(root: Path, name: str) -> Path:
    dev = root / f"input{len(list(root.glob('input*')))}"
    dev.mkdir(parents=True)
    (dev / "name").write_text(name + "\n")
    return dev


def make_event(dev: Path, number: int = 0) -> Path:
    event = dev / f"event{number}"
    event.mkdir()
    return event


class XboxNameTests(unittest.TestCase):
    def test_names(self):
        self.assertTrue(xbox.is_xbox_name("Microsoft X-Box 360 pad"))
        self.assertTrue(xbox.is_xbox_name("Xbox Wireless Controller"))
        self.assertFalse(xbox.is_xbox_name("Wireless Controller"))
        self.assertFalse(xbox.is_xbox_name("Sony PS3 Controller"))

    def test_usb_ids(self):
        self.assertTrue(xbox.is_xbox_usb("045e", "028e"))
        self.assertTrue(xbox.is_xbox_usb("045e", "0b13"))
        self.assertFalse(xbox.is_xbox_usb("054c", "09cc"))
        # El nombre manda aunque el VID:PID no este en la lista.
        self.assertTrue(xbox.is_xbox_usb("1234", "5678",
                                         "Xbox Wireless Controller"))


class XboxDetectTests(unittest.TestCase):
    def test_detect_from_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_input(root, "Microsoft X-Box 360 pad")
            make_input(root, "Wireless Controller")
            devices = xbox.detect(root)
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].name, "Microsoft X-Box 360 pad")
            # En un arbol sysfs temporal no hay idVendor/idProduct.
            self.assertEqual(devices[0].ident, "bluetooth")

    def test_detect_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(xbox.detect(Path(tmp)), [])

    def test_event_devices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pad = make_input(root, "Microsoft X-Box 360 pad")
            make_event(pad, 9)
            make_input(root, "Wireless Controller")
            devices = xbox.event_devices(root)
            self.assertEqual([d.path for d in devices], ["/dev/input/event9"])
            self.assertEqual(devices[0].name, "Microsoft X-Box 360 pad")

    def test_event_devices_skips_virtual(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "virtual" / "input"
            root.mkdir(parents=True)
            pad = make_input(root, "Microsoft X-Box 360 pad")
            make_event(pad, 3)
            self.assertEqual(xbox.event_devices(root), [])

    def test_preload_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "psx-connect.conf"
            dracut = Path(tmp) / "dracut.conf"
            conf.write_text("uinput\n# xpad\n")
            dracut.write_text('force_drivers+=" xpad "\n')
            self.assertFalse(xbox.preload_configured((conf,), (dracut,)))
            conf.write_text("uinput\nxpad\n")
            self.assertTrue(xbox.preload_configured((conf,), (dracut,)))
            dracut.write_text('force_drivers+=" uinput "\n')
            self.assertFalse(xbox.preload_configured((conf,), (dracut,)))
            dracut.write_text(
                'force_drivers+=" uinput xpad "\n')
            self.assertTrue(xbox.preload_configured((conf,), (dracut,)))

    def test_xpad_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "xpad"
            original = xbox.XPAD_MODULE
            xbox.XPAD_MODULE = module
            try:
                self.assertFalse(xbox.xpad_loaded())
                module.mkdir()
                self.assertTrue(xbox.xpad_loaded())
            finally:
                xbox.XPAD_MODULE = original

    def test_status_items(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_input(root, "Xbox Wireless Controller")
            items = dict((label, value) for label, value, _ in
                         xbox.status_items())
            self.assertIn("Soporte Xbox", items)
            self.assertIn("Precarga al arrancar", items)
            self.assertIn("Mandos Xbox", items)


class SilentPadTests(unittest.TestCase):
    def make_usb_pad(self, tmp: str, urb: int = 22):
        usb = Path(tmp) / "4-1.3.3"
        usb.mkdir()
        (usb / "idVendor").write_text("045e\n")
        (usb / "idProduct").write_text("028e\n")
        (usb / "urbnum").write_text(f"{urb}\n")
        device = xbox.XboxDevice(
            name="Microsoft X-Box 360 pad", vendor="045e", product="028e",
            bus="usb", path="/dev/input/event9", usb_path=str(usb))
        return device, usb / "urbnum"

    def test_usb_path_from_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "4-1.3.3"
            root.mkdir()
            (root / "idVendor").write_text("045e\n")
            (root / "idProduct").write_text("028e\n")
            pad = root / "input40"
            pad.mkdir()
            (pad / "name").write_text("Microsoft X-Box 360 pad\n")
            (pad / "event9").mkdir()
            devices = xbox.event_devices(root)
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].usb_path, str(root.resolve()))

    def test_silent_when_urbnum_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            device, _urb = self.make_usb_pad(tmp)

            class Handle:
                def close(self):
                    pass

            found = xbox.silent_pads([device], sample_seconds=0,
                                     opener=lambda _path: Handle())
            self.assertEqual(found, [device])

    def test_not_silent_when_urbnum_grows(self):
        with tempfile.TemporaryDirectory() as tmp:
            device, urb = self.make_usb_pad(tmp)

            class Handle:
                def close(self):
                    pass

            def opener(_path):
                urb.write_text(f"{int(urb.read_text()) + 10}\n")
                return Handle()

            self.assertEqual(
                xbox.silent_pads([device], sample_seconds=0, opener=opener),
                [])

    def test_silent_skips_non_usb_and_missing_urbnum(self):
        bt = xbox.XboxDevice(name="Xbox Wireless Controller", bus="bluetooth",
                             path="/dev/input/event3")
        with tempfile.TemporaryDirectory() as tmp:
            usb = Path(tmp) / "pad"
            usb.mkdir()
            no_urb = xbox.XboxDevice(name="Xbox pad", vendor="045e",
                                     product="028e", bus="usb",
                                     path="/dev/input/event4",
                                     usb_path=str(usb))
            self.assertEqual(
                xbox.silent_pads([bt, no_urb], sample_seconds=0,
                                 opener=lambda _path: object()), [])


if __name__ == "__main__":
    unittest.main()
