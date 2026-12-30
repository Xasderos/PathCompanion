"""Cómo va el plan: qué pasos están hechos, cuáles se pueden hacer ya, qué ha confirmado el personaje y qué marcas no cuadran. Solo calcula."""
from dataclasses import dataclass, field

from pathcompanion.attributes import ATTRIBUTES
from pathcompanion.passives import MAX_LEVEL, load_tree
from pathcompanion.plan import Focus, gem_name

# SPARE: ya no hace falta, por lo que se ha marcado. POSTPONED: el usuario ha dejado para más adelante todo lo que le queda.
DONE, READY, WAITING, LATER, SPARE, POSTPONED = "done", "ready", "waiting", "later", "spare", "postponed"
MIN_NEXT = 3  # pasos que proponer, si los hay; más, si se puede avanzar en más direcciones
# Qué parte del personaje confirma cada clase de paso. En las que llevan un hueco, el hueco.
_AREAS = {"take": "tree", "give": "tree", "gem": "gems", "drop": "gems", "unused": "gems", "skill": "gems", "lineage": "gems", "swap": "attributes", "option": "options",
          "anoint": "Amulet", "anoint-now": "Amulet"}
_SLOTTED = {"gear", "stand-in", "options", "resist", "resist-rune", "rune", "rune-now", "kept"}


def keys(step):
    """Lo que se marca: cada una de sus partes o, si no las tiene, el paso."""
    return step.parts or [step.key]


def area(key):
    """"tree", "attributes", "gems", un hueco o "" si el personaje no lo puede confirmar."""
    kind, _, rest = key.partition(":")
    return rest.partition(":")[0] if kind in _SLOTTED else _AREAS.get(kind, "")


def stamp(key, stamps):
    """La huella (equipment.load_stamps) de lo que puede confirmar ese paso, o "" si nada puede."""
    place = area(key)
    return stamps.get(place, "empty") if place else ""


def doubtful(step, doubts):
    """[(clave, texto)] de lo marcado en ese paso que el personaje sigue sin tener."""
    return [(key, step.lines[i][0].removeprefix("Add ").removeprefix("Remove ").removeprefix("Take ").removeprefix("Refund ") if step.parts else "") for i, key in enumerate(keys(step)) if key in doubts]


@dataclass
class State:
    status: str
    done: int  # partes hechas
    total: int
    after: str = ""  # el paso que conviene hacer antes o, si es POSTPONED, el que lo ha arrastrado
    optional: bool = False  # se puede dejar sin hacer
    level: int = 0  # nivel que espera, si es LATER
    why: str = ""
    postponed: int = 0  # partes sin hacer que se han pospuesto
    note: str = ""  # cuánto basta por ahora, si parte de lo que consigue era para algo pospuesto


@dataclass
class PhaseState:
    status: str  # DONE, READY si se puede avanzar en ella, LATER o POSTPONED si solo queda lo pospuesto
    done: int
    total: int
    level: int = 0


@dataclass
class Overview:
    steps: dict[str, State]  # por la clave del paso
    phases: list[PhaseState]
    current: int  # la fase por la que va
    next: list = field(default_factory=list)  # [(fase, Step)] que conviene hacer ahora
    done: int = 0
    total: int = 0
    headline: str = ""
    unconfirmed: int = 0  # marcas que confirmará el personaje cuando se ponga al día
    postponed: list = field(default_factory=list)  # [(fase, Step)] con algo pospuesto por el usuario
    along: dict[str, list[str]] = field(default_factory=dict)  # clave de uno de ellos -> títulos de los que arrastra
    ahead: list = field(default_factory=list)  # [(nivel, [(fase, Step, sus claves para ese nivel)])] de los próximos niveles, vaya por la fase que vaya


