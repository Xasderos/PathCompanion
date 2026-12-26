import unittest

from pathcompanion.gems import compatible, is_meta, meta_lines, misfits, read_metas, write_metas
from pathcompanion.goalmodel import add_support
from pathcompanion.passives import all_gems, load_tree
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Skill
from test_plan import build, grow

IDS = {}
for gem in all_gems():
    if gem.id:
        IDS.setdefault((gem.kind, gem.name), gem.id)
GRENADE, SPARK, COMET = (IDS["", name] for name in ("Explosive Grenade", "Spark", "Comet"))
CRIT = IDS["m", "Cast on Critical"]
HOURGLASS, UNLEASH = IDS["s", "Hourglass"], IDS["s", "Unleash"]


class CompatibilityTest(unittest.TestCase):
    def test_types(self):
        self.assertTrue(compatible(SPARK, UNLEASH))
        self.assertFalse(compatible(GRENADE, UNLEASH))  # solo hechizos
        self.assertFalse(compatible(GRENADE, HOURGLASS))  # ya tiene recuperación
        self.assertTrue(compatible(SPARK, HOURGLASS))

    def test_the_other_gems_count(self):
        self.assertFalse(compatible(SPARK, UNLEASH, [HOURGLASS]))  # Hourglass le añade una recuperación
        self.assertEqual(misfits({"id": SPARK, "support_skills": [{"id": HOURGLASS}]}), [])
        self.assertIn(UNLEASH, misfits({"id": SPARK, "support_skills": [{"id": HOURGLASS}, {"id": UNLEASH}]}))

    def test_meta_gems(self):
        self.assertTrue(is_meta(CRIT))
        self.assertTrue(compatible(CRIT, COMET))
        self.assertFalse(compatible(CRIT, GRENADE))
        self.assertFalse(compatible(CRIT, UNLEASH, [COMET]))  # lo lanzado por la metagema no admite Unleash

    def test_unknown_gems_are_not_judged(self):
        self.assertTrue(compatible("Metadata/New", UNLEASH))
        self.assertTrue(compatible(SPARK, "Metadata/New"))

    def test_every_support_and_skill_can_be_judged(self):
        gems = [g for g in all_gems() if g.id]
        works = {g.id: sum(compatible(s.id, g.id) for s in gems if not s.kind) for g in gems if g.kind == "s"}
        self.assertLess(sum(not count for count in works.values()), 0.1 * len(works))


class MetaTest(unittest.TestCase):
    def test_reads_and_writes(self):
        data = {"name": "x", "description": "My notes\nMeta gem: something else"}
        metas = [{"id": CRIT, "support_skills": [{"id": COMET}]}]
        add_support(metas[0], IDS["s", "Magnified Area I"])
        write_metas(data, metas)
        self.assertEqual(data["description"], "My notes\nMeta gem: something else\nMeta gem: Cast on Critical with Comet + Magnified Area I")
        self.assertEqual(read_metas(data), metas)
        write_metas(data, [])
        self.assertEqual(data["description"], "My notes\nMeta gem: something else")

    def test_no_empty_description(self):
        data = {"name": "x"}
        write_metas(data, [{"id": CRIT}])
        write_metas(data, [])
        self.assertEqual(data, {"name": "x"})

    def test_every_gem_survives(self):
        for gem in all_gems():
            if gem.id:
                entry = {"id": gem.id} if gem.kind == "m" else {"id": CRIT, "support_skills": [{"id": gem.id}]}
                data = {"name": "x"}
                write_metas(data, [entry])
                self.assertEqual(meta_lines(read_metas(data)), meta_lines([entry]))

    def test_the_plan_counts_them(self):
        tree = load_tree()
        data = build(grow(tree.starts["Witch"], 30), ascendancy="Witch1", skills=[{"id": SPARK}])
        write_metas(data, [{"id": CRIT, "support_skills": [{"id": COMET}, {"id": HOURGLASS}]}])

        def titles(skills):
            me = Build("Witch", "", 90, {}, passives=dict.fromkeys(grow(tree.starts["Witch"], 20), 0), skills=skills)
            plan = make_plan(me, data)
            return plan, [(s.title, s.lines) for p in plan.phases for s in p.steps]

        plan, found = titles([Skill(SPARK, [])])
        self.assertIn("Get Cast on Critical", [title for title, _ in found])
        self.assertIn("Meta gem: Cast on Critical with Comet + Hourglass", plan_build(plan, data)["description"])
        _, found = titles([Skill(SPARK, []), Skill(CRIT, []), Skill(COMET, [])])
        lines = dict(found)
        self.assertNotIn("Remove the skills the build does not use", lines)
        self.assertEqual([text for text, _ in lines["Adjust Cast on Critical"]], ["Add Hourglass"])


if __name__ == "__main__":
    unittest.main()
