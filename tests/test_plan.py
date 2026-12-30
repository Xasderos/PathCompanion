import json
import unittest

from pathcompanion import equipment
from pathcompanion.anoints import asked
from pathcompanion.attributes import Coming, Outfit, State, gem_needs, wear
from pathcompanion.builds import parse
from pathcompanion.db import open_database
from pathcompanion.item import Item, Modifier
from pathcompanion.passives import Budget, ascendancy_order, Node, Tree, connected, find_gear, find_gem, gear_level, link_target, load_tree, plan_route, points_at
from pathcompanion.plan import _Planner, gold_left, gold_text, make_plan, plan_build
from pathcompanion.pob import Build, Skill, parse_build, parse_pob_item
from pathcompanion.progress import achieved, focus, keys, read
from pathcompanion.settings import DEFAULTS
from pathcompanion.sources import tier
from pathcompanion.trade import can_search, prepare
from pathcompanion.upgrades import CAMPAIGN_END, amounts_given, character_resistances, goal_at, item_lines, line_resistances, maximum_resistances, modifiers_met, penalty, slot_base
from pathcompanion.verdict import wear_checks, outfit_now, resistance_drops, with_item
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


class NotablesTest(unittest.TestCase):
    """Las notables van antes que las pasivas que solo sirven de paso."""

    def test_small_passives_wait_for_every_notable(self):
        target = grow(TREE.starts["Ranger"], 110)
        route = plan_route(TREE, TREE.starts["Ranger"], 1, {}, target, {})
        big = [TREE.nodes[m.goal].is_goal for m in route.moves]
        self.assertIn(True, big)
        self.assertEqual(big, sorted(big, reverse=True))

    def test_a_group_of_notables_beats_a_closer_one(self):
        """Tres notables juntas a cuatro puntos salen mejor que una suelta a tres."""
        def node(name, *near, flags=""):
            return Node(name, "", flags, name, "", set(near), [], 0, 0, near)

        tree = Tree({0: node("start", 1, 4, flags="s"), 1: node("a", 0, 2), 2: node("b", 1, 3), 3: node("alone", 2, flags="n"),
                     4: node("c", 0, 5), 5: node("d", 4, 6), 6: node("e", 5, 7, 8, 9), 7: node("one", 6, flags="n"),
                     8: node("two", 6, flags="n"), 9: node("three", 6, flags="n")})
        route = plan_route(tree, 0, 1, {}, dict.fromkeys(range(1, 10), 0), {})
        self.assertEqual([m.goal for m in route.moves], [7, 8, 9, 3])

    def test_small_passives_of_a_weapon_set_do_not_spend_what_a_notable_needs(self):
        def node(name, *near, flags=""):
            return Node(name, "", flags, name, "", set(near), [], 0, 0, near)

        tree = Tree({0: node("start", 1, 4, flags="s"), 1: node("a", 0, 2), 2: node("b", 1, 3), 3: node("notable", 2, flags="n"),
                     4: node("c", 0, 5), 5: node("d", 4)})
        route = plan_route(tree, 0, 3, {}, {1: 0, 2: 0, 3: 0, 4: 1, 5: 1}, {}, budget=Budget(special=2))
        self.assertEqual([(m.level, m.goal) for m in route.moves][0], (4, 3))
        self.assertEqual(route.left, {})

    def test_each_trial_reaches_a_notable(self):
        for ascendancy in ("Ranger1", "Witch1", "Witch2", "Witch3"):
            with self.subTest(ascendancy):
                every = {n for n, i in TREE.nodes.items() if i.ascendancy == ascendancy and "s" not in i.flags}
                order = ascendancy_order(TREE, TREE.starts[ascendancy], (), every)
                self.assertEqual(set(order), every)
                paid = [n for n in order if "f" not in TREE.nodes[n].flags][:8]
                self.assertEqual([bool(TREE.nodes[n].worth) for n in paid], [False, True] * 4)


