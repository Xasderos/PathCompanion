import tempfile
import unittest
from pathlib import Path

from gi.repository import GLib

from pathcompanion.autostart import enabled, set_enabled


class AutostartTest(unittest.TestCase):
    def test_can_be_turned_on_and_off(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "autostart" / "app.desktop"
            root = Path('/home/a b/100% "x" $y \\z')
            self.assertFalse(enabled(file))
            set_enabled(True, file, root)
            self.assertTrue(enabled(file))
            entry = GLib.KeyFile()
            entry.load_from_file(str(file), GLib.KeyFileFlags.NONE)
            line = entry.get_string("Desktop Entry", "Exec").replace("%%", "%")
            self.assertEqual(GLib.shell_parse_argv(line)[1], [str(root / "pathcompanion"), "start"])
            set_enabled(False, file)
            set_enabled(False, file)
            self.assertEqual((enabled(file), list(file.parent.iterdir())), (False, []))
