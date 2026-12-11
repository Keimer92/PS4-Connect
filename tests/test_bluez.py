import unittest

from psxconnect import bluetooth
from psxconnect.bluez import BluezMonitor

MAC = "DB:12:A7:9D:F8:1F"


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.mon = BluezMonitor()

    def test_seed_device(self):
        self.mon._update("/org/bluez/hci0/dev_DB", {
            "Address": MAC, "Alias": "Wireless Controller",
            "Connected": True, "Paired": True,
            "Modalias": "usb:v054Cp09CCd0100"})
        entry = self.mon.snapshot()[MAC]
        self.assertTrue(entry["connected"])
        self.assertTrue(entry["paired"])
        self.assertEqual(entry["name"], "Wireless Controller")
        self.assertEqual(entry["modalias"], "usb:v054Cp09CCd0100")

    def test_properties_changed_without_address(self):
        self.mon._update("/p", {"Address": MAC, "Alias": "Wireless Controller"})
        self.mon._update("/p", {"Connected": True})
        self.assertTrue(self.mon.snapshot()[MAC]["connected"])

    def test_alias_preferred_over_name(self):
        self.mon._update("/p", {"Address": MAC, "Name": "Viejo",
                                "Alias": "Nuevo"})
        self.assertEqual(self.mon.snapshot()[MAC]["name"], "Nuevo")

    def test_name_used_when_no_alias(self):
        self.mon._update("/p", {"Address": MAC, "Name": "Wireless Controller"})
        self.assertEqual(self.mon.snapshot()[MAC]["name"],
                         "Wireless Controller")

    def test_removed_device_disappears(self):
        self.mon._update("/p", {"Address": MAC, "Alias": "Mando"})
        self.mon._on_removed("/p", ["org.bluez.Device1"])
        self.assertEqual(self.mon.snapshot(), {})

    def test_unknown_path_is_ignored(self):
        self.mon._update("/nope", {"Connected": True})
        self.assertEqual(self.mon.snapshot(), {})


class FakeMonitor:
    ready = True

    def __init__(self, devices):
        self._devices = devices

    def snapshot(self):
        return self._devices

    def stop(self):
        pass


class MonitorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._old = bluetooth._monitor

    def tearDown(self):
        bluetooth._monitor = self._old

    def test_connected_and_paired_from_cache(self):
        bluetooth._monitor = FakeMonitor({
            MAC: {"name": "Wireless Controller", "connected": True,
                  "paired": True},
            "F4:40:07:85:BE:88": {"name": "BT SPEAKER", "connected": True,
                                  "paired": True},
        })
        self.assertEqual([d.mac for d in bluetooth.connected_controllers()],
                         [MAC])
        self.assertEqual([d.mac for d in bluetooth.paired_controllers()],
                         [MAC])
        self.assertTrue(bluetooth.is_connected(MAC))
        self.assertTrue(bluetooth.is_paired(MAC))

    def test_unknown_device_falls_back_to_probe(self):
        bluetooth._monitor = FakeMonitor({})
        # La MAC no esta en la cache: se consulta bluetoothctl. En este
        # entorno no hay un dispositivo asi, de modo que es False.
        self.assertFalse(bluetooth.is_connected("AA:BB:CC:DD:EE:FF"))

    def test_non_sony_generic_controller_is_ignored(self):
        xbox = "AA:BB:CC:DD:EE:FF"
        bluetooth._monitor = FakeMonitor({
            xbox: {"name": "Wireless Controller", "connected": True,
                   "paired": True, "modalias": "usb:v045Ep0B13d0903"},
        })
        self.assertEqual(bluetooth.connected_controllers(), [])
        self.assertEqual(bluetooth.paired_controllers(), [])
        self.assertIsNone(bluetooth.find_controller())


if __name__ == "__main__":
    unittest.main()
