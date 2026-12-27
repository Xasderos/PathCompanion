import copy
import unittest

from pathcompanion.affixes import load_data, template
from pathcompanion.goalmodel import (
    Affix, GoalGear, GoalTree, _ladders, add_skill, add_support, ladder_text, read_affix, read_piece, remove_entry, replace_gem, slot_bases, slot_uniques,
    worn_base)
from pathcompanion.passives import load_tree
from pathcompanion.plan import SLOTS, make_plan
from pathcompanion.pob import Build, parse_pob_item
from pathcompanion.upgrades import add_up
from test_plan import GEMS, build, grow, steps

TREE = load_tree()
RING = {"inventory_id": "Ring1", "additional_text": "Rare Ring\nSapphire Ring\n+30% to Fire Resistance\n+80 to maximum Life\nSomething odd"}


class AffixTest(unittest.TestCase):
    def test_every_tier_of_every_base_gives_its_own_text(self):
        seen = set()
        for item_class, bases in load_data()["bases"].items():
            for base, index in bases.items():
                if index in seen:
                    continue
                seen.add(index)
                for side, tiers in _ladders(item_class, base):
                    for number in (0, len(tiers) - 1):
                        made = Affix("", side, tiers)
                        made.move(number + 0.5)
                        self.assertEqual(template(made.text), template(ladder_text(tiers, number)))
                        if template(made.text) == template(ladder_text(tiers)):  # en las tablas, un tier dice «an» y otro, un número
                            self.assertEqual(read_affix(item_class, base, made.text, [side]).side, side)
                        self.assertEqual(made.index, number)

    def test_reads_and_moves(self):
        affix = read_affix("Rings", "Sapphire Ring", "+92 to maximum Life")
        self.assertEqual(affix.side, "prefix")
        low, tier = affix.position, affix.tier
        affix.move(affix.position)
        self.assertEqual((affix.text, affix.tier), ("+92 to maximum Life", tier))
        affix.move(99)
        self.assertEqual(affix.tier, 1)
        affix.move(-1)
        self.assertEqual(affix.tier, len(affix.tiers))
        self.assertLess(affix.position, low)
        self.assertIsNone(read_affix("Rings", "Sapphire Ring", "Something odd"))


class HybridTest(unittest.TestCase):
    BODY = "Rare Body\nRusted Cuirass\n"

    def piece(self, *lines):
        return read_piece("Body Armour", {"inventory_id": "BodyArmour1", "additional_text": self.BODY + "\n".join(lines)})

    def test_reads_a_hybrid_as_one_modifier(self):
        piece = self.piece("24% increased Armour", "+22 to maximum Life", "+100 to maximum Life", "+30% to Fire Resistance")
        self.assertEqual([a.lines for a in piece.side("prefix")], [["24% increased Armour", "+22 to maximum Life"], ["+100 to maximum Life"]])
        self.assertEqual((len(piece.side("suffix")), piece.others), (1, []))

    def test_high_values_are_two_modifiers(self):
        self.assertEqual(len(self.piece("90% increased Armour", "+100 to maximum Life").side("prefix")), 2)

    def test_joins_separated_lines_only_if_they_do_not_fit_otherwise(self):
        apart = ("24% increased Armour", "+100 to maximum Life", "+22 to maximum Life")
        self.assertEqual((len(self.piece(*apart).affixes), self.piece(*apart).others), (2, []))
        self.assertEqual(len(self.piece("24% increased Armour", "+30% to Fire Resistance", "+22 to maximum Life").affixes), 3)

    def test_every_piece_reads_back_the_same(self):
        for item_class, base in (("Body Armours", "Rusted Cuirass"), ("Helmets", "Rusted Greathelm"), ("Gloves", slot_bases("Gloves")[0][1])):
            for first in range(12):
                piece = read_piece("Helmet", {"inventory_id": "Helm1", "additional_text": f"Rare Thing\n{base}"})
                self.assertEqual(piece.item_class, item_class)
                while choices := piece.choices("prefix"):
                    piece.add("prefix", choices[first % len(choices)]).move(0.5)
                piece.store()
                again = read_piece("Helmet", piece.entry)
                self.assertEqual(sorted(a.text for a in again.affixes), sorted(a.text for a in piece.affixes))
                groups = [a.tiers[0].group for a in piece.affixes if a.tiers[0].group]
                self.assertEqual(len(groups), len(set(groups)))

    def test_moves_both_values(self):
        affix = self.piece("24% increased Armour", "+22 to maximum Life").affixes[0]
        affix.move(99)
        self.assertEqual((affix.tier, len(affix.lines)), (1, 2))
        self.assertNotIn("24%", affix.lines[0])

    def test_same_stats_add_up_for_trade(self):
        self.assertEqual(add_up(["+22 to maximum Life", "24% increased Armour", "+100 to maximum Life"]), ["+122 to maximum Life", "24% increased Armour"])


