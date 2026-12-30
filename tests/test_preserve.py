import json
import unittest

from pathcompanion.builds import parse
from pathcompanion.damage import rearm, weapon_dps, weapon_placements
from pathcompanion.item import Item, Modifier
from pathcompanion.plan import make_plan
from pathcompanion.pob import Build, Skill
from pathcompanion.preserve import losses, preserve
from pathcompanion.settings import DEFAULTS
from pathcompanion.trade import build_query, sample
from test_plan import TREE, grow

SWORD = "Metadata/Items/Gems/SkillGemEviscerate"
SPELL = "Metadata/Items/Gems/SkillGemFireball"
SHORT = dict.fromkeys(("Fire", "Cold", "Lightning", "Chaos"), 50)  # falta mucho de todo


def rare(item_class, base, *lines, **fields):
    return Item(item_class, "Rare", f"Old {base}", base, modifiers=[Modifier("", lines=[line]) for line in lines], **fields)


def person(worn, gem=SWORD, level=70):
    return Build("Duelist", "", level, worn, {}, [Skill(gem, level=10)])


class PreserveTest(unittest.TestCase):
    def ring(self, *mine, asked=(), need=SHORT, **options):
        me = person({"Weapon 1": rare("Two Hand Swords", "Claymore"), "Ring 1": rare("Rings", "Iron Ring", *mine)})
        return preserve(me, "Ring 1", "Rings", "Iron Ring", list(asked), 70, need, [SWORD], **options)

    def test_asks_for_what_the_old_piece_gives(self):
        found = self.ring("+30% to Fire Resistance", "+12 to Strength", "+40 to maximum Mana", asked=["+20 to Intelligence"])
        self.assertEqual(found.lines, ["+20 to Intelligence", "+30% to Fire Resistance", "+12 to Strength"])
        self.assertEqual((found.added, found.lost), (found.lines[1:], []))

    def test_attributes_come_on_top_of_what_it_gives(self):
        found = self.ring("+5 to Intelligence", extra={"Intelligence": 20})
        self.assertEqual((found.lines, found.missing), (["+25 to Intelligence"], {}))
        self.assertGreater(self.ring(extra={"Intelligence": 200}).missing["Intelligence"], 100)

    def test_only_the_resistances_that_do_something(self):
        need = SHORT | {"Fire": -18, "Cold": -40}  # sobran 18 y 40
        self.assertEqual(self.ring("+30% to Fire Resistance", "+36% to Cold Resistance", need=need).lines, ["+12% to Fire Resistance"])

    def test_says_what_does_not_fit(self):
        found = self.ring("+30% to Fire Resistance", "+20% to Cold Resistance", "+12 to Strength", asked=["+20 to Intelligence", "+20 to Dexterity"])
        self.assertEqual(len(found.lines), 3)  # tres sufijos
        self.assertEqual(found.lost, ["20% Cold Resistance", "12 Strength"])

    def test_raises_what_is_already_asked(self):
        found = self.ring("+30% to Fire Resistance", asked=["+10% to Fire Resistance"])
        self.assertEqual((found.lines, found.added), (["+30% to Fire Resistance"], ["+30% to Fire Resistance"]))

    def test_damage_that_the_build_uses(self):
        line = "Adds 5 to 15 Fire damage to Attacks"
        self.assertEqual(self.ring(line).lines, [line])
        self.assertEqual(self.ring("20% increased Cast Speed").lines, [])  # la build solo ataca
        self.assertEqual(self.ring(line, asked=["Adds 10 to 20 Fire damage to Attacks"]).added, [])  # ya da más

    def test_weapons_keep_their_dps(self):
        sword = rare("Two Hand Swords", "Claymore", "100% increased Physical Damage")
        found = preserve(person({"Weapon 1": sword}), "Weapon 1", "Two Hand Swords", "Claymore", ["+20 to Strength"], 70, SHORT, [SWORD])
        self.assertEqual((found.least_dps, found.lines), (int(weapon_dps(sword)[2]), ["+20 to Strength"]))
        caster = preserve(person({"Weapon 1": sword}, SPELL), "Weapon 1", "Two Hand Swords", "Claymore", [], 70, SHORT, [SPELL])
        self.assertEqual(caster.least_dps, 0)
        # A un arma a una mano no se le puede pedir lo mismo.
        self.assertEqual(preserve(person({"Weapon 1": sword}), "Weapon 1", "One Hand Swords", "Shortsword", [], 70, SHORT, [SWORD]).least_dps, 0)

    def test_the_maximum_resistance_is_only_mentioned(self):
        found = self.ring("+3% to Maximum Fire Resistance")
        self.assertEqual((found.lines, found.lost), ([], ["3% maximum Fire Resistance"]))

    def test_empty_slot_and_uniques(self):
        self.assertEqual(preserve(person({}), "Ring 1", "Rings", "Iron Ring", ["+20 to Intelligence"], 70, SHORT).added, [])
        me = person({"Ring 1": rare("Rings", "Iron Ring", "+30% to Fire Resistance", "+12 to Strength")})
        unique = Item("Rings", "Unique", "X", "Iron Ring", modifiers=[Modifier("", lines=["+10% to Fire Resistance"])])
        self.assertEqual(losses(me, "Ring 1", unique, SHORT), ["20% Fire Resistance", "12 Strength"])