class LinkTest(unittest.TestCase):
    def test_weapon_set_passives_do_not_block_the_way(self):
        """Si la única entrada a una zona es de un conjunto de armas, pasa a ser común."""
        start = TREE.starts["Ranger"]
        target = grow(start, 60, 1)
        gate = next(n for n in target if len(connected(TREE, start, {k: 0 for k in target if k != n})) < 50)
        target[gate] = 1
        goal = target | link_target(TREE, start, target, {})
        self.assertEqual(len(connected(TREE, start, goal)), len(goal))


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
        plan = make_plan(self.me, data, gem_level=1)
        self.assertEqual(plan.phases, [])
        self.assertEqual(plan.progress, [("Passives", 40, 40), ("Skills", 1, 1), ("Gear", 1, 1)])

    def test_skills_follow_levels(self):
        plan = make_plan(self.me, build({}, skills=[
            {"id": GEMS + "SkillGemEarthquake", "support_skills": [GEMS + "SupportGemImpalingBlade"]},
            {"id": GEMS + "SkillGemSlicingWinds", "level_interval": [50, 100]},
            {"id": GEMS + "SkillGemRendingDash", "level_interval": [1, 20]}]), gem_level=1)
        self.assertEqual([(p.title, [s.title for s in p.steps]) for p in plan.phases], [
            ("Skills and weapons", ["Adjust Earthquake"]), ("Level 50", ["Get Slicing Winds"]),
            ("Finishing touches", ["Remove the skills the build does not use"])])
        self.assertEqual([line[0] for line in steps(plan)[0].lines], ["Add Impaling Blade I", "Remove Heightened Charges"])
        self.assertEqual(steps(plan)[2].lines, [("Shroud", "")])

    def test_gear(self):
        plan = make_plan(self.me, build({}, inventory_slots=[
            {"inventory_id": "Helm1", "additional_text": "Any Helmet\n1. +60 to maximum Life\n2. +30% to Fire Resistance"},
            {"inventory_id": "Weapon1", "unique_name": "Widowhail"}, {"inventory_id": "Raro9"}]))
        # Un casco con +30% a un elemento exige nivel 38: el 80 % del nivel de objeto desde el que sale ese tier.
        self.assertEqual([p.title for p in plan.phases], ["Skills and weapons", "Rest of the gear", "Level 38"])
        self.assertEqual([(s.title, s.detail) for s in steps(plan)], [
            ("Weapon 1: Widowhail", "Tier 3, common · Empty slot"), ("Raro9: no details given", "Empty slot"),
            ("Helmet: Any Helmet", "From level 38 · Wearing Old Crown · Needs item level 48")])
        self.assertEqual(steps(plan)[2].lines, [("+60 to maximum Life", "Now: +31 to maximum Life"), ("+30% to Fire Resistance", "")])

    def test_ascendancy_has_its_own_phase(self):
        notable = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger1"]].near) if TREE.nodes[n].ascendancy)
        old = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger3"]].near) if TREE.nodes[n].ascendancy)
        data = build(self.passives | {notable: 0})
        for ascendancy, passives, title, expected in (
                ("", {}, "Choose your ascendancy", ["Complete your first ascendancy trial", "Choose Deadeye at the altar", "Allocate 1 point of Deadeye"]),
                ("Pathfinder", {old: 0}, "Change ascendancy", ["Complete an ascendancy trial", "Refund 1 point of Pathfinder",
                                                                  "Choose Deadeye at the altar", "Allocate 1 point of Deadeye"]),
                ("Deadeye", {}, "Ascendancy", ["Allocate 1 point of Deadeye"])):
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
            self.assertIn("is for Ranger and your character is Monk", plan.warning)
            self.assertFalse([s for s in steps(plan) if "ascend" in s.key])
        data = build(self.passives)
        del data["ascendancy"]
        self.assertIn("does not state its class", make_plan(self.me, data).warning)
        self.assertIn("class is not recognised", make_plan(Build("Nada", "", 30, {}, {}), data).warning)

    def test_weapon_sets_are_shown_apart(self):
        start = TREE.starts["Duelist"]
        third = next(n for n, i in TREE.nodes.items() if "w" in i.flags)
        common = grow(start, 30)
        ends = [n for n in grow(start, 120) if n not in common and len(connected(TREE, start, common | {n: 1})) == 31][:3]
        me = Build("Duelist", "Master at Arms", 40, {}, common | {third: 0} | {n: 3 for n in ends[:2]})
        data = build(common | {ends[2]: 2} | {third: 0}, ascendancy="Duelist1")
        plan = make_plan(me, data)
        self.assertEqual(plan.progress[:2], [("Shared passives", 30, 30), ("Weapon set 2 passives", 0, 1)])
        self.assertIn("(weapon set 2", steps(plan)[0].lines[0][0])
        # Knight no tiene tercer conjunto: sus pasivas se devuelven en la fase de ascendencia.
        plan = make_plan(me, build(common, ascendancy="Duelist2"))
        self.assertEqual(plan.phases[0].steps[1].title, "Refund 2 weapon set 3 passives")
        self.assertEqual(plan.passives, common)

    def test_quest_points(self):
        self.assertEqual([points_at(70), points_at(70, 10), points_at(1, 0)], [93, 79, 0])
        target = grow(TREE.starts["Ranger"], 93)
        me = Build("Ranger", "", 70, {}, {})
        self.assertEqual(make_plan(me, build(target)).phases[-1].level, 70)
        self.assertEqual(make_plan(me, build(target), quests=10).phases[-1].level, 84)
        # Nunca se cuenta con menos puntos que los ya gastados.
        me.passives = target
        self.assertEqual([p for p in make_plan(me, build(target), quests=0).phases if "passives" in p.title], [])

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
            expected = dict(next((m.taken for m in reversed(moves) if m.level <= level), plan.passives))
            expected |= {n: m.added[n] for m in moves if m.level > level for n, since in m.since.items() if since <= level}
            self.assertEqual(shown(level), expected)
            self.assertEqual(set(connected(TREE, TREE.starts["Ranger"], expected)), set(expected))
            self.assertLessEqual(len(expected), points_at(level) + max(0, len(plan.passives) - points_at(plan.level)))
        self.assertEqual(shown(100), target)
        self.assertTrue(all("Phase " in e["additional_text"] for e in result["passives"] if TREE.by_id[e["id"]] not in plan.passives))
        self.assertEqual(result["skills"][0]["level_interval"], [90, 100])
        data["skills"][0]["level_interval"] = [50, 100]  # dentro de una fase que acaba más tarde
        self.assertEqual(plan_build(make_plan(self.me, data), data)["skills"][0]["level_interval"], [50, 100])
        self.assertIn("Phase 1", result["skills"][1]["additional_text"])
        self.assertIn(" gold", result["description"])
        self.assertEqual(data["skills"][1], {"id": GEMS + "SkillGemRendingDash"})  # la build original no cambia

    def test_the_build_file_follows_the_phase(self):
        target = grow(TREE.starts["Ranger"], 90, 1)
        me = Build("Ranger", "", 90, {}, grow(TREE.starts["Ranger"], 90, 2))
        data = build(target)
        plan = make_plan(me, data)
        self.assertGreater(len([p for p in plan.phases if p.level <= 90]), 2)

        def shown(level, *marks):
            result = parse(json.dumps(plan_build(plan, data, focus=focus(plan, *marks))).encode())
            found = {}
            for entry in result["passives"]:
                low, high = entry.get("level_interval", [1, 100])
                if low <= level <= high:
                    self.assertNotIn(entry["id"], found)
                    found[entry["id"]] = entry
            return {TREE.by_id[k]: v.get("weapon_set", 0) for k, v in found.items()}, found, result["description"]

        # Con cada fase hecha se ve el árbol de la siguiente, y al subir de nivel no falta nada.
        checks = set()
        for number, phase in enumerate(plan.phases, 1):
            tree, entries, text = shown(90, checks)
            if phase.level <= 90:
                # El siguiente cambio del árbol no espera a su fase.
                expected, spend = dict(phase.passives), set()
                opened = focus(plan, checks).open - {k for s in phase.steps for k in keys(s)}
                for key in (k for p in plan.phases for s in p.steps for k in keys(s) if k in opened):
                    kind, node, weapon_set = key.partition("#")[0].split(":")
                    if kind == "take":
                        expected[int(node)] = int(weapon_set)
                        spend.add(int(node))
                    else:
                        expected.pop(int(node), None)
                self.assertEqual(tree, expected)
                self.assertIn(f"YOU ARE IN: Phase {number} of {len(plan.phases)}: {phase.title}", text)
                self.assertEqual({e["additional_text"].split("\n")[1] for e in entries.values()
                                  if "DO NOW: take it" in e.get("additional_text", "") and TREE.by_id[e["id"]] not in spend} - {f"Phase {number} of {len(plan.phases)}: {phase.title}"}, set())
            self.assertEqual(shown(100, checks)[0], plan.phases[-1].passives)
            checks |= {k for s in phase.steps for k in keys(s)}
        tree, entries, text = shown(90, checks)
        self.assertEqual((tree, [e for e in entries.values() if "Phase" in e.get("additional_text", "")]), (plan.phases[-1].passives, []))
        self.assertIn("You have done every phase", text)
        # Lo pospuesto espera, y lo que se va a devolver en otra fase lo dice.
        checks = {k for s in plan.phases[0].steps for k in keys(s)}
        step = next(s for s in plan.phases[1].steps if s.key.startswith("in:"))
        self.assertFalse({int(k.split(":")[1]) for k in step.parts} & shown(90, checks, set(step.parts))[0].keys())
        self.assertTrue(any("Refund it after phase" in e.get("additional_text", "") for e in shown(90, set())[1].values()))

    def test_the_tree_lights_only_what_to_do_next(self):
        me = Build("Ranger", "", 90, {}, grow(TREE.starts["Ranger"], 90, 2))
        data = build(grow(TREE.starts["Ranger"], 113, 1))
        plan, checks, taken = make_plan(me, data), set(), dict(me.passives)
        tree_steps = [s for p in plan.phases for s in p.steps if s.key.startswith("in:")]
        for _ in range(len(tree_steps)):
            following = focus(plan, checks)
            if not following.tree:
                break
            result = parse(json.dumps(plan_build(plan, data, focus=following, only_next=True)).encode())
            lit = {TREE.by_id[e["id"]]: e for e in result["passives"] if e.get("level_interval", [1])[0] <= 90}
            some = {k for s in tree_steps if s.key in following.tree for k in keys(s)} - checks
            self.assertEqual({int(k.split(":")[1]) for k in some}, lit.keys())
            for key in some:
                node = int(key.split(":")[1])
                self.assertIn("REFUND this" if key.startswith("give:") else "TAKE this", lit[node]["additional_text"])
                self.assertEqual(node in taken, key.startswith("give:"))
            for key in some:
                node = int(key.split(":")[1])
                taken.pop(node) if key.startswith("give:") else taken.update({node: 0})
            checks |= some
        self.assertEqual(taken, plan.phases[-1].passives)
        # Sin nada que reasignar, cada nivel enciende lo suyo.
        me.passives = grow(TREE.starts["Ranger"], points_at(90), 1)
        data = build(grow(TREE.starts["Ranger"], 120, 1))
        plan = make_plan(me, data)
        result = plan_build(plan, data, focus=focus(plan, set()), only_next=True)
        self.assertEqual({p["id"] for p in result["passives"]} & {TREE.nodes[n].id for n in me.passives}, set())
        self.assertIn([95, 100], [p.get("level_interval") for p in result["passives"]])

    def test_the_build_file_keeps_the_stand_in_until_the_phase_of_the_unique(self):
        self.me.level = 70
        data = build(self.passives, inventory_slots=[{"inventory_id": "Belt1", "unique_name": "Headhunter"}, {"inventory_id": "Boots1", "unique_name": "Wanderlust"}])
        for options in (0, 5):
            plan = make_plan(self.me, data, stand_ins=True, options=options)
            self.assertGreater(len(plan.phases), 1)
            slots = plan_build(plan, data, focus=focus(plan, set()))["inventory_slots"]
            now = [s for s in slots if s["inventory_id"] == "Belt1" and s.get("level_interval", [1])[0] <= self.me.level]
            self.assertEqual(len(now), 1)
            self.assertEqual("ny of these: " in now[0]["additional_text"], bool(options))
            done = {k for p in plan.phases[:-1] for s in p.steps for k in keys(s)}
            slots = plan_build(plan, data, focus=focus(plan, done))["inventory_slots"]
            belt = next(s for s in slots if s.get("unique_name") == "Headhunter")
            self.assertEqual(belt.get("level_interval", [1])[0] <= self.me.level, True)
            self.assertIn("DO NOW: get it", belt["additional_text"])

    def test_respec_gold_follows_the_level(self):
        target = grow(TREE.starts["Ranger"], 40, 1)
        prices = []
        for level in (30, 90):
            self.me.level = level
            self.me.passives = grow(TREE.starts["Ranger"], points_at(level), 2)
            plan = make_plan(self.me, build(target))
            for phase in plan.phases:
                self.assertEqual(phase.gold, sum(len(m.removed) * TREE.respec[m.level - 1] for m in phase.moves))
                self.assertEqual(" gold" in phase.detail, bool(phase.gold))
            prices.append(sum(p.gold for p in plan.phases))
        self.assertGreater(prices[0], 0)
        self.assertEqual((TREE.respec[29], TREE.respec[89], len(TREE.respec)), (470, 5081, 100))

    def test_steps_and_notes_say_the_gold_and_the_weapon_set(self):
        start = TREE.starts["Ranger"]
        common = grow(start, 111)
        ends = [n for n in grow(start, 211) if n not in common and len(connected(TREE, start, common | {n: 1})) == 112][:4]
        me = Build("Ranger", "", 90, {}, common | {ends[0]: 1, ends[1]: 1}, [Skill(GEMS + "SkillGemShroud", [GEMS + "SkillGemAcrimonySupport"])])
        data = build(common | {ends[0]: 2, ends[2]: 1, ends[3]: 2}, skills=[{"id": GEMS + "SkillGemRendingDash"}])
        plan = make_plan(me, data)
        change = [s for s in steps(plan) if any(k.startswith("give:") for k in s.parts)]
        self.assertTrue(change)
        gives = {k for s in change for k in s.parts if k.startswith("give:")}
        self.assertEqual(sum(gold_left(s) for s in change), len(gives) * TREE.respec[89])
        # Pasar una pasiva a otro conjunto de armas también es devolverla.
        moved = next(s for s in steps(plan) if s.moved)
        self.assertEqual((moved.moved, gold_left(moved)), ({ends[0]: 1}, TREE.respec[89]))
        self.assertIn("(weapon set 2, now in weapon set 1", " ".join(line for line, _ in moved.lines))
        self.assertEqual(sum(gold_left(s, gives) for s in change), 0)
        unused = next(s for s in steps(plan) if s.key.startswith("unused:"))
        self.assertEqual((gold_left(unused), unused.reshape), (0, TREE.respec[89]))  # opcional: no se suma
        self.assertIn("very roughly 5,080 gold", gold_text(unused))
        self.assertEqual(gold_text(unused, set(unused.parts)), "")
        for only_next in (False, True):
            result = plan_build(plan, data, focus=focus(plan, set()), only_next=only_next)
            text = result["description"]
            for part in ("GOLD: about ", "WEAPON SETS in ", "Weapon set 1 (1 passive): ", "Weapon set 2 (2 passives): ", "Costs about 5,080 gold"):
                self.assertIn(part, text)
            self.assertRegex(text, r"(?i)refund from WEAPON SET 1: ")
            for entry in result["passives"]:
                if entry.get("weapon_set"):
                    self.assertIn(f"WEAPON SET {entry['weapon_set']}", entry["additional_text"])
        notes = [e["additional_text"] for e in result["passives"]]
        done = {k for s in change for k in s.parts}
        later = plan_build(plan, data, focus=focus(plan, done), only_next=True)
        self.assertTrue(any("MOVE this passive from WEAPON SET 1 to WEAPON SET 2" in e["additional_text"] for e in later["passives"]))
        self.assertTrue(any("REFUND this passive from WEAPON SET 1" in n and "Costs about 5,080 gold" in n for n in notes))
        # Sin conjuntos de armas no se nombran.
        me.passives, data = grow(start, 60, 2), build(grow(start, 60, 1))
        plan = make_plan(me, data)
        result = plan_build(plan, data, focus=focus(plan, set()), only_next=True)
        self.assertNotIn("WEAPON SET", json.dumps(result))
        self.assertNotIn("SHARED", json.dumps(result))

    def test_ascendancy_points_wait_for_their_trial(self):
        every = {n for n, i in TREE.nodes.items() if i.ascendancy == "Ranger1" and not any(f in i.flags for f in "sf")}
        nodes = ascendancy_order(TREE, TREE.starts["Ranger1"], (), every)[:6]
        data = build(self.passives | dict.fromkeys(nodes, 0))
        plan = make_plan(Build("Ranger", "Deadeye", 30, {}, self.passives | dict.fromkeys(nodes[:1], 0)), data)
        self.assertEqual([(p.level, s.title) for p in plan.phases for s in p.steps],
                         [(30, "Allocate 1 point of Deadeye"), (45, "Allocate 2 points of Deadeye"), (65, "Allocate 2 points of Deadeye")])
        found = {p["id"]: p.get("level_interval") for p in plan_build(plan, data)["passives"]}
        self.assertEqual([found[TREE.nodes[n].id] for n in nodes], [None, None, [45, 100], [45, 100], [65, 100], [65, 100]])
        # Cambiar de ascendencia cuesta cinco veces más por punto.
        old = next(n for n in sorted(TREE.nodes[TREE.starts["Ranger3"]].near) if TREE.nodes[n].ascendancy)
        plan = make_plan(Build("Ranger", "Pathfinder", 30, {}, self.passives | {old: 0}), data)
        self.assertEqual(plan.phases[0].gold, 5 * 470)

    def test_gear_waits_for_its_level(self):
        self.assertEqual(gear_level("Defiance of Destiny"), 56)
        plan = make_plan(self.me, build({}, inventory_slots=[{"inventory_id": "Amulet1", "unique_name": "Defiance of Destiny"}]))
        self.assertEqual([(p.title, p.steps[0].detail) for p in plan.phases][0], ("Level 56", "From level 56 · Tier 2, uncommon · Empty slot"))


