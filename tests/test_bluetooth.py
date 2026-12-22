import unittest
from unittest import mock

from psxconnect import bluetooth


class DeviceParsingTests(unittest.TestCase):
    def test_parse_devices(self):
        output = (
            "Device DB:12:A7:9D:F8:1F Wireless Controller\n"
            "Device F4:40:07:85:BE:88 BT SPEAKER\n"
            "no es una linea de dispositivo\n"
        )
        devices = bluetooth.parse_devices(output)
        self.assertEqual([d.mac for d in devices],
                         ["DB:12:A7:9D:F8:1F", "F4:40:07:85:BE:88"])
        self.assertEqual(devices[0].name, "Wireless Controller")

    def test_controller_filter(self):
        self.assertTrue(bluetooth.is_controller_name("Wireless Controller"))
        self.assertTrue(bluetooth.is_controller_name("DualShock 4"))
        self.assertTrue(bluetooth.is_controller_name("Sony Interactive"))
        self.assertFalse(bluetooth.is_controller_name("Xbox Wireless Controller"))
        self.assertFalse(bluetooth.is_controller_name("BT SPEAKER"))

    def test_ps4_device_gate(self):
        sony = "usb:v054Cp09CCd0100"
        xbox = "usb:v045Ep0B13d0903"
        self.assertTrue(bluetooth.is_ps4_device("Wireless Controller", sony))
        self.assertFalse(bluetooth.is_ps4_device("Wireless Controller", xbox))
        # Los clones que se anuncian como DualShock se aceptan por nombre.
        self.assertTrue(bluetooth.is_ps4_device("DualShock 4", xbox))
        # Sin modalias se mantiene el comportamiento anterior.
        self.assertTrue(bluetooth.is_ps4_device("Wireless Controller"))
        self.assertFalse(bluetooth.is_ps4_device("Xbox Wireless Controller",
                                                 sony))
        self.assertFalse(bluetooth.is_ps4_device("Xbox Wireless Controller",
                                                 xbox))

    def test_parse_empty(self):
        self.assertEqual(bluetooth.parse_devices(""), [])

    def test_wiimote_names(self):
        self.assertTrue(bluetooth.is_wiimote_name("Nintendo RVL-CNT-01"))
        self.assertTrue(bluetooth.is_wiimote_name("Nintendo RVL-CNT-01-TR"))
        self.assertTrue(bluetooth.is_wiimote_name("Nintendo RVL-CNT-01-UC"))
        self.assertTrue(bluetooth.is_wiimote_name("Nintendo RVL-WBC-01"))
        self.assertFalse(bluetooth.is_wiimote_name("Wireless Controller"))
        self.assertFalse(bluetooth.is_wiimote_name("BT SPEAKER"))
        # Un Wiimote nunca debe tratarse como mando PS4.
        self.assertFalse(bluetooth.is_controller_name("Nintendo RVL-CNT-01"))
        self.assertFalse(bluetooth.is_ps4_device("Nintendo RVL-CNT-01"))
        self.assertTrue(bluetooth.is_wiimote_device(
            "Nintendo RVL-CNT-01", "usb:v057Ep0330d0000"))

    def test_wiimote_clone_by_modalias(self):
        self.assertTrue(bluetooth.is_wiimote_device(
            "Wireless Controller", "usb:v057Ep0306d0000"))
        self.assertFalse(bluetooth.is_wiimote_device(
            "Wireless Controller", "usb:v054Cp09CCd0100"))
        self.assertFalse(bluetooth.is_ps4_device(
            "Wireless Controller", "usb:v057Ep0306d0000"))

    def test_scan_devices_ignores_changed_lines(self):
        output = (
            "[NEW] Device 00:17:AB:12:34:56 Nintendo RVL-CNT-01\n"
            "[CHG] Device 00:17:AB:12:34:56 RSSI: 0xffffffc0 (-64)\n"
            "[DEL] Device 00:17:AB:12:34:56 Nintendo RVL-CNT-01\n"
            "[NEW] Device F4:40:07:85:BE:88 BT SPEAKER\n"
        )
        with mock.patch.object(bluetooth, "run", return_value=output):
            devices = bluetooth.scan_devices(1)
        self.assertEqual([(d.mac, d.name) for d in devices], [
            ("00:17:AB:12:34:56", "Nintendo RVL-CNT-01"),
            ("F4:40:07:85:BE:88", "BT SPEAKER"),
        ])

    def test_scan_controllers_and_wiimotes_filter(self):
        output = (
            "[NEW] Device 00:17:AB:12:34:56 Nintendo RVL-CNT-01\n"
            "[NEW] Device DB:12:A7:9D:F8:1F Wireless Controller\n"
        )
        with mock.patch.object(bluetooth, "run", return_value=output) as run:
            self.assertEqual(bluetooth.scan_controllers(1),
                             ["DB:12:A7:9D:F8:1F"])
            wiimotes = bluetooth.scan_wiimotes(1)
        self.assertEqual([d.mac for d in wiimotes], ["00:17:AB:12:34:56"])
        # El escaneo de Wiimotes pide BR/EDR (no usan Bluetooth LE).
        args = run.call_args_list[-1].args[0]
        self.assertEqual(args[-2:], ["scan", "bredr"])


if __name__ == "__main__":
    unittest.main()
