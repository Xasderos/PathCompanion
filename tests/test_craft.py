import re
import unittest

from pathcompanion.affixes import load_craft, load_data
from pathcompanion.craft import _find_goal, _Odds, _rarity, craft, percent
from pathcompanion.market import Prices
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
        self.assertIn("further tries at the desecration", recipe.summary)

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

    def test_a_hybrid_takes_one_place(self):
        lines = ["24% increased Armour", "+22 to maximum Life", "+100 to maximum Life", "90% increased Armour"]
        recipe = craft("Body Armours", "Rusted Cuirass", lines)
        self.assertNotIn("Not included", titles(recipe))
        self.assertIn("24% increased Armour / +22 to maximum Life", " ".join(detail for _, detail in recipe.steps))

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
        self.assertIn("not been measured", recipe.summary)
        self.assertNotIn("Odds per", "".join(d for _, d in recipe.steps))

    def test_percent(self):
        self.assertEqual([percent(p) for p in (0.254, 1 / 299, 0)], ["about 25%", "about 1 in 300", "less than 1 in a million"])

    def test_every_base_has_data(self):
        for item_class, bases in load_craft()["bases"].items():
            self.assertEqual(set(bases), set(load_data()["bases"][item_class]))


class RarityTest(unittest.TestCase):
    def test_easy_pieces_are_worth_crafting_and_hard_ones_point_to_trade(self):
        easy = craft("Helmets", "Rusted Greathelm", ["+125 to maximum Life"])
        self.assertEqual(easy.summary, "Effort: low. Worth crafting yourself")
        hard = craft(*RING, ["+30% to Fire Resistance", "+30% to Cold Resistance", "+92 to maximum Life", "+100 to maximum Mana"])
        self.assertIn("Effort: very high", hard.summary)
        self.assertIn("Buying it on trade", hard.summary)

    def test_gathers_everything_the_steps_use(self):
        for lines in (["+20% to Fire Resistance", "+60 to maximum Life"], CostTest.LINES, ["+92 to maximum Life", "+15% to Lightning and Chaos Resistances"]):
            recipe = craft(*RING, lines)
            materials = recipe.steps[0][1]
            for title, _ in recipe.steps[1:]:
                if not title.startswith(("Mark", "If a", "Divine", "Get")):
                    for name in re.findall(r"(?:Greater |Perfect )?Orb of \w+|(?:Greater |Lesser )?Essence of [\w ]+|Omen of \w+ Necromancy", title):
                        self.assertIn(name, materials)

    def test_avoids_perfect_orbs_and_greater_ones_for_low_items(self):
        self.assertNotIn("Perfect", titles(craft(*RING, CostTest.LINES)))
        self.assertNotIn("Greater", titles(craft(*RING, ["+10% to Fire Resistance", "+25 to maximum Life"])))

    def test_rarity(self):
        names = "Orb of Transmutation", "Exalted Orb", "Essence of the Body", "Greater Essence of the Body", "Perfect Essence of the Body", "Essence of Horror", "Perfect Exalted Orb"
        self.assertEqual([_rarity(n) for n in names], ["common", "uncommon", "uncommon", "rare", "very rare", "very rare", "extremely rare"])


class CostTest(unittest.TestCase):
    LINES = ["+38% to Fire Resistance", "+92 to maximum Life", "15% increased Rarity of Items found"]

    def prices(self, **changes):
        values = {f"{tier}{orb}": cost * price for tier, cost in (("", 1), ("Greater ", 3), ("Perfect ", 500)) for orb, price in (
            ("Orb of Transmutation", 0.2), ("Orb of Augmentation", 0.2), ("Regal Orb", 1), ("Exalted Orb", 1))}
        values |= {name: 1 for *_, rows in ((0, r) for r in load_craft()["essences"].values()) for name, *_ in rows}
        values |= {f"Omen of {side} Exaltation": 10 for side in ("Sinistral", "Dextral")}
        values |= {name.replace("_", " "): value for name, value in changes.items()}
        return Prices({k: v for k, v in values.items() if v is not None}, "exalted", {"exalted": 1.0}, "test")

    def test_guaranteed_piece_costs_its_materials(self):
        recipe = craft("Helmets", "Rusted Greathelm", ["+125 to maximum Life"], prices=self.prices())
        self.assertIn("Costs about 1.4 ex on average, counting each base as 0.25 ex for its rarity", recipe.summary)

    def test_prices_change_the_recipe(self):
        dear, cheap = (craft(*RING, self.LINES, prices=self.prices(Omen_of_Sinistral_Exaltation=p, Omen_of_Dextral_Exaltation=p)) for p in (1000, 0))
        self.assertNotIn("Exaltation", titles(dear))
        self.assertIn("Exaltation", titles(cheap))
        self.assertIn("Perfect Exalted Orb", titles(craft(*RING, self.LINES, prices=self.prices(
            Perfect_Exalted_Orb=0, Perfect_Orb_of_Transmutation=0, Perfect_Orb_of_Augmentation=0))))

    def test_picks_the_cheapest_essence_tier(self):
        line = ["+20 to maximum Life"]
        recipe = craft("Helmets", "Rusted Greathelm", line, prices=self.prices(**{"Lesser_Essence_of_the_Body": 50, "Essence_of_the_Body": 50}))
        self.assertIn("Use Greater Essence of the Body", titles(recipe))

    def test_desecration_always_leaves_a_slot(self):
        recipe = craft(*RING, ["+92 to maximum Life", "+15% to Lightning and Chaos Resistances"], prices=self.prices())
        self.assertNotIn("until the item is full", titles(recipe))
        self.assertIn("further tries at the desecration", recipe.summary)

    def test_missing_prices_and_weights(self):
        recipe = craft(*RING, self.LINES, prices=Prices({}, "exalted", {"exalted": 1.0}, "test"))
        self.assertIn("No cost estimate", recipe.summary)
        self.assertEqual(recipe.steps, craft(*RING, self.LINES).steps)
        self.assertNotIn("cost", craft(*RING, self.LINES).summary.lower())
        claw = next(iter(load_data()["bases"]["Claws"]))
        self.assertIn("effort is unknown", craft("Claws", claw, ["20% increased Attack Speed"], prices=self.prices()).summary)

    def test_request_rebuilds_the_recipe(self):
        recipe = craft(*RING, self.LINES, False)
        self.assertEqual(craft(*recipe.request), recipe)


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