class PriorityTest(unittest.TestCase):
    """Lo fácil y lo que más protege va antes; lo difícil, al final y con algo parecido mientras tanto."""

    def setUp(self):
        self.passives = grow(TREE.starts["Ranger"], 40)
        self.quests = {n: 0 for n, i in TREE.nodes.items() if i.stats in ("+10% to Cold Resistance", "+10% to Fire Resistance") and "f" in i.flags}
        gloves = parse_pob_item("Rarity: RARE\nOld Grasp\nPlate Gauntlets\nArmour: 70\nSockets: S S\nRune: None\nRune: Adept Rune\nImplicits: 1\n"
                                "{enchant}{rune}+9 to Dexterity\n+80 to maximum Life\n+10% to Lightning Resistance")
        ring = Item("", "Rare", "Old Loop", "Iron Ring", modifiers=[Modifier("", lines=["+12% to all Elemental Resistances"])])
        swap = Item("", "Rare", "Old Song", "Crude Bow", modifiers=[Modifier("", lines=["+90% to Fire Resistance"])])
        self.me = Build("Ranger", "Deadeye", 70, {"Gloves": gloves, "Ring 1": ring, "Weapon 1 Swap": swap}, self.passives | self.quests,
                        [Skill(GEMS + "SkillGemEarthquake", [])])
        self.lineage = [{"id": GEMS + "SkillGemEarthquake", "support_skills": [GEMS + "SupportGemOisinsOath"]}]

    def test_resistances_count_quests_and_the_campaign_penalty(self):
        stats = line_resistances(s for n in self.passives for s in TREE.nodes[n].stats.split("; "))
        found = character_resistances(self.me)
        self.assertEqual({e: found.values[e] - stats[e] for e in ("Fire", "Cold", "Lightning")}, {"Fire": -38, "Cold": -38, "Lightning": -38})
        self.assertEqual(found.quests, ["Lightning"])
        self.me.passives = self.passives  # importado sin recompensas de misiones: se suponen hechas
        self.assertEqual(character_resistances(self.me).quests, [])
        self.assertEqual(len(character_resistances(self.me, 0).quests), 3)
        self.assertEqual([penalty(n) for n in (1, 16, 64, 65)], [0, 10, 50, 60])
        self.assertEqual([goal_at(75, n) for n in (1, 40, 65, 90)], [0, 36, 75, 75])
        steps = [goal_at(75, n) - goal_at(75, n - 1) for n in range(2, 67)]
        self.assertTrue(0 <= min(steps) and max(steps) <= 2)  # sin saltos

    def test_the_goal_follows_the_maximum_resistance(self):
        self.assertEqual(maximum_resistances(["+5(3-5)% to Maximum Fire Resistance", "+1% to all Maximum Elemental Resistances", "-(6-4)% to Maximum Cold Resistance",
                                              "+2% to Maximum Cold Resistance while Shapeshifted", "+40% to maximum Lightning Resistance", "+9% to Fire Resistance"]),
                         {"Fire": 81, "Cold": 71, "Lightning": 90, "Chaos": 75})
        self.assertEqual([goal_at(75, 70, 80), goal_at(60, 70, 80), goal_at(75, 70, 70)], [80, 60, 70])
        belt = Item("", "Rare", "Old Cord", "Long Belt", modifiers=[Modifier("", lines=["+5% to Maximum Fire Resistance"])])

        def detail(**slots):
            return next(p.detail for p in make_plan(self.me, build(self.passives, **slots), goal=75).phases if p.title == "Elemental resistances")

        self.assertIn("Aim for 75% each at your level", detail())
        # La que dará la build se busca cuando se tenga lo que la sube.
        self.assertIn("aim for 80% Fire, 75% Cold and 75% Lightning once", detail(inventory_slots=[
            {"inventory_id": "Belt1", "additional_text": "Long Belt\n+5% to Maximum Fire Resistance"}]))
        self.me.equipment["Belt"] = belt
        self.assertIn("Aim for 80% Fire, 75% Cold and 75% Lightning at your level", detail())
        self.me.level = 40
        self.assertIn("51% at level 50, 67% at level 60", detail())

    def test_all_resistances_are_not_counted_twice(self):
        asked = ["+37% to Lightning Resistance", "+9% to all Elemental Resistances"]

        def met(*lines):
            return modifiers_met(asked, "Ring 1", None, Item("Rings", "Rare", "Doom Loop", "Iron Ring", modifiers=[Modifier("", lines=[line]) for line in lines]), 0.9)

        self.assertEqual(met("+28% to Lightning Resistance", "+9% to all Elemental Resistances"), asked[1:])
        self.assertEqual(met("+37% to Lightning Resistance", "+9% to all Elemental Resistances"), asked)
        self.assertEqual(met("+46% to Lightning Resistance"), asked[:1])  # a todos es a todos
        self.assertEqual(met("+46% to Lightning Resistance", "+9% to Fire and Cold Resistances"), asked)
        self.assertEqual([have for have, _ in amounts_given(asked, ["+39% to Lightning Resistance", "+8% to all Elemental Resistances"])], [39, 8])

    def test_a_swap_that_drops_a_resistance_below_the_maximum_says_so(self):
        """Aunque sea por poco y sobre de las demás: es lo que pasa al cambiar un anillo por otro con resistencia a todo."""
        def ring(*lines):
            return Item("Rings", "Rare", f"Doom {len(lines[0])}", "Iron Ring", modifiers=[Modifier("", lines=[line]) for line in lines])

        me = Build("Ranger", "", CAMPAIGN_END, {"Ring 1": ring("+150% to all Elemental Resistances")}, {}, [])
        spare = character_resistances(me).values["Lightning"] - 75
        me.equipment = {"Ring 1": ring(f"+{150 - spare:.0f}% to Lightning Resistance", "+150% to Fire and Cold Resistances")}
        worse, same = (ring(f"+{147 - spare:.0f}% to all Elemental Resistances", f"+{n}% to Lightning Resistance", "+20% to Fire and Cold Resistances") for n in (0, 3))
        self.assertEqual([text for text, *_ in resistance_drops(with_item(worse, "Ring 1", me), me, 75)], ["Lightning Resistance would drop below 75%"])
        self.assertEqual(resistance_drops(with_item(same, "Ring 1", me), me, 75), [])
        self.assertIn("75% → 72%", str(wear_checks(worse, me, outfit_now(me), 75)["Ring 1"]))
        # Una vez puesto, el plan lo pone lo primero aunque solo falten tres puntos.
        me.equipment = {"Ring 1": worse}
        self.assertEqual(make_plan(me, build(self.passives), goal=75).phases[0].title, "Elemental resistances")

    def test_resistances_come_first_and_lineage_gems_last(self):
        plan = make_plan(self.me, build(self.passives, skills=self.lineage), goal=75, gem_level=1)
        self.assertEqual([p.title for p in plan.phases], ["Elemental resistances", "Skills and weapons", "Long-term goals"])
        first = plan.phases[0].steps
        self.assertEqual([s.title for s in first[:2]], ["Collect the permanent resistance rewards", "Add 2 resistance runes"])
        self.assertEqual([("lost" in detail) for _, detail in first[1].lines], [False, True])  # antes el hueco libre
        self.assertGreater(len(first), 2)
        for step in first[2:]:
            self.assertTrue(can_search(step.search, prepare(step.search, DEFAULTS)))
        self.assertEqual(plan.phases[1].steps[0].lines, [("Add Mana Leech", "In place of Oisin's Oath, a lineage gem to leave for later")])
        self.assertEqual(plan.phases[2].steps[0].title, "Earthquake: get Oisin's Oath")
        # Con la sustituta puesta no queda nada que hacer hasta el final, y no se propone quitarla.
        self.me.skills[0].supports.append(GEMS + "SkillGemManaLeechSupport")
        self.assertEqual([p.title for p in make_plan(self.me, build(self.passives, skills=self.lineage), gem_level=1).phases], ["Long-term goals"])

    def test_no_resistance_steps_when_covered_or_disabled(self):
        self.me.equipment["Ring 1"].modifiers[0].lines = ["+140% to all Elemental Resistances"]
        self.me.equipment["Gloves"].modifiers[-1].lines = ["+30% to Lightning Resistance"]
        self.assertEqual(make_plan(self.me, build(self.passives), goal=75).phases, [])
        self.me.equipment["Ring 1"].modifiers = []
        self.assertEqual(make_plan(self.me, build(self.passives)).phases, [])

    def test_lineage_gems_in_the_build_file(self):
        self.me.level = 40
        data = build(self.passives, skills=self.lineage)
        result = parse(json.dumps(plan_build(make_plan(self.me, data), data)).encode())
        self.assertEqual([(find_gem(s["id"]).name, s["level_interval"]) for s in result["skills"][0]["support_skills"]],
                         [("Oisin's Oath", [65, 100]), ("Mana Leech", [1, 64])])
        self.me.level = 70
        supports = plan_build(make_plan(self.me, data), data)["skills"][0]["support_skills"]
        self.assertEqual([s.get("level_interval") for s in supports], [None])
        self.assertIn("Mana Leech", supports[0]["additional_text"])

    def test_stand_in_until_the_unique(self):
        self.me.level = 40
        self.me.equipment["Amulet"] = Item("", "Rare", "Old Beads", "Jade Amulet", modifiers=[Modifier("", lines=["+90 to Intelligence"])])
        data = build(self.passives, inventory_slots=[{"inventory_id": "BodyArmour1", "unique_name": "Temporalis"}])
        plan = make_plan(self.me, data, stand_ins=True)
        easy, better, final = steps(plan)
        # Al subir de nivel toca una base mejor, sin esperar a la definitiva.
        self.assertEqual((better.level, easy.until, better.until), (54, 53, 64))
        self.assertGreater(gear_level(better.search.base), gear_level(easy.search.base))
        self.assertEqual((easy.title, plan.phases[0].level, plan.phases[-1].level), ("Body Armour: rare stand-in for Temporalis", 40, 65))
        self.assertIn("maximum Energy Shield", easy.lines[0][0])
        self.assertIn("Resistance", easy.lines[1][0])
        self.assertEqual((final.search.rarity, final.search.name, final.search.base), ("Unique", "Temporalis", "Silk Robe"))
        slots = parse(json.dumps(plan_build(plan, data)).encode())["inventory_slots"]
        self.assertEqual([(s.get("unique_name"), s["level_interval"]) for s in slots], [("Temporalis", [65, 100]), (None, [1, 53]), (None, [54, 64])])
        self.assertIn("Where to find it: Zarokh", slots[0]["additional_text"])
        # Si ya lleva algo parecido, no hace falta otra.
        self.me.equipment["Body Armour"] = Item("", "Rare", "Good Robe", "Silk Robe", modifiers=[Modifier("", lines=[text for text, _ in easy.lines[:-1]])])
        self.assertEqual([s.key for s in steps(make_plan(self.me, data, stand_ins=True))], [final.key])

    def test_the_rarest_uniques_come_last_with_easier_ones_meanwhile(self):
        """Aunque ya se puedan llevar."""
        data = build(self.passives, skills=self.lineage, inventory_slots=[
            {"inventory_id": "Belt1", "unique_name": "Headhunter"}, {"inventory_id": "Amulet1", "unique_name": "Choir of the Storm"},
            {"inventory_id": "Boots1", "unique_name": "Wanderlust"}])
        plan = make_plan(self.me, data, options=5)
        last = plan.phases[-1]
        self.assertEqual((last.title, [s.title for s in last.steps]),
                         ("Long-term goals", ["Earthquake: get Oisin's Oath", "Amulet: Choir of the Storm", "Belt: Headhunter"]))
        self.assertTrue(all(s.lines[0][0] == "Where to find it" and s.lines[0][1] for s in last.steps))
        self.assertIn("Xesht", last.steps[1].lines[0][1])
        found = {s.title: s for s in steps(plan) if s.options}
        self.assertEqual(set(found), {"Belt: easier uniques until Headhunter", "Amulet: easier uniques until Choir of the Storm"})
        for step in found.values():
            self.assertTrue(3 <= len(step.options) <= 5)
            self.assertTrue(all(tier(name) > 1 for name in step.options))
        saved = parse(json.dumps(plan_build(plan, data)).encode())["inventory_slots"]
        self.assertIn(found["Belt: easier uniques until Headhunter"].options[0], saved[0]["additional_text"])
        # Con una de ellas puesta ya no se recomiendan.
        name = found["Belt: easier uniques until Headhunter"].options[0]
        self.me.equipment["Belt"] = Item("", "Unique", name, find_gear(name).base)
        self.assertNotIn("Belt: easier uniques until Headhunter", [s.title for s in steps(make_plan(self.me, data, options=5))])
        # Se puede cambiar qué se deja para el final.
        titles = [s.title for s in make_plan(self.me, data, hard_uniques=0).phases[-1].steps]
        self.assertEqual(titles, ["Earthquake: get Oisin's Oath"])

    def test_cheap_runes_now_and_the_best_at_the_end(self):
        gloves = {"inventory_id": "Gloves1", "additional_text": "Doom Grip\nPlate Gauntlets\n+100 to maximum Life\n+180 to maximum Life (rune)"}
        data = build(self.passives, inventory_slots=[gloves])
        self.assertFalse([s for s in steps(make_plan(self.me, data)) if s.key.startswith("runes")])
        plan = make_plan(self.me, data, runes=True)
        now, final = (s for s in steps(plan) if s.key.startswith("runes"))
        self.assertEqual(now.lines, [("Gloves: Greater Body Rune", "+75 to maximum Life · Later: Perfect Body Rune")])  # solo le queda un hueco
        self.assertEqual((final.title, plan.phases[-1].title), ("Gloves: add 2× Perfect Body Rune", "Long-term goals"))
        self.me.level = 20
        self.assertEqual(next(s for s in steps(make_plan(self.me, data, runes=True)) if s.key.startswith("runes-now")).lines[0][0], "Gloves: Body Rune")
        # El hueco que ocupa una runa de resistencia no se propone dos veces.
        self.me.level = 70
        self.assertFalse([s for s in steps(make_plan(self.me, data, runes=True, goal=75)) if s.key.startswith("runes-now")])
        # Con la pieza y sus runas puestas no queda nada.
        self.me.equipment["Gloves"] = Item("", "Rare", "Doom Grip", "Plate Gauntlets", sockets="S S", modifiers=[
            Modifier("", lines=["+100 to maximum Life"]), Modifier("rune", lines=["+180 to maximum Life"])])
        self.assertFalse([s for s in steps(make_plan(self.me, data, runes=True)) if s.key.startswith("runes")])

    def test_anoints_come_sooner_or_later_by_rarity(self):
        def find(name, level=80, lines=(), title="Old Choker", flags=(), **entry):
            rows = {"additional_text": f"Doom Locket\nGold Amulet\n+100 to maximum Life\nAllocates {name}"} | entry
            self.me.level = level
            self.me.equipment["Amulet"] = Item("Amulets", "Rare", title, "Gold Amulet", flags=list(flags), modifiers=[Modifier("", lines=[line]) for line in lines])
            data = build(self.passives, inventory_slots=[{"inventory_id": "Amulet1", **rows}])
            self.assertFalse([s for s in steps(make_plan(self.me, data)) if s.key.startswith("anoint")])
            plan = make_plan(self.me, data, anoints=True)
            self.assertFalse([line for s in steps(plan) if s.key.startswith("gear:Amulet") for line in s.lines if "Allocates" in line[0]])
            return [(phase.title, s) for phase in plan.phases for s in phase.steps if s.key.startswith("anoint")]

        rare, middling, easy = "Dominion", "Devastation", "Stand Ground"
        self.assertEqual([tier for tier in (a.tier for a in asked([f"Allocates {n}" for n in (rare, easy)]))], [0, 2])
        # La rara, al final; hasta entonces, un par de las baratas que no se pierdan en el árbol.
        (first, meanwhile), (last, final) = find(rare)
        self.assertEqual((first, last, final.title), ("Rest of the gear", "Long-term goals", "Amulet: anoint Dominion"))
        self.assertEqual((meanwhile.title, len(meanwhile.lines)), ("Amulet: cheap anoints until Dominion", 3))
        for name, _ in meanwhile.lines[:2]:
            anoint = asked([f"Allocates {name}"])[0]
            self.assertTrue(anoint.easy and anoint.node not in self.passives)
        self.assertIn("Potent Liquid Contempt → ", final.lines[0][1])
        # Barata y con el amuleto por cambiar: también en el de ahora.
        self.assertEqual([s.title for _, s in find(easy)], ["Amulet: anoint Stand Ground for now", "Amulet: anoint Stand Ground"])
        # Con el amuleto definitivo, solo la suya; y nada si ya la lleva.
        self.assertEqual([s.title for _, s in find(easy, title="Doom Locket")], ["Amulet: anoint Stand Ground"])
        self.assertEqual(find(easy, title="Doom Locket", lines=["Allocates Stand Ground"]), [])
        self.assertEqual([s.title for _, s in find(middling, title="Doom Locket")], ["Amulet: anoint Devastation"])
        # Con una puesta o un amuleto que ya no admite ninguna, no se propone otra provisional.
        self.assertEqual(len(find(rare, lines=["Allocates Devastation"])), 1)
        (_, step), = find(rare, title="Doom Locket", flags=["Corrupted"])
        self.assertIn("corrupted", step.lines[0][0])
        # Durante la campaña todavía no se puede ungir.
        self.assertTrue(all("65" in phase or phase == "Long-term goals" for phase, _ in find(rare, level=30)))
        # Las caras no se gastan en un amuleto de paso.
        self.assertEqual(find(rare, level_interval=[1, 85]), [])

    def test_a_rare_with_what_the_build_asks_for_is_done(self):
        """Una comprada o fabricada nunca se llama como la de la build."""
        def plan(entry, item, slot, **options):
            me = Build("Ranger", "", 90, {slot: item}, {}, [])
            made = make_plan(me, build({}, inventory_slots=[entry]), **options)
            return next((s for s in steps(made) if s.key.startswith("gear:")), None), dict((p[0], p[1:]) for p in made.progress)["Gear"], made

        def rare(item_class, base, *lines, rune=""):
            return Item(item_class, "Rare", "Other", base, modifiers=[Modifier("Suffix Modifier", lines=[line]) for line in lines]
                        + [Modifier("rune", lines=[rune])] * bool(rune))

        belt = {"inventory_id": "Belt1", "additional_text": "Doom Lash\nHeavy Belt\n+100 to maximum Life\n+30% to Fire Resistance\n+10% to Cold Resistance (rune)"}
        step, progress, made = plan(belt, rare("Belts", "Long Belt", "+90 to maximum Life", "+28% to Fire Resistance"), "Belt")
        self.assertEqual((step, progress, made.targets["Belt"].owned), (None, (1, 1), False))  # otra mejor aún puede ser una mejora
        step, progress, _ = plan(belt, rare("Belts", "Long Belt", "+90 to maximum Life", "+28% to Fire Resistance"), "Belt", match=100)
        self.assertEqual((step.met, progress), (0, (0, 1)))
        # Lo que dan las runas no es de la pieza.
        step, _, _ = plan(belt, rare("Belts", "Long Belt", "+100 to maximum Life", rune="+30% to Fire Resistance"), "Belt")
        self.assertIn("1 of 2 modifiers done", step.detail)
        self.assertIn(("+100 to maximum Life", "Done · Now: +100 to maximum Life"), step.lines)
        # Un arma de otra clase o con una base peor no es la de la build.
        sword = {"inventory_id": "Weapon1", "additional_text": "Doom Edge\nClaymore\n100% increased Physical Damage"}
        for item_class, base, done in (("Two Hand Swords", "Claymore", True), ("Bows", "Crude Bow", False)):
            step, _, _ = plan(sword, rare(item_class, base, "100% increased Physical Damage"), "Weapon 1")
            self.assertEqual(step is None, done, base)
        # Sin modificadores que comprobar, no se da por hecha.
        self.assertIsNotNone(plan({"inventory_id": "Belt1", "additional_text": "Any belt"}, rare("Belts", "Long Belt"), "Belt")[0])

    def test_warns_about_lost_resistances(self):
        data = build(self.passives, inventory_slots=[{"inventory_id": "Ring1", "additional_text": "Gold Ring\n+50 to maximum Life"}])
        ring = next(s for s in steps(make_plan(self.me, data, goal=75)) if s.key.startswith("gear:"))
        self.assertEqual(ring.lines[0][0], "You would lose 12% Fire, 12% Cold, 12% Lightning Resistance")


