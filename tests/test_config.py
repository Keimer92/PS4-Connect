import tempfile
import unittest
from pathlib import Path

from psxconnect import config


class LedTests(unittest.TestCase):
    def test_parse_ignores_case_and_spaces(self):
        cfg = config.parse("[General]\n  LED = 00ff00\n")
        self.assertEqual(cfg.led, "00ff00")

    def test_parse_defaults_to_auto(self):
        self.assertEqual(config.parse("").led, "auto")

    def test_normalize_accepts_hash_and_upper(self):
        self.assertEqual(config.normalize_led("#a1b2c3"), "A1B2C3")
        self.assertEqual(config.normalize_led("auto"), "auto")

    def test_normalize_rejects_invalid(self):
        for value in ("", "12345", "GGGGGG", "rojo"):
            with self.assertRaises(ValueError):
                config.normalize_led(value)

    def test_rgb(self):
        self.assertEqual(config.Config("0000FF").rgb(), (0, 0, 255))
        self.assertIsNone(config.Config("auto").rgb())
        self.assertIsNone(config.Config("malo").rgb())

    def test_set_led_preserves_other_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config"
            path.write_text("otra = 1\nled = FF0000\nfinal = 2\n")
            self.assertEqual(config.set_led("00ff00", path), "00FF00")
            text = path.read_text()
            self.assertIn("otra = 1", text)
            self.assertIn("final = 2", text)
            self.assertIn("led = 00FF00", text)
            self.assertEqual(text.count("led ="), 1)

    def test_lang_parse_and_set(self):
        cfg = config.parse("led = auto\nLANG = EN\n")
        self.assertEqual(cfg.lang, "en")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config"
            self.assertEqual(config.set_lang("es", path), "es")
            self.assertEqual(config.load(path).lang, "es")
            with self.assertRaises(ValueError):
                config.set_lang("fr", path)

    def test_set_led_appends_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "config"
            config.set_led("auto", path)
            self.assertEqual(config.load(path).led, "auto")


if __name__ == "__main__":
    unittest.main()
