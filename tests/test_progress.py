import json
import tempfile
import unittest
from pathlib import Path

from pathcompanion import equipment
from pathcompanion.attributes import Coming, GemStep, Outfit, State, wear
from pathcompanion.db import open_database
from pathcompanion.goal import Plans
from pathcompanion.passives import all_gems, connected, points_at
from pathcompanion.plan import Phase, Plan, Step, make_plan, orders, plan_build
from pathcompanion.pob import Build, Skill
from pathcompanion.progress import DONE, LATER, POSTPONED, READY, SPARE, WAITING, achieved, area, doubtful, focus, keys, news, read
from pathcompanion.settings import save_folder
from test_plan import GEMS, TREE, build, grow, steps

START = TREE.starts["Ranger"]


def plan(*phases, level=50):
    return Plan([Phase(title, "", list(some), level, {}) for title, some in phases], [], [], {}, level=level)


class OverviewTest(unittest.TestCase):
    def test_parts_add_up_to_their_step(self):
        step = Step("skill:X:A,B", "Adjust X", lines=[("Add A", ""), ("Add B", "")], parts=["gem:X:A", "gem:X:B"])
        made = plan(("Skills", [step]))
        half = read(made, {"gem:X:A"})
        self.assertEqual((half.steps[step.key].status, half.steps[step.key].done, half.steps[step.key].total), (READY, 1, 2))
        self.assertEqual((half.done, half.total, half.next), (0, 1, [(0, step)]))
        whole = read(made, {"gem:X:A", "gem:X:B"})
        self.assertEqual((whole.phases[0].status, whole.done, whole.headline), (DONE, 1, "You have ticked the whole plan"))
        self.assertEqual(doubtful(step, {"gem:X:B"}), [("gem:X:B", "B")])

    def test_what_waits_for_a_level_is_not_for_now(self):
        now, later = Step("gear:Belt:0:a", "Belt", slot="Belt"), Step("gear:Boots:0:b", "Boots", slot="Boots", level=60)
        made = plan(("Now", [now]), ("Later", [later]))
        view = read(made, set())
        self.assertEqual(([s for _, s in view.next], view.steps[later.key].status, view.phases[1].level, view.current), ([now], LATER, 60, 0))
        view = read(made, {now.key})
        self.assertEqual((view.next, view.current), ([], 1))
        self.assertIn("waits for level 60", view.headline)

    def test_a_temporary_piece_only_covers_its_levels(self):
        first = Step("stand-in:Belt:x", "Belt: rare", slot="Belt", optional=True, until=32)
        second = Step("stand-in:Belt:y", "Belt: better", slot="Belt", optional=True, level=33, until=59)
        final = Step("gear:Belt:0:a", "Belt: Final", slot="Belt", level=60)
        made = plan(("Now", [first]), ("Later", [second, final]))
        made.level = 20
        self.assertEqual(focus(made, set()).open, {first.key})
        view = read(made, {first.key})
        self.assertEqual((view.steps[second.key].status, view.steps[second.key].level), (LATER, 33))
        self.assertEqual(read(made, {first.key, second.key}).steps[final.key].status, LATER)

    def test_a_temporary_piece_is_spare_once_covered(self):
        final = Step("gear:Belt:0:a", "Belt: Final", slot="Belt")
        rare = Step("stand-in:Belt:x", "Belt: rare", slot="Belt", optional=True)
        options = Step("options:Belt:Final:x", "Belt: easier", slot="Belt", optional=True, options=["x"])
        made = plan(("Gear", [rare, options, final]))
        view = read(made, set())
        self.assertEqual([s for _, s in view.next], [final, rare])  # de lo provisional, basta con proponer una forma
        self.assertTrue(view.steps[rare.key].optional)
        self.assertEqual(read(made, {rare.key}).steps[options.key].status, SPARE)
        self.assertEqual(read(made, {final.key}).phases[0].status, DONE)
        # Si la definitiva se deja para el final, lo provisional es lo que toca ahora.
        final.late = True
        self.assertFalse(read(made, set()).steps[rare.key].optional)
        self.assertEqual(read(made, set()).next[0][1], rare)

    def test_what_goes_first(self):
        piece, rune = Step("gear:Belt:0:a", "Belt: Final", slot="Belt"), Step("runes:Belt:0:['x']", "Belt: add x")
        made = plan(("Gear", [piece, rune]))
        self.assertEqual((read(made, set()).steps[rune.key].status, read(made, set()).steps[rune.key].after), (WAITING, piece.title))
        self.assertEqual(read(made, {piece.key}).steps[rune.key].status, READY)

    def test_goes_on_in_several_directions(self):
        gems = [Step(f"skill:{n}:", f"Get {n}", parts=[f"gem:{n}:A"], lines=[("A", "")]) for n in "XYZ"]
        belt, node = Step("gear:Belt:0:a", "Belt", slot="Belt"), Step("in:1:0", "Reach A", lines=[("A", "")], parts=["take:1:0"])
        view = read(plan(("Skills", gems), ("Gear", [belt]), ("Tree", [node])), set())
        self.assertEqual(([s for _, s in view.next], view.current), ([gems[0], belt, node], 0))
        view = read(plan(("Skills", gems), ("Gear", [belt])), set())
        self.assertEqual([s for _, s in view.next], [gems[0], gems[1], belt])

    def test_points_are_spent_level_by_level(self):
        belt = Step("gear:Belt:0:a", "Belt", slot="Belt")
        path = Step("in:3:0", "Reach C", level=53, lines=[(n, "") for n in "ABC"], parts=["take:1:0", "take:2:0", "take:3:0"], when=[51, 52, 53])
        made = plan(("Gear", [belt]), ("Level 53", [path]))
        view = read(made, set(), ahead=2)
        self.assertEqual((view.steps[path.key].status, view.steps[path.key].level), (LATER, 51))
        self.assertEqual(view.ahead, [(51, [(1, path, ["take:1:0"])]), (52, [(1, path, ["take:2:0"])])])
        view = read(made, {"take:1:0"}, {"take:2:0"}, 3)
        self.assertEqual((view.steps[path.key].level, view.ahead), (53, [(53, [(1, path, ["take:3:0"])])]))
        self.assertEqual(read(made, set()).ahead, [])
        # Con un punto libre ya se puede empezar, sin acabar lo anterior ni tenerlos todos.
        made.level = 51
        view = read(made, set())
        self.assertEqual((view.steps[path.key].status, view.next, view.current), (READY, [(0, belt), (1, path)], 0))
        self.assertIn("until level 53", view.steps[path.key].note)
        self.assertEqual(focus(made, set()).open, {path.key, *path.parts, belt.key})
        self.assertEqual(read(made, {"take:1:0"}).steps[path.key].status, LATER)

    def test_a_real_plan_uses_every_new_level(self):
        me = Build("Ranger", "Deadeye", 60, {}, grow(START, points_at(60)), [])
        made = make_plan(me, build(grow(START, 110)))
        ahead = read(made, set(), ahead=10).ahead
        self.assertEqual([level for level, _ in ahead], list(range(61, 71)))
        spent = 0
        for level, found in ahead:
            spent += sum(k.startswith("take:") for _, _, some in found for k in some)
            self.assertEqual(spent, points_at(level) - points_at(60))

    def test_the_build_says_what_to_do_and_what_it_covers(self):
        me = Build("Ranger", "Deadeye", 70, {}, grow(START, points_at(70), 2), [])
        data = build(grow(START, 110))
        made = make_plan(me, data)
        now = focus(made, set(), set(), 5)
        text = plan_build(made, data, focus=now, only_next=True)["description"].split("\n")
        step = next(s for s in steps(made) if s.key == now.tree[0])
        number = next(n for n, p in enumerate(made.phases, 1) if step in p.steps)
        self.assertIn(f"YOU ARE IN: Phase {now.phase} of {len(made.phases)}: {made.phases[now.phase - 1].title}", text)
        self.assertIn(f"ITS TREE SHOWS: only the next change, from Phase {number} of {len(made.phases)}: {made.phases[number - 1].title}", text)
        self.assertTrue(any(line.startswith("THIS FILE COVERS: level 70") for line in text))
        # Cada cambio es un solo paso: lo que se devuelve y lo que se asigna con esos puntos.
        swap = next(s for s in steps(made) if any(k.startswith("give:") for k in s.parts))
        self.assertEqual([verb for verb, _ in orders(swap)], ["Refund", "Take"])
        self.assertEqual([verb for verb, _ in orders(swap, {k for k in swap.parts if k.startswith("give:")})], ["Take"])

    def test_a_whole_swap_can_be_left_for_later(self):
        lines, parts = [("Refund A", ""), ("Take B", "")], ["give:1:0", "take:2:0"]
        swap, other = Step("in:2:0", "Swap", lines=lines, parts=parts), Step("in:4:0", "Other", lines=lines, parts=["give:3:0", "take:4:0"])
        made = plan(("Tree", [swap, other]))
        self.assertEqual(read(made, set()).steps[other.key].status, WAITING)
        self.assertEqual(read(made, set(), set(parts)).steps[other.key].status, READY)  # ni da puntos ni los gasta
        self.assertEqual(read(made, set(), {"give:1:0"}).steps[swap.key].status, POSTPONED)

    def test_each_tree_phase_follows_the_one_before(self):
        me = Build("Ranger", "Deadeye", 70, {}, grow(START, points_at(70), 2), [])
        made = make_plan(me, build(grow(START, 110)))
        tree = [p for p in made.phases if p.moves]
        view = read(made, set())
        self.assertEqual({view.steps[s.key].status for s in tree[1].steps}, {WAITING})
        ready = [s for s in steps(made) if s.key.startswith(("in:", "out:")) and view.steps[s.key].status == READY]
        self.assertTrue(ready)
        self.assertTrue(all(s in tree[0].steps for s in ready))
        view = read(made, {k for s in tree[0].steps for k in keys(s)})
        self.assertIn(READY, {view.steps[s.key].status for s in tree[1].steps})

    def test_postponed_steps_stay_out_of_the_way(self):
        belt, boots = Step("gear:Belt:0:a", "Belt: Final", slot="Belt"), Step("gear:Boots:0:b", "Boots", slot="Boots")
        rune = Step("runes:Belt:0:['x']", "Belt: add x")
        made = plan(("Gear", [belt, boots]), ("Runes", [rune]))
        view = read(made, set(), {belt.key})
        self.assertEqual(([s for _, s in view.next], view.steps[belt.key].status, view.postponed), ([boots], POSTPONED, [(0, belt)]))
        self.assertEqual((view.steps[rune.key].status, view.steps[rune.key].after, view.done, view.total), (POSTPONED, belt.title, 0, 3))
        self.assertEqual((view.along, read(made, set()).steps[rune.key].status), ({belt.key: [rune.title]}, WAITING))
        view = read(made, {boots.key}, {belt.key})
        self.assertEqual((view.phases[0].status, view.done, view.headline), (POSTPONED, 1, "Only what you postponed is left"))
        self.assertEqual(read(made, {belt.key}, {belt.key}).steps[belt.key].status, DONE)  # lo hecho manda

    def test_postponed_parts(self):
        step = Step("skill:X:A,B", "Adjust X", lines=[("Add A", ""), ("Add B", "")], parts=["gem:X:A", "gem:X:B"])
        made = plan(("Skills", [step]))
        state = read(made, set(), {"gem:X:A"}).steps[step.key]
        self.assertEqual((state.status, state.postponed), (READY, 1))
        self.assertEqual(read(made, {"gem:X:B"}, {"gem:X:A"}).steps[step.key].status, POSTPONED)

    def test_a_temporary_piece_matters_if_the_final_one_is_postponed(self):
        final, rare = Step("gear:Belt:0:a", "Belt: Final", slot="Belt"), Step("stand-in:Belt:x", "Belt: rare", slot="Belt", optional=True)
        view = read(plan(("Gear", [rare, final])), set(), {final.key})
        self.assertEqual((view.next, view.steps[rare.key].optional), ([(0, rare)], False))

    def test_a_postponed_passive_only_stops_what_hangs_from_it(self):
        me = Build("Ranger", "Deadeye", 70, {}, grow(START, points_at(70), 2), [])
        made = make_plan(me, build(grow(START, 110)))
        tree = [p for p in made.phases if p.moves]
        out = {k for s in tree[0].steps for k in keys(s) if k.startswith("give:")}
        reach = [s for s in tree[0].steps if s.key.startswith("in:")]
        view = read(made, out | {k for s in reach[1:] for k in keys(s)}, set(keys(reach[0])))
        self.assertEqual(view.phases[made.phases.index(tree[0])].status, POSTPONED)
        states = {id(s.passives): s for s in made.outfit.states}
        away = {int(k.split(":")[1]) for k in keys(reach[0]) if k.startswith("take:")}
        for phase in tree[1:2]:
            left = {n for n in states[id(phase.passives)].passives if n not in away}
            reached = set(connected(TREE, START, dict.fromkeys(left, 0)))
            for step in (s for s in phase.steps if s.key.startswith("in:")):
                cut = any(int(k.split(":")[1]) not in reached for k in keys(step) if k.startswith("take:"))
                self.assertEqual(view.steps[step.key].after == reach[0].title, cut, step.title)
        # Una devolución pospuesta sí lo detiene: harían falta sus puntos.
        view = read(made, set(), out)
        swaps = [s for s in tree[0].steps if out.intersection(s.parts)]
        self.assertEqual({view.steps[s.key].status for s in swaps}, {POSTPONED})  # sin esos puntos, tampoco lo que se iba a asignar
        self.assertEqual(view.phases[made.phases.index(tree[0])].status, POSTPONED)
        # A medias, lo demás de esa devolución se puede seguir haciendo.
        several = next(s for p in tree for s in p.steps if sum(k.startswith("give:") for k in s.parts) > 1)
        view = read(made, set(), {several.parts[0]})
        self.assertNotIn(POSTPONED, {view.steps[s.key].status for p in tree for s in p.steps})

    def test_postponing_reaches_everything_that_follows(self):
        trial, first, second = Step("trial:1", "Trial"), Step("ascend:1", "First"), Step("ascend:2", "Second", level=60)
        other = Step("gear:Belt:0:a", "Belt", slot="Belt")
        view = read(plan(("Ascend", [trial, first, second, other])), set(), {trial.key})
        self.assertEqual([(view.steps[s.key].status, view.steps[s.key].after) for s in (trial, first, second, other)],
                         [(POSTPONED, ""), (POSTPONED, "Trial"), (POSTPONED, "Trial"), (READY, "")])
        # Si solo se pospone uno del medio, el anterior sigue disponible.
        view = read(plan(("Ascend", [trial, first, second, other])), set(), {first.key})
        self.assertEqual([view.steps[s.key].status for s in (trial, first, second)], [READY, POSTPONED, POSTPONED])

    def test_a_step_is_not_blamed_on_another(self):
        data = build(grow(START, 110), inventory_slots=[{"inventory_id": "Belt1", "additional_text": "Doom Lash\nHeavy Belt\n+100 to maximum Life"}])
        made = make_plan(Build("Ranger", "Deadeye", 70, {}, grow(START, points_at(70), 2), []), data)
        belt = next(s for s in steps(made) if s.slot == "Belt")
        for step in (s for s in steps(made) if s.key.startswith("in:") and len(s.parts) > 1):
            held = {s.after for s in read(made, set(), {step.parts[0], belt.key}).steps.values()}
            self.assertNotIn(belt.title, held)

    def test_all_gear_can_be_worn_without_what_is_postponed(self):
        nodes = list(grow(START, 3))
        strong = next(n for n, node in TREE.nodes.items() if node.stats == "+10 to Strength" or "+25 to Strength" in node.stats)
        near, far = dict.fromkeys(nodes, 0), dict.fromkeys([*nodes, strong], 0)
        ring = wear("Ring", "Rings", "", ["+200 to Strength"])
        plate = wear("Plate", "", "", [])
        plate.needs = (150, 0, 0)
        outfit = Outfit("Ranger", "", [State(50, near, frozenset()), State(50, far, frozenset())], {}, {}, [])
        outfit.coming = [Coming("gear:Ring 1:0:a", "Ring 1", ring, 0, True), Coming("gear:Helmet:0:b", "Helmet", plate, 0, True)]
        give, need = Step("gear:Ring 1:0:a", "Ring", slot="Ring 1"), Step("gear:Helmet:0:b", "Helmet", slot="Helmet")
        made = plan(("Gear", [give, need]))
        made.outfit = outfit
        self.assertEqual(read(made, set()).steps[need.key].status, READY)
        state = read(made, set(), {give.key}).steps[need.key]
        self.assertEqual((state.status, state.after), (POSTPONED, "Ring"))
        self.assertEqual(read(made, set(), {need.key}).steps[give.key].status, READY)
        # Lo mismo si los atributos vienen de una pasiva.
        free = 5 * sum("a" in TREE.nodes[n].flags for n in nodes)  # las de atributo sin elegir también cuentan
        plate.needs = (outfit.has(1, 1, {})[0] + free, 0, 0)
        outfit.coming = [Coming(need.key, "Helmet", plate, 1, True)]
        self.assertEqual(outfit.without({strong}, set())[0], {need.key})
        # O si el árbol deja de dar lo que la pieza pospuesta iba a suplir: se queda en el estado anterior.
        outfit = Outfit("Ranger", "", [State(50, far, frozenset()), State(50, near, frozenset())], {}, {"Helmet": plate}, [])
        outfit.coming = [Coming(give.key, "Ring 1", ring, 0, True)]
        self.assertEqual((outfit.without(set(), set())[1], outfit.without(set(), {give.key})[1]), (None, 1))

    def outfit(self, *states, coming=(), passing=(), gems=()):
        outfit = Outfit("Ranger", "", [State(50, dict.fromkeys(nodes, 0), frozenset()) for nodes in states], {}, {}, [])
        outfit.coming, outfit.passing, outfit.gem_steps = list(coming), list(passing), list(gems)
        return outfit

    def test_temporary_pieces_need_their_attributes(self):
        ring = Coming("gear:Ring 1:0:a", "Ring 1", wear("Ring", "Rings", "", ["+200 to Strength"]), 0, True)
        heavy, light = wear("Heavy", "", "", []), wear("Light", "", "", [])
        heavy.needs = (150, 0, 0)
        rare, some = Coming("stand-in:Helmet:x", "Helmet", heavy, 0, True), Coming("options:Helmet:y", "Helmet", heavy, 0, True)
        outfit = self.outfit([], coming=[ring], passing=[rare, some, Coming(some.key, "Helmet", light, 0, True)])
        self.assertEqual(outfit.without(set(), set())[0], set())
        self.assertEqual(outfit.without(set(), {ring.key})[0], {rare.key})  # de las opciones, una se puede llevar

    def test_gems_need_their_attributes(self):
        ring = Coming("gear:Ring 1:0:a", "Ring 1", wear("Ring", "Rings", "", ["+200 to Strength"]), 0, True)
        none, many = (0, 0, 0), TREE.attributes["Ranger"][0] + 5
        skill = GemStep("skill:X:", 0, 0, (150, 0, 0), {})
        one = GemStep("skill:Y:A", 0, 0, none, {"gem:Y:A": (none, (many, 0, 0))})
        two = GemStep("skill:Z:B", 0, 0, none, {"gem:Z:B": (none, (5, 0, 0))})
        outfit = self.outfit([], coming=[ring], gems=[skill, one, two])
        self.assertEqual(outfit.without(set(), set())[0], set())
        self.assertEqual(outfit.without(set(), {ring.key})[0], {skill.key, one.key})
        # Sin la gema que más suma, y pospuesta por el usuario, las demás caben.
        self.assertEqual(outfit.without(set(), {ring.key, "gem:Y:A"})[0], {skill.key})
        # Lo que se busca fuera para las gemas también cuenta.
        outfit = self.outfit([], gems=[skill])
        outfit.gem_help = [("gem-attributes:50:x", 0, 0, "Strength", 200)]
        self.assertEqual((outfit.without(set(), set())[0], outfit.without(set(), {"gem-attributes:50:x"})[0]), (set(), {skill.key}))

    def test_a_real_plan_drags_its_gems(self):
        winds = {"id": GEMS + "SkillGemSlicingWinds", "support_skills": [{"id": GEMS + "SupportGemTwofold"}]}
        tree = grow(START, 20)
        made = make_plan(Build("Ranger", "", 58, {}, tree, []), build(tree, skills=[winds]))
        need = next(s for s in steps(made) if s.key.startswith("gem-attributes:"))
        gem = next(s for s in steps(made) if s.title == "Get Slicing Winds")
        self.assertEqual(read(made, set()).steps[gem.key].status, READY)
        state = read(made, set(), {need.key}).steps[gem.key]
        self.assertEqual((state.status, state.after), (POSTPONED, need.title))
        self.assertEqual(read(made, {need.key}, set()).steps[gem.key].status, READY)

    def needy(self, *gems, slots=(), level=58, **options):
        tree = grow(START, 20)
        return make_plan(Build("Ranger", "", level, {}, tree, []), build(tree, skills=[{"id": GEMS + g} for g in gems], inventory_slots=list(slots)), **options)

    def test_what_only_served_a_postponed_gem_goes_with_it(self):
        made = self.needy("SkillGemSlicingWinds")
        needs = [s for s in steps(made) if s.key.startswith("gem-attributes:")]
        gem = next(s for s in steps(made) if s.title == "Get Slicing Winds")
        self.assertTrue(needs)
        view = read(made, set(), {gem.key})
        self.assertEqual({(view.steps[s.key].status, view.steps[s.key].after) for s in needs}, {(POSTPONED, gem.title)})
        self.assertEqual(([s for _, s in view.postponed], view.along[gem.key]), ([gem], [s.title for s in needs]))
        # Si la gema ya se tiene, lo que pide sigue haciendo falta.
        self.assertNotIn(POSTPONED, {s.status for s in read(made, {gem.key}).steps.values()})

    def test_what_is_already_missing_is_not_for_the_gem(self):
        """Lo que ya falta para las gemas que lleva no mantiene en el plan lo que se buscaba para la nueva."""
        tree = grow(START, 20)
        supports = [g.id for g in all_gems() if g.kind == "s" and g.weights[2] and g.id][:5]
        me = Build("Ranger", "", 58, {}, tree, [Skill(GEMS + "SkillGemEarthquake", supports, 10)])
        shroud = next(g for g in all_gems() if g.name == "Shroud")
        made = make_plan(me, build(tree, skills=[{"id": GEMS + "SkillGemEarthquake", "support_skills": [{"id": s} for s in supports]}, {"id": shroud.id}]))
        need = next(s for s in steps(made) if s.key.startswith("gem-attributes:") and "Intelligence" in s.title)
        gem = next(s for s in steps(made) if s.title == "Get Shroud")
        self.assertLess(made.outfit.margins_without(set(), {gem.key}, set())[1][1][2], 0)
        self.assertEqual(read(made, set(), {gem.key, *gem.parts}).steps[need.key].after, gem.title)

    def test_a_need_that_shrinks_says_how_much_is_enough(self):
        made = self.needy("SkillGemSlicingWinds", "SkillGemEarthquake")
        need = next(s for s in steps(made) if s.key.startswith("gem-attributes:") and "Strength" in s.title)
        gems = [next(s for s in steps(made) if s.title == f"Get {n}") for n in ("Slicing Winds", "Earthquake")]
        notes = [read(made, set(), {g.key}).steps[need.key].note for g in gems]
        self.assertTrue(any("Strength is enough" in n for n in notes), notes)
        self.assertEqual(read(made, set()).steps[need.key].note, "")

    def test_a_shared_need_stays_until_nothing_asks_for_it(self):
        made = self.needy("SkillGemSlicingWinds", "SkillGemEarthquake")
        gems = [next(s for s in steps(made) if s.title == f"Get {n}") for n in ("Slicing Winds", "Earthquake")]
        needs = [s for s in steps(made) if s.key.startswith("gem-attributes:") and "Strength" in s.title]
        self.assertTrue(needs)
        for gem in gems:
            view = read(made, set(), {gem.key})
            self.assertIn(False, {view.steps[s.key].status == POSTPONED for s in needs}, gem.title)
        view = read(made, set(), {g.key for g in gems})
        self.assertEqual({view.steps[s.key].status for s in needs}, {POSTPONED})

    def test_the_rest_of_a_skill_follows_it(self):
        skill = Step("skill:X:A", "Get X", lines=[("A", "")], parts=["gem:X:A"])
        extra, rare = Step("sockets:X:3:B", "X: 3 support sockets", lines=[("Add B", "")], parts=["gem:X:B"]), Step("lineage:X:C", "X: get C", late=True)
        made = plan(("Skills", [skill, extra, rare]))
        self.assertEqual({s.status for s in read(made, set(), {"gem:X:A"}).steps.values()}, {POSTPONED})
        self.assertEqual(read(made, set()).steps[extra.key].status, READY)

    def test_area(self):
        self.assertEqual([area(k) for k in ("take:1:0", "gem:X:Y", "gear:Ring 1:0:x", "rune-now:Belt:x", "anoint:0:5", "trial:x", "quest:Fire")],
                         ["tree", "gems", "Ring 1", "Belt", "Amulet", "", ""])


