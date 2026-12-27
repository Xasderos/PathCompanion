import unittest

from pathcompanion.anoints import all_anoints
from pathcompanion.attributes import effect_of
from pathcompanion.passives import all_gems, load_rows, load_tree
from pathcompanion.runes import asked, cheaper, usual
from pathcompanion.sources import obtainable, similar, tier, where


class SourcesTest(unittest.TestCase):
    def test_every_unique_and_lineage_gem_has_a_tier_and_a_place(self):
        names = {name for name, _, base, *_ in load_rows("gear.tsv") if base} | {g.name for g in all_gems() if g.kind == "l"}
        known = {row[0] for row in load_rows("sources.tsv")}
        self.assertEqual(names - known, set())
        self.assertTrue(all(tier(name) in range(4) and where(name) for name in names))

    def test_places(self):
        self.assertEqual((tier("Headhunter"), tier("morior invictus"), tier("Wanderlust")), (0, 1, 3))
        self.assertIn("Arbiter of Ash", where("Morior Invictus"))
        self.assertIn("Orb of Chance on a Normal Heavy Belt", where("Headhunter"))
        self.assertNotIn("Orb of Chance", where("Rite of Passage"))  # los charms no pueden ser normales
        self.assertIn("no longer drops", where("The Road Warrior"))
        self.assertEqual((obtainable("The Road Warrior"), where("Nothing Real"), tier("Nothing Real")), (False, "", 2))

    def test_similar_ones_are_easier_usable_and_of_the_same_class(self):
        lines = ["+(40-60) to maximum Life", "+(20-40) to Strength"]
        found = similar("Headhunter", "Belts", lines, {}, 60, lambda base, lines: base != "Plate Belt", 4)
        self.assertIn(len(found), (3, 4))
        self.assertTrue(all(tier(o.name) > 1 and o.level <= 60 and o.base != "Plate Belt" and "Belt" in o.base for o in found))
        self.assertEqual(similar("Headhunter", "Belts", lines, {}, 60, lambda base, lines: False, 4), [])


class AnointsTest(unittest.TestCase):
    def test_every_recipe_has_three_known_emotions(self):
        known = {row[0] for row in load_rows("sources.tsv")}
        self.assertGreater(len(all_anoints()), 900)
        for node, anoint in all_anoints().items():
            self.assertIn(node, load_tree().nodes)
            self.assertEqual((len(anoint.emotions), set(anoint.emotions) - known), (3, set()))

    def test_an_anoint_counts_its_attributes(self):
        self.assertEqual(effect_of(["Allocates Paragon"]).flat, [5, 5, 5])
        self.assertFalse(any(effect_of(["Allocates Devastation"]).flat))


class RunesTest(unittest.TestCase):
    def test_reads_the_runes_of_a_build(self):
        def read(item_class, *lines):
            return [w.title for w in asked(lines, item_class)]

        self.assertEqual(read("Gloves", "+36% to Fire Resistance"), ["2× Greater Desert Rune"])
        self.assertEqual(read("Two Hand Maces", "40% increased Physical Damage"), ["2× Perfect Iron Rune"])
        self.assertEqual(read("Wands", "60% increased Spell Damage"), ["Perfect Iron Rune"])
        self.assertEqual(read("Boots", "Perfect Body Rune", "Perfect Body Rune"), ["2× Perfect Body Rune"])
        self.assertEqual(read("Gloves", "+32% to Fire Resistance"), ["2× Perfect Desert Rune"])  # mezcla de grados
        self.assertEqual(read("Rings", "+36% to Fire Resistance"), [])
        self.assertEqual(read("Gloves", "Something else"), [])

    def test_cheaper_ones_of_the_same_family(self):
        wanted = asked(["20% increased Physical Damage"], "Bows")[0].rune
        self.assertEqual([cheaper(wanted, "Bows", level).name for level in (1, 20, 40, 90)], ["Lesser Iron Rune", "Iron Rune", "Greater Iron Rune", "Greater Iron Rune"])
        self.assertIsNone(cheaper(asked(["14% increased Physical Damage"], "Bows")[0].rune, "Bows", 90))
        self.assertEqual((usual("Helmets", {}, 90).name, usual("Bows", {"cold": 1}, 1).name, usual("Rings", {}, 90)), ("Greater Body Rune", "Lesser Glacial Rune", None))
