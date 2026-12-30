"""Guía para fabricar una pieza a partir del objeto copiado: el siguiente paso, qué hacer según salga y cuándo parar. Solo calcula.

Cada objeto es un estado: qué modificadores de los buscados tiene, cuáles ocupa un tier peor y cuántos sobran en cada lado. De cada acción
posible se saben los estados a los que lleva y su probabilidad (pesos de assets/mods.json, estimados por la comunidad), y se elige la que
menos gasta de media hasta acabar, contando con poder empezar otra base. El presupuesto decide cuántos modificadores es realista buscar.
Todo se mide en Exalted Orbs: con los precios recibidos (market.Prices) o, sin ellos, con la escala de rareza de craft.py.
"""
import re
from dataclasses import dataclass, field, replace

from pathcompanion.affixes import base_name, find_ladder, find_pool, is_explicit, load_craft, template, values
from pathcompanion.craft import (_BASE, _FLOORS, _GNAWED_LEVEL, _LORD_OMEN, _RARITIES, _SIDE_OMEN, SIDES, _essences_for, _materials, _Odds, _rarity, _reaches,
                                 percent, read_goals)
from pathcompanion.equipment import TWO_HAND
from pathcompanion.item import plain_line
from pathcompanion.passives import gear_level
from pathcompanion.upgrades import base_ladder

BUDGETS = (10, 25, 50, 100, 250, 500, 1000, 2500, 0)  # Exalted Orbs; 0, sin límite
_NORMAL, _MAGIC, _RARE = range(3)
_MISSING, _HIT, _WORSE = range(3)  # _WORSE: el sitio lo ocupa un tier peor, y hasta quitarlo no puede salir el bueno
_LOST = "lost"  # tras reforjar sin conseguirlo: lo forjado se queda para siempre
_FROZEN = {"Corrupted": "It is corrupted", "Mirrored": "It is mirrored", "Sanctified": "It is sanctified"}
_ROUNDS, _EXACT = 400, 0.002  # vueltas como mucho y precisión del cálculo
_SLICE = 100  # estados que se calculan entre una pausa y otra
_FORGE_LEVEL = 65  # desde este nivel de objeto, los materiales básicos de la forja no valen
_CORRUPT = {"none": 1, "reroll": 1, "enchant": 1, "slot": 1}  # partes iguales: estimación de la comunidad, GGG no lo publica
_RELAXED, _STRICT, _LEAST = 20, 75, 0.5  # hasta un nivel basta con la mitad de cada valor; desde el otro, se pide entero
# Cuánto merece la pena insistir en una base: (qué parte del presupuesto, lo que cuesta encontrar otra, en Exalted Orbs).
EFFORT = {"plain": (1 / 3, 0.5), "good": (2 / 3, 1), "top": (1, 1), "rare": (1, 4), "exceptional": (1, 15)}
_PATH = 10  # pasos que se adelantan como mucho


@dataclass(frozen=True)
class Aim:
    """Una pieza que pide el plan en un hueco."""
    key: str
    title: str
    item_class: str
    base: str
    lines: tuple
    final: bool = True  # la de la build, no una provisional


@dataclass
class Guide:
    headline: str
    kind: str = ""  # better, mixed o worse, como los veredictos
    notes: list = field(default_factory=list)
    step: tuple | None = None  # (qué hacer ahora, materiales, coste)
    outcomes: list = field(default_factory=list)  # [(qué puede salir, probabilidad, qué hacer entonces, estilo)]
    path: list = field(default_factory=list)  # [(paso, detalle, materiales)] si va saliendo bien
    goals: list = field(default_factory=list)  # [(modificador, "hit", "worse", "missing" o "never", aclaración)]
    left: float | None = None  # lo que se espera gastar aún
    materials: tuple = ()  # los del paso, para saber en qué se ha gastado al volver a copiar
    done: bool = False  # si ya no hay nada que añadirle
    gamble: tuple | None = None  # (consejo sobre corromperlo, estilo, [(qué puede salir, probabilidad, estilo)])


@dataclass(frozen=True)
class _Action:
    title: str
    materials: tuple
    cost: float
    outcomes: tuple  # ((probabilidad, estado), …)
    forged: tuple = ()  # al reforjar, en vez de estados: probabilidad de acabar con 0, 1, 2… de los buscados. No se puede repetir


def _worth(name, prices):
    if prices:
        value = prices.base if name == _BASE else prices.of(name)
        if value is not None:
            return value / prices.base
    return _RARITIES[_rarity(name)] / _RARITIES[_rarity("Exalted Orb")]


def spent_on(materials, prices=None, another=1):
    """«another» es lo que cuesta otra base como la suya (ver judge_base)."""
    return sum(another if name == _BASE else _worth(name, prices) for name in materials)


def amount(value):
    """Un coste en Exalted Orbs, sin precisión que no tiene."""
    if value < 0.95:
        return "under 1 ex"
    return f"{float(f'{value:.2g}'):,.0f} ex" if value < 1e6 else "over a million ex"


class _Weights(_Odds):
    """Los pesos de craft.py; los que nadie ha medido se suponen como la media de los demás."""

    def __init__(self, *base):
        super().__init__(*base)
        known = [t.weight for side in SIDES for tiers in getattr(self.pool, side) for t in tiers if t.weight]
        self._usual = sum(known) / len(known) if known else 1

    def _find_weights(self, tiers, floor):
        usable = [(i, t) for i, t in enumerate(tiers) if t.level <= self.level]
        return [(i, self._usual if t.weight is None else t.weight) for i, t in usable if t.level >= floor or (i, t) == usable[-1]]


def _count(values):
    """{valor: cuántas veces está}"""
    found = {}
    for value in values:
        found[value] = found.get(value, 0) + 1
    return found


def finish(work):
    """El resultado de un cálculo por partes, de una vez."""
    while True:
        try:
            next(work)
        except StopIteration as end:
            return end.value


