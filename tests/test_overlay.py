import ast
import unittest
import unittest.mock
from types import SimpleNamespace

from pathcompanion.db import ROOT, open_database
from pathcompanion.overlay import Companion
from pathcompanion.settings import save_setting
from test_item import BOW, RING


class FakeCompanion(Companion):
    """Sin ventanas: apunta lo que se enseñaría."""

    def show(self, content, open_window=None):
        self.hide()
        self._window = SimpleNamespace(destroy=lambda: None)
        self._is_panel = open_window is not None

    def inspect(self, item, raw):
        self.show(None, lambda: None)


class ImportTest(unittest.TestCase):
    def test_modules_load_at_startup(self):
        # La app es residente: un módulo cargado tarde, tras una actualización, no encajaría con los que ya tiene en memoria.
        for path in (ROOT / "src/pathcompanion").glob("*.py"):
            if path.name == "__main__.py":
                continue
            tree = ast.parse(path.read_text())
            late = [node.lineno for function in ast.walk(tree) if isinstance(function, (ast.FunctionDef, ast.Lambda))
                    for node in ast.walk(function) if isinstance(node, (ast.Import, ast.ImportFrom))]
            self.assertEqual(late, [], path.name)


class ShortcutTest(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        self.clipboard, self.reads = RING, 0
        self.app = FakeCompanion(self.read, "io.github.pathcompanion.test",
                                 lambda: SimpleNamespace(execute=self.db.execute, close=lambda: None), market=object())
        self.enterContext(unittest.mock.patch("pathcompanion.overlay.message_view"))

    def read(self):
        self.reads += 1
        return self.clipboard

    def press(self, *command):
        for gate in self.app._gates.values():
            gate._last = None  # ha pasado tiempo desde la pulsación anterior
        self.app.do_command_line(SimpleNamespace(get_arguments=lambda: ["pathcompanion", *command]))
        return self.app._window is not None

    def test_repeating_closes_without_reading(self):
        self.assertTrue(self.press("inspect"))
        self.clipboard = BOW
        self.assertFalse(self.press("inspect"))
        self.assertEqual(self.reads, 1)
        self.assertTrue(self.press("inspect"))

    def test_can_close_only_with_the_same_item(self):
        save_setting(self.db, "toggle", 2)
        self.press("inspect")
        self.clipboard = BOW
        self.assertTrue(self.press("inspect"))
        self.assertFalse(self.press("inspect"))

    def test_can_be_turned_off(self):
        save_setting(self.db, "toggle", 0)
        self.press("inspect")
        self.assertTrue(self.press("inspect"))

    def test_messages_close_unless_something_was_copied(self):
        self.clipboard = "not an item"
        for command in ("inspect", "equip"):
            self.assertTrue(self.press(command))
            self.assertFalse(self.press(command))
        self.press("inspect")
        self.clipboard = RING
        self.assertTrue(self.press("inspect"))
        self.assertTrue(self.app._is_panel)

    def test_choosing_the_slot_does_not_close(self):
        self.press("equip")
        self.assertTrue(self.press("equip", "Ring 2"))
        self.assertFalse(self.press("equip", "Ring 2"))