def staged(*parts, **data):
    """Build con varios árboles: (último nivel, pasivas)."""
    entries, start = [], 1
    for end, passives in parts:
        entries += [{"id": TREE.nodes[n].id, "weapon_set": s, "level_interval": [start, end]} for n, s in passives.items()]
        start = end + 1
    return build({}, **data) | {"passives": entries}


class StagesTest(unittest.TestCase):
    START = TREE.starts["Ranger"]
    FIRST, SECOND, FINAL = grow(START, 25, 2), grow(START, 50, 3), grow(START, 100, 5)
    DATA = staged((25, FIRST), (45, SECOND), (100, FINAL))

    def moves(self, plan, me):
        """Los pasos del árbol, comprobando que cada uno es válido."""
        taken, level, found = dict(plan.passives), me.level, []
        for move in (m for p in plan.phases for m in p.moves):
            for node, weapon_set in move.removed.items():
                self.assertEqual(taken.pop(node), weapon_set)
            taken |= move.added
            self.assertEqual((taken, len(connected(TREE, self.START, taken))), (move.taken, len(taken)))
            self.assertLessEqual(len(taken), points_at(move.level))
            self.assertGreaterEqual(move.level, level)
            level = move.level
            found.append(move)
        return found

    def at(self, moves, level):
        return next(m.taken for m in reversed(moves) if m.level <= level)

    def test_goes_through_each_tree(self):
        me = Build("Ranger", "", 5, {}, grow(self.START, 4, 2), [])
        plan = make_plan(me, self.DATA)
        moves = self.moves(plan, me)
        for level, tree in ((25, self.FIRST), (45, self.SECOND), (100, self.FINAL)):
            self.assertEqual(self.at(moves, level), tree)
        self.assertTrue(plan.staged)
        self.assertIn("changes at level 26 and 46", " ".join(plan.notes))
        titles = [p.title for p in plan.phases]
        for level in (26, 46):
            self.assertTrue(any(t.startswith(f"Level {level}: change to the next stage") for t in titles), titles)

    def test_direct_never_takes_what_only_a_stage_uses(self):
        me = Build("Ranger", "", 5, {}, {}, [])
        plan = make_plan(me, self.DATA, direct=True)
        self.assertTrue(all(m.taken.keys() <= self.FINAL.keys() for m in self.moves(plan, me)))
        self.assertTrue(plan.staged)
        # Sin etapas por delante, los dos caminos son el mismo.
        me = Build("Ranger", "", 60, {}, grow(self.START, 40, 3), [])
        plans = [make_plan(me, self.DATA, direct=direct) for direct in (False, True)]
        self.assertEqual(plans[0].phases, plans[1].phases)
        self.assertFalse(plans[0].staged)

    def test_the_saved_build_shows_the_tree_of_each_level(self):
        me = Build("Ranger", "", 5, {}, {}, [])
        saved = plan_build(make_plan(me, self.DATA), self.DATA)["passives"]
        for level, tree in ((25, self.FIRST), (45, self.SECOND), (100, self.FINAL)):
            shown = {TREE.by_id[p["id"]] for p in saved if (i := p.get("level_interval", [1, 100])) and i[0] <= level <= i[1]}
            self.assertEqual(shown, set(tree))

    def test_many_changes_are_grouped(self):
        parts = [(level, grow(self.START, level, 1 + level % 4)) for level in range(10, 71, 5)]
        me = Build("Ranger", "", 5, {}, {}, [])
        plan = make_plan(me, staged(*parts, (100, self.FINAL)))
        moves = self.moves(plan, me)
        self.assertLessEqual(max(m.stage for m in moves), 8)
        self.assertEqual(moves[-1].taken, self.FINAL)

    def test_gear_can_be_worn_in_every_stage(self):
        weapon = Item("", "Rare", "Old Bow", "Crude Bow", modifiers=[])
        for skips in ((2, 3, 5), (4, 1, 2), (6, 7, 3)):
            first, second, final = (grow(self.START, n, skip) for n, skip in zip((40, 60, 100), skips))
            nodes = [n for n in first if "a" in TREE.nodes[n].flags]
            chosen = dict.fromkeys(nodes, "Strength")
            have = Outfit("Ranger", "", [State(38, first, frozenset())], chosen, {}, []).has(0, 1)[0]
            helm = Item("", "Rare", "Old Helm", "Decorated Helm", modifiers=[Modifier("", lines=["+400 to Dexterity", "+400 to Intelligence",
                        f"{have * 100 // find_gear('Decorated Helm').needs[0] - 100}% increased Attribute Requirements"])])
            me = Build("Ranger", "", 38, {"Helmet": helm, "Weapon 1": weapon}, first, [], chosen)
            plan = make_plan(me, staged((45, first), (60, second), (100, final)))
            worn = {slot: wear(i.name, *slot_base(slot, i), item_lines(i)) for slot, i in me.equipment.items()}
            moves = self.moves(plan, me)
            self.assertTrue(moves)
            for move in moves:
                lack = Outfit("Ranger", "", [State(38, first, frozenset()), State(move.level, move.taken, frozenset())], chosen | plan.choices, worn, []).lack()
                self.assertEqual(lack, {}, (skips, move.level))

    def test_gear_of_a_stage_only_has_to_fit_until_it_ends(self):
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to maximum Life", "level_interval": [1, 25]}
        data = staged((25, self.FIRST), (100, self.FINAL), inventory_slots=[belt])
        found = [s for s in steps(make_plan(Build("Ranger", "", 10, {}, {}, []), data)) if s.key.startswith("gear:")]
        self.assertEqual(len(found), 1)