def _merge(outcomes):
    total = {}
    for chance, state in outcomes:
        if chance > 0:
            total[state] = total.get(state, 0) + chance
    return tuple((chance, state) for state, chance in total.items())


class _Craft:
    """Los estados y las acciones de una base hacia unos modificadores.

    Un estado es (rareza, prefijos, sufijos), y cada lado, (cómo está cada uno de los buscados, cuántos hay que sobran).
    """

    def __init__(self, item_class, base, level, goals, prices=None, fixed=None, another=1):
        self.item_class, self.base, self.level, self.goals, self.prices = item_class, base, level, goals, prices
        self.odds = _Weights(item_class, base, level)
        self.fixed = fixed or tuple(((False,) * len(goals[side]), 0) for side in SIDES)  # lo fracturado, que nada quita
        self.floors = [t for t in _FLOORS if (prices or t != "Perfect ") and (not t or level >= _FLOORS[t][1])]
        self.another = another
        self.reserve_crafted = any(g.source == "essence" for side in SIDES for g in goals[side])
        self.empty = tuple(((_MISSING,) * len(goals[side]), 0) for side in SIDES)
        self.start = (_NORMAL, *self.empty)
        self._added, self._forged, self.actions = {}, {}, {}

    def cost(self, *names):
        return spent_on(names, self.prices, self.another)

    @staticmethod
    def count(side):
        return sum(status != _MISSING for status in side[0]) + side[1]

    @staticmethod
    def hits(state):
        return sum(side[0].count(_HIT) for side in state[1:])

    def _with(self, state, number, side, rarity=None):
        sides = list(state[1:])
        sides[number] = side
        return (state[0] if rarity is None else rarity, *sides)

    def add(self, state, floor):
        """[(probabilidad, estado)] de añadir un modificador al azar en un lado libre."""
        key = state, floor
        if key not in self._added:
            found, limit = [], 1 if state[0] == _MAGIC else 3
            for number, name in enumerate(SIDES):
                (status, junk), goals = state[number + 1], self.goals[name]
                if self.count(state[number + 1]) >= limit:
                    continue
                rest = self.odds._total(name, floor)
                for i, goal in enumerate(goals):
                    if not goal.tiers:
                        continue
                    weights = self.odds._weights(goal.tiers, floor)
                    every, hit = sum(w for _, w in weights), sum(w for n, w in weights if n >= goal.need)
                    rest -= every
                    if status[i] == _MISSING:
                        for weight, new in ((hit, _HIT), (every - hit, _WORSE)):
                            found.append((weight, self._with(state, number, ((*status[:i], new, *status[i + 1:]), junk))))
                found.append((max(0, rest), self._with(state, number, (status, junk + 1))))
            total = sum(weight for weight, _ in found)
            self._added[key] = _merge((weight / total, new) for weight, new in found) if total else ()
        return self._added[key]

    def remove(self, state, sides=(0, 1)):
        """[(probabilidad, estado)] de quitar uno al azar de esos lados. Vacío si no se puede quitar nada."""
        found = []
        for number in sides:
            (status, junk), (locked, extra) = state[number + 1], self.fixed[number]
            for i, value in enumerate(status):
                if value != _MISSING and not locked[i]:
                    found.append((1, self._with(state, number, ((*status[:i], _MISSING, *status[i + 1:]), junk))))
            if junk > extra:
                found.append((junk - extra, self._with(state, number, (status, junk - 1))))
        total = sum(weight for weight, _ in found)
        return [(weight / total, new) for weight, new in found]

    def _find_actions(self, state):
        rarity, *sides = state
        found = []

        def act(title, materials, outcomes):
            if outcomes and any(new != state for _, new in outcomes):
                found.append(_Action(title, materials, self.cost(*materials), _merge(outcomes)))

        if rarity == _NORMAL:
            for grade in self.floors:
                orb = f"{grade}Orb of Transmutation"
                act(f"Use an {orb}" if not grade else f"Use a {orb}", (orb,), self.add((_MAGIC, *sides), _FLOORS[grade][0]))
            return found
        counts = [self.count(side) for side in sides]
        if rarity == _MAGIC:
            for grade in self.floors:
                orb = f"{grade}Orb of Augmentation"
                if sum(counts) < 2:
                    act(f"Use {'a' if grade else 'an'} {orb}", (orb,), self.add(state, _FLOORS[grade][0]))
                act(f"Use a {grade}Regal Orb", (f"{grade}Regal Orb",), self.add((_RARE, *sides), _FLOORS[grade][1]))
            for number, name in enumerate(SIDES):
                for i, goal in enumerate(self.goals[name]):
                    if sides[number][0][i] != _MISSING or goal.source or self.reserve_crafted:
                        continue
                    status, junk = sides[number]
                    if essences := _essences_for(goal, self.item_class):
                        essence = min(essences, key=lambda e: _worth(e, self.prices))
                        act(f"Use {'an' if essence.startswith('Essence') else 'a'} {essence}", (essence,),
                            [(1, self._with(state, number, ((*status[:i], _HIT, *status[i + 1:]), junk), _RARE))])
            return found
        # Un presagio que limita el lado solo merece la pena si hay algo en el otro.
        room = [number for number in (0, 1) if counts[number] < 3]
        removable = [number for number in (0, 1) if self.remove(state, (number,))]
        for grade in self.floors:
            floor, orb = _FLOORS[grade][1], f"{grade}Exalted Orb"
            if room:
                act(f"Use {'a' if grade else 'an'} {orb}", (orb,), self.add(state, floor))
            for number in room if len(room) == 2 else ():
                name, omen = SIDES[number], f"Omen of {_SIDE_OMEN[SIDES[number]]} Exaltation"
                other = 1 - number
                full = self._with(state, other, (sides[other][0], sides[other][1] + 3))  # con el otro lado lleno, solo puede salir en este
                act(f"Use {'a' if grade else 'an'} {orb} with an {omen}", (orb, omen),
                    [(chance, self._with(new, other, sides[other])) for chance, new in self.add(full, floor)])
            chaos = f"{grade}Chaos Orb"
            for chosen in [(0, 1), *([(n,) for n in removable] if len(removable) == 2 else [])]:
                omen = f"Omen of {_SIDE_OMEN[SIDES[chosen[0]]]} Erasure" if len(chosen) == 1 else ""
                act(f"Use a {chaos}{f' with an {omen}' if omen else ''}", (chaos, omen) if omen else (chaos,),
                    [(p * q, new) for p, less in self.remove(state, chosen) for q, new in self.add(less, floor)])
        for chosen in [(0, 1), *([(n,) for n in removable] if len(removable) == 2 else [])]:
            omen = f"Omen of {_SIDE_OMEN[SIDES[chosen[0]]]} Annulment" if len(chosen) == 1 else ""
            act(f"Use an Orb of Annulment{f' with an {omen}' if omen else ''}", ("Orb of Annulment", *filter(None, [omen])), self.remove(state, chosen))
        for number, name in enumerate(SIDES):
            for i, goal in enumerate(self.goals[name]):
                if goal.source and sides[number][0][i] == _MISSING:
                    self._special(state, number, i, goal, act)
        if not any(any(locked) or extra for locked, extra in self.fixed):
            self._reforge(state, found)
        return found

    def _reforge(self, state, found):
        """Marcar lo que sobra y reforjarlo: cada marca pasa a ser otro modificador al azar del mismo lado, fracturado."""
        great = self.level >= _FORGE_LEVEL
        metal, floor = _materials(self.item_class, great)[0], 35 if great else 0
        unwanted = [side[1] + side[0].count(_WORSE) for side in state[1:]]
        for chosen in [(0, 1), *([(0,), (1,)] if all(unwanted) else [])]:
            marks = sum(unwanted[number] for number in chosen)
            chances = [1.0]
            for number, side in enumerate(state[1:]):
                mine = self._forge(number, tuple(_MISSING if s == _WORSE else s for s in side[0]), unwanted[number], floor) if number in chosen else (0,) * side[0].count(_HIT) + (1.0,)
                joint = [0.0] * (len(chances) + len(mine) - 1)
                for i, p in enumerate(chances):
                    for j, q in enumerate(mine):
                        joint[i + j] += p * q
                chances = joint
            if marks:
                what = "every modifier you do not want" if len(chosen) == 2 else f"every {SIDES[chosen[0]]} you do not want"
                materials = (metal,) * marks
                found.append(_Action(f"Mark {what} with {metal} ({marks}) and reforge it", materials, self.cost(*materials), (), tuple(chances)))

    def _forge(self, number, status, marks, floor):
        """Probabilidad de acabar con 0, 1, 2… de los buscados en ese lado al convertir tantas marcas."""
        key = number, status, marks, floor
        if key not in self._forged:
            chances = [0.0] * (len(status) + 1)
            if not marks:
                chances[status.count(_HIT)] = 1.0
            else:
                name, goals = SIDES[number], self.goals[SIDES[number]]
                rest, options = self.odds._total(name, floor), []
                for i, goal in enumerate(goals):
                    if goal.tiers:
                        weights = self.odds._weights(goal.tiers, floor)
                        every, hit = sum(w for _, w in weights), sum(w for n, w in weights if n >= goal.need)
                        rest -= every
                        if status[i] == _MISSING:
                            options += [((*status[:i], new, *status[i + 1:]), weight) for weight, new in ((hit, _HIT), (every - hit, _WORSE))]
                options.append((status, max(0, rest)))
                total = sum(weight for _, weight in options) or 1
                for new, weight in options:
                    if weight > 0:
                        for i, chance in enumerate(self._forge(number, new, marks - 1, floor)):
                            chances[i] += chance * weight / total
            self._forged[key] = tuple(chances)
        return self._forged[key]

    def _special(self, state, number, i, goal, act):
        """Lo que no sale al azar: las esencias que se usan sobre un objeto raro y la profanación."""
        name = SIDES[number]
        if goal.source == "essence":
            omen = f"Omen of {_SIDE_OMEN[name]} Crystallisation"
            act(f"Use {goal.detail} with an {omen}", (goal.detail, omen), [
                (chance, self._with(new, number, ((*new[number + 1][0][:i], _HIT, *new[number + 1][0][i + 1:]), new[number + 1][1])))
                for chance, new in self.remove(state, (number,))])
        elif goal.source == "desecrated" and self.count(state[number + 1]) < 3:
            bone, omens = _materials(self.item_class, False)[2], [f"Omen of {_SIDE_OMEN[name]} Necromancy"]
            if goal.detail and bone != "Rib":
                omens.append(_LORD_OMEN[goal.detail])
            data = load_craft()
            others = [lord for side, _, lord, _ in data["pools"][data["bases"][self.item_class][self.base]]["desecrated"]
                      if side == name and (len(omens) == 1 or lord == goal.detail)]
            chance = min(1, 3 / max(1, len(others)))  # se elige entre tres
            bone = f"{'Preserved' if self.level > _GNAWED_LEVEL else 'Gnawed'} {bone}"
            status, junk = state[number + 1]
            act(f"Desecrate it: {bone} with an {' and an '.join(omens)}", (bone, *omens), [
                (p, self._with(state, number, ((*status[:i], new, *status[i + 1:]), junk))) for p, new in ((chance, _HIT), (1 - chance, _WORSE))])

    def explore(self, state):
        """Encuentra, por partes, todos los estados a los que se puede llegar, con sus acciones."""
        pending = [state]
        while pending:
            if len(self.actions) % _SLICE == 0:
                yield
            here = pending.pop()
            if here not in self.actions:
                self.actions[here] = self._find_actions(here)
                pending += [new for action in self.actions[here] for _, new in action.outcomes if new not in self.actions]

    def solve(self, wanted, start, restart=None, guess=None):
        """({estado: lo que se gasta de media hasta tener «wanted» modificadores}, {estado: acción, o None para empezar otra base}).

        Es un cálculo por partes (ver finish), para no detener la interfaz. «restart» es lo que cuesta acabar desde una base nueva; sin él, se calcula aquí, que es lo mismo desde el objeto normal.
        «guess» son los costes de una situación parecida, para tardar menos.
        """
        yield from self.explore(start)
        fresh = restart is None
        if fresh:
            yield from self.explore(self.start)
        # De más cerca a más lejos del final, para que cada vuelta aproveche lo recién calculado.
        order = sorted((s for s in self.actions if self.hits(s) < wanted), key=lambda s: (-self.hits(s), -s[0], -self.count(s[1]) - self.count(s[2])))
        index = {state: i for i, state in enumerate(order)}
        end = len(order)
        lost = end + 1  # después del estado final, que no cuesta nada
        rows = []
        for state in order:
            if len(rows) % _SLICE == 0:
                yield
            choices = []
            for action in self.actions[state]:
                if action.forged:
                    if success := sum(action.forged[wanted:]):
                        choices.append((action.cost, [(1 - success, lost)], action))
                    continue
                stay, moves = 0.0, []
                for chance, new in action.outcomes:
                    if new == state:
                        stay += chance
                    elif new in index:
                        moves.append((chance, index[new]))
                # Lo que vuelve al mismo sitio se repite hasta que cambie.
                choices.append((action.cost / (1 - stay), [(chance / (1 - stay), i) for chance, i in moves], action))
            rows.append(choices)
        base = self.cost(_BASE)
        again = restart if restart is not None else 1e4
        # Cada coste es fijo + share · again. Así, al cambiar «again», todos siguen siendo de las mismas decisiones.
        value = [min(again, guess.get(state, again)) if guess else again for state in order] + [0.0, again]
        share, best = [1.0] * end + [0.0, 1.0], [None] * end
        first = index.get(self.start) if fresh else None
        for _ in range(_ROUNDS):
            change = 0.0
            for i, choices in enumerate(rows):
                if i % _SLICE == 0:
                    yield
                # Una base nueva no mejora un objeto normal.
                lowest, chosen, path = (float("inf"), None, ()) if i == first else (again, None, None)
                for cost, moves, action in choices:
                    total = cost
                    for chance, j in moves:
                        total += chance * value[j]
                        if total >= lowest:
                            break
                    else:
                        if total < lowest:
                            lowest, chosen, path = total, action, moves
                if lowest == float("inf"):
                    continue
                change = max(change, abs(value[i] - lowest) / (1 + lowest))
                value[i], best[i] = lowest, chosen
                share[i] = 1.0 if path is None else sum(chance * share[j] for chance, j in path)
            if first is not None:
                # Empezar de nuevo cuesta «again» = base + fijo + share · again: se despeja en vez de esperar a que se acumule.
                new = min(1e12, (base + max(0, value[first] - share[first] * again)) / max(1e-9, 1 - share[first]))
                change = max(change, abs(new - again) / (1 + again))
                value = [v + part * (new - again) for v, part in zip(value, share)]
                again = new
            if change < _EXACT:
                break
        return {state: value[i] for state, i in index.items()}, {state: best[i] for state, i in index.items()}, again


