import json
import unittest

from pathcompanion import equipment
from pathcompanion.builds import parse
from pathcompanion.db import open_database
from pathcompanion.item import Item, Modifier
from pathcompanion.passives import connected, find_gem, load_tree, plan_route, points_at, used_points
from pathcompanion.plan import make_plan, phase_build
from pathcompanion.pob import Build, Skill, parse_build
from test_equipment import XML

GEMS = "Metadata/Items/Gems/"
TREE = load_tree()


def grow(start, count, skip=0):
    """Árbol conectado con las primeras pasivas alcanzables. «skip» cambia por qué lado crece."""
    found, queue = {}, [start]
    for node in queue:
        near = sorted(TREE.nodes[node].near)
        for other in near[skip % len(near):] + near[:skip % len(near)]:
            info = TREE.nodes[other]
            if len(found) < count and other not in found and info.id and info.near and not info.ascendancy and not info.needs \
                    and not any(f in info.flags for f in "smf"):
                found[other] = 0
                queue.append(other)
    return found


def build(passives, **data):
    entries = [{"id": TREE.nodes[n].id, "weapon_set": s} for n, s in passives.items()]
    return parse(json.dumps({"name": "Meta", "ascendancy": "Ranger1", "passives": entries, **data}).encode())


def steps(plan):
    return [step for phase in plan.phases for step in phase.steps]


class RouteTest(unittest.TestCase):
    def check(self, class_name, level, current, target):
        start = TREE.starts[class_name]
        route = plan_route(TREE, start, level, current, target, {})
        taken = dict(current)
        for move in route.moves:
            for node, weapon_set in move.removed.items():
                self.assertEqual(taken.pop(node), weapon_set)
            taken.update(move.added)
            self.assertEqual(taken, move.taken)
            self.assertEqual(len(connected(TREE, start, taken)), len(taken))
            self.assertLessEqual(used_points(taken), max(points_at(move.level), used_points(current)))
            self.assertGreaterEqual(move.level, level)
            level = move.level
        return route, taken

    def test_every_step_is_a_valid_tree(self):
        start = TREE.starts["Ranger"]
        for level, skip in ((1, 0), (40, 2), (75, 3)):
            with self.subTest(level):
                current, target = grow(start, points_at(level), skip), grow(start, 110)
                route, taken = self.check("Ranger", level, current, target)
                self.assertEqual((route.left, route.links), ({}, {}))
                self.assertLessEqual(target.items(), taken.items())

    def test_weapon_sets(self):
        start = TREE.starts["Ranger"]
        target = grow(start, 60)
        ends = [n for n in list(target)[::-1] if len(connected(TREE, start, {k: v for k, v in target.items() if k != n})) == 59][:6]
        current = dict(target)
        target |= dict.fromkeys(ends[:3], 1) | dict.fromkeys(ends[3:], 2)
        self.assertEqual(used_points(target), 57)
        route, taken = self.check("Ranger", 50, current, target)
        self.assertEqual((route.left, taken), ({}, target))

    def test_fills_gaps_and_other_classes(self):
        target = grow(TREE.starts["Witch"], 40)
        for node in list(target)[::7]:
            del target[node]
        for class_name in ("Witch", "Ranger"):
            route, _ = self.check(class_name, 60, {}, target)
            self.assertTrue(route.links)
            self.assertEqual(route.left, {})

    def test_stops_at_the_last_level(self):
        target = grow(TREE.starts["Ranger"], 200)
        route, taken = self.check("Ranger", 90, {}, target)
        self.assertEqual(used_points(taken), points_at(100))
        self.assertEqual(len(route.left), 200 - 123)