class GearTest(unittest.TestCase):
    def test_edits_only_the_final_piece(self):
        early = RING | {"level_interval": [1, 40], "future": 1}
        data = {"name": "x", "inventory_slots": [early, dict(RING, level_interval=[41, 100], future=2)]}
        gear = GoalGear(data)
        before = copy.deepcopy(early)
        piece = gear.pieces["Ring 1"]
        self.assertEqual((piece.base, len(piece.side("prefix")), len(piece.side("suffix")), piece.others, gear.earlier["Ring 1"]),
                         ("Sapphire Ring", 1, 1, ["Something odd"], 1))
        tiers = piece.choices("suffix")[0]
        piece.add("suffix", tiers)
        self.assertNotIn(tiers, piece.choices("suffix"))
        piece.store()
        self.assertEqual(data["inventory_slots"][0], before)
        self.assertEqual((data["inventory_slots"][1]["future"], data["inventory_slots"][1]["level_interval"]), (2, [41, 100]))
        again = read_piece("Ring 1", data["inventory_slots"][1])
        self.assertEqual([a.text for a in again.affixes], [a.text for a in piece.affixes])

    def test_a_side_never_has_more_than_three(self):
        piece = read_piece("Ring 1", dict(RING))
        while choices := piece.choices("suffix"):
            piece.add("suffix", choices[0])
        self.assertEqual(len(piece.side("suffix")), 3)

    def test_base_change_keeps_what_fits_and_shows_the_rest(self):
        piece = read_piece("Body Armour", {"inventory_id": "BodyArmour1", "additional_text": "Rusted Cuirass\n+100 to maximum Life\n50% increased Armour"})
        silk = next(b for c, b in slot_bases("Body Armour") if not any("increased Armour" in t[0].lines[0] for _, t in _ladders(c, b)))
        piece.set_base("Body Armours", silk)
        self.assertEqual(([a.text for a in piece.affixes], piece.others), (["+100 to maximum Life"], ["50% increased Armour"]))

    def test_uniques(self):
        self.assertIn(("Headhunter", "Belts", "Heavy Belt"), slot_uniques("Belt"))
        piece = read_piece("Belt", {"inventory_id": "Belt1", "additional_text": "Rare Belt\nHeavy Belt\n+80 to maximum Life"})
        piece.set_unique("Headhunter", "Belts", "Heavy Belt")
        piece.store()
        self.assertEqual(piece.entry, {"inventory_id": "Belt1", "unique_name": "Headhunter"})
        self.assertTrue(piece.lines)
        piece.set_base("Belts", "Heavy Belt")
        piece.store()
        self.assertEqual(piece.entry, {"inventory_id": "Belt1", "additional_text": "Rare Belt\nHeavy Belt"})

    def test_new_pieces_in_every_slot_reach_the_plan(self):
        data = build({}, inventory_slots=[])
        gear = GoalGear(data)
        for slot in dict.fromkeys(SLOTS.values()):
            if "Set 3" not in slot:
                gear.create(slot)
        self.assertEqual(set(GoalGear(data).pieces), set(gear.pieces))
        self.assertTrue(gear.clash)
        plan = make_plan(Build("Ranger", "", 80, {}, {}, []), data)
        self.assertEqual(sum(s.key.startswith("gear:") for s in steps(plan)), len(gear.pieces))
        gear.remove("Belt")
        self.assertNotIn("Belt", GoalGear(data).pieces)

    def test_reads_flasks_and_charms_from_every_site(self):
        texts = ["Substantial Transcendent Life Flask of the Medic\n1. 60% increased Amount Recovered", "Ultimate Mana Flask", *["Ruby Charm"] * 6]
        for inventory, first in (("Flask1", 2), ("Charm1", 0), ("Trinket1", 2)):
            places = [("Flask1", 0), ("Flask1", 1), *((inventory, first + n) for n in range(6))]
            data = build({}, inventory_slots=[{"inventory_id": i, "slot_x": x, "additional_text": text} for (i, x), text in zip(places, texts)])
            pieces = GoalGear(data).pieces
            self.assertEqual(list(pieces), ["Flask 1", "Flask 2", *(f"Charm {n}" for n in range(1, 7))])
            self.assertEqual([p.base for p in pieces.values()], ["Transcendent Life Flask", "Ultimate Mana Flask", *["Ruby Charm"] * 6])
            self.assertEqual(pieces["Flask 1"].name, "Substantial Transcendent Life Flask of the Medic")
            data["inventory_slots"].pop()
            gear = GoalGear(data)
            self.assertEqual(gear.create("Charm 6").entry["inventory_id"], inventory)

    def test_worn_magic_flasks_and_charms_know_their_base(self):
        for slot, name, place in (("Flask 1", "Substantial Transcendent Life Flask of the Medic", ("Life Flasks", "Transcendent Life Flask")),
                                  ("Flask 2", "Full-bodied Gargantuan Mana Flask of the Sylvan", ("Mana Flasks", "Gargantuan Mana Flask")),
                                  ("Charm 1", "Investigator's Sapphire Charm of the Medic", ("Charms", "Sapphire Charm"))):
            item = parse_pob_item(f"Rarity: MAGIC\n{name}\nItem Level: 58\nLevelReq: 50\nImplicits: 0\n20% increased Charges")
            self.assertEqual(worn_base(slot, item), place)
            piece = read_piece(slot, {"inventory_id": "Flask1", "additional_text": ""})
            GoalGear.copy(piece, item)
            self.assertEqual((piece.item_class, piece.base), place)

    def test_copies_what_the_character_wears(self):
        item = parse_pob_item("Rarity: RARE\nDoom Loop\nSapphire Ring\nImplicits: 1\n+25% to Cold Resistance\n+30% to Fire Resistance")
        data = {"name": "x"}
        piece = GoalGear(data).create("Ring 2", item)
        self.assertEqual((piece.title, piece.base), ("Doom Loop", "Sapphire Ring"))
        self.assertIn("+30% to Fire Resistance", data["inventory_slots"][0]["additional_text"])