def _read_state(item, goals, pool):
    """(estado, lo fracturado, {posición: líneas de cada buscado que tiene}, [(lado, posición o None, nivel, si está fracturado, si se puede fracturar)]) del objeto, o None si no se sabe de qué lado es cada modificador."""
    status = {side: [_MISSING] * len(goals[side]) for side in SIDES}
    junk, extra, locked, rows = dict.fromkeys(SIDES, 0), dict.fromkeys(SIDES, 0), {side: [False] * len(goals[side]) for side in SIDES}, {}
    each = []
    for modifier in filter(is_explicit, item.modifiers):
        side = next((s for s in SIDES if s.capitalize() in modifier.kind), None)
        if not side:
            if modifier.lines and not modifier.lines[0].startswith("Grants Skill: "):
                return None
            continue
        ladder, fractured = find_ladder(modifier, pool, item.level), "Fractured" in modifier.kind
        about = ladder.tiers[ladder.index].level if ladder else None, fractured, "Desecrated" not in modifier.kind
        for i, goal in enumerate(goals[side]):
            if status[side][i] != _MISSING:
                continue
            if goal.tiers and ladder:
                group = goal.tiers[0].group
                if ladder.tiers is goal.tiers or group and group == ladder.tiers[0].group:
                    status[side][i] = _HIT if ladder.tiers is goal.tiers and ladder.index >= goal.need else _WORSE
                    break
            elif any(template(line) == template(goal.text) for line in modifier.lines):
                status[side][i] = _HIT if any(_reaches(line, template(goal.text), goal.wanted) for line in modifier.lines) else _WORSE
                break
            elif goal.source == "desecrated" and "Desecrated" in modifier.kind or goal.source == "essence" and "Crafted" in modifier.kind:
                status[side][i] = _WORSE  # solo cabe uno de cada clase
                break
        else:
            junk[side] += 1
            extra[side] += fractured
            each.append((SIDES.index(side), None, *about))
            continue
        locked[side][i] = fractured
        each.append((SIDES.index(side), i, *about))
        rows[side, i] = " / ".join(map(plain_line, modifier.lines))
    rarity = {"Normal": _NORMAL, "Magic": _MAGIC}.get(item.rarity, _RARE)
    return ((rarity, *((tuple(status[s]), junk[s]) for s in SIDES)), tuple((tuple(locked[s]), extra[s]) for s in SIDES), rows, each)


