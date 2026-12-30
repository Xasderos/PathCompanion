import json
import random
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pathcompanion.affixes import load_data, load_pool, template
from pathcompanion.builds import parse
from pathcompanion.craft import read_goals
from pathcompanion.craftguide import BUDGETS, Aim, Session, _Craft, choose_aim, finish, make_guide, used_between
from pathcompanion.crafting import Crafting
from pathcompanion.db import open_database
from pathcompanion.item import Item, Modifier, parse_item
from pathcompanion.market import Prices
from pathcompanion.plan import make_plan
from pathcompanion.pob import Build
from pathcompanion.settings import DEFAULTS, LIMITS
from test_item import RING as RING_TEXT

RING = "Rings", "Sapphire Ring"
FIRE, LIFE, RARITY, COLD = "+38% to Fire Resistance", "+92 to maximum Life", "15% increased Rarity of Items found", "+30% to Cold Resistance"


def affix(side, line, tier=-1, state=""):
    """Un modificador de ese anillo como lo copia el juego con Ctrl+Alt+C. «tier»: 0 el peor, -1 el mejor."""
    tiers = next(t for t in getattr(load_pool(load_data()["bases"][RING[0]][RING[1]]), side) if len(t[0].lines) == 1 and template(t[0].lines[0]) == template(line))
    tier %= len(tiers)
    return Modifier(f"{state}{side.capitalize()} Modifier", tiers[tier].name, len(tiers) - tier, [re.sub(r"\((-?[\d.]+)-", r"\1(\1-", tiers[tier].lines[0])])


def ring(rarity, *modifiers, level=80, **fields):
    return Item(RING[0], rarity, "Doom Loop" if rarity == "Rare" else RING[1], RING[1] if rarity == "Rare" else "", level=level, modifiers=list(modifiers), **fields)


def aim(*lines, key="gear", base=RING[1], final=True):
    return Aim(key, "Ring 1", RING[0], base, lines, final)


JUNK = [affix("suffix", "+5 to Dexterity", 0), affix("suffix", "+5 to Intelligence", 0), affix("suffix", "+5 to Strength", 0)]


