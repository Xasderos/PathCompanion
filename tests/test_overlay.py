import ast
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

from pathcompanion import equipment, sync
from pathcompanion.db import ROOT, open_database
from pathcompanion.equipment import equip, import_build, load_equipment
from pathcompanion.item import parse_item
from pathcompanion.overlay import Companion
from pathcompanion.pob import parse_build
from pathcompanion.settings import save_setting
from test_equipment import XML
from test_item import BOW, RING


class FakeCompanion(Companion):
    """Sin ventanas: apunta lo que se enseñaría."""

    def show(self, content, open_window=None):
        self.hide()
        self._window = SimpleNamespace(__gtype__=SimpleNamespace(name=""))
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

    def test_with_the_crafting_guide_open_the_shortcut_reads_again(self):
        self.press("inspect")
        self.app.crafting.active = True
        self.clipboard = BOW
        self.assertTrue(self.press("inspect"))  # otro texto: se enseña
        self.app.crafting.active = True
        self.assertFalse(self.press("inspect"))  # el mismo: se cierra
        self.assertEqual((self.reads, self.app.crafting.active), (3, False))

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

    def test_copying_in_game_shows_changes_and_closes_the_panel(self):
        def copy(text, seconds):
            with unittest.mock.patch("pathcompanion.overlay.time.monotonic", return_value=seconds):
                self.app.copied(text)
            return self.app._window is not None

        self.assertFalse(copy("not an item", 10))
        self.assertTrue(copy(RING, 20))
        self.assertTrue(copy(RING, 20.1))  # la misma pulsación
        self.assertTrue(copy(BOW, 20.3))
        self.assertFalse(copy(BOW, 30))
        self.assertTrue(copy(BOW, 40))
        save_setting(self.db, "toggle", 0)
        self.assertTrue(copy(BOW, 50))
        self.assertEqual(self.reads, 0)

    def test_messages_close_unless_something_was_copied(self):
        self.clipboard = "not an item"
        for command in ("inspect", "equip"):
            self.assertTrue(self.press(command))
            self.assertFalse(self.press(command))
        self.press("inspect")
        self.clipboard = RING
        self.assertTrue(self.press("inspect"))
        self.assertTrue(self.app._is_panel)

    def test_equipping_says_what_it_does_to_the_plan_and_refreshes_it(self):
        steps, done = {"Ring 1: Doom Loop": SimpleNamespace(slot="Ring 1", met=0)}, []
        import_build(self.db, "Prueba", parse_build(XML))
        self.app._main = SimpleNamespace(get_visible=lambda: visible, reload=lambda: done.append("character"), reload_plan=lambda: done.append("plan"))
        visible = True
        with unittest.mock.patch.object(self.app.plans, "gear_steps", side_effect=[steps, {}]):
            text = self.app.equip(parse_item(RING), RING, "Ring 1")
        self.assertIn("saved as equipped in Ring 1.\nPlan step completed: Ring 1: Doom Loop.", text)
        self.assertEqual(done, ["character", "plan"])
        visible = False  # oculta no gasta nada: se pone al día al abrirla
        self.app.equip(parse_item(RING), RING, "Ring 2")
        self.assertEqual(done, ["character", "plan"])

    def test_a_two_handed_weapon_takes_off_the_other_hand(self):
        character = import_build(self.db, "Prueba", parse_build(XML))
        shield = "Item Class: Bucklers\nRarity: Rare\nDoom Guard\nOak Buckler\n--------\nItem Level: 40"
        for slot, raw in (("Weapon 1", "Item Class: Spears\nRarity: Rare\nDoom Thirst\nHunting Spear\n--------\nItem Level: 40"), ("Weapon 2", shield)):
            equip(self.db, character, slot, raw)
        bow = "Item Class: Bows\nRarity: Rare\nDoom Song\nCrude Bow\n--------\nItem Level: 40"
        self.assertIn("Doom Guard taken off", self.app.equip(parse_item(bow), bow, "Weapon 1"))
        self.assertNotIn("Weapon 2", load_equipment(self.db, character))

    def test_saving_in_path_of_building_updates_the_character_and_the_plan(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = open_database(Path(folder.name) / "test.db")
        self.addCleanup(db.close)
        self.app._open_db = lambda: open_database(Path(folder.name) / "test.db")
        file = Path(folder.name) / "Prueba.xml"
        file.write_text(XML)
        self.addCleanup(self.app._build_watcher.stop)
        self.app.watch_build()
        self.assertIsNone(self.app._build_watcher._path)
        sync.link(db, "Prueba", file)
        self.app.watch_build()
        self.assertEqual(self.app._build_watcher._path, str(file))
        self.app.plans = unittest.mock.Mock(**{"follow.return_value": "", "filter_state.return_value": ("", "")})
        file.write_text(XML[:300])
        self.app.build_saved()  # a medio escribir: no se toca nada
        self.app.plans.load.assert_not_called()
        file.write_text(XML.replace("Old Song", "Newer Song"))
        self.app.build_saved()
        self.assertEqual(equipment.load_equipment(db, equipment.active_character(db))["Weapon 1"].name, "Newer Song")
        self.app.plans.load.assert_called_once()
        self.app.plans.follow.assert_called_once()
        save_setting(db, "watch_build", 0)
        self.app.watch_build()
        self.assertIsNone(self.app._build_watcher._path)

    def test_starting_in_the_background_opens_nothing(self):
        self.app.activate = unittest.mock.Mock()
        self.assertFalse(self.press("start"))
        self.app.activate.assert_not_called()
        self.assertEqual(self.reads, 0)

    def test_choosing_the_slot_does_not_close(self):
        self.press("equip")
        self.assertTrue(self.press("equip", "Ring 2"))
        self.assertFalse(self.press("equip", "Ring 2"))