def _fits_item(aim, item):
    """(cuántos de los modificadores que se piden pueden salir en este objeto, cuántos son)"""
    goals, extra, unknown = read_goals(item.item_class, base_name(item), list(aim.lines))
    every = [g for side in SIDES for g in goals[side]]
    return sum(g.level <= (item.level or 100) for g in every), len(every) + len(extra) + len(unknown)


def choose_aim(aims, item):
    """La pieza del plan para la que mejor sirve este objeto: donde quepa la mayor parte de lo que pide; a igualdad, la de la build."""
    def fit(aim):
        some, every = _fits_item(aim, item)
        return some / every if every else 0, aim.final

    return max(aims, key=fit, default=None)


def _describe(craft, before, after):
    """(qué ha cambiado entre dos estados, estilo)"""
    if after == _LOST:
        return "stuck", "worse", []
    gained, lost, worse = [], [], []
    for number, side in enumerate(SIDES):
        for goal, old, new in zip(craft.goals[side], before[number + 1][0], after[number + 1][0]):
            if new == _HIT != old:
                gained.append(goal.text)
            elif old == _HIT != new:
                lost.append(goal.text)
            elif new == _WORSE != old:
                worse.append(goal.text)
    if gained and not lost:
        return "gained", "better", gained
    if lost:
        return ("swapped" if gained else "lost"), "worse", lost
    if worse:
        return "worse", "worse", worse
    fewer = sum(map(craft.count, after[1:])) < sum(map(craft.count, before[1:]))
    return ("cleared", "better", []) if fewer else ("nothing", "", [])