class PartsTest(unittest.TestCase):
    def test_marks_survive_another_split(self):
        me = Build("Ranger", "Deadeye", 40, {}, grow(START, points_at(40), 2), [])
        data = build(grow(START, 110), skills=[{"id": GEMS + "SkillGemEarthquake", "support_skills": [GEMS + "SupportGemImpalingBlade"]}])
        some, other = ([k for s in steps(make_plan(me, data, size)) for k in keys(s)] for size in (5, 20))
        self.assertEqual(set(some), set(other))
        self.assertEqual(len(some), len(set(some)))
        for step in steps(make_plan(me, data)):
            self.assertIn(len(step.parts), (0, len(step.lines)))

    def test_only_what_the_character_confirms_is_news(self):
        me = Build("Ranger", "Deadeye", 40, {}, grow(START, 30), [])
        target = grow(START, 60)
        data = build(target, skills=[{"id": GEMS + "SkillGemEarthquake", "support_skills": [GEMS + "SupportGemImpalingBlade"]}])
        seen = {k for s in steps(make_plan(me, data)) for k in keys(s)} | {"level:40"}
        after = Build("Ranger", "Deadeye", 42, {}, grow(START, 33), [Skill(GEMS + "SkillGemEarthquake", [GEMS + "SupportGemImpalingBlade"])])
        made = make_plan(after, data)
        found = achieved(seen, {k for s in steps(made) for k in keys(s)}, after, made)
        self.assertEqual(sum(k.startswith("take:") for k in found), 3)
        lines = news(found, seen, after, made)
        self.assertEqual(lines[0], "Level 40 → 42")
        self.assertIn("Earthquake: Impaling Blade I", lines)
        # Lo que desaparece porque ha cambiado la build no lo ha conseguido nadie.
        self.assertEqual(achieved(seen, set(), me, make_plan(me, build({}))), set())


class StoredTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file, builds = Path(folder.name) / "test.db", Path(folder.name) / "BuildPlanner"
        builds.mkdir()
        entries = [{"id": TREE.nodes[n].id} for n in grow(START, 60)]
        (builds / "one.build").write_text(json.dumps({"name": "one", "ascendancy": "Ranger1", "passives": entries}))
        self.db = open_database(self.file)
        self.addCleanup(self.db.close)
        save_folder(self.db, str(builds))
        self.character = self.wear(30)
        equipment.save_goal(self.db, self.character, "one.build")
        self.plans = Plans(lambda: open_database(self.file))

    def wear(self, count, level=40):
        return equipment.import_build(self.db, "Prueba", Build("Ranger", "Deadeye", level, {}, grow(START, count), []))

    def test_ticks_are_checked_when_the_character_changes(self):
        found = self.plans.load()
        nodes = [f"take:{n}:0" for n in list(grow(START, 32))[30:]]
        self.assertLessEqual(set(nodes), {k for s in steps(found.plan) for k in keys(s)})
        self.plans.check("one.build", nodes, True)
        self.assertEqual((self.plans.load().doubts, self.plans.load().overview().unconfirmed), (set(), 2))
        self.wear(31, 41)  # solo ha cogido la primera
        found = self.plans.load()
        self.assertEqual((found.checks, found.doubts), ({nodes[1]}, {nodes[1]}))
        self.assertEqual(found.news[0], "Level 40 → 41")
        self.assertTrue(found.news[1].startswith("1 passive allocated"))
        self.assertEqual(Plans(lambda: open_database(self.file)).load().news, found.news)  # también al volver a abrir la app
        # «It is done» vale por lo que lleva ahora.
        self.plans.check("one.build", nodes[1:], True)
        self.plans.dismiss("one.build")
        found = self.plans.load()
        self.assertEqual((found.checks, found.doubts, found.news), ({nodes[1]}, set(), []))

    def test_whole_steps_ticked_in_older_versions_still_count(self):
        step = next(s for s in steps(self.plans.load().plan) if len(s.parts) > 1)
        self.db.execute("INSERT INTO plan_check (character_id, build, step) VALUES (?, 'one.build', ?)", (self.character, step.key))
        found = Plans(lambda: open_database(self.file)).load()
        self.assertEqual((found.checks, found.doubts), (set(step.parts), set()))

    def test_postponed_steps_are_kept_until_done_or_gone(self):
        nodes = [f"take:{n}:0" for n in list(grow(START, 32))[30:]]
        self.plans.postpone("one.build", [*nodes, "otro"], True)
        other = Plans(lambda: open_database(self.file))
        self.assertEqual(other.load().postponed, set(nodes))  # lo que ya no está en el plan se olvida al rehacerlo
        self.plans.check("one.build", nodes[:1], True)
        self.plans.check("one.build", nodes[:1], False)
        self.assertEqual(self.plans.load().postponed, {nodes[1]})
        equipment.rename_build(self.db, "one.build", "two.build")
        self.assertEqual(equipment.load_postponed(self.db, self.character, "two.build"), {nodes[1]})
        equipment.rename_build(self.db, "two.build", "one.build")
        self.plans.postpone("one.build", nodes, False)
        self.assertEqual(self.plans.load().postponed, set())
