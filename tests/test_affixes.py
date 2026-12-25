import unittest

from pathcompanion.affixes import base_name, find_ladder, find_pool, is_explicit, load_data, ranked, template, values
from pathcompanion.item import Item, Modifier, parse_item
from test_item import BOW

# Modificadores reales de la base, con sus rangos.
REAL_BOW = """Item Class: Bows
Rarity: Rare
Test Song
Obliterator Bow
--------
Item Level: 82
--------
{ Prefix Modifier "Merciless" (Tier: 1) — Damage, Physical, Attack }
175(170-179)% increased Physical Damage
{ Prefix Modifier "Burnished" (Tier: 8) — Damage, Physical, Attack }
Adds 6(5-8) to 12(9-14) Physical Damage
{ Suffix Modifier "of Acclaim" (Tier: 1) — Attack, Speed }
18(17-19)% increased Attack Speed
{ Suffix Modifier "of the Phantom" (Tier: 1) — Attribute }
+32(31-33) to Dexterity
"""


class AffixesTest(unittest.TestCase):
    def test_reads_numbers_and_ranges(self):
        self.assertEqual(values("Adds 30(20-40) to 60(40-60) Physical Damage"), [(30, 20, 40), (60, 40, 60)])
        self.assertEqual(values("+(16-20) to X"), [(None, 16, 20)])
        self.assertEqual(values("-15(-20--10)% to X"), [(-15, -20, -10)])
        self.assertEqual(values("(20-10)% reduced X"), [(None, 10, 20)])
        self.assertEqual(template("+25(20-30)% to Fire Resistance — Unscalable Value"), template("+#% to Fire Resistance"))

    def test_ladder_agrees_with_the_game(self):
        item = parse_item(REAL_BOW)
        pool = find_pool(item)
        for modifier in item.modifiers:
            ladder = find_ladder(modifier, pool, item.level)
            self.assertEqual((ladder.offset, ladder.number(ladder.index)), (0, modifier.tier), modifier.name)
            self.assertTrue(0 < ladder.chance < 1)
        self.assertEqual(find_ladder(item.modifiers[0], pool, 82).total, 8)

    def test_unknown_or_impossible_modifiers_have_no_ladder(self):
        item = parse_item(REAL_BOW)
        pool = find_pool(item)
        self.assertIsNone(find_ladder(Modifier("Prefix Modifier", "Merciless", 1, ["+5 to Strength"]), pool))
        self.assertIsNone(find_ladder(Modifier("Prefix Modifier", "Burnished", 1, ["Adds 6(5-8) to 12(9-14) Physical Damage"]), pool))
        self.assertIsNone(find_ladder(item.modifiers[0], None))
        self.assertIsNone(find_pool(Item("Otra clase", "Rare", "x", "y")))

    def test_magic_items_keep_the_base_in_the_name(self):
        self.assertEqual(base_name(Item("Bows", "Magic", "Merciless Obliterator Bow of Acclaim", "")), "Obliterator Bow")

    def test_ranks_by_rarity(self):
        pairs = ranked(parse_item(REAL_BOW))
        chances = [ladder.chance for _, ladder in pairs]
        self.assertEqual(chances, sorted(chances))
        self.assertEqual(pairs[-1][0].name, "Burnished")

    def test_ranks_by_tier_then_roll_without_weights(self):
        low = Modifier("Prefix Modifier", tier=1, lines=["+31(30-50) to maximum Life"])
        high = Modifier("Suffix Modifier", tier=1, lines=["+49(30-50) to Dexterity"])
        worse = Modifier("Suffix Modifier", tier=2, lines=["+50(30-50) to Strength"])
        crafted = Modifier("Crafted Suffix Modifier", lines=["+2 to Level of all Attack Skills"])
        implicit = Modifier("Implicit Modifier", lines=["+30(20-30)% to Fire Resistance"])
        item = Item("Rings", "Rare", "x", "y", modifiers=[implicit, crafted, worse, low, high])
        self.assertEqual([m for m, _ in ranked(item)], [high, low, worse, crafted, implicit])

    def test_only_affixes_are_explicit(self):
        self.assertEqual([m.kind for m in parse_item(BOW).modifiers if not is_explicit(m)], ["rune", "Implicit Modifier"])

    def test_every_ladder_goes_from_worst_to_best(self):
        data = load_data()
        for pool in data["pools"]:
            for ladder in pool["prefix"] + pool["suffix"]:
                levels = [data["mods"][name][1] for name, _ in ladder]
                self.assertEqual(levels, sorted(levels))
