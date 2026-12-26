import json
import unittest

from pathcompanion import equipment
from pathcompanion.builds import parse
from pathcompanion.db import open_database
from pathcompanion.item import Item, Modifier
from pathcompanion.passives import Budget, connected, find_gem, gear_level, load_tree, plan_route, points_at
from pathcompanion.plan import make_plan, plan_build
from pathcompanion.pob import Build, Skill, parse_build
from test_equipment import XML

GEMS = "Metadata/Items/Gems/"
TREE = load_tree()


def grow(start, count, skip=0):
    """Árbol conectado que crece a lo ancho o, con «skip», alejándose del inicio por un camino distinto para cada valor."""
    found, queue = {}, [start]
    while len(found) < count:
        node = queue.pop(-1 if skip else 0)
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
    def check(self, class_name, level, current, target, budget=None):
        start = TREE.starts[class_name]
        budget = budget or Budget()
        route = plan_route(TREE, start, level, current, target, {}, budget=budget)
        taken = dict(current)
        for move in route.moves:
            for node, weapon_set in move.removed.items():
                self.assertEqual(taken.pop(node), weapon_set)
            taken.update(move.added)
            self.assertEqual(taken, move.taken)
            self.assertEqual(len(connected(TREE, start, taken)), len(taken))
            self.assertEqual(budget.over(taken, move.level), (set(), set()))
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
        route, taken = self.check("Ranger", 50, current, target)
        self.assertEqual((route.left, taken), ({}, target))

    def specialised(self, start, common, *sizes):
        """Árbol con tantas pasivas comunes y, colgando de ellas, tantas de cada conjunto de armas."""
        taken = grow(start, common)
        spare = [n for n in grow(start, common + 150) if n not in taken]
        for number, size in enumerate(sizes, 1):
            for _ in range(size):
                node = next(n for n in spare if n not in taken and len(connected(TREE, start, taken | {n: number})) == len(taken) + 1)
                taken[node] = number
        return taken

    def test_each_weapon_set_has_its_own_points(self):
        budget = Budget()
        # A nivel 40: 39 puntos de nivel y 8 de misiones, que valen a la vez en los dos conjuntos.
        self.assertEqual(budget.over({**dict.fromkeys(range(39), 0), **dict.fromkeys(range(100, 108), 1), **dict.fromkeys(range(200, 208), 2)}, 40),
                         (set(), set()))
        self.assertEqual(budget.over({**dict.fromkeys(range(30), 0), **dict.fromkeys(range(100, 109), 1)}, 40), ({1}, set()))
        self.assertEqual(budget.over({**dict.fromkeys(range(40), 0), **dict.fromkeys(range(100, 108), 2)}, 40), (set(), {2}))
        self.assertEqual(budget.over({1: 3}, 40), ({3}, set()))
        self.assertEqual(budget.free({**dict.fromkeys(range(39), 0), **dict.fromkeys(range(100, 108), 1), 200: 2}, 40), {0: 0, 1: 0, 2: 7})
        self.assertEqual(Budget(quests=4, special=6, sets=3).limit(40, 3), 10)

    def test_free_points_of_one_set_do_not_touch_the_other(self):
        start = TREE.starts["Ranger"]
        full = self.specialised(start, 39, 8, 8)
        second = [n for n, s in full.items() if s == 2]
        current = {n: s for n, s in full.items() if n not in second[-3:]}
        route, taken = self.check("Ranger", 40, current, full)
        self.assertEqual((taken, [m.level for m in route.moves]), (full, [40] * len(route.moves)))
        self.assertFalse(any(m.removed for m in route.moves))

    def test_swaps_inside_the_same_set(self):
        start = TREE.starts["Ranger"]
        full = self.specialised(start, 39, 8, 8)
        first = [n for n, s in full.items() if s == 1]
        target = {n: s for n, s in full.items() if n != first[-1]}
        extra = next(n for n in grow(start, 190) if n not in full and len(connected(TREE, start, target | {n: 1})) == len(full))
        route, taken = self.check("Ranger", 40, full, target | {extra: 1})
        self.assertEqual([(m.level, m.removed, m.added) for m in route.moves], [(40, {first[-1]: 1}, {extra: 1})])

    def test_set_limit(self):
        start = TREE.starts["Ranger"]
        target = self.specialised(start, 30, 30)
        for budget, left in ((Budget(), 6), (Budget(special=6), 0)):
            route, taken = self.check("Ranger", 90, {}, target, budget)
            self.assertEqual(len(route.left), left)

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
        self.assertEqual(len(taken), points_at(100))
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

    def test_weapon_sets_are_shown_apart(self):
        start = TREE.starts["Duelist"]
        third = next(n for n, i in TREE.nodes.items() if "w" in i.flags)
        common = grow(start, 30)
        ends = [n for n in grow(start, 120) if n not in common and len(connected(TREE, start, common | {n: 1})) == 31][:3]
        me = Build("Duelist", "Master at Arms", 40, {}, common | {third: 0} | {n: 3 for n in ends[:2]})
        data = build(common | {ends[2]: 2} | {third: 0}, ascendancy="Duelist1")
        plan = make_plan(me, data)
        self.assertEqual(plan.progress[:2], [("Pasivas comunes", 30, 30), ("Pasivas del conjunto de armas 2", 0, 1)])
        self.assertIn("1 del conjunto de armas 2" if not TREE.nodes[ends[2]].is_goal else "punto", steps(plan)[0].detail)
        # Knight no tiene tercer conjunto: sus pasivas se devuelven en la fase de ascendencia.
        plan = make_plan(me, build(common, ascendancy="Duelist2"))
        self.assertEqual(plan.phases[0].steps[1].title, "Devuelve 2 pasivas del conjunto de armas 3")
        self.assertEqual(plan.passives, common)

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

    def test_whole_plan_in_one_build(self):
        target = grow(TREE.starts["Ranger"], 90, 1)
        data = build(target, skills=[{"id": GEMS + "SkillGemShroud", "level_interval": [90, 100]}, {"id": GEMS + "SkillGemRendingDash"}])
        plan = make_plan(self.me, data)
        result = parse(json.dumps(plan_build(plan, data)).encode())

        def shown(level):
            found = {}
            for entry in result["passives"]:
                low, high = entry.get("level_interval", [1, 100])
                if low <= level <= high:
                    self.assertNotIn(entry["id"], found)
                    found[entry["id"]] = entry.get("weapon_set", 0)
            return {TREE.by_id[k]: v for k, v in found.items()}

        # A cada nivel, el juego muestra justo el árbol que el plan tiene entonces.
        moves = [m for p in plan.phases for m in p.moves]
        for level in range(30, 101):
            self.assertEqual(shown(level), next((m.taken for m in reversed(moves) if m.level <= level), plan.passives))
        self.assertEqual(shown(100), target)
        self.assertTrue(all("Fase " in e["additional_text"] for e in result["passives"] if TREE.by_id[e["id"]] not in plan.passives))
        self.assertEqual(result["skills"][0]["level_interval"], [90, 100])
        data["skills"][0]["level_interval"] = [50, 100]  # dentro de una fase que acaba más tarde
        self.assertEqual(plan_build(make_plan(self.me, data), data)["skills"][0]["level_interval"], [50, 100])
        self.assertIn("Fase 1", result["skills"][1]["additional_text"])
        self.assertIn("de oro", result["description"])
        self.assertEqual(data["skills"][1], {"id": GEMS + "SkillGemRendingDash"})  # la build original no cambia

    def test_respec_gold_follows_the_level(self):
        target = grow(TREE.starts["Ranger"], 40, 1)
        prices = []
        for level in (30, 90):
            self.me.level = level
            self.me.passives = grow(TREE.starts["Ranger"], points_at(level), 2)
            plan = make_plan(self.me, build(target))
            for phase in plan.phases:
                self.assertEqual(phase.gold, sum(len(m.removed) * TREE.respec[m.level - 1] for m in phase.moves))
                self.assertEqual("de oro" in phase.detail, bool(phase.gold))
            prices.append(sum(p.gold for p in plan.phases))
        self.assertGreater(prices[0], 0)
        self.assertEqual((TREE.respec[29], TREE.respec[89], len(TREE.respec)), (470, 5081, 100))

    def test_ascendancy_points_wait_for_their_trial(self):
        start = TREE.starts["Ranger1"]
        nodes = [start]
        for node in nodes:
            nodes += [n for n in sorted(TREE.nodes[node].near) if TREE.nodes[n].ascendancy and "f" not in TREE.nodes[n].flags and n not in nodes]
        nodes = nodes[1:7]
        data = build(self.passives | dict.fromkeys(nodes, 0))
        plan = make_plan(Build("Ranger", "Deadeye", 30, {}, self.passives | dict.fromkeys(nodes[:1], 0)), data)
        self.assertEqual([(p.level, s.title) for p in plan.phases for s in p.steps],
                         [(30, "Asigna 1 punto de Deadeye"), (45, "Asigna 2 puntos de Deadeye"), (65, "Asigna 2 puntos de Deadeye")])
        found = {p["id"]: p.get("level_interval") for p in plan_build(plan, data)["passives"]}
        self.assertEqual([found[TREE.nodes[n].id] for n in nodes], [None, None, [45, 100], [45, 100], [65, 100], [65, 100]])
        # Cambiar de ascendencia cuesta cinco veces más por punto.
        old = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger3"]].near) if TREE.nodes[n].ascendancy)
        plan = make_plan(Build("Ranger", "Pathfinder", 30, {}, self.passives | {old: 0}), data)
        self.assertEqual(plan.phases[0].gold, 5 * 470)

    def test_gear_waits_for_its_level(self):
        self.assertEqual(gear_level("Choir of the Storm"), 55)
        plan = make_plan(self.me, build({}, inventory_slots=[{"inventory_id": "Amulet1", "unique_name": "Choir of the Storm"}]))
        self.assertEqual([(p.title, p.steps[0].detail) for p in plan.phases][0], ("Nivel 55", "Desde el nivel 55 · Hueco vacío"))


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