def _before(step, phase, by_key, finished, tree_phase, stuck, stops):
    """[(título, pasos)] de lo pendiente que conviene hacer antes. «tree_phase» es la primera fase del árbol sin acabar, porque cada una parte de la anterior, y «stuck», lo que la detiene."""
    kind, _, rest = step.key.partition(":")
    found = []
    if kind in ("in", "out") and tree_phase and phase is not tree_phase:
        found.append((f"“{tree_phase.title}”", stuck))
    if kind in ("runes", "anoint"):  # se ponen en la pieza de la build
        slot, _, rest = rest.partition(":") if kind == "runes" else ("Amulet", "", rest)
        start = f"gear:{slot}:{rest.partition(':')[0]}:"
        piece = next((s for key, s in by_key.items() if key.startswith(start)), None)
        if piece and not finished(piece):
            found.append((piece.title, [piece]))
    for other in phase.steps:
        if other is step:
            break
        first = other.key.partition(":")[0]
        if not finished(other) and (first == "attributes" or kind == "in" and stops(other) or
                                    first in ("trial", "ascend", "ascend-clear", "ascend-out") and kind.startswith("ascend")):
            found.append((other.title, [other]))
    return found


def _put_off(step, checks, aside):
    """Si todo lo que queda de él está pospuesto. En un cambio del árbol basta con lo que se devuelve: sin esos puntos no se asigna nada."""
    left = [key for key in keys(step) if key not in checks]
    given = [key for key in left if key.startswith("give:") and step.key.startswith("in:")]
    return all(key in aside for key in given or left)


def _held(plan, checks, aside):
    """{clave de un paso: el pospuesto que necesita}: sin él, sus pasivas quedan sin conexión o no se podrían usar el equipo o sus gemas."""
    held, nodes, pieces, known, unchanged = {}, set(), set(), set(), set()
    if not aside or not plan.outfit:
        return held
    position = {id(state.passives): i for i, state in enumerate(plan.outfit.states)}
    gems = {key for key in aside if area(key) == "gems"}  # las gemas pospuestas no exigen nada
    for step in (s for phase in plan.phases for s in phase.steps):
        some = aside.intersection(keys(step))
        if some and _put_off(step, checks, aside):
            some = set(keys(step)) - set(checks)
        found = {int(key.split(":")[1]) for key in some if key.startswith("take:")}
        swaps = {int(key.split(":")[1]) for key in some if key.startswith("swap:")}
        if not found and not swaps and (step.parts or not some):
            continue
        nodes |= found
        unchanged |= swaps
        pieces |= some if not step.parts else set()
        blocked, stop, lost = plan.outfit.without(nodes, pieces | gems, unchanged)  # con los pospuestos anteriores: la culpa es del que lo estropea
        for phase in plan.phases:
            index = position.get(id(phase.passives))
            for other in phase.steps:
                moves = index is not None and other.key.startswith(("in:", "out:"))
                if other.key not in known and (other.key in blocked or moves and (
                        stop is not None and index >= stop or any(k.startswith("take:") and int(k.split(":")[1]) in lost[index] for k in other.parts))):
                    known.add(other.key)
                    if other is not step:
                        held[other.key] = step
    return held


