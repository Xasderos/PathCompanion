import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pathcompanion.shortcuts import LAUNCHER, ShortcutError, Shortcuts, parse_kdl

BINDS = r'''binds {
    // Mod+I { spawn "comentado"; }
    /* Mod+J { spawn "x"; } /* anidado */ */
    /-Mod+K { spawn "x"; }
    Mod+Q { close-window; }
    Mod+CTRL+UP   cooldown-ms=150 { move-window-up; }
    Mod+Return hotkey-overlay-title="Terminal: \"kitty\"" { spawn "kitty"; }
    Win+Z { spawn-sh r#"echo "}" "#; }
}'''


class ShortcutsTest(unittest.TestCase):
    def test_development_copy_does_not_touch_the_user_shortcuts(self):
        with mock.patch.dict("os.environ", NIRI_CONFIG=str(self.config)), mock.patch("pathcompanion.shortcuts.IS_WORKTREE", True):
            with self.assertRaisesRegex(ShortcutError, "development copy"):
                self.save({"inspect": "Mod+X"})
        self.assertFalse((self.dir / "cfg/pathcompanion.kdl").exists())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.config = self.dir / "config.kdl"
        (self.dir / "cfg").mkdir()
        (self.dir / "cfg/keys.kdl").write_text(BINDS)
        self.original = 'include "./cfg/keys.kdl"\ninclude optional=true "nada.kdl"\ninput { keyboard { xkb { layout "es"; }; }; }\n'
        self.config.write_text(self.original)

    def load(self):
        return Shortcuts(self.config)

    def save(self, changes, check=lambda: ""):
        self.load().save(changes, check)

    def test_parser(self):
        binds = parse_kdl(BINDS)[0].children
        self.assertEqual([b.name for b in binds], ["Mod+Q", "Mod+CTRL+UP", "Mod+Return", "Win+Z"])
        self.assertEqual(binds[2].props["hotkey-overlay-title"], 'Terminal: "kitty"')
        self.assertEqual(binds[3].children[0].args, ['echo "}" '])
        for bad in ("a {", "}", "/* x", '"sin cerrar'):
            with self.subTest(bad), self.assertRaises(ShortcutError):
                parse_kdl(bad)

    def test_conflicts(self):
        state = self.load()
        for combo in ("Mod+Q", "Super+Q", "Ctrl+Mod+Up", "Mod+Z", "Mod+Return", "Ctrl+C", "Ctrl+Alt+C", "X", "Shift+X", "Mod+;"):
            with self.subTest(combo):
                self.assertTrue(state.problem(combo, "inspect"))
        for combo in ("Mod+X", "Mod+I", "Mod+J", "Mod+K", "F5", "Ctrl+Alt+X", "Mod+C"):
            with self.subTest(combo):
                self.assertEqual(state.problem(combo, "inspect"), "")

    def test_mod_key_changes_conflicts(self):
        self.config.write_text(self.original + 'input { mod-key "Alt"; }\n')
        state = self.load()
        self.assertTrue(state.problem("Alt+Q", "inspect"))
        self.assertEqual(state.problem("Super+Q", "inspect"), "")

    def test_save_edit_and_clear(self):
        self.save({"inspect": "Mod+X", "equip": "Mod+Shift+X"})
        state = self.load()
        self.assertEqual([b.combo for b in state.for_action("equip")], ["Mod+Shift+X"])
        self.assertFalse(state.for_action("inspect")[0].repeats)
        self.assertEqual(state.problem("Mod+X", "inspect"), "")
        self.assertIn("Inspect", state.problem("Mod+X", "equip"))
        self.save({"inspect": "Mod+F5"})
        self.save({"equip": None})
        state = self.load()
        self.assertEqual([(b.action, b.combo) for b in state.binds if b.action], [("inspect", "Mod+F5")])
        self.assertEqual(self.config.read_text().count("pathcompanion.kdl"), 1)
        self.assertEqual((self.dir / "config.kdl.antes-de-pathcompanion").read_text(), self.original)
        self.assertEqual((self.dir / "cfg/keys.kdl").read_text(), BINDS)

    def test_rolls_back_when_niri_rejects(self):
        with self.assertRaises(ShortcutError):
            self.save({"inspect": "Mod+X"}, lambda: "error")
        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse((self.dir / "cfg/pathcompanion.kdl").exists())
        self.save({"inspect": "Mod+X"})
        with self.assertRaises(ShortcutError):
            self.save({"inspect": "Mod+F6"}, lambda: "error")
        self.assertEqual(self.load().for_action("inspect")[0].combo, "Mod+X")

    def test_reads_binds_written_by_hand(self):
        (self.dir / "cfg/keys.kdl").write_text(f'binds {{ Mod+F9 {{ spawn "{LAUNCHER}" "inspect"; }}; Mod+F10 {{ spawn-sh "{LAUNCHER}"; }}; }}')
        state = self.load()
        bind = state.for_action("inspect")[0]
        self.assertTrue(bind.repeats)
        self.assertFalse(state.is_own(bind))
        self.assertEqual(state.for_action("open")[0].combo, "Mod+F10")

    def test_follows_symlinked_config(self):
        real = self.dir / "real.kdl"
        self.config.rename(real)
        self.config.symlink_to(real)
        self.save({"open": "Mod+I"})
        self.assertTrue(self.config.is_symlink())
        self.assertIn("pathcompanion.kdl", real.read_text())
