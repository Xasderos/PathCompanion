import tempfile
import unittest
from pathlib import Path

from pathcompanion.builds import parse, _dump
from pathcompanion.gems import read_metas
from pathcompanion.goalmodel import GoalGear, GoalTree
from pathcompanion.passives import load_tree
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Export, PobError, parse_build, parse_pob_item, read_text
from pathcompanion.pobgoal import goal_data
from test_equipment import encode
from test_gems import COMET, CRIT, HOURGLASS, SPARK, UNLEASH
from test_plan import grow

TREE = load_tree()
START = TREE.starts["Ranger"]
FULL = list(grow(START, 40))
ATTRIBUTE = next(n for n in FULL if "a" in TREE.nodes[n].flags)
ASCENDANCY = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger1"]].near) if TREE.nodes[n].ascendancy == "Ranger1")


def gems(*ids, **attributes):
    extra = "".join(f' {key}="{value}"' for key, value in attributes.items())
    return f"<Skill{extra}>{''.join(f'<Gem gemId=\"{gem}\" level=\"20\" enabled=\"true\"/>' for gem in ids)}</Skill>"


def numbers(nodes):
    return ",".join(map(str, nodes))


GUIDE = f"""<PathOfBuilding2>
<Build level="92" className="Ranger" ascendClassName="Deadeye"/>
<Tree activeSpec="2">
<Spec title="^2Levelling {{1}}" ascendancyInternalId="" nodes="{numbers([START, *FULL[:10]])}"/>
<Spec title="Endgame" ascendancyInternalId="Ranger1" nodes="{numbers([START, *FULL, ASCENDANCY, 999999999])}">
<WeaponSet1 nodes="{FULL[-1]}"/>
<Overrides><AttributeOverride strNodes="" dexNodes="{ATTRIBUTE}" intNodes=""/></Overrides>
<Sockets><Socket nodeId="1" itemId="4"/></Sockets></Spec>
<Spec title="Other class" ascendancyInternalId="Witch1" nodes=""/>
</Tree>
<Skills activeSkillSet="1">
<SkillSet id="1" title="Endgame">{gems(SPARK, UNLEASH)}{gems(SPARK, UNLEASH)}{gems(CRIT, COMET, HOURGLASS)}{gems(COMET, source="Item")}</SkillSet>
<SkillSet id="2" title="First acts {{1}}">{gems(COMET)}</SkillSet>
</Skills>
<Items activeItemSet="1">
<Item id="1">
Rarity: RARE
New Item
Ruby Ring
Implicits: 2
{{rune}}+10% to Cold Resistance
+(20-30)% to Fire Resistance
+90 to maximum Life
+35% to Lightning Resistance
</Item>
<Item id="2">
Rarity: UNIQUE
Goldrim
Felt Cap
Implicits: 0
+30% to all Elemental Resistances
</Item>
<Item id="3">
Rarity: MAGIC
Seething Transcendent Life Flask of the Medic
Implicits: 0
25% Chance to gain a charge when you kill an enemy
</Item>
<Item id="4">
Rarity: RARE
Odd Eye
Ruby
Implicits: 0
+5 to Strength
</Item>
<ItemSet id="1" title="Endgame"><Slot name="Ring 1" itemId="1"/><Slot name="Helmet" itemId="2"/><Slot name="Flask 1" itemId="3"/><Slot name="Ring 2" itemId="0"/></ItemSet>
<ItemSet id="2" title="levelling"><Slot name="Helmet" itemId="2"/></ItemSet>
</Items>
</PathOfBuilding2>"""


