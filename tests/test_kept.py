import json
import tempfile
import unittest
from pathlib import Path

from pathcompanion import equipment
from pathcompanion.builds import parse
from pathcompanion.db import open_database
from pathcompanion.goal import Plans
from pathcompanion.item import parse_item
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, parse_build
from pathcompanion.settings import save_folder, save_setting
from test_equipment import XML
from test_goal import rare

BELT = ("Item Class: Belts\nRarity: Rare\nDoom Lash\nHeavy Belt\n--------\nRequires: Level {level}\n--------\nItem Level: 75\n--------\n"
        '{{ Suffix Modifier "of the Volcano" (Tier: 2) }}\n+{fire}(16-40)% to Fire Resistance')
HELM = {"inventory_id": "Helm1", "additional_text": "Decorated Helm\n+60 to maximum Life"}  # exige 42 de Strength y Dexterity
UNIQUE = {"inventory_id": "Belt1", "unique_name": "Headhunter"}


class KeptTest(unittest.TestCase):
    def plan(self, items, worn=None, slots=(), level=70, **options):
        self.me = Build("Duelist", "", level, worn or {}, {}, [])
        self.data = parse(json.dumps({"name": "Meta", "passives": [], "inventory_slots": list(slots)}).encode())
        return make_plan(self.me, self.data, goal=75, kept={str(n): item for n, item in enumerate(items)}, **options)

    def steps(self, plan):
        return [(phase.title, step) for phase in plan.phases for step in phase.steps if step.key.startswith("kept:")]

    def test_goes_first_and_the_rest_counts_on_it(self):
        belt = rare("Belts", "Heavy Belt", "+40% to Fire Resistance")
        plan = self.plan([belt], {"Ring 1": rare("Rings", "Ruby Ring")}, [UNIQUE])
        self.assertEqual([title for title, _ in self.steps(plan)], ["Equip what you kept"])
        self.assertEqual(plan.phases[0].title, "Equip what you kept")
        self.assertIn("Until you get Headhunter", plan.phases[0].steps[0].detail)
        self.assertEqual(plan.kept[0].text, "Equip it now in Belt, until you get Headhunter")
        text = next(p.detail for p in plan.phases if p.title == "Elemental resistances")
        self.assertIn("With the items you kept you have", text)
        # Lo que lleva de verdad no cambia: con eso se comparan los demás objetos.
        self.assertNotIn("Belt", plan.outfit.worn)
        self.assertNotIn("Belt", self.me.equipment)

    def test_waits_for_its_level(self):
        belt = rare("Belts", "Heavy Belt", "+40% to Fire Resistance", requires="Level 62")
        plan = self.plan([belt], level=40)
        (title, step), = self.steps(plan)
        self.assertNotEqual(title, "Equip what you kept")
        self.assertEqual((step.level, plan.kept[0].text), (62, "Equip it at level 62 in Belt"))
        slot = parse(json.dumps(plan_build(plan, self.data)).encode())["inventory_slots"][0]
        self.assertEqual((slot["inventory_id"], slot["level_interval"][0]), ("Belt1", 62))
        self.assertIn("Equip Old Heavy Belt", slot["additional_text"])

    def test_only_what_adds_something(self):
        good, poor = (rare("Belts", "Heavy Belt", f"+{n}% to Fire Resistance") for n in (40, 20))
        plan = self.plan([poor, good])
        self.assertEqual([(f.placed, f.useful) for f in plan.kept], [(False, False), (True, True)])
        self.assertEqual(self.steps(self.plan([poor], {"Belt": good})), [])
        self.assertFalse(self.plan([rare("Jewels", "Ruby", "+5 to Strength")]).kept[0].useful)
        # En los anillos caben los dos, cada uno en su hueco.
        rings = [rare("Rings", "Ruby Ring", f"+{n}% to Cold Resistance") for n in (30, 20)]
        self.assertEqual({f.slot for f in self.plan(rings).kept if f.placed}, {"Ring 1", "Ring 2"})

    def test_a_better_one_for_later_follows_the_first(self):
        now = rare("Belts", "Rawhide Belt", "+20% to Fire Resistance")
        later = rare("Belts", "Heavy Belt", "+45% to Fire Resistance", requires="Level 60")
        self.assertEqual([f.level for f in self.plan([later, now], level=40).kept if f.placed], [60, 40])

    def test_never_leaves_gear_that_cannot_be_worn(self):
        worn = {"Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        life = rare("Belts", "Heavy Belt", "+200 to maximum Life")
        self.assertTrue(self.plan([life], worn).kept[0].placed)
        for equipped, slots in ((worn | {"Helmet": rare("Helmets", "Decorated Helm")}, ()), (worn, [HELM])):  # el casco, puesto o por venir
            plan = self.plan([life], equipped, slots)
            self.assertEqual((plan.kept[0].placed, plan.kept[0].useful, self.steps(plan)), (False, True, []))
            self.assertIn("You would lack", plan.kept[0].text)
        # El conjunto también: cada uno serviría solo, pero no los dos a la vez.
        both = {"Belt": rare("Belts", "Long Belt", "+40 to all Attributes"), "Amulet": rare("Amulets", "Jade Amulet", "+40 to all Attributes"),
                "Helmet": rare("Helmets", "Decorated Helm")}
        plan = self.plan([life, rare("Amulets", "Jade Amulet", "+200 to maximum Life")], both)
        self.assertEqual(sum(f.placed for f in plan.kept), 1)

    def test_the_piece_of_the_build_takes_its_step(self):
        slot = {"inventory_id": "Belt1", "additional_text": "Old Heavy Belt\nHeavy Belt\n+100 to maximum Life"}
        for level in (70, 40):
            plan = self.plan([rare("Belts", "Heavy Belt", "+100 to maximum Life", requires="Level 62")], slots=[slot], level=level)
            self.assertTrue(plan.kept[0].final)
            self.assertEqual([s.key for p in plan.phases for s in p.steps if s.key.startswith("gear:")], [])
            self.assertEqual(len(self.steps(plan)), 1)
            self.assertFalse(plan.targets["Belt"].owned)
            self.assertIn(("Gear", 0, 1), plan.progress)
            self.assertEqual(len(plan_build(plan, self.data)["inventory_slots"]), 1)

    def test_one_with_all_the_build_asks_for_takes_its_step_too(self):
        slot = {"inventory_id": "Belt1", "additional_text": "Doom Lash\nHeavy Belt\n+100 to maximum Life"}
        for level in (70, 40):
            plan = self.plan([rare("Belts", "Heavy Belt", "+95 to maximum Life", requires="Level 62")], slots=[slot], level=level)
            self.assertIn("has everything your build asks for", plan.kept[0].text)
            self.assertEqual([s.key for p in plan.phases for s in p.steps if s.key.startswith("gear:")], [])
        self.assertIn("until you get Doom Lash", self.plan([rare("Belts", "Heavy Belt", "+50 to maximum Life")], slots=[slot]).kept[0].text)

    def test_a_weapon_for_both_hands_frees_the_other(self):
        worn = {"Weapon 1": rare("One Hand Swords", "Sanctuary Sword"), "Weapon 2": rare("Foci", "Twig Focus")}
        bow = rare("Bows", "Crude Bow", "+300 to maximum Life", "+40% to Fire Resistance", "+40% to Cold Resistance")
        self.assertEqual(self.plan([bow], worn).kept[0].slot, "Weapon 1")


class StoredTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file, builds = Path(folder.name) / "test.db", Path(folder.name) / "BuildPlanner"
        builds.mkdir()
        (builds / "one.build").write_text(json.dumps({"name": "one", "passives": [], "skills": [], "inventory_slots": []}))
        self.db = open_database(file)
        self.addCleanup(self.db.close)
        save_folder(self.db, str(builds))
        self.character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, self.character, "one.build")
        self.plans = Plans(lambda: open_database(file))

    def test_keeping_rebuilds_the_plan(self):
        raw = BELT.format(level=1, fire=40)
        item, before = parse_item(raw), self.plans.load()
        fit, kept = before.place(item, raw)
        self.assertEqual((fit.useful, kept, before.plan.kept), (True, False, []))
        self.plans.keep(item, raw)
        found = self.plans.load()
        self.assertEqual([f.text for f in found.plan.kept], [fit.text])
        self.assertEqual((found.place(item, raw)[0].text, found.place(item, raw)[1]), (fit.text, True))
        # La misma pieza copiada sin los rangos no se guarda dos veces, y se puede quitar con cualquiera de las dos.
        plain = raw.replace("(16-40)", "")
        self.plans.keep(parse_item(plain), plain)
        self.assertEqual(list(equipment.load_kept(self.db, self.character)), [raw])
        save_setting(self.db, "kept_items", 0)
        self.assertEqual(self.plans.load().plan.kept, [])
        self.plans.keep(parse_item(plain), plain, False)
        self.assertEqual(equipment.load_kept(self.db, self.character), {})


if __name__ == "__main__":
    unittest.main()