class PlanTest(unittest.TestCase):
    def steps(self, me, *slots, **options):
        data = parse(json.dumps({"name": "Meta", "passives": [], "inventory_slots": list(slots), "skills": [{"id": SWORD}]}).encode())
        return [s for p in make_plan(me, data, **{"goal": 75, "keep_stats": True, **options}).phases for s in p.steps]

    def test_gear_steps_search_for_it(self):
        ring = {"inventory_id": "Ring1", "additional_text": "Iron Ring\n+20 to Intelligence"}
        me = person({"Ring 1": rare("Rings", "Iron Ring", "+30% to Fire Resistance")})
        asked = [[m.lines[0] for m in next(s for s in self.steps(me, ring, keep_stats=keep) if s.key.startswith("gear:")).search.modifiers] for keep in (False, True)]
        self.assertEqual(asked, [["+20 to Intelligence"], ["+20 to Intelligence", "+30% to Fire Resistance"]])

    def test_low_levels_do_not_have_to_keep_it_all(self):
        ring = {"inventory_id": "Ring1", "additional_text": "Iron Ring\n+8 to Intelligence"}
        me = person({"Ring 1": rare("Rings", "Iron Ring", "+40% to Fire Resistance")}, level=10)  # a este nivel basta con 5
        step = next(s for s in self.steps(me, ring) if s.key.startswith("gear:"))
        self.assertEqual([m.lines[0] for m in step.search.modifiers], ["+8 to Intelligence", "+5% to Fire Resistance"])

    def test_attribute_steps_say_which_piece_to_change(self):
        # Le falta destreza para el casco: cambiar el anillo vacío no quita nada.
        me = person({"Helmet": rare("Helmets", "Decorated Helm"), "Ring 1": rare("Rings", "Iron Ring", "+30% to Fire Resistance"),
                     "Amulet": rare("Amulets", "Jade Amulet", "+30% to Cold Resistance")})
        me.passives = grow(TREE.starts["Duelist"], 3)
        step = next(s for s in self.steps(me, goal=0) if s.key.startswith("shortage:"))
        self.assertIn("Change Ring 2, which is empty", [text for text, _ in step.lines])
        me.equipment["Ring 2"] = rare("Rings", "Iron Ring", "+30% to Fire Resistance", "+25% to Cold Resistance", "+20% to Lightning Resistance")
        step = next(s for s in self.steps(me, goal=0) if s.key.startswith("shortage:"))
        self.assertIn("Change Ring 1, Old Iron Ring", [text for text, _ in step.lines])
        self.assertIn("+30% to Fire Resistance", [m.lines[0] for m in step.search.modifiers])

    def test_the_search_asks_for_the_dps(self):
        weapon = {"inventory_id": "Weapon1", "additional_text": "Claymore\n+20 to Strength"}
        sword = rare("Two Hand Swords", "Claymore", "100% increased Physical Damage")
        step = next(s for s in self.steps(person({"Weapon 1": sword}), weapon) if s.key.startswith("gear:"))
        least = int(weapon_dps(sword)[2])
        self.assertIn(f"At least {least} DPS", [text for text, _ in step.lines])
        found = sample(step.search, DEFAULTS)
        self.assertEqual(build_query(step.search, found.entries)["filters"]["equipment_filters"], {"filters": {"dps": {"min": least}}})
        found.entries[0].active = False
        self.assertNotIn("equipment_filters", build_query(step.search, found.entries)["filters"])


class WeaponsTest(unittest.TestCase):
    ONE = "One Hand Swords", "Shortsword"

    def test_dps_is_calculated_when_the_text_lacks_it(self):
        # Claymore: 79 de daño físico medio y 1,2 ataques por segundo.
        self.assertAlmostEqual(weapon_dps(rare("Two Hand Swords", "Claymore"))[2], 94.8)
        physical, other, total = weapon_dps(rare("", "Claymore", "100% increased Physical Damage", "Adds 5 to 15 Fire Damage"))
        self.assertEqual([round(n, 3) for n in (physical, other, total)], [189.6, 12, 201.6])
        self.assertIsNone(weapon_dps(rare("Rings", "Iron Ring")))

    def test_every_hand_of_every_set(self):
        me = person({"Weapon 1": rare(*self.ONE), "Weapon 2": rare(*self.ONE), "Weapon 1 Swap": rare("Two Hand Swords", "Claymore")})
        found = {p.slot: p for p in weapon_placements(me, rare(*self.ONE, "100% increased Physical Damage"), [SWORD])}
        self.assertEqual(set(found), {"Weapon 1", "Weapon 2", "Weapon 1 Swap", "Weapon 2 Swap"})
        # Con dos iguales se alternan: doblar una sube la media la mitad.
        for slot, changed in (("Weapon 1", 0), ("Weapon 2", 1)):
            self.assertAlmostEqual(found[slot].percent, 50)
            hands = found[slot].skills[0].hands
            self.assertAlmostEqual(hands[changed][2], 2 * hands[changed][1])
            self.assertAlmostEqual(hands[1 - changed][2], hands[1 - changed][1])
        self.assertEqual(found["Weapon 2 Swap"].removed.base, "Claymore")  # no cabe junto a una a dos manos
        self.assertEqual(weapon_placements(me, rare("Rings", "Iron Ring")), [])

    def test_two_handed_weapons_take_both_hands(self):
        worn = {"Weapon 1": rare(*self.ONE), "Weapon 2": rare(*self.ONE)}
        changed, removed = rearm(worn, "Weapon 1", rare("Two Hand Swords", "Claymore"))
        self.assertEqual((set(changed), removed), ({"Weapon 1"}, worn["Weapon 2"]))
        self.assertIsNone(rearm(worn, "Weapon 1", rare("Two Hand Swords", "Claymore"), True)[1])
        quiver = {"Weapon 1": rare("Bows", "Crude Bow")}
        self.assertIsNone(rearm(quiver, "Weapon 2", rare("Quivers", "Broadhead Quiver"))[1])