class PlanTest(unittest.TestCase):
    def setUp(self):
        start = TREE.starts["Ranger"]
        self.passives = grow(start, 40)
        helmet = Item("", "Rare", "Old Crown", "Iron Hat", modifiers=[Modifier("", lines=["+31 to maximum Life"])])
        self.me = Build("Ranger", "Deadeye", 30, {"Helmet": helmet}, dict(self.passives),
                        [Skill(GEMS + "SkillGemEarthquake", ["Metadata/Items/Gem/SupportGemTwofold"]), Skill(GEMS + "SkillGemShroud")])

    def test_reached_build_has_no_steps(self):
        self.me.skills.pop()
        data = build(self.passives, skills=[{"id": "Metadata/Items/Gem/SkillGemEarthquake", "support_skills": [GEMS + "SupportGemTwofold"]}],
                     inventory_slots=[{"inventory_id": "Helm1", "additional_text": "<rgb(1,2,3)>{<b>{Old Crown\nIron Hat}}\n+31 to maximum Life"}])
        plan = make_plan(self.me, data)
        self.assertEqual(plan.phases, [])
        self.assertEqual(plan.progress, [("Pasivas", 40, 40), ("Habilidades", 1, 1), ("Equipo", 1, 1)])

    def test_skills_follow_levels(self):
        plan = make_plan(self.me, build({}, skills=[
            {"id": GEMS + "SkillGemEarthquake", "support_skills": [GEMS + "SupportGemImpalingBlade"]},
            {"id": GEMS + "SkillGemSlicingWinds", "level_interval": [50, 100]},
            {"id": GEMS + "SkillGemRendingDash", "level_interval": [1, 20]}]))
        self.assertEqual([(p.title, [s.title for s in p.steps]) for p in plan.phases], [
            ("Habilidades y armas", ["Ajusta Earthquake"]), ("Nivel 50", ["Consigue Slicing Winds"]),
            ("Últimos ajustes", ["Retira las habilidades que la build no usa"])])
        self.assertEqual([line[0] for line in steps(plan)[0].lines], ["Añade Impaling Blade I", "Quita Heightened Charges"])
        self.assertEqual(steps(plan)[2].lines, [("Shroud", "")])

    def test_gear(self):
        plan = make_plan(self.me, build({}, inventory_slots=[
            {"inventory_id": "Helm1", "additional_text": "Any Helmet\n1. +60 to maximum Life\n2. +30% to Fire Resistance"},
            {"inventory_id": "Weapon1", "unique_name": "Widowhail"}, {"inventory_id": "Raro9"}]))
        self.assertEqual([p.title for p in plan.phases], ["Habilidades y armas", "Resto del equipo", "Últimos ajustes"][:2])
        self.assertEqual([(s.title, s.detail) for s in steps(plan)], [
            ("Weapon 1: Widowhail", "Hueco vacío"), ("Helmet: Any Helmet", "Llevas Old Crown"), ("Raro9: pieza sin indicaciones", "Hueco vacío")])
        self.assertEqual(steps(plan)[1].lines, [("+60 to maximum Life", "Ahora: +31 to maximum Life"), ("+30% to Fire Resistance", "")])

    def test_ascendancy_has_its_own_phase(self):
        notable = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger1"]].near) if TREE.nodes[n].ascendancy)
        old = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger3"]].near) if TREE.nodes[n].ascendancy)
        data = build(self.passives | {notable: 0})
        for ascendancy, passives, title, expected in (
                ("", {}, "Elige tu ascendencia", ["Supera tu primera prueba de ascendencia", "Elige Deadeye en el altar", "Asigna 1 punto de Deadeye"]),
                ("Pathfinder", {old: 0}, "Cambia de ascendencia", ["Supera una prueba de ascendencia", "Devuelve 1 punto de Pathfinder",
                                                                  "Elige Deadeye en el altar", "Asigna 1 punto de Deadeye"]),
                ("Deadeye", {}, "Ascendencia", ["Asigna 1 punto de Deadeye"])):
            with self.subTest(title):
                plan = make_plan(Build("Ranger", ascendancy, 30, {}, self.passives | passives), data)
                self.assertEqual([(p.title, [s.title for s in p.steps]) for p in plan.phases], [(title, expected)])
                self.assertEqual(plan.warning, "")
        # Aunque la build no detalle sus puntos, hay que cambiarla.
        plan = make_plan(Build("Ranger", "Pathfinder", 30, {}, self.passives | {old: 0}), build(self.passives))
        self.assertEqual(len(plan.phases[0].steps), 3)

    def test_class_warning(self):
        notable = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger1"]].near) if TREE.nodes[n].ascendancy)
        data = build(self.passives | {notable: 0})
        for known in (True, False):  # sin el campo, se deduce de las pasivas de ascendencia
            if not known:
                del data["ascendancy"]
            plan = make_plan(Build("Monk", "", 30, {}, {}), data)
            self.assertIn("es para Ranger y tu personaje es Monk", plan.warning)
            self.assertFalse([s for s in steps(plan) if "ascend" in s.key])
        data = build(self.passives)
        del data["ascendancy"]
        self.assertIn("no indica su clase", make_plan(self.me, data).warning)
        self.assertIn("No se reconoce la clase", make_plan(Build("Nada", "", 30, {}, {}), data).warning)

    def test_quest_points(self):
        self.assertEqual([points_at(70), points_at(70, 10), points_at(1, 0)], [93, 79, 0])
        target = grow(TREE.starts["Ranger"], 93)
        me = Build("Ranger", "", 70, {}, {})
        self.assertEqual(make_plan(me, build(target)).phases[-1].level, 70)
        self.assertEqual(make_plan(me, build(target), quests=10).phases[-1].level, 84)
        # Nunca se cuenta con menos puntos que los ya gastados.
        me.passives = target
        self.assertEqual([p for p in make_plan(me, build(target), quests=0).phases if "pasivas" in p.title], [])

    def test_keys_survive_and_unknown_ids_are_reported(self):
        target = grow(TREE.starts["Ranger"], 90, 1)
        data = build(target)
        data["passives"].append({"id": "no_existe"})
        plan = make_plan(self.me, data)
        keys = [s.key for s in steps(plan)]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys, [s.key for s in steps(make_plan(self.me, data))])
        self.assertIn("no_existe", " ".join(plan.notes))

    def test_phase_as_build(self):
        target = grow(TREE.starts["Ranger"], 90, 1)
        data = build(target, skills=[{"id": GEMS + "SkillGemShroud", "level_interval": [90, 100]}])
        plan = make_plan(self.me, data)
        for number, phase in enumerate(plan.phases):
            result = parse(json.dumps(phase_build(plan, number, data)).encode())
            self.assertEqual({TREE.by_id[p["id"]] for p in result["passives"]}, set(phase.passives))
            self.assertEqual(len(result["skills"]), phase.level >= 90)
        self.assertTrue(any("additional_text" in p for p in phase_build(plan, 0, data)["passives"]))