class GemAttributesTest(unittest.TestCase):
    """Los atributos que exigen las gemas de la build al subir de nivel, y los de las de asistencia."""
    WINDS = GEMS + "SkillGemSlicingWinds"

    def setUp(self):
        # Sin pasivas de atributo ni nada que los dé, salvo el amuleto.
        self.tree = {n: 0 for n in grow(TREE.starts["Ranger"], 12) if "a" not in TREE.nodes[n].flags and "Attribute" not in TREE.nodes[n].stats}
        self.tree = {n: 0 for n in connected(TREE, TREE.starts["Ranger"], self.tree)}

    def plan(self, skills, level=58, tree=None, slots=(), worn=("+0 to Strength",), **options):
        amulet = Item("", "Rare", "Old Charm", "Jade Amulet", modifiers=[Modifier("", lines=list(worn))])
        me = Build("Ranger", "", level, {"Amulet": amulet}, tree or self.tree, [])
        return make_plan(me, build(tree or self.tree, skills=skills, inventory_slots=list(slots)), **options)

    def found(self, plan):
        return [s for s in steps(plan) if s.key.startswith("gem-attributes:")]

    def test_a_new_skill_needs_its_attributes_at_its_level(self):
        plan = self.plan([{"id": self.WINDS}], gem_level=14)
        have = plan.outfit.has(0, 1)
        step, = self.found(plan)
        self.assertIn(f"+{57 - have[0]} Strength", step.title)
        self.assertIn(("Slicing Winds needs 57 Strength at level 14", "Until you have it, use the gem at a lower level"), step.lines)
        self.assertLess(steps(plan).index(step), [s.title for s in steps(plan)].index("Get Slicing Winds"))
        self.assertEqual(self.found(self.plan([{"id": self.WINDS}], worn=["+90 to all Attributes"], gem_level=14)), [])
        self.assertEqual(self.found(self.plan([{"id": self.WINDS}], gem_level=1)), [])

    def test_gems_are_checked_as_they_level_up(self):
        plan = self.plan([{"id": self.WINDS}], worn=["+60 to all Attributes"])
        step = self.found(plan)[0]
        self.assertGreater(step.level, 58)
        self.assertTrue(any(" by level 90" in text for text, _ in step.lines))

    def test_support_gems_add_up(self):
        supports = [g for g in ("SupportGemImpalingBlade", "SupportGemTwofold") if any(find_gem(GEMS + g).weights)]
        skills = [{"id": self.WINDS, "support_skills": [{"id": GEMS + g} for g in supports]}]
        needs = [5 * sum(bool(find_gem(GEMS + g).weights[i]) for g in supports) for i in range(3)]
        planner = _Planner(Build("Ranger", "", 58, {}, self.tree, []), build(self.tree, skills=skills), 10, None, 0, 65, False)
        planner.plan()
        self.assertEqual(planner._gem_needs(58)[2], tuple(needs))
        self.assertGreater(sum(needs), 0)

    def test_free_attribute_passives_are_chosen_for_the_gems(self):
        tree = grow(TREE.starts["Ranger"], 40)
        me = Build("Ranger", "", 58, {}, self.tree, [])
        plan = make_plan(me, build(tree, skills=[{"id": self.WINDS}]), gem_level=14)
        self.assertIn("Strength", plan.choices.values())
        self.assertIn("Choose Strength: your gems need it", str(plan.phases))

    def test_the_gear_of_the_build_counts_from_its_level(self):
        ring = {"inventory_id": "Ring1", "additional_text": "Iron Ring\n+90 to all Attributes", "level_interval": [70, 100]}
        step = self.found(self.plan([{"id": self.WINDS}], slots=[ring], gem_level=14))[0]
        self.assertIn("Your plan covers the Strength at level 70", [text for text, _ in step.lines])


