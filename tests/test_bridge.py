import unittest

from psxconnect import bridge


class RgbParseTests(unittest.TestCase):
    def test_plain_hex(self):
        self.assertEqual(bridge._parse_rgb("00FF00"), (0, 255, 0))

    def test_hash_and_lowercase(self):
        self.assertEqual(bridge._parse_rgb("#123abc"), (0x12, 0x3A, 0xBC))

    def test_invalid(self):
        self.assertIsNone(bridge._parse_rgb("auto"))
        self.assertIsNone(bridge._parse_rgb("12345"))
        self.assertIsNone(bridge._parse_rgb("GGGGGG"))


if __name__ == "__main__":
    unittest.main()