_OUTCOMES = {"gained": "You get one you want", "swapped": "You get one but lose another", "lost": "You lose one you want", "worse": "A low tier of one you want",
             "cleared": "It removes one you do not want", "nothing": "Nothing useful", "stuck": "It falls short, and what came out stays for good"}


_BASES = {"plain": "Plain base", "good": "Good base", "top": "Top base", "rare": "Top base", "exceptional": "Exceptional base"}


def _least(goal, full):
    """Desde qué valor vale, si se acepta uno peor que el que pide la build."""
    if not goal.tiers or goal.need == full.need:
        return ""
    return next((f" · from {low:g} is enough" for _, low, _ in values(goal.tiers[goal.need].lines[0])), "")


def _whittle(craft, state, each):
    """[_Action] con Omen of Whittling: quita el modificador de menor nivel, que solo se sabe con el objeto delante. En un empate, cualquiera de ellos."""
    loose = [mod for mod in each if not mod[3]]
    if state[0] != _RARE or not loose or any(mod[2] is None for mod in loose):
        return []
    lowest = [mod for mod in loose if mod[2] == min(m[2] for m in loose)]
    left = []
    for number, i, *_ in lowest:
        status, junk = state[number + 1]
        left.append(craft._with(state, number, (status, junk - 1) if i is None else ((*status[:i], _MISSING, *status[i + 1:]), junk)))
    found = []
    for grade in craft.floors:
        materials = f"{grade}Chaos Orb", "Omen of Whittling"
        outcomes = _merge((p / len(left), new) for less in left for p, new in craft.add(less, _FLOORS[grade][1]))
        if outcomes:
            found.append(_Action(f"Use a {materials[0]} with an Omen of Whittling", materials, craft.cost(*materials), outcomes))
    return found


def _gamble(item, remake, left):
    """Si compensa corromperlo cuando ya no se va a seguir: solo si se podría hacer otro igual con lo que queda."""
    parts = {**_CORRUPT, **({"none": 2, "slot": 0} if item.item_class in ("Rings", "Amulets", "Belts") else {})}
    texts = {"none": ("Nothing changes", ""), "reroll": ("Some modifiers change at random", "worse"), "enchant": ("It gains an enchantment", "better"),
             "slot": ("It gains one more place for runes, or quality", "better")}
    rows = [(texts[key][0], percent(part / sum(parts.values())), texts[key][1]) for key, part in parts.items() if part]
    if left >= remake:
        return f"You can risk a Vaal Orb: another like this takes about {amount(remake)}, and you can pay for it", "mixed", rows
    return f"Do not corrupt it: another like this takes about {amount(remake)}, more than you have left" if left > 0 else \
        f"Do not corrupt it: another like this takes about {amount(remake)}, and the budget is spent", "worse", rows


def _any(names):
    return " or ".join(names) if len(names) < 3 else f"any of the {len(names)} missing"


def share_asked(level):
    """Qué parte de cada valor basta a ese nivel: las piezas de camino duran poco, y su mejor tier no compensa lo que cuesta."""
    return min(1.0, max(_LEAST, _LEAST + (1 - _LEAST) * (level - _RELAXED) / (_STRICT - _RELAXED)))


def relax(goal, share):
    """El mismo _Goal conformándose con esa parte de su valor."""
    if share >= 1:
        return goal
    wanted = None if goal.wanted is None else goal.wanted * share
    if not goal.tiers:
        return replace(goal, wanted=wanted)

    def top(tier):
        return next((high for _, _, high in values(tier.lines[0])), 0)

    least = (goal.wanted if goal.wanted is not None else top(goal.tiers[goal.need])) * share
    need = min(goal.need, next((i for i, tier in enumerate(goal.tiers) if top(tier) >= least), goal.need))
    return replace(goal, wanted=wanted, need=need, level=goal.tiers[need].level)


def judge_base(item, aim, level=0, relaxed=True):
    """(clase de base: una de EFFORT, por qué). «level» es el nivel del personaje; sin él, cuenta el del objeto. «relaxed»: ver plan_guide."""
    base, high = base_name(item), item.level or 100
    share, level = share_asked(level or high) if relaxed else 1.0, min(level or high, 80)
    goals, _, unknown = read_goals(item.item_class, base, list(aim.lines))
    every = [relax(g, share) for side in SIDES for g in goals[side]]
    able = sum(g.level <= high for g in every) / max(1, len(every) + len(unknown))
    ladder = base_ladder(item.item_class, base, level)
    # Los anillos, amuletos y cinturones se eligen por lo que dan, no por su nivel.
    near = 1 if base == aim.base else gear_level(base) / max(1, ladder[-1][0]) if ladder else 0.75
    quality = next((int(found[0]) for key, value in item.properties if key.startswith("Quality") and (found := re.search(r"\d+", value))), 0)
    usual = 2 if item.item_class == "Body Armours" or item.item_class in TWO_HAND else 1
    if able < 0.5 or near < 0.6:
        return "plain", "only some of the modifiers can appear on it" if able < 0.5 else "there are better ones for your level"
    if quality > 20 or item.sockets.count("S") > usual:
        return "exceptional", "bases with this much quality or this many sockets are hard to find"
    if able < 1 or near < 0.9:
        return "good", "it is close to the best for your level"
    return ("rare", "every modifier can appear on it, and bases like this are not common") if high >= _STRICT else ("top", "it is as good as you can use at your level")


