import unittest

from pathcompanion.goalmodel import GoalTree
from pathcompanion.granted import grants
from pathcompanion.passives import all_gems, find_gem, load_tree
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Skill, _groups, _skills, parse_pob_item
from pathcompanion.progress import achieved, news
from pathcompanion.verdict import outfit_now
from xml.etree import ElementTree

IDS = {}
for gem in all_gems():
    if gem.id:
        IDS.setdefault(gem.name, gem.id)
DAMAGE = ["Chain I", "Elemental Armament II", "Brutality II", "Magnified Area II", "Rage III"]
STAFF = "Rarity: RARE\nOld Song\nAshen Staff\nImplicits: 1\nGrants Skill: Level {} Firebolt\n"


def skill(name, *supports):
    return {"id": IDS[name], "support_skills": [{"id": IDS[s]} for s in supports]}


class GrantedTest(unittest.TestCase):
    def me(self, level, staff=0, skills=(), passives=None):
        gear = {"Weapon 1": parse_pob_item(STAFF.format(staff))} if staff else {}
        return Build("Sorceress", "", level, gear, passives or {}, list(skills))

    def steps(self, me, *skills, gear=()):
        self.data = {"name": "x", "skills": list(skills), "inventory_slots": list(gear)}
        self.plan = make_plan(me, self.data)
        return {s.title: (p.title, s.detail, len(s.lines)) for p in self.plan.phases for s in p.steps if s.key.startswith(("skill:", "sockets:"))}

    def test_basic_attacks_open_with_the_character(self):
        found = self.steps(self.me(20), skill("Bow Shot", *DAMAGE))
        self.assertEqual({t: (p, n) for t, (p, _, n) in found.items()}, {
            "Adjust Bow Shot": ("Skills and weapons", 2), "Bow Shot: 3 support sockets": ("Level 36", 1),
            "Bow Shot: 4 support sockets": ("Level 64", 1), "Bow Shot: 5 support sockets": ("Level 90", 1)})
        self.assertFalse(any("Orb" in detail for _, detail, _ in found.values()))
        self.assertEqual(sorted(s.get("level_interval", [1])[0] for s in plan_build(self.plan, self.data)["skills"][0]["support_skills"]), [1, 1, 36, 64, 90])
        self.assertEqual(self.steps(self.me(95), skill("Bow Shot", *DAMAGE))["Adjust Bow Shot"][2], 5)

    def test_item_skills_open_with_the_level_of_the_item(self):
        self.assertEqual(grants(self.me(70, 12))["Firebolt"].level, 12)
        found = self.steps(self.me(70, 12), skill("Firebolt", *DAMAGE))
        self.assertIn("4 support sockets: opens by itself at skill level 15: use an item that grants it at that level (yours is 12)", found["Adjust Firebolt"][1])
        self.assertEqual(list(found), ["Adjust Firebolt", "Firebolt: 5 support sockets"])
        self.assertNotIn("opens by itself", self.steps(self.me(70, 16), skill("Firebolt", *DAMAGE))["Adjust Firebolt"][1])
        self.assertEqual(list(self.steps(self.me(90, 20), skill("Firebolt", *DAMAGE))), ["Adjust Firebolt"])

    def test_item_of_the_build(self):
        gear = [{"inventory_id": "Weapon1", "additional_text": "Any Staff\nAshen Staff"}]
        found = self.steps(self.me(40), skill("Firebolt", *DAMAGE), gear=gear)
        self.assertIn("Granted by Any Staff", found["Get Firebolt"][1])
        self.assertIn("Firebolt: 4 support sockets", found)

    def test_they_do_not_take_the_place_of_a_main_gem(self):
        found = self.steps(self.me(75), skill("Bow Shot", *DAMAGE), *(skill(n, *DAMAGE) for n in ("Ice Shot", "Lightning Arrow", "Tornado Shot")))
        self.assertEqual({t for t, (p, _, _) in found.items() if p == "Level 85"}, {f"{n}: 5 support sockets" for n in ("Ice Shot", "Lightning Arrow", "Tornado Shot")})

    def test_ascendancy_skills(self):
        node = next(n for n, i in load_tree().nodes.items() if "Grants Skill: Temporal Rift" in i.stats)
        ids = [IDS["Temporal Rift"]]
        self.assertFalse(grants(self.me(40), ids)["Temporal Rift"].owned)
        found = grants(self.me(40, passives={node: 0}), ids)["Temporal Rift"]
        self.assertEqual((found.owned, found.item, found.by), (True, False, "Footprints in the Sand"))

    def test_ascendancy_options(self):
        tree = load_tree()
        node, options = next((n, {t[1].removeprefix("Grants Skill: "): o for (m, o), t in tree.variants.items() if m == n})
                             for (n, _), text in tree.variants.items() if text[1] == "Grants Skill: Sand of the Dunes")
        me = self.me(40, passives={node: 0})
        me.choices = {node: options["Blood of the Arena"]}
        found = grants(me, [IDS["Sand of the Dunes"], IDS["Blood of the Arena"]])
        self.assertEqual((found["Sand of the Dunes"].owned, found["Blood of the Arena"].owned), (False, True))
        step = self.steps(me, skill("Sand of the Dunes", *DAMAGE))["Get Sand of the Dunes"]
        self.assertIn("Granted by Slumborn Cunning, an option of Formative Years", step[1])
        me.choices = {node: options["Sand of the Dunes"]}
        self.assertIn("Adjust Sand of the Dunes", self.steps(me, skill("Sand of the Dunes", *DAMAGE)))

    def test_the_option_the_build_needs(self):
        tree = load_tree()
        node = next(n for (n, _), text in tree.variants.items() if text[1] == "Grants Skill: Sand of the Dunes")
        options = {text[1].removeprefix("Grants Skill: "): o for (n, o), text in tree.variants.items() if n == node}
        sand, blood = skill("Sand of the Dunes", "Chain I"), skill("Blood of the Arena")

        def made(choice, *skills):
            me = Build("Duelist", "Master at Arms", 70, {}, {node: 0} if choice else {}, [], choices={node: options[choice]} if choice else {})
            data = {"name": "x", "ascendancy": "Duelist1", "skills": list(skills), "passives": [{"id": tree.nodes[node].id}]}
            plan = make_plan(me, data)
            return plan, [(p.level, s) for p in plan.phases for s in p.steps if s.key.startswith("option:")], data, me

        plan, steps, data, me = made("Blood of the Arena", sand, blood)  # imposible: gana la que lleva gemas de asistencia
        self.assertEqual([(level, s.title) for level, s in steps], [(70, "Change Formative Years to Slumborn Cunning")])
        self.assertIn("In place of Pit Fighter", steps[0][1].detail)
        self.assertTrue(any("lists both Sand of the Dunes and Blood of the Arena" in n for n in plan.notes))
        self.assertIn("Change Formative Years to Slumborn Cunning", plan_build(plan, data)["description"])
        self.assertEqual(GoalTree(data).text(node)[0], "Slumborn Cunning")
        key = steps[0][1].key
        self.assertFalse(achieved({key}, set(), me, plan))
        me.choices = {node: options["Sand of the Dunes"]}
        self.assertEqual(achieved({key}, set(), me, plan), {key})
        self.assertEqual(news({key}, {key}, me, plan), ["Formative Years: Slumborn Cunning"])
        self.assertEqual(made("Sand of the Dunes", sand, blood)[1], [])
        self.assertEqual(made("Blood of the Arena", blood)[1], [])
        # Una para subir de nivel y otra después: se cambia al llegar.
        _, steps, _, _ = made("Blood of the Arena", blood | {"level_interval": [1, 79]}, sand | {"level_interval": [80, 100]})
        self.assertEqual([(level >= 80, s.title) for level, s in steps], [(True, "Change Formative Years to Slumborn Cunning")])
        # Sin la pasiva todavía, se dice qué elegir al asignarla.
        plan, steps, _, _ = made("", sand)
        self.assertEqual(steps, [])
        self.assertIn("Formative Years: choose Slumborn Cunning", [line for p in plan.phases for s in p.steps for line, _ in s.lines])

    def test_options_that_give_the_same_skill(self):
        both = [k for k, text in load_tree().variants.items() if text[1].endswith("Grants Skill: Into The Shadows")]
        self.assertGreater(len(both), 1)
        for node, option in both:
            me = self.me(40, passives={node: 0})
            me.choices = {node: option}
            self.assertTrue(grants(me, [IDS["Into The Shadows"]])["Into The Shadows"].owned)

    def test_import_keeps_those_with_supports(self):
        gem, support = f'<Gem gemId="{IDS["Bow Shot"]}" level="17"/>', f'<Gem gemId="{IDS["Chain I"]}"/>'
        node = ElementTree.fromstring(f'<S><Skill source="Default Attack">{gem}{support}</Skill><Skill source="Default Attack">{gem}</Skill></S>')
        self.assertEqual(_skills(_groups(node)), [Skill(IDS["Bow Shot"], [IDS["Chain I"]], 17)])

    def test_an_item_skill_asks_for_no_attributes(self):
        me = self.me(70, 16, [Skill(IDS["Firebolt"], [], 16)])
        self.assertEqual(outfit_now(me)._gems, [(0, 0, 0)])
        me.equipment = {}
        self.assertGreater(outfit_now(me)._gems[0][2], 0)


if __name__ == "__main__":
    unittest.main()