class GoalDataTest(unittest.TestCase):
    def setUp(self):
        self.data, self.notes = goal_data(parse_build(encode(GUIDE)), " Guide ")

    def test_is_a_valid_build_file(self):
        self.assertEqual(parse(_dump(self.data)), self.data)
        self.assertEqual((self.data["name"], self.data["ascendancy"]), ("Guide", "Ranger1"))

    def test_passives(self):
        entries = {TREE.by_id[e["id"]]: e for e in self.data["passives"]}
        self.assertEqual(entries.keys(), {*FULL, ASCENDANCY})
        self.assertEqual({n for n, e in entries.items() if e.get("weapon_set") == 1}, {FULL[-1]})
        self.assertEqual({n: e["additional_text"] for n, e in entries.items() if "additional_text" in e}, {ATTRIBUTE: "Allocate Dexterity"})
        self.assertIn("1 passive not recognised", str(self.notes))
        self.assertEqual(GoalTree(self.data).loose(), set())

    def test_skills_and_meta_gems(self):
        self.assertEqual(self.data["skills"], [{"id": SPARK, "support_skills": [{"id": UNLEASH}]}])
        self.assertEqual(read_metas(self.data), [{"id": CRIT, "support_skills": [{"id": COMET}, {"id": HOURGLASS}]}])
        self.assertIn("meta gems", str(self.notes))

    def test_gear(self):
        gear = GoalGear(self.data).pieces
        self.assertEqual(gear.keys(), {"Ring 1", "Helmet", "Flask 1"})
        ring = gear["Ring 1"]
        self.assertEqual((ring.title, ring.base), ("Rare Ring", "Ruby Ring"))
        # Un implícito que parece un afijo no ocupa el sitio de los de verdad.
        self.assertEqual([a.text for a in ring.affixes][:2], ["+90 to maximum Life", "+35% to Lightning Resistance"])
        self.assertIn("+25% to Fire Resistance", ring.lines)
        self.assertEqual((gear["Helmet"].unique, gear["Helmet"].base), ("Goldrim", "Felt Cap"))
        self.assertEqual((gear["Flask 1"].item_class, gear["Flask 1"].base), ("Life Flasks", "Transcendent Life Flask"))
        self.assertIn("Jewel: Odd Eye, Ruby: +5 to Strength", self.data["description"])

    def test_the_plan_comes_out_of_it(self):
        me = Build("Ranger", "Deadeye", 60, {}, dict.fromkeys(FULL[:20], 0), [])
        plan = make_plan(me, self.data)
        titles = [step.title for phase in plan.phases for step in phase.steps]
        for title in ("Get Spark", "Get Cast on Critical", "Helmet: Goldrim", "Ring 1: Rare Ring"):
            self.assertIn(title, titles)
        self.assertEqual(plan.warning, "")
        saved = plan_build(plan, self.data)
        self.assertEqual(parse(_dump(saved))["name"], "Guide · plan")

    def test_the_same_character_has_nothing_left_to_get(self):
        build = parse_build(GUIDE.replace("New Item", "Old Grasp"))
        data, _ = goal_data(build, "Me")
        build.equipment = {slot: parse_pob_item(raw) for slot, raw in build.equipment.items()}
        plan = make_plan(build, data)
        self.assertEqual({name: done for name, done, total in plan.progress if done != total}, {"Gear": 2})  # los frascos no se comparan
        self.assertEqual([s.title.partition(":")[0] for p in plan.phases for s in p.steps], ["Flask 1"])

    def test_empty(self):
        with self.assertRaisesRegex(PobError, "empty"):
            goal_data(Build("Ranger", "", 1, {}), "x")


class ExportTest(unittest.TestCase):
    def test_sets(self):
        export = Export(GUIDE)
        self.assertEqual(export.sets, {"tree": ["Levelling", "Endgame", "Other class"], "skills": ["Endgame", "First acts"], "items": ["Endgame", "levelling"]})
        self.assertEqual(export.active, {"tree": 1, "skills": 0, "items": 0})
        chosen = export.matching(0)
        self.assertEqual(chosen, {"tree": 0, "skills": 1, "items": 1})  # por el enlace {1} y por el nombre
        build = export.build(**chosen)
        self.assertEqual((build.ascendancy, build.groups, list(build.equipment)), ("", [[COMET]], ["Helmet"]))
        self.assertEqual(len(build.passives), 11)
        self.assertEqual(export.matching(2), {"tree": 2, "skills": 0, "items": 0})
        other = export.build(tree=2)
        self.assertEqual((other.class_name, other.ascendancy), ("Witch", "Infernalist"))

    def test_links_are_explained(self):
        with self.assertRaisesRegex(PobError, "link"):
            parse_build("https" + "://example.com/abc")

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            code, settings, link = (Path(folder) / name for name in ("code.txt", "Settings.xml", "link.xml"))
            code.write_text(encode(GUIDE))
            settings.write_text(GUIDE)
            link.symlink_to(settings)
            self.assertEqual(Export(read_text(code, (".xml", ".txt"))).level, 92)
            for path in (code, settings, link):
                with self.assertRaises(PobError):
                    read_text(path)


if __name__ == "__main__":
    unittest.main()