def _spread(plan, checks, aside, by_key):
    """({clave de un paso: lo que conviene hacer antes, de «_before»}, {clave: el pospuesto que lo arrastra, porque lo necesita})"""
    def finished(step):
        return all(key in checks for key in keys(step))

    def put_off(step):
        return not finished(step) and _put_off(step, checks, aside)

    def stops(step):
        """Si lo que sigue en el árbol necesita los puntos que devuelve. Un cambio pospuesto entero no: ni los da ni los gasta."""
        left = [key.partition("#")[0].split(":") for key in keys(step) if key not in checks]
        given, taken = ([s for kind, _, s in left if kind == which] for which in ("give", "take")) if step.key.startswith("in:") else ([], [])
        return bool(given) and not (put_off(step) and all(given.count(s) <= taken.count(s) for s in given))

    held = _held(plan, checks, aside)
    # Una pasiva pospuesta no detiene el árbol, salvo lo que dependa de ella («held»); una devolución sí, porque hacen falta sus puntos.
    tree_phase, stuck = None, []
    for phase in plan.phases:
        stuck = [s for s in phase.steps if phase.moves and not finished(s) and (
            s.key.startswith("in:") and (stops(s) or not put_off(s) and s.key not in held))]
        if stuck:
            tree_phase = phase
            break
    needs = {step.key: _before(step, phase, by_key, finished, tree_phase if phase.moves else None, stuck, stops) for phase in plan.phases for step in phase.steps}
    # Posponer un requisito pospone lo que lo necesita. No se guarda: al recuperarlo, vuelve todo.
    dragged = {key: step for key, step in held.items() if not finished(by_key[key]) and not put_off(by_key[key])}
    # Los huecos y las gemas de linaje de una habilidad, si aún no se ha conseguido nada de ella.
    skills = {step.key.split(":")[1]: step for step in by_key.values() if step.key.startswith("skill:") and step.title.startswith("Get ")
              and not any(key in checks for key in keys(step))}
    follows = {key: skills[name] for key in by_key if key.startswith(("sockets:", "lineage:")) and (name := key.split(":")[1]) in skills}
    growing = True
    while growing:
        growing = False
        for key, step in by_key.items():
            if key in dragged or finished(step) or put_off(step):
                continue
            first = next((s for some in (*(some for _, some in needs[key]), [follows[key]] if key in follows else []) for s in some if put_off(s) or s.key in dragged), None)
            if first:
                dragged[key] = dragged.get(first.key, first)
                growing = True
    return needs, dragged


def _idle(plan, checks, aside, dragged, idle, by_key):
    """({clave de un paso que solo consigue atributos: el pospuesto por el que ya no hacen falta por ahora}, sin repetir los de «idle»;
    {clave: (cuánto basta, nivel desde el que hace falta)} de los que siguen haciendo falta, pero menos)."""
    outfit = plan.outfit
    if not aside or not outfit or not outfit.moments:
        return {}, {}
    steps = [s for s in by_key.values() if s.key.startswith(("swap:", "gem-attributes:")) and not all(key in checks or key in aside for key in keys(s))]
    if not steps:
        return {}, {}
    waiting = aside | {part for key in dragged for part in by_key[key].parts if part not in checks}
    nodes = {int(key.split(":")[1]) for key in waiting if key.startswith("take:")}
    unchanged = {int(key.split(":")[1]) for key in aside if key.startswith("swap:")}
    groups = {}  # clave de cada pospuesto por el usuario -> las suyas y las de lo que arrastra
    for step in by_key.values():
        some = aside.intersection(keys(step))
        whole = step.key in dragged or some and all(key in checks or key in aside for key in keys(step))
        if some or whole:
            root = dragged.get(step.key, step)
            root = idle.get(root.key, root)
            groups.setdefault(root.key, set()).update(some, {step.key, *step.parts} - checks if whole else ())

    def needed(step, gone):
        """Si sin ese paso faltaría algo para lo que no se ha pospuesto («gone»)."""
        before = outfit.margins_without(nodes, gone, unchanged)
        if step.key.startswith("swap:"):
            swaps = {int(key.split(":")[1]) for key in keys(step) if key not in checks}
            after = outfit.margins_without(nodes, gone, unchanged | swaps)
            return any(b < min(0, a) for (_, old, _), (_, new, _) in zip(before, after) for a, b in zip(old, new))
        return bool(asked(step, gone))

    def asked(step, gone):
        """{atributo: (lo que aún hay que buscar para las gemas, nivel desde el que falta)} de un paso «gem-attributes». Lo que ya falta por lo que lleva no es cosa suya."""
        found = {}
        for key, first, last, attribute, _ in outfit.gem_help:
            if key == step.key:
                amounts = [(lacking[attribute], level) for level, _, lacking in outfit.margins_without(nodes, gone, unchanged)[1:]
                           if first <= level - plan.level <= last and attribute in lacking]
                if amounts:
                    found[attribute] = max(amounts)[0], amounts[0][1]
        return found

    def enough(step):
        """(cuánto basta por ahora, nivel desde el que hace falta), o ("", 0) si es lo que dice el paso."""
        if step.key.startswith("gem-attributes:"):
            now, whole = asked(step, everything), asked(step, set())
            if now == whole:
                return "", 0
            since = min(level for _, level in now.values())
            amount = " and ".join(f"+{n:.0f} {a}" for a, (n, _) in now.items())
            return amount + (f" from level {since}" if since > plan.level else "") + " is enough", since
        swaps = [int(key.split(":")[1]) for key in keys(step) if key not in checks]
        before = outfit.margins_without(nodes, everything, unchanged)
        spare = 0
        for count in range(1, len(swaps)):
            after = outfit.margins_without(nodes, everything, unchanged | set(swaps[-count:]))
            if any(b < min(0, a) for (_, old, _), (_, new, _) in zip(before, after) for a, b in zip(old, new)):
                break
            spare = count
        return f"The first {len(swaps) - spare} of them {'is' if len(swaps) - spare == 1 else 'are'} enough" if spare else "", 0

    everything, found, notes = set().union(*groups.values()), {}, {}
    for step in steps:
        if not needed(step, set()):
            continue
        if needed(step, everything):
            text, since = enough(step)
            if text:
                notes[step.key] = f"{text}: the rest is for what you postponed", since
            continue
        # Tampoco puede ser lo que permite usar una pieza provisional, con las que no cuenta «moments».
        swaps = {int(key.split(":")[1]) for key in keys(step) if key.startswith("swap:") and key not in checks}
        extra = outfit.without(nodes, everything | {step.key}, unchanged | swaps)[0] - outfit.without(nodes, everything, unchanged)[0]
        if extra - everything:
            continue
        gone = set()
        for key, some in groups.items():  # el último sin el que aún hacía falta
            gone |= some
            if not needed(step, gone):
                found[step.key] = by_key[key]
                break
    return found, notes


