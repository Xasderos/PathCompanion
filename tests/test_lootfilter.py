import re
import tempfile
import unittest
from pathlib import Path

from pathcompanion import equipment
from pathcompanion.builds import BuildError
from pathcompanion.db import open_database
from pathcompanion.goal import Plans
from pathcompanion.lootfilter import BUNDLED, FILE, LEVELS, FilterFile, Source, Wishes, make, rules, source, wishes
from pathcompanion.plan import Phase, Plan, Step, Target
from pathcompanion.pob import parse_build
from pathcompanion.settings import save_folder, save_setting
from test_equipment import XML


def plan(targets=None, *steps):
    return Plan([Phase("", "", list(steps), 1, {})], [], [], {}, targets=targets or {})


def target(unique="", base=None, owned=False):
    return Target("", unique, base[0] if base else "", [], owned, base=base)


class WishesTest(unittest.TestCase):
    def test_what_is_missing_comes_before_what_is_owned(self):
        found = wishes(plan({"Helmet": target("Goldrim"), "Belt": target("", ("Belts", "Heavy Belt"), True), "Boots": target("", ("Boots", "Iron Greaves"))}))
        self.assertEqual(found.uniques, {"Felt Cap": "need"})
        self.assertEqual(found.gear, {("Belts", "Heavy Belt"): "have", ("Boots", "Iron Greaves"): "need"})
        self.assertIn(("Boots", (True, False, False)), found.kinds)
        self.assertIn(("Belts", ()), found.kinds)

    def test_ticked_steps_no_longer_count(self):
        steps = (Step("gear:Helmet:0:Goldrim", "", entry={"unique_name": "Goldrim"}, slot="Helmet"),
                 Step("runes", "", parts=["rune:Boots:0:2× Iron Rune", "rune:Boots:0:Storm Rune", "rune-now:Gloves:Desert Rune"]),
                 Step("lineage:Comet:Dialla's Desire", ""), Step("options", "", options=["Wanderlust"]))
        found = wishes(plan({"Helmet": target("Goldrim")}, *steps))
        self.assertEqual(found.uniques["Felt Cap"], "need")
        self.assertIn("spare", found.uniques.values())
        self.assertEqual(found.small, {"Iron Rune": "need", "Storm Rune": "need", "Desert Rune": "spare", "Dialla's Desire": "need"})
        found = wishes(plan({"Helmet": target("Goldrim")}, *steps), {"gear:Helmet:0:Goldrim", "rune:Boots:0:2× Iron Rune", "lineage:Comet:Dialla's Desire"})
        self.assertEqual(found.uniques["Felt Cap"], "have")
        self.assertEqual(set(found.small), {"Storm Rune", "Desert Rune"})


class RulesTest(unittest.TestCase):
    FOUND = Wishes({"Felt Cap": "need", "Heavy Belt": "have", "Wrapped Boots": "spare"}, {("Boots", "Iron Greaves"): "need", ("Charms", "Ruby Charm"): "need"},
                   {"Oisin's Oath": "need", "Iron Rune": "spare", "Not A Rune": "need"}, {("Boots", (True, False, False)), ("Belts", ()), ("Claws", ())})

    def test_only_uses_what_the_game_knows(self):
        words = {word for level in range(len(LEVELS)) for word in re.findall(r"^\t(\w+)", source(level).text, re.MULTILINE)}
        for level in range(len(LEVELS)):
            base = source(level)
            text = "".join(rules(self.FOUND, level, base.text).values())
            with self.subTest(level):
                self.assertLessEqual(set(re.findall(r"^\t(\w+)", text, re.MULTILINE)), words)
                self.assertNotIn("Not A Rune", text)
                self.assertNotIn("Claws", text)
                self.assertIn("Oisín's Oath", text)  # como lo escribe el juego
                for block in text.strip().split("\n\n"):
                    self.assertTrue(block.startswith("Show # PathCompanion"))
                    self.assertFalse([line for line in block.splitlines()[1:] if not line.startswith("\t")])

    def test_stricter_levels_highlight_less(self):
        texts = ["".join(rules(self.FOUND, level, source(level).text).values()) for level in range(len(LEVELS))]
        self.assertIn("Wrapped Boots", texts[0])
        self.assertIn("Normal Magic\n\tBaseType == \"Iron Greaves\"", texts[0])
        self.assertIn("ItemLevel >= 75\n\tBaseType == \"Iron Greaves\"", texts[3])
        self.assertNotIn("Wrapped Boots", texts[4])
        self.assertNotIn("Normal Magic\n\tItemLevel", texts[4])
        self.assertIn("Rarity Rare\n\tItemLevel >= 80\n\tBaseType == \"Iron Greaves\"", texts[6])
        for text in texts:
            self.assertIn("Felt Cap", text)

    def test_same_kind_items_are_only_hinted(self):
        text = rules(self.FOUND, 1, source(1).text)[""]
        hint = next(b for b in text.split("\n\n") if "BaseArmour > 0" in b)
        self.assertIn("BaseEvasion 0", hint)
        self.assertTrue(hint.endswith("SetBorderColor 120 255 60 255\n\tContinue"))

    def test_neversink_does_not_use_the_mark_of_the_build(self):
        for level in range(len(LEVELS)):
            self.assertIsNone(re.search(r"^\t(MinimapIcon \d Green Star|SetBackgroundColor 120 255 60)", source(level).text, re.MULTILINE))

    def test_the_original_filter_is_kept_whole(self):
        for level in range(len(LEVELS)):
            base = source(level)
            text = make("Mía\nShow", self.FOUND, level, base)
            self.assertTrue(re.sub(r"Show # PathCompanion.*\n(\t.*\n)+\n", "", text).endswith(base.text))
        header = text.split("\n\n")[0]
        self.assertTrue(all(line.startswith("#") for line in header.splitlines()))
        self.assertIn("NeverSink, MIT License", header)

    def test_valuable_items_keep_their_alerts(self):
        for level in range(len(LEVELS)):
            text = make("A", self.FOUND, level, source(level))
            own = text.index("uniques of the build, already covered")
            self.assertLess(text.index("uniques of the build, still missing"), text.index("$type->"))
            self.assertLess(text.index("$type->uniques $tier->t1 "), own)
            self.assertLess(own, text.index("#   [2805]", own))
            self.assertLess(text.rindex("# [[0800]]"), text.index("flasks and charms, still missing"))
        moved = make("A", self.FOUND, 0, Source(source(0).text.replace("[2805]", "[9]"), "9.9.9"))
        self.assertLess(moved.index("uniques of the build, already covered"), moved.index("$type->"))


class FileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.builds = self.folder / "BuildPlanner"
        self.builds.mkdir()
        self.binned = []
        self.file = FilterFile(self.builds, lambda path: (self.binned.append(path.read_text()), path.unlink()))

    def test_only_replaces_its_own_file(self):
        text = make("A", Wishes(), 0, source(0))
        self.assertEqual(self.file.state(), "")
        self.assertTrue(self.file.write(text))
        self.assertFalse(self.file.write(text))
        self.assertEqual(self.file.state(), "own")
        self.assertTrue(self.file.write(make("B", Wishes(), 0, source(0))))
        self.file.path.write_text(self.file.path.read_text() + "Show\n")
        self.assertEqual(self.file.state(), "changed")
        with self.assertRaises(BuildError):
            self.file.write(text)
        self.assertEqual(self.binned, [])
        self.file.write(text, True)
        self.assertEqual((len(self.binned), self.file.state()), (1, "own"))
        self.file.remove()
        self.assertEqual(sorted(f.name for f in self.folder.iterdir()), ["BuildPlanner"])

    def test_a_link_is_never_followed(self):
        other = self.folder / "other.txt"
        other.write_text("mine")
        self.file.path.symlink_to(other)
        self.assertEqual(self.file.state(), "changed")
        with self.assertRaises(BuildError):
            self.file.write(make("A", Wishes(), 0, source(0)))
        self.assertEqual(other.read_text(), "mine")

    def test_uses_a_newer_filter_from_the_folder(self):
        name = "NeverSink's filter 2 - 1-REGULAR.filter"
        own = source(1)
        for version, expected in (("99.0.0", "99.0.0"), ("0.1.0", own.version), ("x", own.version)):
            (self.folder / name).write_text((BUNDLED / name).read_text("utf-8").replace(own.version, version, 1), "utf-8")
            self.assertEqual(source(1, self.folder).version, expected)
        (self.folder / name).write_text("# VERSION:  99.0.0\nHide\n")  # no es el de NeverSink
        self.assertEqual(source(1, self.folder).version, own.version)

    def test_follows_the_goal_only_after_being_created(self):
        database = self.folder / "test.db"
        db = open_database(database)
        self.addCleanup(db.close)
        for name, unique in (("one", "Goldrim"), ("two", "Wanderlust")):
            (self.builds / f"{name}.build").write_text(f'{{"name": "{name}", "passives": [], "skills": [], "inventory_slots": '
                                                       f'[{{"inventory_id": "{"Helm1" if name == "one" else "Boots1"}", "unique_name": "{unique}"}}]}}')
        save_folder(db, str(self.builds))
        character = equipment.import_build(db, "Prueba", parse_build(XML))
        equipment.save_goal(db, character, "one.build")
        plans, path = Plans(lambda: open_database(database)), self.folder / FILE
        self.assertEqual(plans.follow(), "")
        self.assertFalse(path.exists())
        plans.save_filter()
        self.assertIn('"Felt Cap"', path.read_text("utf-8")[:4000])
        self.assertEqual(plans.filter_state()[0], "own")
        equipment.save_goal(db, character, "two.build")
        save_setting(db, "filter_follow", 0)
        plans.follow()
        self.assertIn("# Build: one", path.read_text("utf-8")[:400])
        save_setting(db, "filter_follow", 1)
        plans.follow()
        self.assertIn("# Build: two", path.read_text("utf-8")[:400])
        path.write_text("mine")
        self.assertEqual(plans.follow(), "")  # no se toca ni se insiste
        self.assertEqual(path.read_text(), "mine")
