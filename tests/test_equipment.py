import base64
import unittest
import zlib
from dataclasses import replace

from pathcompanion import equipment
from pathcompanion.damage import differences, weapon_dps
from pathcompanion.db import open_database
from pathcompanion.item import parse_item
from pathcompanion.pob import Build, PobError, Skill, parse_build, parse_pob_item
from pathcompanion.upgrades import character_resistances
from pathcompanion.verdict import outfit_now
from test_item import BOW, RING

XML = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
<Build level="90" className="Ranger" ascendClassName="Deadeye"/>
<Items activeItemSet="2">
<Item id="1">
Rarity: RARE
Old Song
Obliterator Bow
Item Level: 80
Implicits: 1
50% reduced Projectile Range
100% increased Physical Damage
</Item>
<Item id="2">
Rarity: RARE
Old Grasp
Ruby Ring
Unique ID: abc
Item Level: 80
LevelReq: 60
Implicits: 2
{rune}+5% to Chaos Resistance
{range:0.5}+(20-30)% to Fire Resistance
{prefix}+60 to maximum Life
{disabled}+99 to maximum Life
Corrupted
<ModRange id="1" range="0.5"/></Item>
<ItemSet id="1"><Slot name="Ring 1" itemId="1"/></ItemSet>
<ItemSet id="2"><Slot name="Weapon 1" itemId="1"/><Slot name="Ring 1" itemId="2"/><Slot name="Ring 2" itemId="0"/></ItemSet>
</Items>
</PathOfBuilding2>"""


def encode(xml):
    return base64.urlsafe_b64encode(zlib.compress(xml.encode())).decode()


class PobTest(unittest.TestCase):
    def test_reads_code_and_xml(self):
        for text in (XML, encode(XML), encode(XML).rstrip("=") + "\n"):
            build = parse_build(text)
            self.assertEqual((build.class_name, build.ascendancy, build.level), ("Ranger", "Deadeye", 90))
            self.assertEqual(list(build.equipment), ["Weapon 1", "Ring 1"])

    def test_rejects_bad_input(self):
        bomb = base64.urlsafe_b64encode(zlib.compress(b"a" * 30_000_000)).decode()
        for text in ("", "hola mundo!", "abcd", encode(XML)[:-40], bomb, "<PathOfBuilding/>", "<otro/>",
                     '<!DOCTYPE x [<!ENTITY a "b">]><PathOfBuilding2/>', XML.replace('level="90"', 'level="x"')):
            with self.subTest(text[:30]), self.assertRaises(PobError):
                parse_build(text)

    def test_item(self):
        ring = parse_pob_item(parse_build(XML).equipment["Ring 1"])
        self.assertEqual((ring.name, ring.base, ring.level, ring.flags), ("Old Grasp", "Ruby Ring", 80, ["Corrupted"]))
        self.assertEqual(ring.totals, {"Life": 60, "Elemental Res.": 25, "Chaos Res.": 5})
        self.assertTrue(ring.approximate)

    def test_catalysts_boost_only_their_modifiers(self):
        text = ("Rarity: RARE\nOld Loop\nTopaz Ring\nCatalyst: Esh's\nCatalystQuality: 10\nImplicits: 1\n{tags:lightning,resistance}{range:0}+(20-30)% to Lightning Resistance\n"
                "{tags:fire,lightning}{range:1}+(9-11)% to all Elemental Resistances\n{tags:lightning}+17% to Lightning Resistance\n{tags:fire}+30% to Fire Resistance\n"
                "{tags:lightning}Adds 1 to 29 Lightning damage to Attacks\n+9 to Dexterity")
        lines = ["+22% to Lightning Resistance", "+12% to all Elemental Resistances", "+18% to Lightning Resistance", "+30% to Fire Resistance",
                 "Adds 1 to 31 Lightning damage to Attacks", "+9 to Dexterity"]
        self.assertEqual([line for m in parse_pob_item(text).modifiers for line in m.lines], lines)

    def test_chosen_options_are_kept_and_counted(self):
        spec = """<Tree activeSpec="1"><Spec nodes="7855,61559"><Overrides><VariantOverride nodeId="7855" effectId="47471"/>
                  <VariantOverride nodeId="61559" effectId="29191"/></Overrides></Spec></Tree>"""
        with open_database(":memory:") as db:
            equipment.import_build(db, "Prueba", parse_build(XML.replace("<Items ", spec + "<Items ")))
            me = equipment.load_character(db, equipment.active_character(db))[1]
        self.assertEqual(me.choices, {7855: 47471, 61559: 29191})
        chosen, plain = character_resistances(me).values, character_resistances(replace(me, choices={})).values
        self.assertEqual({e: chosen[e] - plain[e] for e in plain}, {"Fire": 5, "Cold": 0, "Lightning": 0, "Chaos": 0})
        self.assertEqual(outfit_now(me).has(0, 1)[2] - outfit_now(replace(me, choices={})).has(0, 1)[2], 5)


class EquipmentTest(unittest.TestCase):
    def test_gems_repeated_by_path_of_building_count_once(self):
        # Al importar varias veces sin borrar las gemas anteriores, Path of Building las deja todas.
        first, last = Skill("A", ["x"], 10), Skill("A", ["x", "y"], 12)
        character = equipment.import_build(self.db, "Repeated", Build("Ranger", "", 70, {}, {}, [first, Skill("B", [], 5), last]))
        self.assertEqual(equipment.load_character(self.db, character)[1].skills, [Skill("B", [], 5), last])

    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        equipment.import_build(self.db, "Prueba", parse_build(XML))
        self.character = equipment.active_character(self.db)

    def load(self):
        return equipment.load_equipment(self.db, self.character)

    def test_compare(self):
        self.assertEqual(differences(parse_item(RING), self.load()["Ring 1"]),
                         {"Life": -20, "Elemental Res.": 42, "Chaos Res.": 7})
        # Path of Building no exporta el DPS: se calcula con la base y sus modificadores.
        bow = self.load()["Weapon 1"]
        self.assertIsNone(bow.dps)
        self.assertAlmostEqual(differences(parse_item(BOW), bow)["DPS"], parse_item(BOW).dps[2] - weapon_dps(bow)[2])

    def test_equip_from_game_gives_dps(self):
        bow = parse_item(BOW)
        slot = equipment.slot_to_replace(bow, self.load())
        equipment.equip(self.db, self.character, slot, BOW)
        self.assertEqual(differences(bow, self.load()["Weapon 1"])["DPS"], 0)

    def test_ring_slots(self):
        ring = parse_item(RING)
        self.assertEqual(equipment.slot_to_replace(ring, self.load()), "Ring 2")
        equipment.equip(self.db, self.character, "Ring 2", RING.replace("Test Grasp", "Other Grasp"))
        self.assertIsNone(equipment.slot_to_replace(ring, self.load()))
        equipment.equip(self.db, self.character, "Ring 1", RING)
        self.assertEqual(equipment.slot_to_replace(ring, self.load()), "Ring 1")

    def test_one_hand_ignores_shield(self):
        wand = parse_item(BOW.replace("Item Class: Bows", "Item Class: Wands"))
        shield = parse_item("Item Class: Shields\nRarity: Normal\nTest Shield\n--------\nArmour: 1,100 (augmented)")
        self.assertEqual(shield.defences["Armour"], 1100)
        equipped = {"Weapon 1": wand, "Weapon 2": shield}
        self.assertEqual(equipment.slots_to_compare(wand, equipped), ["Weapon 1"])
        self.assertEqual(equipment.slots_to_compare(shield, equipped), ["Weapon 2"])
        new = parse_item(BOW.replace("Item Class: Bows", "Item Class: Wands").replace("Test Song", "New Song"))
        self.assertEqual(equipment.slot_to_replace(new, equipped), "Weapon 1")
        self.assertEqual(equipment.slot_to_replace(new, {"Weapon 1": wand}), "Weapon 1")

    def test_reimport_keeps_game_copy_until_pob_changes(self):
        equipment.equip(self.db, self.character, "Weapon 1", BOW)
        equipment.equip(self.db, self.character, "Ring 2", RING)
        equipment.import_build(self.db, "Prueba", parse_build(XML))
        self.assertEqual({s: i.name for s, i in self.load().items()},
                         {"Weapon 1": "Test Song", "Ring 1": "Old Grasp", "Ring 2": "Test Grasp"})
        equipment.import_build(self.db, "Prueba", parse_build(XML.replace("Old Song", "New Song")))
        self.assertEqual(self.load()["Weapon 1"].name, "New Song")
        equipment.import_build(self.db, "Prueba", parse_build(XML.replace('name="Ring 1" itemId="2"', 'name="Ring 1" itemId="0"')))
        self.assertNotIn("Ring 1", self.load())

    def test_only_one_active_character(self):
        equipment.import_build(self.db, "Otro", parse_build(XML))
        self.assertNotEqual(equipment.active_character(self.db), self.character)
