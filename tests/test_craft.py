import unittest

from pathcompanion.affixes import load_craft, load_data
from pathcompanion.craft import _find_goal, _Odds, craft, percent
from pathcompanion.plan import make_plan
from pathcompanion.pob import Build
from test_plan import build, steps

RING = "Rings", "Sapphire Ring"


def titles(recipe):
    return "\n".join(title for title, _ in recipe.steps)


class CraftTest(unittest.TestCase):
    def test_uses_the_cheapest_essence_that_is_enough(self):
        self.assertIn("Use Lesser Essence of the Body", titles(craft("Helmets", "Rusted Greathelm", ["+20 to maximum Life"])))
        recipe = craft("Helmets", "Rusted Greathelm", ["+125 to maximum Life"])
        self.assertIn("Use Greater Essence of the Body", titles(recipe))
        self.assertNotIn("Exalted", titles(recipe))

    def test_only_one_crafted_and_one_desecrated_modifier(self):
        lines = ["10% increased maximum Life", "+100 to maximum Life", "+15% to Lightning and Chaos Resistances", "+15% to Fire and Chaos Resistances"]
        recipe = craft("Body Armours", "Rusted Cuirass", lines)
        text = titles(recipe)
        self.assertEqual(text.count("Essence"), 1)
        self.assertIn("Perfect Essence of the Body with an Omen of Sinistral Crystallisation", text)
        self.assertIn("Regal Orb", text)
        self.assertEqual(text.count("Necromancy"), 1)
        self.assertIn(lines[3], dict(recipe.steps)["Not included"])
        self.assertIn("not counting the desecration", recipe.summary)

    def test_abyss_omen_only_on_weapons_and_jewellery(self):
        line = ["+15% to Lightning and Chaos Resistances"]
        self.assertIn("Omen of the Sovereign", titles(craft(*RING, line)))
        self.assertNotIn("Sovereign", titles(craft("Body Armours", "Rusted Cuirass", line)))

    def test_bloodforged(self):
        recipe = craft("Boots", "Rough Greaves", ["Immune to Chill", "30% increased Movement Speed"])
        self.assertIn("Bloodvial of Eldra", titles(recipe))
        self.assertIn("item level 65", titles(recipe))

    def test_low_items_do_not_ask_for_greater_orbs(self):
        text = titles(craft(*RING, ["+10% to Fire Resistance", "+25 to maximum Life"]))
        self.assertNotIn("Greater Orb", text)
        self.assertIn("Gnawed Collarbone", text)

    def test_nothing_to_craft(self):
        self.assertIsNone(craft(*RING, ["Nonsense"]))
        self.assertIsNone(craft("Rings", "Unknown Ring", ["+25 to maximum Life"]))
        self.assertIsNone(craft("Life Flasks", "Lesser Life Flask", ["+25 to maximum Life"]))

    def test_never_more_than_three_per_side(self):
        recipe = craft(*RING, [f"+30% to {e} Resistance" for e in ("Fire", "Cold", "Lightning")] + ["+20 to Strength"])
        self.assertIn("+20 to Strength", dict(recipe.steps)["Not included"])

    def test_odds(self):
        odds = _Odds(*RING, 75)
        life = _find_goal(*RING, "+90 to maximum Life")
        mana = _find_goal(*RING, "+100 to maximum Mana")
        self.assertEqual((life.side, mana.side), ("prefix", "prefix"))
        plain, greater = (odds.one_of("prefix", [life], floor) for floor in (0, 35))
        self.assertTrue(0 < plain < greater < 1)
        self.assertAlmostEqual(odds.all_of("prefix", [life], [35]), greater)
        # Con más intentos sube, y pedir dos es más difícil que pedir uno.
        one, both = odds.all_of("prefix", [life], [35, 35]), odds.all_of("prefix", [life, mana], [35, 35])
        self.assertTrue(both < greater < one < 2 * greater)
        self.assertEqual(odds.all_of("prefix", [life, mana], [35]), 0)

    def test_minimum_level_never_excludes_a_modifier(self):
        odds = _Odds(*RING, 75)
        tiers = _find_goal(*RING, "+90 to maximum Life").tiers
        self.assertEqual([i for i, _ in odds._weights(tiers, 100)], [max(i for i, t in enumerate(tiers) if t.level <= 75)])

    def test_unknown_weights_give_no_odds(self):
        recipe = craft("Claws", next(iter(load_data()["bases"]["Claws"])), ["20% increased Attack Speed", "100% increased Physical Damage"])
        self.assertIn("No odds", recipe.summary)
        self.assertNotIn("Odds per", "".join(d for _, d in recipe.steps))

    def test_percent(self):
        self.assertEqual([percent(p) for p in (0.254, 1 / 299, 0)], ["about 25%", "about 1 in 300", "less than 1 in a million"])

    def test_every_base_has_data(self):
        for item_class, bases in load_craft()["bases"].items():
            self.assertEqual(set(bases), set(load_data()["bases"][item_class]))


class PlanCraftTest(unittest.TestCase):
    def test_rare_gear_explains_how_to_craft_it(self):
        data = build({}, inventory_slots=[
            {"inventory_id": "Ring1", "additional_text": "Rare Ring\nSapphire Ring\n+30% to Fire Resistance\n+80 to maximum Life"},
            {"inventory_id": "Belt1", "unique_name": "Headhunter"}])
        me = Build("Ranger", "", 80, {}, {}, [])
        found = {s.title: s.craft for s in steps(make_plan(me, data, crafting=True)) if s.key.startswith("gear:")}
        self.assertEqual({bool(recipe) for title, recipe in found.items() if "Ring" in title}, {True})
        self.assertFalse(any(recipe for title, recipe in found.items() if "Headhunter" in title))
        self.assertFalse(any(s.craft for s in steps(make_plan(me, data))))


if __name__ == "__main__":
    unittest.main()