class GuideTest(unittest.TestCase):
    def test_costs_match_playing_it_out(self):
        goals, _, _ = read_goals(*RING, [FIRE, LIFE])
        craft = _Craft(*RING, 80, goals)
        values, actions, _ = finish(craft.solve(2, craft.start))
        chance, spent, games = random.Random(1), 0, 3000
        for _ in range(games):
            state = craft.start
            while craft.hits(state) < 2:
                if action := actions[state]:
                    spent += action.cost
                    state = chance.choices([new for _, new in action.outcomes], [p for p, _ in action.outcomes])[0]
                else:
                    spent, state = spent + craft.cost("base"), craft.start
        self.assertAlmostEqual(spent / games / values[craft.start], 1, delta=0.08)

    def test_probabilities_add_up(self):
        goals, _, _ = read_goals(*RING, [FIRE, LIFE, RARITY, "+15% to Lightning and Chaos Resistances"])
        craft = _Craft(*RING, 80, goals)
        finish(craft.explore(craft.start))
        for state, actions in craft.actions.items():
            self.assertTrue(all(craft.count(side) <= (3, 1, 3)[state[0]] for side in state[1:]), state)
            for action in actions:
                self.assertAlmostEqual(sum(p for p, _ in action.outcomes), 1, msg=(state, action.title))

    def test_a_normal_base_starts_with_a_transmutation(self):
        guide = make_guide(ring("Normal"), aim(FIRE, LIFE))
        self.assertIn("Orb of Transmutation", guide.step[0])
        self.assertEqual(guide.headline, "Go for 2 of 2 modifiers")
        self.assertTrue(guide.outcomes and guide.path)

    def test_the_budget_decides_how_far_to_go(self):
        wanted = [make_guide(ring("Normal"), aim(FIRE, LIFE, RARITY), budget).headline for budget in (1, 50, 0)]
        self.assertEqual(wanted, ["Do not craft it with this budget", "Go for 2 of 3 modifiers", "Go for 3 of 3 modifiers"])
        spent = make_guide(ring("Rare", affix("prefix", LIFE), JUNK[0]), aim(FIRE, LIFE), 50, 50)
        self.assertEqual((spent.headline, spent.step), ("Stop: the budget is spent", None))

    def test_stops_when_it_is_done(self):
        guide = make_guide(ring("Rare", affix("prefix", LIFE), affix("suffix", FIRE)), aim(FIRE, LIFE), 100)
        self.assertTrue(guide.done)
        self.assertEqual((guide.step, {status for _, status, _ in guide.goals}), (None, {"hit"}))

    def test_starts_over_when_the_item_is_worse_than_a_new_base(self):
        guide = make_guide(ring("Rare", *JUNK), aim(FIRE, COLD), 2500)
        self.assertIn("start over", guide.headline)
        self.assertEqual(guide.materials, ("base",))

    def test_a_low_tier_takes_the_place(self):
        guide = make_guide(ring("Rare", affix("prefix", LIFE), affix("suffix", FIRE, 0)), aim(FIRE, LIFE))
        self.assertIn((FIRE, "worse"), [goal[:2] for goal in guide.goals])

    def test_fractured_modifiers_are_never_removed(self):
        goals, _, _ = read_goals(*RING, [FIRE, LIFE])
        craft = _Craft(*RING, 80, goals, fixed=(((True,), 0), ((False,), 1)))
        state = 2, ((1,), 0), ((0,), 1)
        self.assertEqual(craft.remove(state), [])
        self.assertTrue(make_guide(ring("Rare", affix("prefix", LIFE, state="Fractured "), JUNK[0]), aim(FIRE, LIFE)).step)

    def test_items_that_cannot_be_crafted(self):
        self.assertIn("cannot be changed", make_guide(ring("Rare", *JUNK, flags=["Corrupted"]), aim(FIRE)).headline)
        self.assertEqual(make_guide(ring("Rare", flags=["Unidentified"]), aim(FIRE)).headline, "Identify it first")
        self.assertIn("Ctrl+Alt+C", make_guide(ring("Rare", Modifier("", lines=["+5 to Strength"])), aim(FIRE)).headline)
        low = make_guide(ring("Normal", level=1), aim(LIFE))
        self.assertEqual(low.headline, "Do not craft this one")
        self.assertIn("Needs item level", low.goals[0][2])

    def test_the_implicit_does_not_count(self):
        self.assertTrue(make_guide(ring("Normal", Modifier("Implicit Modifier", lines=["+25% to Cold Resistance"])), aim(FIRE)).step)

    def test_prices_change_the_costs(self):
        class Cheap(dict):
            def get(self, name, default=None):
                return 0.001

        prices = Prices(Cheap(), "divine", {"exalted": 100}, "poe.ninja")
        self.assertLess(make_guide(ring("Normal"), aim(FIRE, LIFE), 0, 0, prices).left, make_guide(ring("Normal"), aim(FIRE, LIFE)).left)

    def test_copied_text_from_the_game(self):
        item = parse_item(RING_TEXT)
        self.assertTrue(make_guide(item, Aim("a", "Ring 1", "Rings", "Ruby Ring", (LIFE, FIRE)), 100).headline)

    def test_picks_the_piece_that_suits_the_item(self):
        final, meanwhile = aim(LIFE, FIRE, key="final"), aim("+20 to maximum Life", "+8% to Fire Resistance", key="stand-in", final=False)
        self.assertEqual(choose_aim([meanwhile, final], ring("Normal")).key, "final")
        self.assertEqual(choose_aim([final, meanwhile], ring("Normal", level=15)).key, "stand-in")


