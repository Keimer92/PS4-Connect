import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psxconnect import paths, service


class UserspaceHidTests(unittest.TestCase):
    def _conf(self, text):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        tmp.write(text)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)

    def test_false_is_ok(self):
        self.assertTrue(service.userspacehid_ok(self._conf(
            "[General]\nUserspaceHID=false\n")))

    def test_true_is_not_ok(self):
        self.assertFalse(service.userspacehid_ok(self._conf(
            "[General]\nUserspaceHID=true\n")))

    def test_missing_file(self):
        self.assertFalse(service.userspacehid_ok(Path("/no/existe.conf")))

    def test_missing_key(self):
        self.assertFalse(service.userspacehid_ok(self._conf("[General]\n")))


class XpadPreloadTests(unittest.TestCase):
    def test_requires_modules_load_and_dracut(self):
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp) / "mods.conf"
            dracut = Path(tmp) / "dracut.conf"
            mods.write_text("uinput\nxpad\n")
            self.assertFalse(service.xpad_preload_ok(mods, dracut))
            dracut.write_text(
                'force_drivers+=" xpad "\n'
                'install_items+=" /etc/modules-load.d/psx-connect.conf "\n')
            self.assertTrue(service.xpad_preload_ok(mods, dracut))

    def test_commented_xpad_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp) / "mods.conf"
            dracut = Path(tmp) / "dracut.conf"
            mods.write_text("uinput\n# xpad\n")
            dracut.write_text('force_drivers+=" xpad "\n')
            self.assertFalse(service.xpad_preload_ok(mods, dracut))


class UnitTests(unittest.TestCase):
    def test_unit_content(self):
        content = service.unit_content()
        self.assertIn("[Unit]", content)
        self.assertIn("ExecStart=", content)
        self.assertIn("daemon", content)
        self.assertIn("WantedBy=default.target", content)
        self.assertIn("Restart=always", content)

    def test_desktop_content(self):
        content = service.desktop_content()
        self.assertIn("[Desktop Entry]", content)
        self.assertIn("Exec=", content)
        self.assertIn("gui", content)
        self.assertIn("Icon=", content)
        self.assertIn("Terminal=false", content)

    def test_autostart_content(self):
        content = service.autostart_content()
        self.assertIn("[Desktop Entry]", content)
        self.assertIn("gui", content)
        self.assertIn("--tray", content)
        self.assertIn("Terminal=false", content)
        self.assertIn("X-GNOME-Autostart-enabled=true", content)


class MigrateTests(unittest.TestCase):
    def test_copies_legacy_config_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            legacy = base / "config" / paths.LEGACY_APP_ID / "config"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("led = 00FF00\n")
            new_file = base / "config" / paths.APP_DIR_NAME / "config"
            with mock.patch.object(paths, "CONFIG_HOME", base / "config"), \
                 mock.patch.object(paths, "CONFIG_FILE", new_file), \
                 mock.patch.object(paths, "CONFIG_DIR", new_file.parent):
                self.assertTrue(service.migrate_legacy_config())
                self.assertEqual(new_file.read_text(), "led = 00FF00\n")
                self.assertFalse(service.migrate_legacy_config())

    def test_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            legacy = base / "config" / paths.LEGACY_APP_ID / "config"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("led = FF0000\n")
            new_file = base / "config" / paths.APP_DIR_NAME / "config"
            new_file.parent.mkdir(parents=True)
            new_file.write_text("led = 0000FF\n")
            with mock.patch.object(paths, "CONFIG_HOME", base / "config"), \
                 mock.patch.object(paths, "CONFIG_FILE", new_file), \
                 mock.patch.object(paths, "CONFIG_DIR", new_file.parent):
                self.assertFalse(service.migrate_legacy_config())
                self.assertEqual(new_file.read_text(), "led = 0000FF\n")

    def test_migrates_identifier_config_and_state_to_app_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_config = base / "config" / paths.APP_ID / "config"
            old_config.parent.mkdir(parents=True)
            old_config.write_text("led = 00FF00\n")
            old_state = base / "state" / paths.APP_ID
            old_state.mkdir(parents=True)
            (old_state / "pads.json").write_text("[]")
            new_file = base / "config" / paths.APP_DIR_NAME / "config"
            new_state = base / "state" / paths.APP_DIR_NAME
            with mock.patch.object(paths, "CONFIG_HOME", base / "config"), \
                 mock.patch.object(paths, "STATE_HOME", base / "state"), \
                 mock.patch.object(paths, "PREVIOUS_CONFIG_DIR",
                                   base / "config" / paths.PREVIOUS_APP_ID), \
                 mock.patch.object(paths, "PREVIOUS_STATE_DIR",
                                   base / "state" / paths.PREVIOUS_APP_ID), \
                 mock.patch.object(paths, "CONFIG_FILE", new_file), \
                 mock.patch.object(paths, "CONFIG_DIR", new_file.parent), \
                 mock.patch.object(paths, "STATE_DIR", new_state):
                self.assertTrue(service.migrate_previous_app())
                self.assertEqual(new_file.read_text(), "led = 00FF00\n")
                self.assertTrue(service.migrate_previous_state())
                self.assertTrue((new_state / "pads.json").exists())
                self.assertFalse(old_state.exists())

    def test_packaged_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            unit = Path(tmp) / "psx-connect.service"
            with mock.patch.object(paths, "SYSTEM_UNIT_FILE", unit):
                self.assertFalse(service.packaged())
                unit.write_text("[Unit]\n")
                self.assertTrue(service.packaged())


if __name__ == "__main__":
    unittest.main()