def _why(step, piece):
    kind = step.key.partition(":")[0]
    if step.optional:
        return f"Optional: only if {piece.title} takes you a while." if piece else ""
    if kind == "in":
        return next((detail for title, detail in step.lines if step.goal and title.startswith(f"Take {step.goal}")), "")
    return {"shortage": "You cannot use them until then.",
            "swap": "Costs half a refund, and the rest of your tree stays as it is.",
            "gem-attributes": "You cannot use those gems at that level until then.", "resist-quests": "Permanent, whatever you wear.",
            "unused": "They take up room for the ones in the build."}.get(kind, "")


def _side(step):
    """En qué dirección hace avanzar: el árbol, las gemas, el equipo o, lo demás, la suya."""
    if step.key.startswith(("ascend", "trial:")):
        return "ascendancy"
    place = area(keys(step)[0])
    return place if place in ("tree", "attributes", "gems", "options") else "gear" if place else step.key.partition(":")[0]


def _several(ready, states):
    """Lo que conviene hacer ahora: lo primero de cada dirección, porque se avanza en todas a la vez, y si quedan sitios, lo siguiente."""
    main = [found for found in ready if not found[1].late and not states[found[1].key].optional]
    sides = {}
    for found in main:
        sides.setdefault(_side(found[1]), found)
    chosen = [*sides.values()]
    chosen += [found for found in ready if found not in chosen][:max(0, MIN_NEXT - len(chosen))]
    return [found for found in ready if found in chosen]


