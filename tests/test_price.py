import unittest

from pathcompanion.item import Item, Modifier, parse_item
from pathcompanion.price import is_explicit, ranked, search_filters
from test_item import BOW, RING


class PriceTest(unittest.TestCase):
    def test_ranks_by_tier_then_roll(self):
        low = Modifier("Prefix Modifier", tier=1, lines=["+31(30-50) to maximum Life"])
        high = Modifier("Suffix Modifier", tier=1, lines=["+49(30-50) to Dexterity"])
        worse = Modifier("Suffix Modifier", tier=2, lines=["+50(30-50) to Strength"])
        crafted = Modifier("Crafted Suffix Modifier", lines=["+2 to Level of all Attack Skills"])
        implicit = Modifier("Implicit Modifier", lines=["+30(20-30)% to Fire Resistance"])
        item = Item("Rings", "Rare", "x", "y", modifiers=[implicit, crafted, worse, low, high])
        self.assertEqual(ranked(item), [high, low, worse, crafted, implicit])

    def test_only_affixes_are_explicit(self):
        kinds = [m.kind for m in parse_item(BOW).modifiers if not is_explicit(m)]
        self.assertEqual(kinds, ["rune", "Implicit Modifier"])

    def test_filters(self):
        bow, ring = parse_item(BOW), parse_item(RING)
        self.assertEqual(search_filters(bow.modifiers[2:4]), [
            ("Adds # to # Physical Damage", 45), ("#% increased Physical Damage", 47), ("# to Accuracy Rating", 111)])
        self.assertEqual(search_filters(ring.modifiers[:1]), [("#% to Fire Resistance", 25)])
        self.assertEqual(search_filters([Modifier("", lines=["Cannot be Frozen"])]), [("Cannot be Frozen", None)])
        self.assertEqual(search_filters(ring.modifiers[:1], 90), [("#% to Fire Resistance", 22.5)])
        self.assertEqual(search_filters([Modifier("", lines=["-10% to Fire Resistance"])], 90), [("#% to Fire Resistance", -10)])
        self.assertEqual(search_filters([]), [])