class SpendingTest(unittest.TestCase):
    def test_works_out_what_was_used(self):
        life, fire, dex = affix("prefix", LIFE), affix("suffix", FIRE), JUNK[0]
        magic, rare = ring("Magic", life), ring("Rare", life, dex)
        for before, after, used in (
                (ring("Normal"), magic, ("Orb of Transmutation",)), (magic, ring("Magic", life, dex), ("Orb of Augmentation",)),
                (magic, rare, ("Regal Orb",)), (rare, ring("Rare", life, dex, fire), ("Exalted Orb",)), (rare, ring("Rare", life, fire), ("Chaos Orb",)),
                (rare, ring("Rare", life), ("Orb of Annulment",)), (rare, rare, ()),
                (rare, ring("Magic", life), None), (rare, ring("Rare", life, dex, level=79), None), (rare, ring("Rare", *JUNK[1:]), None)):
            self.assertEqual(used_between(before, after), used)
        self.assertEqual(used_between(rare, ring("Rare", life, dex, fire), ("Greater Exalted Orb", "Omen of Dextral Exaltation")),
                         ("Greater Exalted Orb", "Omen of Dextral Exaltation"))

    def test_another_rare_is_another_piece(self):
        other = ring("Rare", affix("prefix", LIFE), JUNK[0])
        other.name = "Other Loop"
        self.assertIsNone(used_between(ring("Rare", affix("prefix", LIFE), JUNK[0]), other))

    def test_a_new_base_keeps_the_count_until_it_is_done(self):
        session = Session(ring("Normal"))
        self.assertTrue(session.follow(ring("Rare", *JUNK)))
        self.assertTrue(session.follow(ring("Normal")))
        self.assertIn(("another base", 1), session.history())
        session.item, session.done = ring("Rare", *JUNK), True
        self.assertFalse(session.follow(ring("Normal")))


class CraftingTest(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        plan = SimpleNamespace(phases=[SimpleNamespace(steps=[
            SimpleNamespace(key="gear", title="Ring 1", optional=False, craft=SimpleNamespace(request=(*RING, [LIFE, FIRE], True))),
            SimpleNamespace(key="belt", title="Belt", optional=False, craft=SimpleNamespace(request=("Belts", "Heavy Belt", [LIFE], True))),
            SimpleNamespace(key="tree", title="Tree", optional=False, craft=None)])])
        self.crafting = Crafting(lambda: SimpleNamespace(execute=self.db.execute, close=lambda: None), SimpleNamespace(load=lambda: SimpleNamespace(plan=plan)),
                                 SimpleNamespace(materials=lambda done: False))

    def guide(self, item):
        """La guía, sin bucle de GTK."""
        session, found = self.crafting.open(item), []
        def run(work):
            while work():
                pass

        with patch("pathcompanion.crafting.GLib.idle_add", run):
            self.crafting.guide(session, item, self.crafting.aim(session, item, self.crafting.aims(item)), lambda *result: found.append(result))
        return found[0]

    def test_follows_the_item_from_copy_to_copy(self):
        guide, spent, _ = self.guide(ring("Normal"))
        self.assertEqual(spent, 0)
        better = ring("Magic", affix("prefix", LIFE))
        self.assertTrue(self.crafting.resume(better))
        after, spent, _ = self.guide(better)
        self.assertAlmostEqual(spent, guide.step[2])
        self.assertLess(after.left, guide.left)
        self.assertEqual(self.guide(better)[1], spent)  # volver a mirarlo no gasta nada
        self.assertFalse(self.crafting.resume(parse_item(RING_TEXT)))

    def test_only_the_pieces_of_that_class(self):
        self.assertEqual([a.key for a in self.crafting.aims(ring("Normal"))], ["gear"])

    def test_reads_the_pieces_of_a_real_plan(self):
        slot = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+100 to maximum Life\n+30% to Fire Resistance"}
        data = parse(json.dumps({"name": "Meta", "passives": [], "inventory_slots": [slot]}).encode())
        plan = make_plan(Build("Duelist", "", 80, {}, {}, []), data, crafting=True)
        self.crafting._plans = SimpleNamespace(load=lambda: SimpleNamespace(plan=plan))
        belt = Item("Belts", "Normal", "Heavy Belt", "", level=80)
        self.assertTrue(any(a.final for a in self.crafting.aims(belt)))
        self.assertTrue(self.guide(belt)[0].step)

    def test_the_budget_stays_in_its_limits(self):
        self.assertEqual(LIMITS["craft_budget"], (0, len(BUDGETS) - 1))
        self.assertEqual(self.crafting.budget(), BUDGETS[DEFAULTS["craft_budget"]])
        for _ in BUDGETS:
            self.crafting.move_budget(1)
        self.assertEqual(self.crafting.budget(), 0)


if __name__ == "__main__":
    unittest.main()
