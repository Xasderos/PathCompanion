import unittest

from pathcompanion.clipboard import KeyPressGate
from pathcompanion.item import parse_item, plain_line

BOW = """Item Class: Bows
Rarity: Rare
Test Song
Obliterator Bow
--------
Quality: +20% (augmented)
Physical Damage: 100-200 (augmented)
Cold Damage: 20-40 (cold)
Attacks per Second: 1.50 (augmented)
--------
Requires: Level 78, 163 Dex
--------
Sockets: S S 
--------
Item Level: 82
--------
20% increased Physical Damage (rune)
--------
{ Implicit Modifier }
50% reduced Projectile Range
--------
{ Fractured Prefix Modifier "Flaring" (Tier: 1) — Damage, Physical, Attack }
Adds 30(20-40) to 60(40-60) Physical Damage
{ Prefix Modifier "Champion's" (Tier: 4) — Damage, Physical, Attack }
47(45-54)% increased Physical Damage
+111(98-123) to Accuracy Rating
{ Crafted Suffix Modifier "of the Essence" — Attack }
+2 to Level of all Attack Skills
--------
Corrupted
--------
Fractured Item
--------
Note: ~b/o 1 divine
"""

RING = """Item Class: Rings
Rarity: Rare
Test Grasp
Ruby Ring
--------
Requires: Level 65
--------
Item Level: 82
--------
{ Implicit Modifier — Fire }
+25(20-30)% to Fire Resistance
--------
{ Prefix Modifier "Hale" (Tier: 9) — Life }
+40(30-50) to maximum Life
{ Suffix Modifier "of A" (Tier: 1) — Elemental, Resistance }
+10(8-12)% to all Elemental Resistances
{ Suffix Modifier "of B" (Tier: 1) — Resistance }
+12% to Cold and Chaos Resistances
{ Suffix Modifier "of C" (Tier: 1) — Resistance }
+1% to Maximum Fire Resistance
"""


class ItemTest(unittest.TestCase):
    def test_headers_with_either_dash(self):
        """El juego ha escrito las cabeceras con guion largo y con corto."""
        for dash in "—–-":
            item = parse_item("Item Class: Rings\nRarity: Rare\nDoom Loop\nPrismatic Ring\n--------\nItem Level: 78\n--------\n"
                              f"{{ Implicit Modifier {dash} Elemental, Resistance }}\n+8(7-10)% to all Elemental Resistances {dash} Unscalable Value\n--------\n"
                              f'{{ Suffix Modifier "of the Rune" (Tier: 2) {dash} Elemental }}\n+39(36-40)% to Lightning Resistance')
            self.assertEqual([(m.kind, m.name, m.tier) for m in item.modifiers], [("Implicit Modifier", "", None), ("Suffix Modifier", "of the Rune", 2)])
            self.assertEqual(item.totals, {"Elemental Res.": 63})
            self.assertEqual(plain_line(item.modifiers[0].lines[0]), "+8% to all Elemental Resistances")

    def test_weapon(self):
        item = parse_item(BOW.replace("\n", "\r\n"))
        self.assertEqual((item.name, item.base, item.level, item.sockets), ("Test Song", "Obliterator Bow", 82, "S S"))
        self.assertEqual(item.dps, (225, 45, 270))
        self.assertEqual(item.open_affixes, (1, 2))
        self.assertEqual(item.flags, ["Corrupted", "Fractured Item"])
        self.assertEqual([m.kind for m in item.modifiers[:2]], ["rune", "Implicit Modifier"])
        flaring = item.modifiers[2]
        self.assertEqual((flaring.tier, flaring.roll), (1, 75))
        self.assertEqual(len(item.modifiers[3].lines), 2)
        self.assertIsNone(item.modifiers[4].tier)

    def test_totals(self):
        item = parse_item(RING)
        self.assertEqual(item.totals, {"Life": 40, "Elemental Res.": 67, "Chaos Res.": 12})
        self.assertEqual(item.open_affixes, (2, 0))
        self.assertIsNone(item.dps)

    def test_simple_items(self):
        item = parse_item("Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 3/20\n--------\nAugments a rare item")
        self.assertEqual((item.name, item.base), ("Exalted Orb", ""))
        self.assertEqual(item.properties, [("Stack Size", "3/20")])
        self.assertIsNone(item.open_affixes)

    def test_unique_flavour_text_is_not_a_modifier(self):
        head = "Item Class: Sceptres\nRarity: Unique\nTest Name\nTest Base\n--------\nSpirit: 100\n--------\nItem Level: 80\n--------\n"
        skill = "Grants Skill: Level 11 Test\n--------\n10% increased Damage (rune)\n--------\n"
        story = "--------\nUna historia de 3 reyes,\ny su final.\n--------\nPlace into a Socket.\n--------\nCorrupted\n"
        expected = ["Grants Skill: Level 11 Test", "10% increased Damage", "+30 to maximum Life", "Cannot be Frozen"]
        for mods in ("+30 to maximum Life\nCannot be Frozen\n",
                     "{ Unique Modifier — Life }\n+30 to maximum Life\n{ Unique Modifier }\nCannot be Frozen\n"):
            item = parse_item(head + skill + mods + story)
            self.assertEqual([line for m in item.modifiers for line in m.lines], expected)
            self.assertEqual(item.flags, ["Corrupted"])
        self.assertEqual(parse_item(head + "Unidentified\n" + story).modifiers, [])

    def test_rejects_other_text(self):
        for text in ("", "una contraseña", "Item Class: Bows", BOW + "x" * 20_000):
            self.assertIsNone(parse_item(text))


class GateTest(unittest.TestCase):
    def test_held_key_reads_once(self):
        gate = KeyPressGate()
        held = [0, 0.6] + [0.6 + i * 0.04 for i in range(1, 50)]
        self.assertEqual(sum(map(gate.accept, held)), 1)
        self.assertTrue(gate.accept(10))
