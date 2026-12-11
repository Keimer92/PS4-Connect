import unittest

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


if __name__ == "__main__":
    unittest.main()