def _coming(plan, checks, aside, states, levels):
    """Lo de los próximos «levels» niveles, para «Overview.ahead»."""
    found = {}
    for number, phase in enumerate(plan.phases):
        for step in phase.steps:
            state = states[step.key]
            if state.status in (DONE, SPARE, POSTPONED) or state.optional or step.late:  # lo más raro no llega con un nivel
                continue
            for key, level in zip(keys(step), step.when or [state.level] * len(keys(step))):
                if key not in checks and key not in aside and plan.level < level <= plan.level + levels:
                    found.setdefault(level, {}).setdefault(step.key, (number, step, []))[2].append(key)
    return [(level, list(found[level].values())) for level in sorted(found)]


def read(plan, checks, postponed=frozenset(), ahead=0):
    """Overview del plan con esos pasos marcados y esos pospuestos (los dos, claves de «keys»), y lo que traen los próximos «ahead» niveles."""
    aside = set(postponed) - set(checks)
    by_key = {step.key: step for phase in plan.phases for step in phase.steps}
    pieces = {step.slot: step for step in reversed(by_key.values()) if step.key.startswith("gear:")}  # la primera de cada hueco

    def finished(step):
        return all(key in checks for key in keys(step))

    def put_off(step):
        """Si no queda nada por hacer en él salvo lo pospuesto."""
        return not finished(step) and _put_off(step, checks, aside)

    # Lo que solo hacía falta para lo pospuesto también se pospone, y eso puede cambiar de qué depende lo demás.
    chosen, idle = set(aside), {}
    while True:
        needs, dragged = _spread(plan, checks, aside, by_key)
        found, notes = _idle(plan, checks, aside, dragged, idle, by_key)
        if not found:
            break
        idle |= found
        aside |= {key for name in found for key in keys(by_key[name]) if key not in checks}
    dragged = {key: idle.get(step.key, step) for key, step in dragged.items() if key not in idle} | idle
    replaced = {}  # hueco -> hasta qué nivel lo cubre lo provisional que ya se tiene
    for step in by_key.values():
        if step.optional and finished(step):
            replaced[step.slot] = max(replaced.get(step.slot, 0), step.until or MAX_LEVEL)

    def resting(step):
        return put_off(step) or step.key in dragged

    states, phases = {}, []
    for phase in plan.phases:
        for step in phase.steps:
            piece = pieces.get(step.slot) if step.optional else None
            note, since = notes.get(step.key, ("", 0))
            # Un camino por el árbol se empieza con el primer punto, sin esperar a tenerlos todos.
            opens = [level for key, level in zip(keys(step), step.when) if key not in checks and key not in aside]
            level = max(min(opens, default=step.level), since)
            level = level if level > plan.level else 0
            if opens and not level and max(opens) > plan.level:
                note = f"You have points for part of it. The rest comes as you level up, until level {max(opens)}."
            after = next((title for title, _ in needs[step.key]), "")
            if finished(step):
                status = DONE
            elif step.optional and (step.level <= replaced.get(step.slot, -1) or piece and finished(piece)):
                status = SPARE
            elif resting(step):
                status, after = POSTPONED, dragged[step.key].title if step.key in dragged else ""
            else:
                status = LATER if level else WAITING if after else READY
            # Lo provisional se puede saltar si la pieza de la build ya está al alcance; si no, o si se ha pospuesto, es lo que toca.
            optional = bool(piece and not piece.late and not resting(piece) and piece.level <= plan.level)
            states[step.key] = State(status, sum(key in checks for key in keys(step)), len(keys(step)), after if status in (READY, WAITING, POSTPONED) else "", optional,
                                     level if status == LATER else 0, _why(step, piece if optional else None),
                                     sum(key in aside for key in keys(step)), note if status in (READY, WAITING, LATER) else "")
        found = [states[s.key] for s in phase.steps]
        needed = [s for s in found if not s.optional] or found
        left = [s for s in needed if s.status not in (DONE, SPARE)]
        kinds = {s.status for s in left}
        status = DONE if not left else READY if kinds & {READY, WAITING} else LATER if LATER in kinds else POSTPONED
        phases.append(PhaseState(status, len(needed) - len(left), len(needed), min((s.level for s in left if s.level), default=0) if status == LATER else 0))

    order = [(number, step) for number, phase in enumerate(plan.phases) for step in phase.steps]
    ready = [(n, s) for n, s in order if states[s.key].status == READY]
    ready.sort(key=lambda found: (found[1].late, states[found[1].key].optional))
    listed, slots = [], set()
    for number, step in ready:  # de dos formas de cubrir el mismo hueco, basta con proponer una
        if step.optional and step.slot in slots:
            continue
        slots |= {step.slot} if step.optional else set()
        listed.append((number, step))
    later = [(n, s) for n, s in order if states[s.key].status == LATER]
    left = [n for n, phase in enumerate(phases) if phase.status != DONE]
    current = next((n for n, _ in [*listed, *later]), left[0] if left else 0)
    view = Overview(states, phases, current, _several(listed, states), sum(p.done for p in phases), sum(p.total for p in phases))
    view.ahead = _coming(plan, checks, aside, states, ahead)
    view.unconfirmed = sum(bool(area(key)) for step in by_key.values() for key in keys(step) if key in checks)
    view.postponed = [(n, s) for n, s in order if chosen.intersection(keys(s)) and states[s.key].status != SPARE]
    for key, step in dragged.items():
        if states[key].status == POSTPONED:
            view.along.setdefault(step.key, []).append(by_key[key].title)
    if not order:
        view.headline = "Nothing left to do"
    elif count := sum(not step.late for _, step in listed):
        view.headline = f"{count} {'step' if count == 1 else 'steps'} ready at level {plan.level}"
    elif listed:
        view.headline = f"Only long-term goals left for level {plan.level}"
    elif later and view.postponed:
        view.headline = f"Only what you postponed is left for level {plan.level}. The next step waits for level {min(states[s.key].level for _, s in later)}"
    elif left and view.postponed:
        view.headline = "Only what you postponed is left"
    elif later:
        view.headline = f"You have ticked everything for level {plan.level}. The next step waits for level {min(states[s.key].level for _, s in later)}"
    else:
        view.headline = "You have ticked the whole plan"
    return view


