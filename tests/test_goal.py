import json
import tempfile
import unittest
from pathlib import Path

from pathcompanion import equipment
from pathcompanion.builds import BuildError, parse
from pathcompanion.db import open_database
from pathcompanion.goal import Plans
from pathcompanion.item import Item, Modifier, parse_item
from pathcompanion.plan import make_plan
from pathcompanion.pob import Build, parse_build
from pathcompanion.settings import save_folder
from pathcompanion.verdict import judge
from test_equipment import XML


def rare(item_class, base, *lines, **fields):
    return Item(item_class, "Rare", f"Old {base}", base, modifiers=[Modifier("", lines=[line]) for line in lines], **fields)


class VerdictTest(unittest.TestCase):
    def judge(self, item, worn=None, slots=(), level=70, goal=75):
        me = Build("Duelist", "", level, worn or {}, {}, [])
        data = parse(json.dumps({"name": "Meta", "passives": [], "inventory_slots": list(slots)}).encode())
        return judge(item, me, make_plan(me, data, goal=goal), goal)

    def test_resistances_that_are_missing_count(self):
        worn = {"Belt": rare("Belts", "Long Belt", "+10% to Fire Resistance")}
        better = self.judge(rare("Belts", "Heavy Belt", "+30(26-30)% to Fire Resistance"), worn)[0]
        self.assertEqual((better.kind, better.blocked, better.current), ("better", False, "Old Long Belt"))
        self.assertIn("Goal 75%", str(better.lines))
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt", "+30 to maximum Mana"), worn)[0].kind, "worse")
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt"), worn, goal=0)[0].kind, "same")

    def test_what_the_build_asks_for_counts(self):
        slot = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+100 to maximum Life\n+30 to Strength"}
        worn = {"Belt": rare("Belts", "Long Belt", "+40 to maximum Life", "+30% to Fire Resistance")}
        found = self.judge(rare("Belts", "Heavy Belt", "+90 to maximum Life", "+30 to all Attributes"), worn, [slot])[0]
        self.assertEqual(found.kind, "mixed")  # se acerca a la build, pero pierde una resistencia que falta
        self.assertIn(("Build: +100 to maximum Life", "This 90 · Yours 40", "better"), found.lines)
        self.assertIn(("Build: +30 to Strength", "This 30 · Yours 0", "better"), found.lines)
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt", "+90 to maximum Life"), worn, [slot], goal=0)[0].kind, "better")

    def test_the_unique_of_the_build(self):
        slot = {"inventory_id": "Helm1", "unique_name": "Goldrim"}
        goldrim = Item("Helmets", "Unique", "Goldrim", "Felt Cap", modifiers=[Modifier("", lines=["+30% to all Elemental Resistances"])])
        self.assertTrue(self.judge(goldrim, {}, [slot])[0].title.startswith("The piece your build uses"))
        other = rare("Helmets", "Felt Cap", "+45% to Fire Resistance")
        self.assertEqual(self.judge(other, {"Helmet": goldrim}, [slot])[0].title, "You already wear the piece your build uses")
        self.assertEqual(self.judge(goldrim, {"Helmet": goldrim}, [slot])[0].title, "You are already wearing it")

    def test_says_when_it_cannot_be_worn(self):
        sword = rare("Two Hand Swords", "Claymore", requires="Level 80, 59 Str")
        found = self.judge(sword, {})[0]
        self.assertTrue(found.blocked)
        self.assertIn("Requires level 80", str(found.lines))
        self.assertIn("You would lack", str(found.lines))
        # Lo que se quita también cuenta: el cinturón actual sostiene el casco.
        worn = {"Helmet": rare("Helmets", "Decorated Helm"), "Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        found = self.judge(rare("Belts", "Heavy Belt", "+30% to Fire Resistance"), worn)[0]
        self.assertEqual((found.kind, found.blocked), ("better", True))
        self.assertIn("cannot wear it yet", found.title)

    def test_both_hands(self):
        worn = {"Weapon 1": rare("One Hand Swords", "Sanctuary Sword", "+200 to all Attributes"), "Weapon 2": rare("One Hand Swords", "Sanctuary Sword", "+200 to all Attributes")}
        self.assertIn("cannot hold it", str(self.judge(rare("Two Hand Swords", "Claymore"), worn)[0].lines))
        self.assertIn("take off Old Sanctuary Sword", str(self.judge(rare("Bows", "Crude Bow"), worn)[0].lines))

    def test_other_items(self):
        self.assertEqual(self.judge(rare("Jewels", "Ruby", "+5 to Strength")), [])
        self.assertIn("Identify", self.judge(rare("Rings", "Ruby Ring", flags=["Unidentified"]))[0].title)
        self.assertEqual({v.slot for v in self.judge(rare("Rings", "Ruby Ring"))}, {"Ring 1", "Ring 2"})

    def test_text_from_the_game(self):
        item = parse_item("Item Class: Belts\nRarity: Rare\nDoom Lash\nHeavy Belt\n--------\nRequires: Level 65\n--------\nItem Level: 75\n--------\n"
                          '{ Suffix Modifier "of the Volcano" (Tier: 2) }\n+38(36-40)% to Fire Resistance')
        self.assertEqual(self.judge(item)[0].kind, "better")
        self.assertTrue(self.judge(item, level=60)[0].blocked)


class PlansTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "test.db"
        self.folder = Path(folder.name) / "BuildPlanner"
        self.folder.mkdir()
        self.write("one", "Goldrim")
        self.db = open_database(self.file)
        self.addCleanup(self.db.close)
        save_folder(self.db, str(self.folder))
        self.plans = Plans(lambda: open_database(self.file))

    def write(self, name, unique):
        (self.folder / f"{name}.build").write_text(json.dumps({"name": name, "passives": [], "skills": [], "inventory_slots": [
            {"inventory_id": "Helm1", "unique_name": unique}]}))

    def test_goal_plan_and_checks(self):
        with self.assertRaisesRegex(BuildError, "Add your character"):
            self.plans.load()
        self.assertEqual(self.plans.goal(), "")
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        with self.assertRaisesRegex(BuildError, "No goal"):
            self.plans.load()
        equipment.save_goal(self.db, character, "one.build")
        found = self.plans.load()
        self.assertIs(self.plans.load().plan, found.plan)
        step = found.plan.phases[0].steps[0].key
        self.plans.check("one.build", step, True)
        self.assertEqual((self.plans.load().checks, found.checks), ({step}, set()))
        self.assertEqual(found.judge(Item("Helmets", "Unique", "Goldrim", "Felt Cap"))[0].kind, "better")
        # Al cambiar la build, el plan se rehace y las marcas que ya no valen se olvidan.
        self.plans.check("one.build", "otro", True)
        self.write("one", "Temporalis")
        self.assertIsNot(self.plans.load().plan, found.plan)
        self.assertNotIn("otro", equipment.load_checks(self.db, character, "one.build"))

    def test_rename_and_missing_file(self):
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, character, "one.build")
        equipment.save_check(self.db, character, "one.build", "paso", True)
        equipment.rename_build(self.db, "one.build", "two.build")
        self.assertEqual((self.plans.goal(), equipment.load_checks(self.db, character, "two.build")), ("two.build", {"paso"}))
        with self.assertRaisesRegex(BuildError, "no longer"):
            self.plans.load()
        equipment.save_goal(self.db, character, "")
        self.assertEqual(self.plans.goal(), "")