class StoredTest(unittest.TestCase):
    def test_passives_gems_and_checks(self):
        xml = XML.replace("</PathOfBuilding2>", """<Tree activeSpec="2"><Spec nodes="1"/><Spec nodes="10,20,30,x"><WeaponSet2 nodes="20"/></Spec></Tree>
            <Skills activeSkillSet="1"><SkillSet id="1">
            <Skill enabled="true" source="Tree:1"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGemShroud"/></Skill>
            <Skill enabled="true"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGemEarthquake"/>
            <Gem enabled="true" gemId="Metadata/Items/Gem/SupportGemTwofold"/><Gem enabled="false" gemId="Metadata/Items/Gem/SupportGemHeft"/></Skill>
            </SkillSet></Skills></PathOfBuilding2>""")
        db = open_database(":memory:")
        self.addCleanup(db.close)
        for _ in range(2):
            character = equipment.import_build(db, "Prueba", parse_build(xml))
        name, found = equipment.load_character(db, character)
        self.assertEqual((name, found.class_name, found.level, found.passives), ("Prueba", "Ranger", 90, {10: 0, 20: 2, 30: 0}))
        self.assertEqual(found.skills, [Skill("Metadata/Items/Gems/SkillGemEarthquake", ["Metadata/Items/Gem/SupportGemTwofold"])])
        self.assertEqual(found.equipment["Weapon 1"].name, "Old Song")
        equipment.save_check(db, character, "a.build", "paso", True)
        self.assertEqual(equipment.load_checks(db, character, "a.build"), {"paso"})
        self.assertEqual(equipment.load_checks(db, character, "b.build"), set())
        equipment.save_check(db, character, "a.build", "paso", False)
        self.assertEqual(equipment.load_checks(db, character, "a.build"), set())
        for points in (None, 0, 12, None):
            equipment.save_quest_points(db, character, points)
            self.assertEqual(equipment.load_quest_points(db, character), points)

    def test_gem_names(self):
        self.assertEqual(find_gem("Metadata/Items/Gem/SupportGemTwofold").name, "Heightened Charges")
        self.assertIsNone(find_gem("nada"))
