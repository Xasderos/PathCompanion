import unittest

from pathcompanion.db import open_database
from pathcompanion.settings import DEFAULTS, load_settings, save_setting


class SettingsTest(unittest.TestCase):
    def test_defaults_save_and_limits(self):
        db = open_database(":memory:")
        self.addCleanup(db.close)
        self.assertEqual(load_settings(db), DEFAULTS)
        save_setting(db, "hide_after", 30.0)
        save_setting(db, "auto_hide", False)
        self.assertEqual(load_settings(db), DEFAULTS | {"auto_hide": 0, "hide_after": 30})
        save_setting(db, "hide_after", 0)
        self.assertEqual(load_settings(db)["hide_after"], 3)
        save_setting(db, "horizontal", 9)
        self.assertEqual(load_settings(db)["horizontal"], 2)
        with self.assertRaises(KeyError):
            save_setting(db, "otro", 1)
