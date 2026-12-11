import unittest
from unittest import mock

from psxconnect import pairing

MAC = "DB:12:A7:9D:F8:1F"


class AttemptOnceTests(unittest.TestCase):
    def test_usb_controller_skips_bluetooth_attempt(self):
        with mock.patch.object(pairing.bluetooth, "paired_controller_macs",
                               return_value=[MAC]), \
                mock.patch.object(pairing.inputdev, "ps4_input_present",
                                  side_effect=[True, False]), \
                mock.patch.object(pairing.bluetooth, "try_connect") as connect:
            self.assertTrue(pairing.attempt_once(allow_scan=False))
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
