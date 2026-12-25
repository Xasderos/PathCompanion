import unittest

from pathcompanion.db import open_database
from pathcompanion.settings import load_settings, save_setting


class SettingsTest(unittest.TestCase):
    def test_defaults_save_and_limits(self):
        db = open_database(":memory:")
        self.addCleanup(db.close)
        self.assertEqual(load_settings(db), {"auto_hide": 1, "hide_after": 15})
        save_setting(db, "hide_after", 30.0)
        save_setting(db, "auto_hide", False)
        self.assertEqual(load_settings(db), {"auto_hide": 0, "hide_after": 30})
        save_setting(db, "hide_after", 0)
        self.assertEqual(load_settings(db)["hide_after"], 3)
        with self.assertRaises(KeyError):
            save_setting(db, "otro", 1)
