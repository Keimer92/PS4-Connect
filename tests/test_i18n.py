import os
import unittest
from unittest import mock

from ps4connect import i18n


class TranslationTests(unittest.TestCase):
    def tearDown(self):
        i18n.LANG = "es"

    def test_known_key(self):
        i18n.LANG = "es"
        self.assertEqual(i18n.tr("actions_title"), "Acciones")
        i18n.LANG = "en"
        self.assertEqual(i18n.tr("actions_title"), "Actions")

    def test_format(self):
        i18n.LANG = "es"
        self.assertIn("DB:12", i18n.tr("status_connected", mac="DB:12"))

    def test_fallback_to_spanish(self):
        i18n.LANG = "en"
        self.assertEqual(i18n.tr("app_subtitle"),
                         i18n.STRINGS["en"]["app_subtitle"])
        self.assertEqual(i18n.tr("clave_inexistente"), "clave_inexistente")

    def test_detect_from_env(self):
        with mock.patch.dict(os.environ,
                             {"LC_ALL": "", "LC_MESSAGES": "",
                              "LANG": "en_US.UTF-8"}):
            self.assertEqual(i18n.detect_from_env(), "en")
        with mock.patch.dict(os.environ,
                             {"LC_ALL": "", "LC_MESSAGES": "",
                              "LANG": "es_MX.UTF-8"}):
            self.assertEqual(i18n.detect_from_env(), "es")

    def test_init_and_set_language(self):
        with mock.patch("ps4connect.config.set_lang") as set_lang:
            self.assertEqual(i18n.init("en"), "en")
            self.assertEqual(i18n.tr("actions_title"), "Actions")
            i18n.set_language("es")
            set_lang.assert_called_once_with("es")
            self.assertEqual(i18n.tr("actions_title"), "Acciones")

    def test_invalid_language_falls_back(self):
        self.assertEqual(i18n.init("fr"), "es")


if __name__ == "__main__":
    unittest.main()