def make_guide(*request):
    """La guía de una vez: ver plan_guide."""
    return finish(plan_guide(*request))


def plan_guide(item, aim, budget=0, spent=0.0, prices=None, level=0, relaxed=True, by_base=True, corrupt=True):
    """Calcula por partes (ver finish) la Guide de un objeto hacia una pieza del plan. «budget» son los Exalted Orbs para toda la pieza (0, sin límite) y «spent», lo ya gastado.

    «level» es el nivel del personaje, si se sabe. «relaxed»: conformarse con tiers peores a niveles bajos. «by_base»: insistir más cuanto mejor sea la base.
    «corrupt»: decir si compensa corromperlo al acabar.
    """
    base, pool = base_name(item), find_pool(item)
    if reason := next((text for flag, text in _FROZEN.items() if flag in item.flags), ""):
        return Guide("Stop: it cannot be changed any more", "worse", [f"{reason}, so no orb works on it. Start with another base."])
    if item.rarity == "Unique" or not pool or base not in load_craft()["bases"].get(item.item_class, {}):
        return Guide("This item cannot be crafted this way", "worse", ["Only Normal, Magic and Rare gear can."])
    if "Unidentified" in item.flags:
        return Guide("Identify it first", "mixed", ["Then copy it again: the guide depends on its modifiers."])
    goals, extra, unknown = read_goals(item.item_class, base, list(aim.lines))
    character, asked = level or item.level or 100, {}
    share = share_asked(character) if relaxed else 1.0
    needed = max((g.level for side in SIDES for g in goals[side]), default=1)
    level, never, later = item.level or 100, [(line, "This base cannot have it") for line in unknown], []
    never += [(g.text, "Does not fit with the rest") for g in extra]
    possible = {side: [] for side in SIDES}
    for side in SIDES:
        for full in goals[side]:
            goal = relax(full, share)
            asked[full.text] = goal, full
            if goal.level > level:
                never.append((goal.text, f"Needs item level {goal.level}"))
            elif goal.source in ("bloodforged", "alloy"):
                later.append((goal.text, "Only from a Bloodmark" if goal.source == "bloodforged" else "Only from an Alloy"))
            else:
                possible[side].append(goal)
    every = [(side, i, g) for side in SIDES for i, g in enumerate(possible[side])]
    listed = [(text, "never", why) for text, why in later + never]
    if not every:
        return Guide("Do not craft this one", "worse", [f"Nothing your build wants can appear on it. Look for {aim.base} instead."], goals=listed)
    read = _read_state(item, possible, pool)
    if not read:
        return Guide("Copy it with Ctrl+Alt+C", "mixed", ["That text says which modifiers are prefixes and suffixes, and their tiers. The guide needs both."])
    state, fixed, rows, each = read
    notes = []
    poor = len(every) * 2 < len(every) + len(never)
    if poor:
        ask = f"{aim.base}, item level {needed} or higher" if needed > level else aim.base
        notes.append(f"Poor base for this: only {len(every)} of the {len(every) + len(never)} modifiers can appear. Better: {ask}.")
    for side, i, goal in every:
        status = state[SIDES.index(side) + 1][0][i]
        listed.insert(len(rows) if status == _MISSING else 0, (goal.text, ("missing", "hit", "worse")[status], {
            _HIT: f"Has {rows.get((side, i), '')}", _WORSE: "Its place is taken by a worse one", _MISSING: side.capitalize() + _least(*asked[goal.text])}[status]))
    order = {"hit": 0, "worse": 1, "missing": 2, "never": 3}
    listed.sort(key=lambda row: order[row[1]])

    kind, reason = judge_base(item, aim, character, relaxed)
    part, another = EFFORT[kind] if by_base else (1, 1)
    left = budget * part - spent if budget else float("inf")
    fresh = _Craft(item.item_class, base, level, possible, prices, None, another)
    locked = any(any(flags) or count for flags, count in fixed)
    craft = _Craft(item.item_class, base, level, possible, prices, fixed, another) if locked else fresh
    if any(t.weight is None for _, _, g in every for t in g.tiers):
        notes.append("Nobody has measured the odds for this base. These are guesses.")
    if share < 1:
        notes.append(f"At level {character}, about {share:.0%} of each value is enough. You will replace it soon.")
    if by_base:
        limit = "worth your whole budget" if part == 1 else f"worth up to {amount(budget * part)} of your budget" if budget else "not worth insisting much"
        notes.append(f"{_BASES[kind]}: {reason}. It is {limit}.")
    have, total = craft.hits(state), len(every)

    def solve(wanted):
        if not locked:
            return (yield from craft.solve(wanted, state))
        again = (yield from fresh.solve(wanted, fresh.start))[2]
        return (yield from craft.solve(wanted, state, again))

    def improve(wanted, costs, again, fracture):
        """(coste, _Action, {resultado: siguiente}) de lo que solo se puede valorar con el objeto delante, si mejora lo demás; si no, None."""
        found = []
        if whittled := _whittle(craft, state, each):
            found += [(action.cost + sum(p * costs.get(new, 0) for p, new in action.outcomes), action, None) for action in whittled]
        price = craft.cost("Fracturing Orb")
        able = [mod for mod in each if mod[4]]
        # Calcular cada posible resultado tarda: solo si puede salir a cuenta.
        if fracture and state[0] == _RARE and not locked and len(able) >= 4 and price < costs[state] and price <= left and costs[state] < 3 * left:
            ways, total = {}, price
            for number, i, *_ in able:
                ways[number, i] = ways.get((number, i), 0) + 1 / len(able)
            results = []
            for (number, i), chance in ways.items():
                lock = [((False,) * len(side[0]), 0) for side in state[1:]]
                lock[number] = (lock[number][0], 1) if i is None else (tuple(k == i for k in range(len(lock[number][0]))), 0)
                after = _Craft(item.item_class, base, level, possible, prices, tuple(lock), another)
                after.odds, after._added = craft.odds, craft._added
                locked_costs, locked_actions, _ = yield from after.solve(wanted, state, again, costs)
                total += chance * locked_costs[state]
                good = i is not None and state[number + 1][0][i] == _HIT
                results.append((chance, good, possible[SIDES[number]][i].text if good else "", locked_actions[state]))
            found.append((total, _Action("Use a Fracturing Orb", ("Fracturing Orb",), price, ()), results))
        best = min(found, key=lambda f: f[0], default=None)
        return best if best and best[0] < costs[state] * 0.98 else None

    # Cada modificador de más cuesta bastante más que el anterior: se sube hasta donde llega el presupuesto.
    chosen, beyond = None, None
    for wanted in range(have + 1, total + 1):
        costs, actions, again = yield from solve(wanted)
        better = yield from improve(wanted, costs, again, False)
        cost = better[0] if better else costs[state]
        if cost > left or cost >= 1e9:
            better = (yield from improve(wanted, costs, again, True)) if cost < 1e9 else None
            if not better or better[0] > left:
                beyond = wanted, better[0] if better else cost
                break
            cost = better[0]
        chosen = wanted, cost, costs, actions, better, again
    guide = Guide("", goals=listed, notes=notes)
    if corrupt and have and not chosen:
        remake = (yield from fresh.solve(have, fresh.start))[2]
        guide.gamble = _gamble(item, remake, left)
    if later:
        notes.append("What only comes from a Bloodmark or an Alloy goes last. An item can be reforged only once: put the Bloodmark in the same reforge as any other mark.")
    if have == total:
        guide.headline, guide.kind, guide.done = "Stop: it is done", "better", True
        notes.insert(0, "It has every modifier you can get on it. If the values are low, a Divine Orb rerolls them.")
        return guide
    if not chosen:
        wanted, cost = beyond
        price = f"about {amount(cost)}" if cost < 1e9 else "more than it can ever be worth"
        if budget and left <= 0:
            guide.headline, why = "Stop: the budget is spent", f"You have used about {amount(spent)} of {budget:,} ex. One more modifier would take {price}."
        else:
            guide.headline = "Stop here" if have else "Do not craft it with this budget"
            why = f"Getting {'one more' if have else 'the first'} modifier would take {price} on average" + (f", and you have {amount(left)} left." if budget else ".")
        guide.kind = "mixed" if have else "worse"
        notes.insert(0, why)
        notes.insert(1, f"It has {have} of {total}. Use “Compare with plan” to see if it is worth wearing as it is." if have else "Look for one on trade instead.")
        return guide

    wanted, guide.left, costs, actions, better, again = chosen
    if not better or not better[2]:
        better = (yield from improve(wanted, costs, again, True)) or better
        guide.left = better[0] if better else guide.left
    action = better[1] if better else actions[state]
    guide.headline = f"Go for {wanted} of {total} modifiers"
    guide.kind = "better" if wanted == total else "mixed"
    notes.insert(0, f"About {amount(guide.left)} more on average" + (f", with {amount(left)} left. With bad luck it can be much more." if budget else ". With bad luck it can be much more."))
    if beyond:
        notes.insert(1, f"One more would take about {amount(beyond[1])}, over your budget." if beyond[1] < 1e9 else "One more is not realistic.")
    if action is None:
        guide.headline, guide.kind = "Give up on this one and start over", "worse"
        notes.insert(1, f"With what it has now, another {base} gets there for less.")
        guide.step, guide.materials = (f"Get another Normal {base}, item level {level} or higher", (), craft.cost(_BASE)), (_BASE,)
        guide.path = _path(fresh, fresh.start, costs, actions, wanted) if not locked else []
        return guide
    guide.step, guide.materials = (action.title, action.materials, action.cost), action.materials

    if better and better[2]:
        fractured = {}
        for chance, good, text, following in better[2]:
            row = fractured.setdefault(good, [0.0, [], {}])
            row[0] += chance
            row[1] += [text] if text else []
            title = following.title if following else "Start over with another base"
            row[2][title] = row[2].get(title, 0) + chance
        for good, (chance, texts, nexts) in sorted(fractured.items(), reverse=True):
            guide.outcomes.append((f"It locks one you want: {' or '.join(texts)}" if good else "It locks one you do not want", "always" if chance > 0.999 else percent(chance),
                                   max(nexts, key=nexts.get), "better" if good else "worse"))
        return guide
    if action.forged:
        success = sum(action.forged[wanted:])
        guide.outcomes = [(f"It ends with {wanted} or more of the {total}", percent(success), "Stop, or copy it to see if more is worth it", "better"),
                          (_OUTCOMES["stuck"], percent(1 - success), "Copy it: it may still have open places. If not, start over", "worse")]
        return guide

    def then(new):
        if craft.hits(new) >= wanted:
            return "Stop, or copy it to see if more is worth it"
        following = actions.get(new)
        return following.title if following else "Start over with another base"

    groups = {}
    for chance, new in action.outcomes:
        kind, style, texts = _describe(craft, state, new)
        group = groups.setdefault(kind, [0.0, {}, style, []])
        group[0] += chance
        group[1][then(new)] = group[1].get(then(new), 0) + chance
        group[3] += [t for t in texts if t not in group[3]]
    for kind, (chance, nexts, style, texts) in sorted(groups.items(), key=lambda g: list(_OUTCOMES).index(g[0])):
        guide.outcomes.append((_OUTCOMES[kind] + (f": {_any(texts)}" if texts else ""), "always" if chance > 0.999 else percent(chance), max(nexts, key=nexts.get), style))
    guide.path = _path(craft, state, costs, {**actions, state: action}, wanted)
    return guide