def next_tree(plan, view):
    """El siguiente cambio del árbol, vaya por la fase que vaya. Si es todo del tercer conjunto de armas, que el planificador del juego no dibuja, también el que le sigue."""
    found = []
    for phase in plan.phases if view.steps else ():
        for step in phase.steps if phase.moves else ():
            if view.steps[step.key].status in (DONE, SPARE, POSTPONED):
                continue
            # Antes hacen falta atributos o cambiar alguna pieza.
            if not step.key.startswith("in:") or not step.safe and phase is not plan.phases[view.current]:
                return found
            found.append(step)
            if any(not key.partition("#")[0].endswith(":3") for key in keys(step)):
                return found
    return found


def focus(plan, checks, postponed=frozenset(), ahead=0):
    """Por dónde va el plan, para que su .build enseñe esa fase y lo que ya se puede hacer de otras (plan.plan_build)."""
    view = read(plan, checks, postponed, ahead)
    found = Focus(view.current + 1, set(checks), set(postponed) - set(checks), set(), {n for n, phase in enumerate(view.phases, 1) if phase.status == DONE})
    found.tree = [step.key for step in next_tree(plan, view)]
    found.ahead = view.ahead
    proposed = {step.key for _, step in view.next}
    # El equipo que ya se puede llevar tampoco espera a su fase. En cada hueco, la pieza provisional va antes que la de la build.
    ready = [step for phase in plan.phases for step in phase.steps if view.steps[step.key].status == READY and not step.late]
    easier = {step.slot for step in ready if step.until}
    found.open |= {step.key for step in ready if step.until or step.options or step.key.startswith("gear:") and step.slot not in easier}
    for number, phase in enumerate(plan.phases):
        for step in phase.steps:
            state = view.steps[step.key]
            if state.status == DONE:
                found.done.add(step.key)
            elif state.status == SPARE:
                found.spare.add(step.key)
            elif state.status == POSTPONED:
                found.postponed |= {step.key, *keys(step)} - found.done
            elif state.status == READY:
                kind = step.key.partition(":")[0]
                if kind in ("in", "ascend-in") or kind in ("skill", "sockets") and not step.late:  # no estorban a lo que se lleva
                    found.open |= {step.key, *keys(step)}
                if step.key in found.tree if kind == "in" else step.key in proposed or not state.optional and not step.late and (
                        number == view.current or kind in ("skill", "sockets") or _side(step) == "ascendancy"):
                    found.now.append(step.key)
    found.open |= {key for phase in plan.phases for step in phase.steps if step.key in found.tree and step.safe for key in keys(step)}
    return found


