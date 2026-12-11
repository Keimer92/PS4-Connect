import unittest

from ps4connect import bluetooth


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

    def test_parse_empty(self):
        self.assertEqual(bluetooth.parse_devices(""), [])


if __name__ == "__main__":
    unittest.main()