def _path(craft, state, costs, actions, wanted):
    """[(paso, detalle, materiales)] desde ese estado si va saliendo bien."""
    path = []
    for _ in range(_PATH):
        if state not in costs:
            break
        action = actions[state]
        if not action:
            break
        if action.forged:
            path.append((action.title, f"To end with {wanted} · {percent(sum(action.forged[wanted:]))}", action.materials))
            break
        # Lo que menos deja por gastar es lo que se espera conseguir; lo que lo iguala también vale.
        good = [(chance, new) for chance, new in action.outcomes if costs.get(new, 0) < costs[state] - 1e-9]
        if not good:
            break
        kept = [(c, new, *_describe(craft, state, new)) for c, new in good]
        gains = [k for k in kept if k[2] == "gained"] or kept
        names = list(dict.fromkeys(text for k in gains if k[2] == "gained" for text in k[4]))
        chance = sum(k[0] for k in gains)
        detail = f"For {_any(names)}" if names else "To make room" if gains[0][2] == "cleared" else "Any modifier will do"
        path.append((action.title, f"{detail} · {'always' if chance > 0.999 else percent(chance)}", action.materials))
        state = max(gains, key=lambda k: k[0])[1]
    return path


def _marks(item):
    return _count((re.sub("Fractured |Crafted |Desecrated ", "", m.kind), m.name, tuple(map(template, m.lines))) for m in item.modifiers if is_explicit(m))