def _achieved(key, me, plan):
    """Si el personaje confirma que eso, que estaba pendiente, se ha conseguido. None si no se puede saber."""
    kind, _, rest = key.partition("#")[0].partition(":")
    first, _, second = rest.partition(":")
    supports = {}
    for skill in me.skills or ():
        supports.setdefault(gem_name(skill.gem), set()).update(map(gem_name, skill.supports))
    if kind == "take":
        return me.passives.get(int(first)) == int(second)
    if kind == "give":
        return me.passives.get(int(first)) != int(second)
    if kind == "swap":
        return me.attributes.get(int(first)) == second
    if kind == "option":
        return me.choices.get(int(first)) == int(second)
    if kind in ("gem", "lineage"):
        return second in supports.get(first, ())
    if kind == "drop":
        return first in supports and second not in supports[first]
    if kind == "unused":
        return rest not in supports
    if kind == "skill":
        return first in supports
    if kind == "gear":
        return key in plan.owned
    return None


def achieved(seen, pending, me, plan):
    """De lo que quedaba por hacer («seen»), lo que ya no está en el plan porque el personaje lo ha conseguido."""
    return {key for key in seen - pending if not key.startswith("level:") and _achieved(key, me, plan)}


def news(found, seen, me, plan):
    """[texto] que resume lo conseguido, de lo más importante a lo menos."""
    tree, lines = load_tree(), []
    before = next((int(key[6:]) for key in seen if key.startswith("level:")), me.level)
    if before != me.level:
        lines.append(f"Level {before} → {me.level}")
    lines += sorted(plan.owned[key] for key in found if key.startswith("gear:"))
    gems = {}
    for key in sorted(found):
        kind, _, rest = key.partition(":")
        if kind == "skill":
            gems.setdefault(rest.partition(":")[0], [])
        elif kind in ("gem", "lineage"):
            name, _, support = rest.partition(":")
            gems.setdefault(name, []).append(support)
    lines += [f"{name}: {', '.join(dict.fromkeys(added))}" if added else name for name, added in gems.items()]
    if taken := [int(key.split(":")[1]) for key in found if key.startswith("take:")]:
        names = sorted({tree.nodes[n].name for n in taken if n in tree.nodes and tree.nodes[n].worth})
        lines.append(f"{len(taken)} {'passive' if len(taken) == 1 else 'passives'} allocated{': ' if names else ''}{', '.join(names)}")
    if given := sum(key.startswith("give:") for key in found):
        lines.append(f"{given} {'passive' if given == 1 else 'passives'} refunded")
    if swapped := sum(key.startswith("swap:") for key in found):
        lines.append(f"{swapped} attribute {'passive' if swapped == 1 else 'passives'} changed")
    lines += [f"{tree.nodes[int(node)].name}: {tree.text(int(node), int(choice))[0]}" for node, choice in
              (key.split(":")[1:] for key in sorted(found) if key.startswith("option:"))]
    if dropped := sum(key.startswith(("drop:", "unused:")) for key in found):
        lines.append(f"{dropped} {'gem' if dropped == 1 else 'gems'} removed")
    return lines
