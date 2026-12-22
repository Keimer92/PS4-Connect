import unittest
from unittest import mock

from psxconnect import pairing

MAC = "DB:12:A7:9D:F8:1F"
WII = "00:17:AB:12:34:56"


class AttemptOnceTests(unittest.TestCase):
    def test_usb_controller_skips_bluetooth_attempt(self):
        with mock.patch.object(pairing.bluetooth, "paired_controller_macs",
                               return_value=[MAC]), \
                mock.patch.object(pairing.inputdev, "ps4_input_present",
                                  side_effect=[True, False]), \
                mock.patch.object(pairing.bluetooth, "try_connect") as connect:
            self.assertTrue(pairing.attempt_once(allow_scan=False))
            connect.assert_not_called()

    def test_wiimote_in_scan_connects_without_pair(self):
        devices = [pairing.bluetooth.Device(WII, "Nintendo RVL-CNT-01")]
        with mock.patch.object(pairing.bluetooth, "paired_controller_macs",
                               return_value=[]), \
                mock.patch.object(pairing.bluetooth,
                                  "connected_controller_mac",
                                  return_value=None), \
                mock.patch.object(pairing.bluetooth, "scan_devices",
                                  return_value=devices), \
                mock.patch.object(pairing.wiimote, "connect",
                                  return_value=True) as connect, \
                mock.patch.object(pairing, "commit_pairing") as commit:
            self.assertTrue(pairing.attempt_once())
        connect.assert_called_once_with(WII)
        commit.assert_not_called()

    def test_attempt_wiimotes(self):
        devices = [pairing.bluetooth.Device(WII, "Nintendo RVL-CNT-01")]
        with mock.patch.object(pairing.bluetooth, "scan_wiimotes",
                               return_value=devices), \
                mock.patch.object(pairing.wiimote, "connect",
                                  return_value=True) as connect:
            self.assertTrue(pairing.attempt_wiimotes(1))
        connect.assert_called_once_with(WII)


if __name__ == "__main__":
    unittest.main()
