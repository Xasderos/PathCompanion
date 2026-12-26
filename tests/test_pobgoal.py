import tempfile
import unittest
from pathlib import Path

from pathcompanion.builds import parse, _dump
from pathcompanion.gems import read_metas
from pathcompanion.goalmodel import GoalGear, GoalTree, read_piece
from pathcompanion.passives import load_tree
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Export, PobError, parse_build, parse_pob_item, read_text
from pathcompanion.pobgoal import Stage, _gear, _merge, goal_data, suggest_stages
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


STAGED = f"""<PathOfBuilding2>
<Build level="92" className="Ranger" ascendClassName="None"/>
<Tree activeSpec="3">
<Spec title="Early" nodes="{numbers([START, *FULL[:10]])}"/>
<Spec title="Level 12-30" nodes="{numbers([START, *FULL[:25]])}"/>
<Spec title="Final" nodes="{numbers([START, *FULL])}"><Notes><Note nodeId="{FULL[0]}">Very good</Note></Notes></Spec>
<Spec title="Twin" nodes="{numbers([START, *FULL])}"/>
</Tree>
<Skills activeSkillSet="1">
<SkillSet id="1" title="Final"><Skill><Gem gemId="{SPARK}" note="Main skill"/><Gem gemId="{UNLEASH}"/></Skill></SkillSet>
<SkillSet id="2" title="Level 12-30">{gems(SPARK)}</SkillSet>
<SkillSet id="3" title="Early">{gems(COMET)}</SkillSet>
</Skills>
<Items activeItemSet="1">
<Item id="2">
Rarity: UNIQUE
Goldrim
Felt Cap
Implicits: 0
+30% to all Elemental Resistances
</Item>
<ItemSet id="1" title="Final"><Slot name="Helmet" itemId="2" note="Any helmet works"/></ItemSet>
<ItemSet id="2" title="Level 12-30"><Slot name="Helmet" itemId="2"/></ItemSet>
</Items>
<Notes>^1Read this first.
Use ^xFF00AA{{style}} wisely.</Notes>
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

    def test_runes_are_not_part_of_the_piece(self):
        raw = ("Rarity: RARE\nOld Grasp\nPlate Gauntlets\nSockets: S\nRune: Test Rune\nImplicits: 1\n{enchant}{rune}+12 to Strength\n"
               "+80 to maximum Life\n+20 to Strength")
        entries, _ = _gear(Build("Warrior", "", 60, {"Gloves": raw}, {}, [], {}))
        self.assertTrue(entries[0]["additional_text"].endswith("+20 to Strength\n+12 to Strength (rune)"))
        piece = read_piece("Gloves", entries[0])
        self.assertEqual((len(piece.affixes), piece.others), (2, ["+12 to Strength (rune)"]))
        plan = make_plan(Build("Warrior", "", 60, {}, {}, [], {}), {"name": "x", "passives": [], "skills": [], "inventory_slots": entries}, crafting=True)
        step = next(s for p in plan.phases for s in p.steps if s.key.startswith("gear:"))
        self.assertEqual([m.lines for m in step.search.modifiers], [["+80 to maximum Life"], ["+20 to Strength"]])
        self.assertNotIn("12 to Strength", str(step.craft))
        self.assertIn("+32 to Strength", plan.targets["Gloves"].wants)  # para comparar cuenta todo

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
        self.assertEqual([s.title.partition(":")[0] for p in plan.phases for s in p.steps],
                         ["Get +85 Intelligence to use what you wear", "Flask 1"])  # una Ranger no llega a lo que exige Spark a nivel 20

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


class StagesTest(unittest.TestCase):
    def setUp(self):
        self.export = Export(STAGED)
        found, level = suggest_stages(self.export, 2)
        self.found = found
        self.earlier = [Stage(s.name, s.level, self.export.build(**self.export.matching(s.tree, strict=True))) for s in found if s.fits]
        self.data, self.notes = goal_data(self.export.build(**self.export.matching(2)), "Guide", self.earlier, level, self.export.notes)

    def test_levels_come_from_the_name_or_the_points(self):
        self.assertEqual([(s.name, s.level, s.fits) for s in self.found], [("Early", 1, True), ("Level 12-30", 12, True), ("Twin", 31, False)])

    def test_each_thing_has_its_levels(self):
        levels = {TREE.by_id[e["id"]]: e.get("level_interval") for e in self.data["passives"]}
        self.assertEqual({n: levels[n] for n in (FULL[0], FULL[12], FULL[-1])}, {FULL[0]: None, FULL[12]: [12, 100], FULL[-1]: [31, 100]})
        skills = [(e["id"], len(e.get("support_skills", [])), e.get("level_interval")) for e in self.data["skills"]]
        self.assertEqual(skills, [(COMET, 0, [1, 11]), (SPARK, 0, [12, 30]), (SPARK, 1, [31, 100])])
        self.assertEqual([(e["unique_name"], e["level_interval"]) for e in self.data["inventory_slots"]], [("Goldrim", [12, 100])])
        self.assertEqual(parse(_dump(self.data)), self.data)
        self.assertEqual(GoalTree(self.data).taken.keys(), set(FULL))  # el editor muestra la build final

    def test_notes(self):
        text = self.data["description"]
        self.assertIn("Stages: Early (1-11), Level 12-30 (12-30), final build (31-100)", text)
        self.assertTrue(text.endswith("Read this first.\nUse style wisely."))
        self.assertIn("Helmet: Any helmet works", text)
        self.assertIn({"id": TREE.nodes[FULL[0]].id, "additional_text": "Very good"}, self.data["passives"])
        self.assertEqual(self.data["skills"][-1]["additional_text"], "Main skill")

    def test_the_plan_follows_the_stages(self):
        me = Build("Ranger", "", 5, {}, {}, [])
        plan = make_plan(me, self.data, stand_ins=True)
        steps = [(s.title, s.level) for p in plan.phases for s in p.steps]
        self.assertIn(("Change the support gems of Spark", 31), steps)
        self.assertIn("Get Comet", [title for title, _ in steps])
        self.assertEqual(parse(_dump(plan_build(plan, self.data)))["name"], "Guide · plan")
        done = make_plan(Build("Ranger", "", 90, {}, dict.fromkeys(FULL, 0), []), self.data)
        self.assertNotIn("Get Comet", [s.title for p in done.phases for s in p.steps])

    def test_levels_must_go_up(self):
        with self.assertRaisesRegex(PobError, "higher level"):
            goal_data(self.export.build(), "x", self.earlier, 12)

    def test_what_disappears_and_comes_back(self):
        self.assertEqual(_merge([[{"id": "a"}], [], [{"id": "a"}, {"id": "a"}]], [(1, 9), (10, 19), (20, 100)]),
                         [{"id": "a", "level_interval": [1, 9]}, *[{"id": "a", "level_interval": [20, 100]}] * 2])


if __name__ == "__main__":
    unittest.main()