class TreeTest(unittest.TestCase):
    def goal(self, count=30, **data):
        return GoalTree(build(grow(TREE.starts["Ranger"], count), **data))

    def test_adds_the_shortest_path_and_removes_what_hangs(self):
        goal = self.goal()
        before = dict(goal.taken)
        far = next(n for n in grow(TREE.starts["Ranger"], 200) if n not in before and not set(TREE.nodes[n].near) & before.keys())
        added, removed = goal.toggle(far)
        self.assertGreater(len(added), 1)
        self.assertFalse(removed or goal.loose())
        first = next(n for n in added if set(TREE.nodes[n].near) & before.keys())
        _, removed = goal.toggle(first)
        self.assertLessEqual(removed, added)
        self.assertFalse(goal.loose())

    def test_keeps_notes_and_levelling_entries(self):
        data = build(grow(TREE.starts["Ranger"], 5))
        for entry in data["passives"]:
            entry |= {"level_interval": [1, 90], "additional_text": "note"}
        spare = next(n for n in grow(TREE.starts["Ranger"], 20) if n not in GoalTree(data).taken)
        early = {"id": TREE.nodes[spare].id, "level_interval": [1, 30]}
        data["passives"].append(early)
        goal = GoalTree(data)
        self.assertNotIn(spare, goal.taken)
        goal.toggle(spare)
        self.assertIn(early, data["passives"])
        self.assertEqual(GoalTree(data).taken, goal.taken)  # las nuevas no convierten al resto en provisionales
        self.assertEqual(sum(e.get("additional_text") == "note" for e in data["passives"]), 5)
        goal.toggle(spare)
        self.assertIn(early, data["passives"])
        self.assertEqual(len(goal.taken), 5)

    def test_weapon_sets(self):
        goal = self.goal()
        node = next(n for n in grow(TREE.starts["Ranger"], 60) if n not in goal.taken)
        added, _ = goal.toggle(node, 2)
        self.assertEqual({goal.taken[n] for n in added}, {2})
        beyond = next((n for n in TREE.nodes[node].near if n not in goal.taken and goal._allowed(n)), None)
        if beyond:  # el conjunto 1 no puede pasar por las pasivas del 2
            self.assertFalse(goal.preview(beyond, 1)[0] & added)
        self.assertEqual(goal.points()[2][2][0], len(added))

    def test_third_weapon_set(self):
        goal = self.goal()
        self.assertFalse(goal.third)
        self.assertNotIn(3, goal.points()[2])
        node = next(n for n in grow(TREE.starts["Ranger"], 60) if n not in goal.taken)
        added, _ = goal.toggle(node, 3)
        self.assertTrue(goal.third)
        self.assertEqual(goal.points()[2][3], (len(added), 0))  # sin la pasiva que lo da, sobran todas
        self.assertEqual({GoalTree(goal._data).taken[n] for n in added}, {3})
        gives = next(n for n, info in TREE.nodes.items() if "w" in info.flags)
        data = build({gives: 0}, ascendancy=TREE.nodes[gives].ascendancy)
        goal = GoalTree(data)
        self.assertTrue(goal.third)
        self.assertGreater(goal.points()[2][3][1], 0)
        goal.toggle(gives)
        self.assertFalse(goal.third)

    def test_third_weapon_set_gear(self):
        data = build({}, inventory_slots=[])
        gear = GoalGear(data)
        gear.create("Weapon 1 Set 3").set_base("Bows", next(b for c, b in slot_bases("Weapon 1") if c == "Bows"))
        gear.create("Weapon 2 Set 3")
        self.assertTrue(gear.clash)
        self.assertEqual(set(GoalGear(data).pieces), {"Weapon 1 Set 3", "Weapon 2 Set 3"})

    def test_ascendancy(self):
        goal = self.goal()
        start = TREE.starts["Ranger1"]
        node = next(n for n in TREE.nodes[start].near)
        goal.toggle(node, 1)
        self.assertEqual((goal.taken[node], goal.points()[3]), (0, 1))
        self.assertFalse(goal.visible(TREE.starts["Witch1"]))
        goal.set_ascendancy("Witch1")
        self.assertNotIn(node, goal.taken)
        self.assertTrue(goal.loose())
        goal.drop(goal.loose())
        self.assertFalse(goal.loose())
        self.assertEqual(goal._data["ascendancy"], "Witch1")


class SkillTest(unittest.TestCase):
    def test_gems(self):
        data = {"name": "x"}
        skill = add_skill(data, GEMS + "SkillGemAbyssalPact")
        for _ in range(7):
            add_support(skill, GEMS + "SupportGemFastForward")
        self.assertEqual(len(skill["support_skills"]), 5)
        replace_gem(skill | {"level_interval": 3}, "y")
        remove_entry(data, "skills", skill)
        self.assertEqual(data["skills"], [])


if __name__ == "__main__":
    unittest.main()
