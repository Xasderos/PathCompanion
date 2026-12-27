import unittest

from pathcompanion.links import Rules, rank
from pathcompanion.passives import all_gems, find_gem
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Skill, parse_pob_item

IDS = {}
for gem in all_gems():
    if gem.id:
        IDS.setdefault(gem.name, gem.id)
DAMAGE = ["Chain I", "Elemental Armament II", "Brutality II", "Magnified Area II", "Rage III"]


def skill(name, *supports, **more):
    return {"id": IDS[name], "support_skills": [{"id": IDS[s]} for s in supports], **more}


class LinksTest(unittest.TestCase):
    def setUp(self):
        self.data = {"name": "x", "skills": [
            skill("Herald of Ice", "Prolonged Duration I", "Magnified Area II", "Efficiency II", "Durability II"),
            skill("Barrage", "Prolonged Duration I", "Efficiency II", "Second Wind I"),
            *(skill(name, *DAMAGE) for name in ("Lightning Arrow", "Ice Shot", "Tornado Shot"))]}

    def me(self, level, *skills):
        return Build("Ranger", "Deadeye", level, {"Weapon 1": parse_pob_item("Rarity: RARE\nX\nCrude Bow\nImplicits: 0\n")}, {}, list(skills))

    def plan(self, level, *skills, **more):
        plan = make_plan(self.me(level, *skills), self.data, **more)
        return plan, [(p.title, s.title) for p in plan.phases for s in p.steps]

    def test_levels(self):
        rules = Rules()
        self.assertEqual([rules.level(n, True) for n in range(1, 6)], [0, 0, 30, 70, 85])
        self.assertEqual([rules.level(n, False) for n in range(1, 6)], [0, 0, 30, None, None])
        self.assertEqual(Rules(50, 40, 30).level(5, True), 50)  # nunca antes que el hueco anterior

    def test_damage_goes_first(self):
        found = rank(self.me(45), self.data["skills"])
        self.assertEqual(found["SkillGemBarrage"], 0)
        self.assertGreater(found["SkillGemLightningArrow"], found["SkillGemHeraldOfIce"])

    def test_more_places_with_level(self):
        plan, titles = self.plan(20)
        first = plan.phases[0].steps
        self.assertTrue(all(len(s.lines) == 2 for s in first))
        self.assertEqual(first[-1].title, "Get Barrage")
        self.assertIn(("Level 30", "Barrage: 3 support sockets"), titles)
        for level, number in ((70, 4), (85, 5)):
            self.assertEqual({t for p, t in titles if p == f"Level {level}"},
                             {f"{n}: {number} support sockets" for n in ("Lightning Arrow", "Ice Shot", "Tornado Shot")})
        self.assertEqual([t for p, t in titles if p == "Long-term goals"], ["Herald of Ice: 4 support sockets"])
        self.assertTrue(any("Ice Shot" in note and "estimate" in note for note in plan.notes))

    def test_places_already_in_use_count(self):
        plan, titles = self.plan(45, Skill(IDS["Ice Shot"], [IDS[s] for s in DAMAGE]))
        self.assertFalse([t for _, t in titles if "Ice Shot" in t])

    def test_a_stage_that_ends_before_the_place_leaves_it_out(self):
        self.data["skills"] = [skill("Ice Shot", *DAMAGE, level_interval=[1, 50])]
        plan, titles = self.plan(45)
        self.assertEqual(titles, [("Skills and weapons", "Get Ice Shot")])
        self.assertEqual(len(plan.phases[0].steps[0].lines), 3)

    def test_gems_for_different_levels_share_a_place(self):
        entry = skill("Ice Shot", *DAMAGE[:3])
        entry["support_skills"][1]["level_interval"] = [1, 24]
        entry["support_skills"][2]["level_interval"] = [25, 100]
        self.data["skills"] = [entry]
        self.assertFalse([t for _, t in self.plan(20)[1] if "sockets" in t])

    def test_build_file(self):
        plan, _ = self.plan(20)
        found = {find_gem(s["id"]).name: sorted(x.get("level_interval", [1])[0] for x in s["support_skills"]) for s in plan_build(plan, self.data)["skills"]}
        self.assertEqual(found["Ice Shot"], [1, 1, 30, 70, 85])
        self.assertEqual(found["Herald of Ice"], [1, 1, 30, 90])

    def test_settings(self):
        _, titles = self.plan(45, sockets=Rules(1, 1, 1, 5))
        self.assertFalse([t for _, t in titles if "sockets" in t])


if __name__ == "__main__":
    unittest.main()
