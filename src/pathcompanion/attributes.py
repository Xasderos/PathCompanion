"""Comprueba que el personaje pueda llevar siempre su equipo: atributos que tiene y que le exigen en cada estado del plan.

Sigue las reglas de Path of Building. Lo que no se interpreta (condiciones, joyas con radio) no se cuenta a favor.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.equipment import ONE_HAND, TWO_HAND
from pathcompanion.item import plain_line
from pathcompanion.passives import connected, find_gear, find_gem, load_tree

ATTRIBUTES = ("Strength", "Dexterity", "Intelligence")
WEAPONS = {1: ("Weapon 1", "Weapon 2"), 2: ("Weapon 1 Swap", "Weapon 2 Swap"), 3: ("Weapon 1 Set 3", "Weapon 2 Set 3")}
_ALL_WEAPONS = {slot for slots in WEAPONS.values() for slot in slots}
_CASTER = {"Wands", "Staves", "Sceptres"}
BIG = {"Two Hand Axes", "Two Hand Maces", "Two Hand Swords"}
_BIG_IN_ONE_HAND = "You can wield Two-Handed Axes, Maces and Swords in one hand"
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_parsed = {}


@dataclass
class Effect:
    """Lo que un conjunto de líneas cambia en los atributos y en lo que se exige."""
    flat: list[float] = field(default_factory=lambda: [0, 0, 0])
    increased: list[float] = field(default_factory=lambda: [0, 0, 0])
    more: float = 1
    needs: dict[str, float] = field(default_factory=dict)  # "all", "weapon" y "gem": % de más en lo exigido
    triple: bool = False
    grip: bool = False  # permite llevar un arma a dos manos en cada mano
    gloves: bool = False  # los guantes no exigen nada

    def add(self, other):
        # Sin bucles: se llama decenas de miles de veces por plan.
        (a, b, c), (d, e, f) = self.flat, other.flat
        self.flat = [a + d, b + e, c + f]
        (a, b, c), (d, e, f) = self.increased, other.increased
        self.increased = [a + d, b + e, c + f]
        self.more *= other.more
        for key, value in other.needs.items():
            self.needs[key] = self.needs.get(key, 0) + value
        self.triple |= other.triple
        self.grip |= other.grip
        self.gloves |= other.gloves


_NOTHING = Effect()


def _line(text):
    """Effect de una línea, o None si no toca los atributos."""
    if text not in _parsed:
        _parsed[text] = _parse(_RANGE.sub(lambda m: m[1], plain_line(text)))  # del rango, lo peor
    return _parsed[text]


def _parse(line):
    found = Effect()
    if match := re.fullmatch(r"([+-]\d+(?:\.\d+)?) to (all Attributes|(?:Strength|Dexterity|Intelligence)(?: and (?:Strength|Dexterity|Intelligence))*)", line):
        found.flat = [float(match[1]) * (match[2] == "all Attributes" or a in match[2]) for a in ATTRIBUTES]
    elif match := re.fullmatch(r"(\d+)% (increased|reduced|less|more) (Attributes|Strength|Dexterity|Intelligence)", line):
        value = int(match[1]) * (1 if match[2] in ("increased", "more") else -1)
        if match[2] in ("less", "more"):
            found.more = 1 + value / 100
        else:
            found.increased = [value * (match[3] in ("Attributes", a)) for a in ATTRIBUTES]
    elif match := re.fullmatch(r"(Equipment and Skill Gems|Martial Weapons) have (\d+)% (reduced|increased) Attribute Requirements", line):
        found.needs = {"all" if match[1].startswith("Equipment") else "weapon": int(match[2]) * (1 if match[3] == "increased" else -1)}
    elif line == "Triple Attribute requirements of Martial Weapons":
        found.triple = True
    elif line == _BIG_IN_ONE_HAND:
        found.grip = True
    elif line == "Ignore Attribute Requirements to equip Gloves":
        found.gloves = True
    elif match := re.fullmatch(r"Allocates (.+)", line):  # la unción de un amuleto
        same = [node for node in load_tree().nodes.values() if node.name == match[1] and "n" in node.flags]
        return effect_of(same[0].stats.split("; ")) if len(same) == 1 else None
    else:
        return None
    return found


def effect_of(lines):
    total = Effect()
    for line in lines:
        if found := _line(line):
            total.add(found)
    return total


@dataclass
class Worn:
    """Una pieza, puesta o por conseguir, vista solo por sus atributos."""
    name: str
    item_class: str
    effect: Effect
    needs: tuple[int, ...]  # ya con los modificadores propios


def wear(name, item_class, base, lines):
    gear = find_gear(base) if base else None
    needs = gear.needs if gear and gear.needs else (0, 0, 0)
    change = 0
    for line in map(plain_line, lines):
        if match := re.fullmatch(r"(\d+)% (reduced|increased) Attribute Requirements", _RANGE.sub(lambda m: m[1], line)):
            change += int(match[1]) * (1 if match[2] == "increased" else -1)
        elif line.lower() == "has no attribute requirements":
            change = -1000
    return Worn(name, item_class, effect_of(lines), tuple(max(0, int(n * (100 + change) / 100)) for n in needs))


def put(worn, slot, piece):
    """El equipo con esa pieza puesta y sin la de la otra mano, si no pueden ir juntas. De dos armas a dos manos se ocupa «grip»."""
    worn = worn | {slot: piece}
    for main, other in WEAPONS.values():
        if slot in (main, other) and main in worn and other in worn and worn[main].item_class in TWO_HAND - BIG \
                and worn[other].item_class not in ("Quivers", ""):
            del worn[other if slot == main else main]
    return worn


@dataclass
class Coming:
    """Una pieza de la build que todavía no se lleva."""
    key: str  # la del paso del plan
    slot: str
    piece: Worn
    first: int  # estado del árbol desde el que se puede llevar
    soon: bool  # ya se podría llevar a su nivel
    level: int = 0  # desde el que se puede llevar


def gem_needs(gem, level):
    """Lo que exige una gema de habilidad al nivel dado."""
    if not gem or not gem.levels or not level:
        return (0, 0, 0)
    needed = gem.levels[min(level, len(gem.levels)) - 1]

    def need(weight):
        value = int((5 + (needed - 3) * 1.7) * (weight / 100) ** 0.9 + 0.5) + 4 if weight else 0
        return value if value >= 8 else 0

    return tuple(map(need, gem.weights))


def support_needs(gems):
    """Lo que exigen entre todas las gemas de asistencia: 5 de su atributo cada una."""
    gems = list(gems)
    return tuple(5 * sum(bool(g.weights[i]) for g in gems) for i in range(3))


def usable_level(gem, level, cap=20):
    """El nivel más alto de una gema de habilidad que admite el nivel del personaje, sin pasar de «cap»; 0 si aún no puede usarla."""
    return max((n for n, needed in enumerate(gem.levels[:cap], 1) if needed <= level), default=0) if gem else 0


@dataclass
class State:
    level: int
    passives: dict[int, int]
    ascendancy: frozenset


@dataclass
class GemStep:
    """Lo que exige un paso de gemas del plan."""
    key: str
    first: int  # estado del árbol en el que se hace
    moment: int  # 0, al nivel actual; después, uno por nivel
    skill: tuple[int, ...]  # la habilidad, si aún no se tiene
    parts: dict[str, tuple]  # clave de cada gema engarzada -> (lo que exige si es una habilidad, lo que suma si es de asistencia)


class Outfit:
    """El personaje a lo largo del plan. Lo que ya no cumple al empezar no se le exige: puede faltar algo por interpretar."""

    def __init__(self, class_name, ascendancy, states, choices, worn, skills, options=None, swaps=None):
        """«swaps»: {pasiva que ya tiene: el atributo por el que lo va a cambiar antes que nada}."""
        self._tree = load_tree()
        self._owners = ascendancy, class_name
        self._base = self._tree.attributes.get(class_name, (0, 0, 0))
        self._options = options or {}  # pasiva que ofrece varias opciones -> la elegida
        self.states = states
        self.choices = dict(choices)  # pasiva -> atributo
        self.worn = dict(worn)
        self._first = dict(worn)
        self._gems = [gem_needs(find_gem(s.gem), s.level) for s in skills]
        self._supports = support_needs(gem for s in skills for g in s.supports if (gem := find_gem(g)))
        self.coming = []  # [Coming]
        self.passing = []  # [Coming] provisionales: nada cuenta con ellas. Las de una misma clave son alternativas
        self.gem_steps = []  # [GemStep] en el orden del plan
        self.gem_help = []  # [(clave del paso, primer momento, último, atributo, cantidad)] que se busca fuera para las gemas
        self.pieces = []  # [(estado, nivel, Coming)] con las que cuenta el plan, en el orden en que se ponen
        self.moments = []  # [(estado, nivel, [(habilidad, lo que exige, claves)], [(lo que suma una de asistencia, claves)])]; el primero, sin gemas nuevas
        self._asked = {}  # lo ya calculado por «margins_without»
        self.bonus = []  # [(estado, atributo, cantidad)] que se consigue fuera del árbol
        self._cache, self._effects, self._nodes, self._gem_needs = {}, {}, {}, {}
        self._slack, self._baseline = {}, {}
        self._slack = {(number, i): lack for number in WEAPONS for i, lack in enumerate(self._lack(0, number, self.worn))}
        self._loose_grip = {number for number in WEAPONS if not self._grips(0, number, self.worn)}
        self._swapped = {n: choices[n] for n in swaps or () if n in choices}  # el atributo que tienen antes de cambiarlo
        if swaps:
            # Un cambio puede arreglar algo que ya faltaba, pero nunca se perdona lo que quite.
            before, self._slack, self._effects = self._slack, {}, {}
            self.choices |= swaps
            self._slack = {(number, i): min(before[number, i], lack) for number in WEAPONS for i, lack in enumerate(self._lack(0, number, self.worn))}

    def _passives(self, index, number):
        """(efecto de las pasivas, las que dan un atributo a elegir)"""
        key = index, number
        if key not in self._cache:
            state, total, open_nodes = self.states[index], Effect(), []
            for node, weapon_set in (*state.passives.items(), *((n, 0) for n in state.ascendancy)):
                if weapon_set in (0, number):
                    if "a" in self._tree.nodes[node].flags:
                        open_nodes.append(node)
                    if (effect := self._node(node)) is not _NOTHING:
                        total.add(effect)
            self._cache[key] = total, open_nodes
        return self._cache[key]

    def _node(self, node):
        """Effect de una pasiva, solo para leerlo; _NOTHING si no toca los atributos, como casi todas."""
        if node not in self._nodes:
            lines = self._tree.text(node, self._options.get(node), *self._owners)[1].split("; ")
            self._nodes[node] = effect_of(lines) if any(map(_line, lines)) else _NOTHING
        return self._nodes[node]

    def _tree_effect(self, index, number):
        """(lo que da el árbol, con los atributos elegidos y lo conseguido fuera de él; eso mismo como texto; pasivas de atributo sin elegir)"""
        version = len(self.choices), len(self.bonus)
        found = self._effects.get((index, number))
        if not found or found[0] != version:
            passives, open_nodes = self._passives(index, number)
            total = Effect()
            total.add(passives)
            for node in open_nodes:
                if node in self.choices:
                    total.flat[ATTRIBUTES.index(self.choices[node])] += 5
            for start, attribute, amount in self.bonus:
                if start <= index:
                    total.flat[ATTRIBUTES.index(attribute)] += amount
            found = self._effects[index, number] = version, total, repr(total), sum(n not in self.choices for n in open_nodes)
        return found[1:]

    def _total(self, index, number, worn):
        total = Effect()
        total.add(self._tree_effect(index, number)[0])
        for slot, piece in worn.items():
            if slot not in _ALL_WEAPONS or slot in WEAPONS[number]:
                total.add(piece.effect)
        return total

    def has(self, index, number, worn=None):
        return self._having(self._total(index, number, self.worn if worn is None else worn))

    def _having(self, total):
        return tuple(int((b + f) * (1 + i / 100) * total.more + 0.5) for b, f, i in zip(self._base, total.flat, total.increased))

    def needs(self, index, number, worn=None):
        """[(qué lo exige, los tres atributos)]"""
        worn = self.worn if worn is None else worn
        return self._needing(self._total(index, number, worn), number, worn)

    def _needing(self, total, number, worn):
        general = 1 + total.needs.get("all", 0) / 100
        if general not in self._gem_needs:
            self._gem_needs[general] = [("skill gems", tuple(int(n * general) for n in gem)) for gem in dict.fromkeys(self._gems)] + [("support gems", self._supports)]
        found = [*self._gem_needs[general]]
        for slot, piece in worn.items():
            if slot in _ALL_WEAPONS and slot not in WEAPONS[number] or slot == "Gloves" and total.gloves:
                continue
            factor = general
            if piece.item_class in (ONE_HAND | TWO_HAND) - _CASTER:
                factor = (1 + (total.needs.get("all", 0) + total.needs.get("weapon", 0)) / 100) * (3 if total.triple else 1)
            found.append((f"{slot} ({piece.name})", tuple(int(n * factor + 1e-6) for n in piece.needs)))
        return found

    def _used(self, number):
        return number < 3 or any(slot in self.worn for slot in WEAPONS[3])

    def _lack(self, index, number, worn, known=None):
        """«known» guarda lo que solo depende del equipo, para mirar muchos estados del árbol con las mismas piezas."""
        known = {} if known is None else known
        if number not in known:
            known[number] = Effect()
            for slot, piece in worn.items():
                if (slot not in _ALL_WEAPONS or slot in WEAPONS[number]) and piece.effect != _NOTHING:
                    known[number].add(piece.effect)
        tree, gear = self._tree_effect(index, number)[0], known[number]
        total = Effect(tree.flat, tree.increased, tree.more, dict(tree.needs), tree.triple, tree.grip, tree.gloves)
        total.add(gear)
        have = self._having(total)
        rules = number, total.needs.get("all", 0), total.needs.get("weapon", 0), total.triple, total.gloves
        if rules not in known:
            known[rules] = [max(column) for column in zip(*(n for _, n in self._needing(total, number, worn)))]
        return [max(0, most - have[i] - self._slack.get((number, i), 0)) for i, most in enumerate(known[rules])]

    def _grips(self, index, number, worn):
        both = [worn.get(slot) for slot in WEAPONS[number]]
        # Con un arma a dos manos no cabe nada en la otra mano, salvo que la pasiva lo permita.
        return not all(both) or not any(w.item_class in BIG for w in both) or self._total(index, number, worn).grip

    def _numbers(self, index):
        third = any("w" in self._tree.nodes[n].flags for n in self.states[index].ascendancy)
        return [n for n in WEAPONS if self._used(n) and (n < 3 or third)]

    def lack(self, worn=None, first=0, last=None, spare=False):
        """{atributo: lo que falta en el peor momento} entre dos estados. "grip" si no podría empuñar sus dos armas.

        «spare»: descuenta lo que pueden dar las pasivas de atributo que aún no tienen uno elegido.
        """
        worn = self.worn if worn is None else worn
        worst, seen, known = {}, set(), {}
        for index in range(first, len(self.states) if last is None else last + 1):
            for number in self._numbers(index):
                _, text, unchosen = self._tree_effect(index, number)
                free = unchosen if spare else 0
                key = number, free, text
                if key in seen:  # el árbol ha cambiado, pero no en lo que importa aquí
                    continue
                seen.add(key)
                for attribute, amount in zip(ATTRIBUTES, self._lack(index, number, worn, known)):
                    used = min(free, -(-amount // 5))
                    free, amount = free - used, max(0, amount - 5 * used)
                    if amount > worst.get(attribute, 0):
                        worst[attribute] = amount
                if number not in self._loose_grip and not self._grips(index, number, worn):
                    worst["grip"] = 1
        return worst

    def shortage(self, index=0):
        """({atributo: lo que ya falta al empezar}, [piezas y gemas que lo exigen]). Descuenta las pasivas de atributo sin uno conocido.

        «index» es el estado del árbol en el que se mira, si el plan lo cambia antes de lo demás.
        """
        slack, self._slack = self._slack, {}
        lacking = {a: n for a, n in self.lack(self._first, index, index, True).items() if a != "grip"}
        names = self.unmet(self._first, index) if lacking else []
        self._slack = slack
        return lacking, names

    def unmet(self, worn, index=0):
        """Las piezas y gemas que no se podrían usar en un estado."""
        found = {}
        for number in self._numbers(index):
            have = [h + self._slack.get((number, i), 0) for i, h in enumerate(self.has(index, number, worn))]
            found |= {name: None for name, needs in self.needs(index, number, worn) if any(n > h for n, h in zip(needs, have))}
        return list(found)

    def gem_lack(self, index, worn, skills, supports, spare=False):
        """{atributo: lo que falta para esas gemas} en un estado, sin repetir lo que ya falta para las piezas.

        «skills» son los atributos que exige cada gema de habilidad; «supports», los que suman todas las de asistencia.
        «spare»: como en «lack».
        """
        worst, most = {}, [max(column) for column in zip((0, 0, 0), *skills)]
        for number in self._numbers(index):
            total = self._total(index, number, worn)
            general, have = 1 + total.needs.get("all", 0) / 100, self._having(total)
            gear = [max(column) for column in zip(*(n for _, n in self._needing(total, number, worn)))]
            free = self._tree_effect(index, number)[2] if spare else 0
            for i, attribute in enumerate(ATTRIBUTES):
                needed = max(supports[i], int(most[i] * general))
                amount = needed - max(have[i] + self._slack.get((number, i), 0), gear[i])
                if amount > 0 and free:
                    used = min(free, -(-amount // 5))
                    free, amount = free - used, amount - 5 * used
                if amount > worst.get(attribute, 0):
                    worst[attribute] = amount
        return worst

    def margin(self, index, worn, skills, supports):
        """[(lo que sobra de cada atributo o, en negativo, lo que falta; quién exige más)] en un estado, sin perdonar nada.

        «skills» es [(nombre, los tres atributos)] y «supports», lo que suman todas las gemas de asistencia.
        """
        worst = [(float("inf"), "")] * 3
        for number in self._numbers(index):
            total = self._total(index, number, worn)
            general, have = 1 + total.needs.get("all", 0) / 100, self._having(total)
            asked = [*self._needing(total, number, worn), *((name, tuple(int(n * general) for n in needs)) for name, needs in skills),
                     ("your support gems", supports)]
            for i in range(3):
                name, needs = max(asked, key=lambda a: a[1][i])
                worst[i] = min(worst[i], (have[i] - needs[i], name))
        return worst

    def choose_for_gems(self, index, worn, skills, supports):
        """Como «choose», para esas gemas. Devuelve las pasivas elegidas."""
        chosen = []
        for number in self._numbers(index):
            for attribute in ATTRIBUTES:
                while attribute in self.gem_lack(index, worn, skills, supports):
                    free = next((n for n in self._passives(index, number)[1] if n not in self.choices), None)
                    if free is None:
                        break
                    self.choices[free] = attribute
                    chosen.append(free)
        return chosen

    def queue(self, held):
        """Las piezas por venir, en el orden en que se cuenta con ellas.

        «held» es el hueco que se está probando: si su pieza de la build ya se podría llevar, cuenta la última de ellas, porque
        no se sabe cuándo se conseguirá.
        """
        return sorted(self.coming, key=lambda c: (not c.soon, c.soon and c.slot == held, c.first))

    def _ahead(self, worn, held):
        """[(pieza por venir, lo que falta desde que se pone hasta la siguiente)] al ir poniéndose las de la build."""
        queue = self.queue(held)
        found, first = [], 0
        for position, coming in enumerate(queue):
            first = max(first, coming.first)
            following = queue[position + 1].first if position + 1 < len(queue) else len(self.states) - 1
            worn = put(worn, coming.slot, coming.piece)
            found.append((coming, self.lack(worn, first, max(first, following), True)))
        return found

    def ahead(self, trial, slot):
        """Lo que cambia para las piezas por venir si se lleva «trial», que difiere de lo actual en un hueco.

        ([(pieza, {atributo: cuánto más faltaría})], [(pieza, {atributo: cuánto menos})])
        """
        worse, better = [], []
        if self.coming:
            # Se prueban muchas piezas seguidas contra el mismo equipo: lo actual solo se calcula cuando cambia.
            source = dict(self.worn), list(self.coming), len(self.choices), len(self.bonus)
            if slot not in self._baseline or self._baseline[slot][0] != source:
                self._baseline[slot] = source, self._ahead(self.worn, slot)
            for (coming, before), (_, after) in zip(self._baseline[slot][1], self._ahead(trial, slot)):
                change = {a: after.get(a, 0) - before.get(a, 0) for a in before | after}
                if more := {a: n for a, n in change.items() if n > 0}:
                    worse.append((coming, more))
                if less := {a: -n for a, n in change.items() if n < 0}:
                    better.append((coming, less))
        return worse, better

    def _less(self, nodes, unchanged):
        """(el mismo personaje sin esas pasivas ni las que quedan sin conexión, y sin cambiar el atributo de «unchanged»; [las que quedan sin conexión] por estado)"""
        other, start = Outfit.__new__(Outfit), self._tree.starts.get(self._owners[1])
        vars(other).update(vars(self))  # comparte lo que no depende del árbol
        other.choices = self.choices | {n: self._swapped[n] for n in unchanged if n in self._swapped}
        nodes = nodes - self.states[0].passives.keys() - self.states[0].ascendancy
        other._cache, other._effects, other.states, lost = {}, {}, [], []
        for state in self.states:
            left = {n: s for n, s in state.passives.items() if n not in nodes}
            gone = set()
            if start is not None and len(left) < len(state.passives):
                gone = set(connected(self._tree, start, state.passives)) - nodes - set(connected(self._tree, start, left))
            lost.append(gone)
            other.states.append(State(state.level, {n: s for n, s in left.items() if n not in gone}, state.ascendancy - nodes))
        return other, lost

    def margins_without(self, nodes, keys, unchanged):
        """[(nivel, [lo que sobra de cada atributo o, en negativo, lo que falta], {atributo: lo que falta solo por las gemas})] en cada momento del plan
        sin esas pasivas, piezas, gemas ni cambios."""
        case = frozenset(nodes), frozenset(keys), frozenset(unchanged)
        if case not in self._asked:
            other, found = self._less(set(nodes), unchanged)[0], []
            for index, level, skills, supports in self.moments:
                worn = self.worn
                for first, start, coming in self.pieces:
                    if first <= index and start <= level and coming.key not in keys:
                        worn = put(worn, coming.slot, coming.piece)
                asked = [(name, needs) for name, needs, where in skills if not keys & where]
                total = tuple(map(sum, zip((0, 0, 0), *(n for n, where in supports if not keys & where))))
                found.append((level, [left for left, _ in other.margin(index, worn, asked, total)], other.gem_lack(index, worn, [n for _, n in asked], total)))
            self._asked[case] = found
        return self._asked[case]

    def without(self, nodes, keys, unchanged=()):
        """Lo que no se puede hacer aún si se dejan para más adelante esas pasivas y las piezas y gemas del plan con esas claves,
        y si en las de «unchanged» no se cambia el atributo.

        ({clave de cada paso cuya pieza o gemas no se podrían usar}, primer estado del árbol en el que faltaría algo para el equipo o None,
        [{pasivas que quedan sin conexión} en cada estado])
        """
        other, lost = self._less(nodes, unchanged)

        def more(after, before):
            return any(n > before.get(a, 0) for a, n in after.items())

        # «at» es el estado al que se llega: el árbol se queda en el último con el que se puede llevar todo.
        usable, useless = set(), set()
        blocked, stop, at, full, worn = set(), None, 0, self.worn, self.worn
        gems, fewer = self._supports, self._supports  # lo que suman las de asistencia con todo el plan y sin lo que se deja

        def add(gem, held, total):
            """(lo que exigen las habilidades de ese paso, lo que suman con él las de asistencia)"""
            parts = [found for part, found in gem.parts.items() if part not in held]
            skills = [gem.skill] * (not gem.parts or bool(parts)) + [skill for skill, _ in parts]
            return skills, tuple(map(sum, zip(total, *(s for _, s in parts))))

        def short(outfit, index, worn, gem, skills, supports, held):
            lacking = outfit.gem_lack(index, worn, skills, supports, True)
            for key, first, last, attribute, amount in self.gem_help:
                if key not in held and first <= gem.moment <= last and attribute in lacking:
                    lacking[attribute] -= amount
            return {a: n for a, n in lacking.items() if n > 0}

        for index in range(len(self.states)):
            if stop is None and index:
                lacking = other.lack(worn, index, index, True)
                if more(lacking, self.lack(full, index, index, True)) and more(lacking, other.lack(worn, at, at, True)):
                    stop = index
                else:
                    at = index
            for coming in (c for c in self.coming if c.first == index):
                full = put(full, coming.slot, coming.piece)
                if coming.key in keys:
                    continue
                trial = put(worn, coming.slot, coming.piece)
                lacking = other.lack(trial, at, at, True)
                if more(lacking, self.lack(full, index, index, True)) and more(lacking, other.lack(worn, at, at, True)):
                    blocked.add(coming.key)
                else:
                    worn = trial
            fine, bad = set(), set()
            for piece in (c for c in self.passing if c.first == index and c.key not in keys):
                lacking = other.lack(put(worn, piece.slot, piece.piece), at, at, True)
                worse = more(lacking, self.lack(put(full, piece.slot, piece.piece), index, index, True)) and more(lacking, other.lack(worn, at, at, True))
                (bad if worse else fine).add(piece.key)
            usable |= fine
            useless |= bad
            for gem in (g for g in self.gem_steps if g.first == index):
                skills, gems = add(gem, (), gems)
                left, total = add(gem, keys, fewer)
                if gem.key in keys or not left:
                    continue
                lacking = short(other, at, worn, gem, left, total, keys)
                if more(lacking, short(self, index, full, gem, skills, gems, ())) and more(lacking, short(other, at, worn, gem, [], fewer, keys)):
                    blocked.add(gem.key)
                else:
                    fewer = total
        blocked |= useless - usable  # de varias alternativas basta con que valga una
        return blocked, stop, lost

    def harm(self, slot, piece):
        """{atributo: lo que tendría que dar además esa pieza} para poder llevar todo, también las piezas por venir."""
        trial = put(self.worn, slot, piece)
        found = self.lack(trial)
        for _, more in self.ahead(trial, slot)[0]:
            for attribute, amount in more.items():
                found[attribute] = max(amount, found.get(attribute, 0))
        return found

    def settle(self, fixed):
        """Elige los atributos de las pasivas nuevas según hagan falta. Devuelve el primer problema que quede: (estado, conjunto, atributo, cantidad)."""
        for index in range(len(self.states)):
            for number in self._numbers(index):
                if number not in self._loose_grip and not self._grips(index, number, self.worn):
                    return index, number, "grip", 1
                for i, attribute in enumerate(ATTRIBUTES):
                    while amount := self._lack(index, number, self.worn)[i]:
                        free = next((n for n in self._passives(index, number)[1] if n not in fixed and n not in self.choices), None)
                        if free is None:
                            return index, number, attribute, amount
                        self.choices[free] = attribute
        return None

    def choose(self, worn, first, last=None):
        """Como «settle», para piezas que todavía no se llevan: usa las pasivas sin elegir que haya entre dos estados."""
        for index in range(first, len(self.states) if last is None else last + 1):
            for number in self._numbers(index):
                for i, attribute in enumerate(ATTRIBUTES):
                    while self._lack(index, number, worn)[i]:
                        free = next((n for n in self._passives(index, number)[1] if n not in self.choices), None)
                        if free is None:
                            break
                        self.choices[free] = attribute

    def ignore_grip(self, number):
        self._loose_grip.add(number)

    def safe(self, passives, level):
        """Si con ese árbol, que solo dura unos niveles, se puede llevar el equipo del principio y el del final del plan."""
        near = next(s for s in reversed(self.states) if s.level <= level)
        self.states.append(State(level, passives, near.ascendancy))
        index = len(self.states) - 1
        fine = not any(self.lack(worn, index, index) for worn in (self._first, self.worn))
        self.states.pop()
        for number in WEAPONS:
            self._cache.pop((index, number), None)
            self._effects.pop((index, number), None)
        return fine

    def gives(self, node, attribute):
        """Cuánto aporta una pasiva a un atributo, contando lo que rebaja de lo exigido como un aporte pequeño."""
        found, i = self._node(node), ATTRIBUTES.index(attribute)
        if "a" in self._tree.nodes[node].flags:
            return 5 if self.choices.get(node, attribute) == attribute else 0
        return max(0, found.flat[i]) + max(0, found.increased[i]) + (5 if any(n < 0 for n in found.needs.values()) else 0)

    def grips(self, node):
        return self._node(node).grip
