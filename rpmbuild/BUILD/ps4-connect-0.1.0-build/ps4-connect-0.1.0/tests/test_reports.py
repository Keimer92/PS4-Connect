import unittest

from ps4connect import hid


def full_report(lx=128, ly=128, rx=128, ry=128, l2=0, r2=0,
                b0=0x08, b1=0, b2=0x08):
    raw = bytearray([0xA1, 0x11, 0xC0, 0x00, lx, ly, rx, ry,
                     b0, b1, b2, l2, r2])
    raw.extend(b"\x00" * (79 - len(raw)))
    return bytes(raw)


class ParseReportTests(unittest.TestCase):
    def test_full_report(self):
        report = hid.parse_report(full_report(lx=10, ly=20, rx=30, ry=40,
                                              l2=50, r2=60, b0=0x2F,
                                              b1=0x13, b2=0x01))
        self.assertIsNotNone(report)
        self.assertEqual((report.left_x, report.left_y), (10, 20))
        self.assertEqual((report.right_x, report.right_y), (30, 40))
        self.assertEqual((report.left_trigger, report.right_trigger), (50, 60))
        self.assertEqual(report.buttons0, 0x2F)
        self.assertEqual(report.buttons1, 0x13)
        self.assertEqual(report.buttons2, 0x01)

    def test_dpad_values(self):
        expected = {0: (0, -1), 1: (1, -1), 2: (1, 0), 3: (1, 1),
                    4: (0, 1), 5: (-1, 1), 6: (-1, 0), 7: (-1, -1),
                    8: (0, 0)}
        for value, direction in expected.items():
            report = hid.parse_report(full_report(b0=value))
            self.assertEqual(report.dpad, direction, value)

    def test_unknown_dpad_is_centered(self):
        self.assertEqual(hid.parse_report(full_report(b0=0x0F)).dpad, (0, 0))

    def test_minimal_report(self):
        # a1 01 x y rx ry b0 b1 b2 z rz
        raw = bytes([0xA1, 0x01, 11, 22, 33, 44, 0x20, 0x02, 0x01, 55, 66])
        report = hid.parse_report(raw)
        self.assertIsNotNone(report)
        self.assertEqual((report.left_x, report.left_y), (11, 22))
        self.assertEqual((report.right_x, report.right_y), (33, 44))
        self.assertEqual((report.left_trigger, report.right_trigger), (55, 66))
        self.assertEqual(report.buttons0, 0x20)
        self.assertEqual(report.buttons1, 0x02)
        self.assertEqual(report.buttons2, 0x01)

    def test_ignores_non_input_reports(self):
        self.assertIsNone(hid.parse_report(b"\x00" * 20))
        self.assertIsNone(hid.parse_report(bytes([0xA1, 0x11])))
        self.assertIsNone(hid.parse_report(bytes([0xA1, 0x99] + [0] * 20)))


class LedReportTests(unittest.TestCase):
    def test_structure(self):
        report = hid.build_led_report((0, 0, 255))
        self.assertEqual(len(report), hid.LED_REPORT_SIZE)
        self.assertEqual(report[0], 0x11)
        self.assertEqual(report[1], 0xC4)
        self.assertEqual(report[3], 0x03)
        self.assertEqual(report[8:11], bytes([0, 0, 255]))

    def test_crc_known_value(self):
        # CRC32 con semilla 0xA2 del informe azul, little endian.
        report = hid.build_led_report((0, 0, 255))
        self.assertEqual(report[-4:], bytes.fromhex("5ef2ae1a"))

    def test_crc_changes_with_color(self):
        red = hid.build_led_report((255, 0, 0))
        blue = hid.build_led_report((0, 0, 255))
        self.assertNotEqual(red[-4:], blue[-4:])


if __name__ == "__main__":
    unittest.main()