def used_between(before, after, advised=()):
    """Lo que se ha gastado para pasar de un objeto copiado al siguiente, o None si no parece el mismo.

    Los modificadores no dicen si el orbe era Greater ni si había un presagio: si encaja con lo aconsejado, se supone que fue eso.
    """
    if (before.item_class, base_name(before), before.level) != (after.item_class, base_name(after), after.level):
        return None
    ranks = {"Normal": 0, "Magic": 1, "Rare": 2}
    if before.rarity not in ranks or after.rarity not in ranks:
        return None
    if "Corrupted" in after.flags and "Corrupted" not in before.flags:
        return ("Vaal Orb",) if (before.rarity, before.name) == (after.rarity, after.name) else None
    old, new = _marks(before), _marks(after)
    kept = sum(min(count, new.get(mark, 0)) for mark, count in old.items())
    gone, come = sum(old.values()) - kept, sum(new.values()) - kept
    had = [m.kind for m in before.modifiers]
    kinds = {m.kind for m in after.modifiers if [n.kind for n in after.modifiers].count(m.kind) > had.count(m.kind)}
    frozen = sum("Fractured" in m.kind for m in after.modifiers) - sum("Fractured" in m.kind for m in before.modifiers)
    if frozen > 0 and before.rarity == after.rarity == "Rare" and before.name == after.name and gone == come:
        return (_materials(after.item_class, after.level and after.level >= _FORGE_LEVEL)[0],) * frozen if gone else ("Fracturing Orb",)
    if before.rarity == after.rarity:
        if before.rarity == "Rare" and before.name != after.name or gone and not kept and sum(old.values()) > 1:
            return None
        if not gone and not come:
            changed = [m.lines for m in before.modifiers] != [m.lines for m in after.modifiers]
            return ("Divine Orb",) if changed else ()
        if before.rarity == "Magic":
            if gone and come:
                return None
            used = ["Orb of Augmentation"] * come + ["Orb of Annulment"] * gone
        else:
            special = [k for k in kinds if "Desecrated" in k or "Crafted" in k]
            if special and come and len(advised) > 1 and not any("Orb" in name for name in advised):
                return advised
            used = ["Chaos Orb"] * min(gone, come) + ["Orb of Annulment"] * (gone - come) + ["Exalted Orb"] * (come - gone)
    elif ranks[after.rarity] < ranks[before.rarity] or gone:
        return None
    else:
        used, count = [], sum(new.values())
        if before.rarity == "Normal":
            used = ["Orb of Transmutation"] + ["Orb of Augmentation"] * (count > 1)
            kept = min(count, 2)
        if after.rarity == "Rare":
            essence = next((name for name in advised if "Essence" in name), "")
            used += [essence if essence and any("Crafted" in k for k in kinds) else "Regal Orb"] + ["Exalted Orb"] * max(0, count - kept - 1)
    if advised and used and re.sub("^(Greater|Perfect) ", "", advised[0]) == used[0]:
        return (*advised, *used[1:])
    return tuple(used)


@dataclass
class Session:
    """Lo que se lleva hecho de una pieza, mientras la app siga abierta. Solo guarda el último objeto copiado."""
    item: object
    aim: str = ""  # Aim.key
    used: list = field(default_factory=list)
    advised: tuple = ()  # los materiales del último paso aconsejado
    done: bool = False

    def follow(self, item):
        """Continúa con el objeto recién copiado, si es el mismo después de usar algo u otra base igual para volver a empezar. Devuelve si lo es."""
        used = used_between(self.item, item, self.advised)
        if used is None:
            again = not self.done and item.rarity == "Normal" and (item.item_class, base_name(item)) == (self.item.item_class, base_name(self.item))
            if not again:
                return False
            used = (_BASE,)
        self.used += used
        self.item = item
        if used:
            self.advised = ()
        return True

    def history(self):
        """[(material, cuántos)] de lo gastado."""
        return [("another base" if name == _BASE else name, count) for name, count in sorted(_count(self.used).items(), key=lambda pair: -pair[1])]