class EarlyTreeTest(unittest.TestCase):
    """Cuándo compensa cambiar el árbol antes que lo demás."""
    WINDS = GEMS + "SkillGemSlicingWinds"
    START = TREE.starts["Ranger"]

    def plan(self, attribute, goal, level=40, equipment=None, early=True, worn="+5 to Strength", skills=True):
        current = grow(self.START, points_at(level), 1)
        chosen = {n: attribute for n in current if "a" in TREE.nodes[n].flags}
        amulet = Item("", "Rare", "Old Charm", "Jade Amulet", modifiers=[Modifier("", lines=[worn])])
        self.me = Build("Ranger", "Deadeye", level, {"Amulet": amulet, **(equipment or {})}, current, [], chosen)
        self.data = build(grow(self.START, 110, goal), skills=[{"id": self.WINDS, "support_skills": [{"id": GEMS + "SupportGemTwofold"}]}] if skills else [],
                          inventory_slots=[{"inventory_id": "Helm1", "additional_text": "Decorated Helm\n+60 to maximum Life"}])
        return make_plan(self.me, self.data, early_tree=early)

    def lacking(self, plan):
        found = [s for s in steps(plan) if s.key.startswith("gem-attributes:") and s.level <= plan.level]
        return sum(int(word[1:]) for s in found for word in s.title.split() if word.startswith("+"))

    def titles(self, plan):
        return [p.title.partition(" (")[0] for p in plan.phases]

    def test_changes_the_attribute_of_the_passives_it_keeps(self):
        plan, before = self.plan("Dexterity", 1), self.plan("Dexterity", 1, early=False)
        step = plan.phases[0].steps[0]
        self.assertEqual(plan.phases[0].title, "Change attribute passives")
        self.assertIn("to Strength", step.title)
        self.assertIn("Slicing Winds", step.detail)
        self.assertEqual(step.parts, [f"swap:{n}:Strength" for n in plan.swaps])
        self.assertEqual(plan.phases[0].gold, len(plan.swaps) * TREE.respec[39] // 2)
        self.assertLess(self.lacking(plan), self.lacking(before))
        self.assertNotIn("Change attribute passives", self.titles(before))
        # Al hacerlo se da por conseguido y no se vuelve a pedir.
        done = Build(**{**vars(self.me), "attributes": self.me.attributes | plan.swaps})
        again = make_plan(done, self.data, early_tree=True)
        self.assertEqual(again.swaps, {})
        self.assertEqual(achieved(set(step.parts), set(), done, again), set(step.parts))
        self.assertEqual(achieved(set(step.parts), set(), self.me, plan), set())

    def test_the_tree_goes_first_when_it_gives_what_is_missing(self):
        plan, before = self.titles(self.plan("Dexterity", 2)), self.titles(self.plan("Dexterity", 2, early=False))
        self.assertLess(plan.index("Reassign passives"), plan.index("Skills and weapons"))
        self.assertGreater(before.index("Reassign passives"), before.index("Skills and weapons"))
        plan = self.plan("Dexterity", 2)
        self.assertIn("Strength for Slicing Winds", plan.phases[0].detail)
        self.assertLessEqual(self.lacking(plan), self.lacking(self.plan("Dexterity", 2, early=False)))

    def test_nothing_changes_when_nothing_is_missing(self):
        for goal in (1, 2):
            plan, before = (self.plan("Dexterity", goal, early=early, worn="+200 to all Attributes") for early in (True, False))
            self.assertEqual(plan.phases, before.phases)

    def test_what_is_worn_can_always_be_worn(self):
        """Ningún cambio de atributo ni de orden quita lo que exige lo que ya lleva, en ningún estado del árbol."""
        changed = 0
        for attribute in ("Dexterity", "Strength", "Intelligence"):
            self.plan(attribute, 1)
            i = ("Strength", "Dexterity", "Intelligence").index(attribute)
            have = Outfit("Ranger", "Ranger1", [State(40, self.me.passives, frozenset())], self.me.attributes,
                          {"Amulet": wear("", "Amulets", "Jade Amulet", ["+5 to Strength"])}, []).has(0, 1)
            # Un casco que exige justo lo que tiene ahora de ese atributo; lo demás lo pone él.
            base = {"Strength": "Soldier Greathelm", "Dexterity": "Felt Cap", "Intelligence": "Beaded Circlet"}[attribute]
            need = find_gear(base).needs[i]
            helmet = Item("", "Rare", "Old Helm", base, modifiers=[Modifier("", lines=[f"{have[i] * 100 // need - 100}% increased Attribute Requirements"])])
            for goal in (1, 2, 3):
                plan = self.plan(attribute, goal, equipment={"Helmet": helmet})
                worn = {slot: wear(x.name, *slot_base(slot, x), item_lines(x)) for slot, x in self.me.equipment.items()}
                chosen = self.me.attributes | plan.choices
                changed += bool(plan.swaps) or self.titles(plan)[0] == "Reassign passives"
                for level, tree in ((40, plan.passives), *((m.level, m.taken) for p in plan.phases for m in p.moves)):
                    outfit = Outfit("Ranger", "Ranger1", [State(40, self.me.passives, frozenset()), State(level, tree, frozenset())], self.me.attributes, worn, [])
                    outfit.choices, outfit._effects = dict(chosen), {}
                    self.assertEqual(outfit.lack(), {}, (attribute, goal, level))
        self.assertGreater(changed, 0)

    def test_what_needs_a_postponed_change_waits(self):
        plan = self.plan("Dexterity", 1)
        nodes = list(plan.swaps)
        changed, kept = plan.outfit, make_plan(self.me, self.data).outfit
        have = changed.has(0, 1)[0]
        self.assertGreaterEqual(have, kept.has(0, 1)[0] + 5 * len(nodes))
        # Una pieza por venir que exige justo la fuerza que se tiene con el cambio.
        helmet = wear("", "Helmets", "Soldier Greathelm", [f"{have * 100 // find_gear('Soldier Greathelm').needs[0] - 100}% increased Attribute Requirements"])
        changed.coming = [Coming("gear:Helmet", "Helmet", helmet, 0, True)]
        self.assertEqual(changed.without(set(), set())[0], set())
        gem = next(s.key for s in steps(plan) if s.title == "Get Slicing Winds")  # el cambio se propone por ella
        self.assertEqual(changed.without(set(), set(), nodes)[0], {"gear:Helmet", gem})

    def test_a_change_waits_when_nothing_else_asks_for_it(self):
        plan = self.plan("Dexterity", 1)
        swap = next(s for s in steps(plan) if s.key.startswith("swap:"))
        gem = next(s for s in steps(plan) if s.title == "Get Slicing Winds")
        helmet = next(s for s in steps(plan) if s.key.startswith("gear:Helmet:"))  # más adelante, también exige esa fuerza
        for some in ([gem], [helmet]):
            self.assertEqual(read(plan, set(), {k for s in some for k in keys(s)}).steps[swap.key].status, "ready")
        view = read(plan, set(), {k for s in (gem, helmet) for k in keys(s)})
        self.assertEqual((view.steps[swap.key].status, view.steps[swap.key].after), ("postponed", helmet.title))
        self.assertEqual([s for _, s in view.postponed], [gem, helmet])
        self.assertIn(swap.title, view.along[helmet.key])

    def test_the_build_says_what_to_do_with_each_thing(self):
        plan = self.plan("Intelligence", 2)
        result = parse(json.dumps(plan_build(plan, self.data)).encode())
        notes = {}
        for entry in result["passives"]:
            notes.setdefault(TREE.by_id[entry["id"]], []).append(entry.get("additional_text", ""))
        for node, attribute in plan.swaps.items():
            self.assertIn(f"Change its attribute to {attribute} now", notes[node][0])
        for number, phase in enumerate(plan.phases, 1):
            for position, step in enumerate(phase.steps, 1):
                for part in step.parts:
                    kind, node, *_ = part.partition("#")[0].split(":")
                    if kind == "take":
                        self.assertIn(f"Phase {number}, step {position}: take it", " ".join(notes[int(node)]))
                    elif kind == "give" and step.level:
                        self.assertIn(f"Refund it at level {step.level}", " ".join(notes[int(node)]))
        refund = next(s for s in steps(plan) if s.lines and s.lines[0][0].startswith("Refund ") and not s.level)
        self.assertIn(refund.lines[0][0], result["description"])
        self.assertIn("add it now", result["skills"][0]["support_skills"][0]["additional_text"])
        self.assertRegex(result["inventory_slots"][0]["additional_text"], r"Phase \d+, step \d+: get it at level 54")


class WearableTest(unittest.TestCase):
    """El personaje tiene que poder llevar siempre su equipo, con cualquier cambio del plan."""

    def setUp(self):
        self.start = TREE.starts["Duelist"]
        self.blood = next(n for n, i in TREE.nodes.items() if "wield Two-Handed" in i.stats)
        links = link_target(TREE, self.start, {self.blood: 0}, {})
        self.current = links | {self.blood: 0}
        self.current |= dict.fromkeys([n for n in grow(self.start, 90) if n not in self.current][:93 - len(self.current)], 0)
        self.open = [n for n in self.current if "a" in TREE.nodes[n].flags]
        self.target = grow(self.start, 93, 3)

    def person(self, **equipment):
        return Build("Duelist", "", 70, {k.replace("_", " "): v for k, v in equipment.items()}, self.current, [],
                     dict.fromkeys(self.open, "Strength"))

    def rare(self, base, *lines):
        return Item("", "Rare", f"Old {base}", base, modifiers=[Modifier("", lines=list(lines))])

    def lack(self, me, plan):
        """Lo que falta en cada estado del árbol, con lo que el plan pide conseguir fuera."""
        found = []
        trees = [plan.passives, *(m.taken for p in plan.phases for m in p.moves)]
        worn = {slot: wear(i.name, *slot_base(slot, i), item_lines(i)) for slot, i in me.equipment.items()}
        for tree in trees:
            outfit = Outfit("Duelist", "", [State(70, tree, frozenset())], me.attributes | plan.choices, {}, [])
            found.append(outfit.lack(worn))
        return found

    def test_attributes_match_the_rules(self):
        worn = {"Weapon 1": wear("a", "Two Hand Swords", "Claymore", ["+10 to all Attributes", "20% reduced Attribute Requirements"]),
                "Weapon 1 Swap": wear("b", "Bows", "Crude Bow", ["+50 to Dexterity"]), "Amulet": wear("c", "Amulets", "Jade Amulet", ["10% increased Strength"])}
        outfit = Outfit("Duelist", "", [State(70, {self.blood: 0, self.open[0]: 0}, frozenset())], {self.open[0]: "Strength"}, worn, [])
        self.assertEqual((outfit.has(0, 1), outfit.has(0, 2)), ((29, 21, 17), (18, 61, 7)))  # (11 + 5 + 10) * 1.1
        self.assertEqual(dict(outfit.needs(0, 1))["Weapon 1 (a)"], (141, 99, 0))  # 59 y 42, con 20 % menos y el triple
        self.assertEqual(gem_needs(find_gem(GEMS + "SkillGemSlicingWinds"), 14), (57, 57, 0))  # nivel 58, comprobado con PoB

    def test_keeps_what_lets_both_weapons_be_held(self):
        me = self.person(Weapon_1=self.rare("Claymore", "+400 to all Attributes"), Weapon_2=self.rare("Claymore"))
        plan = make_plan(me, build(self.target, ascendancy="Duelist1"))
        self.assertTrue(all(self.blood in m.taken for p in plan.phases for m in p.moves))
        self.assertEqual([x for x in self.lack(me, plan) if x], [])
        self.assertIn("Giant's Blood", " ".join(plan.notes))
        self.assertFalse([n for n in make_plan(self.person(), build(self.target, ascendancy="Duelist1")).notes if "wear" in n])

    def test_needed_passives_are_not_returned_even_for_a_while(self):
        me = self.person(Weapon_1=self.rare("Claymore", "+400 to all Attributes"), Weapon_2=self.rare("Claymore"))
        for skip in range(1, 9):
            plan = make_plan(me, build(grow(self.start, 93, skip), ascendancy="Duelist1"))
            self.assertTrue(all(self.blood in s.passives for s in plan.outfit.states), skip)
        # Si aun así faltara en algún momento, se conserva también el camino que la sostiene.
        planner = _Planner(me, build(self.target, ascendancy="Duelist1"), 10, None, 0, 65, False)
        without = {n: 0 for n in self.current if n != self.blood}
        outfit = planner._outfit([State(70, self.current, frozenset()), State(70, without, frozenset())])
        problem = outfit.settle(set())
        self.assertEqual(problem[2], "grip")
        held = planner._providers(outfit, problem, self.current, {self.blood: 0})
        self.assertGreater(len(held), 1)
        self.assertIn(self.blood, connected(TREE, self.start, held | {self.blood: 0}))

    def test_new_attribute_passives_say_what_to_choose(self):
        self.current.pop(self.blood)
        self.current = {n: 0 for n in connected(TREE, self.start, self.current)}
        self.open = [n for n in self.open if n in self.current]
        give = Outfit("Duelist", "", [State(70, self.current, frozenset())], dict.fromkeys(self.open, "Strength"), {}, []).has(0, 1)[0]
        # El arma exige justo la fuerza que tiene con el cinturón que se va a cambiar.
        more = (give + 10) * 100 // find_gear("Claymore").needs[0] - 100
        me = self.person(Weapon_1=self.rare("Claymore", f"{more}% increased Attribute Requirements", "+400 to Dexterity"),
                         Belt=self.rare("Long Belt", "+10 to Strength"))
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to maximum Life"}
        chosen = 0
        for skip in range(1, 6):
            data = build(grow(self.start, 93, skip), ascendancy="Duelist1", inventory_slots=[belt])
            plan = make_plan(me, data)
            self.assertEqual([x for x in self.lack(me, plan) if x], [])
            if "Strength" in plan.choices.values():
                chosen += 1
                self.assertIn("Choose Strength: your gear needs it", str(plan.phases))
                self.assertTrue(any("Choose Strength" in p.get("additional_text", "") for p in plan_build(plan, data)["passives"]))
        self.assertGreater(chosen, 0)

    def test_runes_with_needed_attributes_stay(self):
        def runes(extra):
            helmet = parse_pob_item("Rarity: RARE\nOld Helm\nDecorated Helm\nArmour: 9\nSockets: S\nRune: Adept Rune\nImplicits: 1\n"
                                    "{enchant}{rune}+12 to Dexterity\n" + extra)
            me = Build("Duelist", "", 70, {"Helmet": helmet}, {}, [])
            return [s for s in steps(make_plan(me, build({}, ascendancy="Duelist1"), goal=75)) if s.key.startswith("resist-runes")]

        self.assertEqual(runes("+31 to Strength\n+19 to Dexterity"), [])  # justo los 42 que exige
        self.assertEqual(len(runes("+31 to Strength\n+31 to Dexterity")), 1)

    def test_what_already_cannot_be_used_comes_first(self):
        self.current = {n: 0 for n in connected(TREE, self.start, {n: 0 for n in self.current if n not in self.open})}
        self.open = []
        me = self.person(Helmet=self.rare("Decorated Helm"))
        plan = make_plan(me, build({}, ascendancy="Duelist1"), goal=75)
        lacking, names = plan.outfit.shortage()
        self.assertIn("Strength", lacking)
        self.assertEqual(names, ["Helmet (Old Decorated Helm)"])
        self.assertEqual(plan.phases[0].title, "Wear all your gear")
        self.assertIn("Old Decorated Helm", plan.phases[0].steps[0].detail)
        # Al conseguirlo desaparece, y sin conocer las pasivas no se puede saber.
        me.equipment["Belt"] = self.rare("Long Belt", "+60 to all Attributes")
        self.assertNotIn("Wear all your gear", [p.title for p in make_plan(me, build({}, ascendancy="Duelist1"), goal=75).phases])
        me = Build("Duelist", "", 70, {"Helmet": self.rare("Decorated Helm")}, {}, [])
        self.assertNotIn("Wear all your gear", [p.title for p in make_plan(me, build({}, ascendancy="Duelist1"), goal=75).phases])

    def test_the_order_of_the_gear_keeps_it_wearable(self):
        """Primero la pieza que da los atributos y después la que los exige, aunque sea más fácil o sea un arma."""
        helmet = {"inventory_id": "Helm1", "additional_text": "Decorated Helm\n+10 to maximum Life"}
        amulet = {"inventory_id": "Amulet1", "additional_text": "Jade Amulet\n+31 to Strength\n+31 to Dexterity"}
        weapon = {"inventory_id": "Weapon1", "additional_text": "Claymore\n+10 to Strength"}
        for first in (helmet, weapon):
            for order in ([first, amulet], [amulet, first]):
                me = Build("Duelist", "", 70, {"Ring 1": self.rare("Iron Ring", "+20 to Strength", "+20 to Dexterity")}, {}, [])
                found = [s for s in steps(make_plan(me, build({}, ascendancy="Duelist1", inventory_slots=order))) if s.key.startswith("gear:")]
                self.assertIn("Amulet", found[0].title)
                self.assertNotIn("First get", str(found))

    def test_says_when_a_swap_takes_what_a_later_piece_needs(self):
        me = Build("Duelist", "", 70, {"Belt": self.rare("Long Belt", "+60 to all Attributes")}, {}, [])
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to maximum Life"}
        helmet = {"inventory_id": "Helm1", "additional_text": "Decorated Helm\n+60 to maximum Life", "level_interval": [80, 100]}
        found = {s.title.split(":")[0]: s for s in steps(make_plan(me, build({}, ascendancy="Duelist1", inventory_slots=[belt, helmet])))}
        self.assertEqual(found["Belt"].lines[0][0], "Later you will need +31 Strength and +31 Dexterity")
        self.assertIn("Decorated Helm", found["Belt"].lines[0][1])
        # Las piezas que propone el plan por su cuenta ya incluyen esos atributos.
        proposed = [s for s in steps(make_plan(me, build({}, ascendancy="Duelist1", inventory_slots=[helmet]), goal=75)) if s.key.startswith("resist:Belt")]
        for step in proposed:
            self.assertIn("Dexterity", str(step.lines))

    def test_replacing_a_piece_does_not_drop_another(self):
        me = Build("Duelist", "", 70, {"Helmet": self.rare("Decorated Helm"), "Belt": self.rare("Long Belt", "+31 to Strength", "+31 to Dexterity")}, {}, [])
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to maximum Life"}
        step = next(s for s in steps(make_plan(me, build({}, ascendancy="Duelist1", inventory_slots=[belt]))) if s.key.startswith("gear:"))
        self.assertEqual(step.lines[0][0], "First get +31 Strength and +31 Dexterity")
        # Las resistencias que se proponen también conservan los atributos que hacen falta.
        for found in steps(make_plan(me, build({}, ascendancy="Duelist1"), goal=75)):
            if found.key.startswith("resist:Belt"):
                self.assertIn("Dexterity", str(found.lines))


class StoredTest(unittest.TestCase):
    def test_passives_gems_and_checks(self):
        xml = XML.replace("</PathOfBuilding2>", """<Tree activeSpec="2"><Spec nodes="1"/><Spec nodes="10,20,30,x"><WeaponSet2 nodes="20"/><Overrides><AttributeOverride strNodes="10" dexNodes="" intNodes="30"/></Overrides><Sockets><Socket nodeId="30" itemId="2"/><Socket nodeId="10" itemId="0"/></Sockets></Spec></Tree>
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
        self.assertEqual(found.attributes, {10: "Strength", 30: "Intelligence"})
        self.assertEqual(found.equipment["Jewel 1"].name, "Old Grasp")
        equipment.save_checks(db, character, "a.build", ["paso"], {"paso": "x"})
        self.assertEqual(equipment.load_checks(db, character, "a.build"), {"paso": "x"})
        self.assertEqual(equipment.load_checks(db, character, "b.build"), {})
        equipment.save_checks(db, character, "a.build", ["paso"])
        self.assertEqual(equipment.load_checks(db, character, "a.build"), {})
        for points in (None, 0, 12, None):
            equipment.save_quest_points(db, character, points)
            self.assertEqual(equipment.load_quest_points(db, character), points)

    def test_gem_names(self):
        self.assertEqual(find_gem("Metadata/Items/Gem/SupportGemTwofold").name, "Heightened Charges")
        self.assertIsNone(find_gem("nada"))
