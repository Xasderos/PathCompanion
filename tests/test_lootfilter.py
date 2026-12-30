import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from pathcompanion import equipment
from pathcompanion.builds import BuildError
from pathcompanion.db import open_database
from pathcompanion.filterupdate import DAY, PAUSE_SECONDS, FilterUpdates
from pathcompanion.goal import Plans
from pathcompanion.item import Item
from pathcompanion.lootfilter import BUNDLED, FILE, LEVELS, FilterFile, Source, Wishes, file_name, make, parse, rules, source, wishes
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


    def test_the_bases_on_the_way_follow_the_level_of_the_area(self):
        made = plan({"Boots": target("", ("Boots", "Ornate Greaves")), "Helmet": target("", ("Helmets", "Paragon Greathelm"), True),
                     "Ring 1": target("", ("Rings", "Prismatic Ring"))})
        made.level = 30
        found = wishes(made)
        self.assertEqual(found.ladder[(26, 30)], {"Bronze Greaves", "Trimmed Greaves"})  # lo que ya se tiene y los anillos, no
        self.assertEqual(min(found.ladder)[0], 21)  # las zonas que ya quedan atrás, tampoco
        self.assertFalse(any("Ornate Greaves" in names for names in found.ladder.values()))
        text = "".join(rules(found, 0, source(0).text).values())
        self.assertIn('\tAreaLevel >= 26\n\tAreaLevel <= 30\n\tBaseType == "Bronze Greaves" "Trimmed Greaves"', text)

    def test_the_stand_in_of_now_is_highlighted_too(self):
        sample = Item("Boots", "Rare", "", "Bronze Greaves")
        steps = [Step("stand-in:Boots:x", "", slot="Boots", search=sample), Step("stand-in:Boots:y", "", slot="Boots", level=60, search=replace(sample, base="Carved Greaves"))]
        found = wishes(plan({}, *steps))
        self.assertEqual(found.gear, {("Boots", "Bronze Greaves"): "need"})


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
        plans.follow_filter(True)  # otra versión del de NeverSink sí se usa
        self.assertIn("# Build: two", path.read_text("utf-8")[:400])
        equipment.save_goal(db, character, "one.build")
        save_setting(db, "filter_follow", 1)
        plans.follow()
        self.assertIn("# Build: one", path.read_text("utf-8")[:400])
        equipment.save_goal(db, character, "two.build")
        plans.follow()
        self.assertIn("# Build: two", path.read_text("utf-8")[:400])
        path.write_text("mine")
        self.assertEqual(plans.follow(), "")  # no se toca ni se insiste
        self.assertEqual(path.read_text(), "mine")


class UpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "filters"
        self.db = open_database(Path(folder.name) / "test.db")
        self.addCleanup(self.db.close)
        self.now, self.created, self.asked, self.versions = 1_000_000_000, True, [], []
        self.updates = FilterUpdates(lambda: open_database(Path(folder.name) / "test.db"), self, lambda: self.created, self.versions.append, self.folder, lambda: self.now)
        self.raw = (BUNDLED / file_name(1)).read_bytes()

    def filter(self, name, done):  # hace de net.Client
        self.asked.append((name, done))

    def answer(self, status, data=b"", wait=0):
        self.asked[-1][1](status, data, wait)

    def newer(self, version):
        return self.raw.replace(source(1, downloaded=None).version.encode(), version.encode(), 1)

    def test_looks_once_a_day_and_uses_what_arrives(self):
        self.updates.check()
        self.updates.check()  # aún sin respuesta
        self.assertEqual([name for name, _ in self.asked], [file_name(1)])
        self.answer(200, self.newer("99.0.0"))
        self.assertEqual(self.versions, ["99.0.0"])
        self.assertEqual(source(1, downloaded=self.folder).version, "99.0.0")
        self.now += DAY - 1
        self.updates.check()
        self.assertEqual(len(self.asked), 1)
        self.now += 1
        self.updates.check()
        self.answer(200, self.newer("99.0.0"))  # la misma: no se avisa, y vale otro día
        self.updates.check()
        self.assertEqual((len(self.asked), self.versions), (2, ["99.0.0"]))
        save_setting(self.db, "filter_level", 4)  # el otro nivel aún no se ha mirado
        self.updates.check()
        self.assertEqual(self.asked[-1][0], file_name(4))

    def test_waits_after_an_error_and_keeps_what_there_was(self):
        for status, data, wait in ((0, b"", 0), (429, b"", 2 * PAUSE_SECONDS), (200, b"<html>", 0), (200, self.raw[:5000], 0), (200, self.raw + b"\nImport \"x.filter\"\n", 0)):
            asked = len(self.asked)
            self.updates.check()
            self.assertEqual(len(self.asked), asked + 1)
            self.answer(status, data, wait)
            self.now += max(wait, PAUSE_SECONDS) - 1
            self.updates.check()
            self.assertEqual(len(self.asked), asked + 1)
            self.now += 1
        self.assertEqual((self.versions, self.folder.exists()), ([], False))

    def test_asks_nothing_unless_it_is_wanted(self):
        self.created = False
        self.updates.check()
        self.created = True
        for key in ("online", "filter_updates"):
            save_setting(self.db, key, 0)
            self.updates.check()
            save_setting(self.db, key, 1)
        self.assertEqual(self.asked, [])

    def test_says_nothing_if_it_is_the_one_that_comes_with_the_app(self):
        self.updates.check()
        self.answer(200, self.raw)
        self.assertEqual((self.versions, (self.folder / file_name(1)).exists()), ([], True))

    def test_the_app_keeps_working_with_an_older_download(self):
        self.folder.mkdir()
        (self.folder / file_name(1)).write_bytes(self.newer("0.1.0"))
        self.assertEqual(source(1, downloaded=self.folder).version, source(1, downloaded=None).version)

    def test_every_bundled_filter_is_valid(self):
        for level in range(len(LEVELS)):
            self.assertTrue(parse((BUNDLED / file_name(level)).read_bytes()))
