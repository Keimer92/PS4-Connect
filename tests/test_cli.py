import unittest

from psxconnect import cli


class GuiParserTests(unittest.TestCase):
    def test_gui_defaults_to_visible(self):
        args = cli.build_parser().parse_args(["gui"])
        self.assertFalse(args.tray)

    def test_gui_tray_flag(self):
        parser = cli.build_parser()
        self.assertTrue(parser.parse_args(["gui", "--tray"]).tray)
        self.assertTrue(parser.parse_args(["gui", "--minimized"]).tray)


if __name__ == "__main__":
    unittest.main()
