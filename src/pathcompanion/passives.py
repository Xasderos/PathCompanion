"""Datos del árbol de pasivas y de las gemas, y ruta para pasar de un árbol a otro. Origen en assets/tree-LICENSE.md."""
from dataclasses import dataclass, field

from pathcompanion.db import ROOT

MAX_LEVEL = 100
QUEST_POINTS = ((65, 24), (61, 20), (54, 16), (46, 12), (33, 8), (16, 4))  # puntos de misiones a cada nivel, según PoB
MAX_QUEST_POINTS = QUEST_POINTS[0][1]
_loaded = {}


@dataclass
class Node:
    id: str
    ascendancy: str
    flags: str  # n notable, k clave, j joya, a atributo, f gratuita, m maestría, s inicio, w da un conjunto de armas más
    name: str
    stats: str
    near: set[int]
    needs: list[int]  # pasivas que la desbloquean
    points: int  # puntos de pasivas que concede
    special: int  # puntos que pasan a poder especializarse por conjunto de armas
    ordered: tuple[int, ...] = ()  # «near» en orden, para que el resultado sea siempre el mismo

    @property
    def is_goal(self):
        return any(f in self.flags for f in "nkj")

    @property
    def worth(self):
        """Lo que vale como objetivo: un hueco de joya, la mitad que una notable o una clave; las pequeñas, nada."""
        return 1 if any(f in self.flags for f in "nk") else 0.5 if "j" in self.flags else 0


@dataclass
class Tree:
    nodes: dict[int, Node] = field(default_factory=dict)
    by_id: dict[str, int] = field(default_factory=dict)
    starts: dict[str, int] = field(default_factory=dict)  # clase o ascendencia -> pasiva inicial
    ascendancies: dict[str, tuple[str, str]] = field(default_factory=dict)  # identificador -> (nombre, clase)
    attributes: dict[str, tuple[int, ...]] = field(default_factory=dict)  # clase -> Strength, Dexterity e Intelligence iniciales
    respec: tuple[int, ...] = ()  # oro por devolver una pasiva a cada nivel, desde el 1
    ascendancy_factor: int = 1  # veces más que cuesta una de ascendencia
    variants: dict[tuple[int, str | int], tuple[str, str]] = field(default_factory=dict)  # (pasiva, clase u opción elegida) -> (nombre, efectos)

    def text(self, node, *owners):
        """(nombre, efectos) de una pasiva, que en algunas cambian según la opción elegida, la clase o la ascendencia."""
        found = next((self.variants[node, o] for o in owners if (node, o) in self.variants), None)
        return found or (self.nodes[node].name, self.nodes[node].stats)

    def find_ascendancy(self, text):
        """Identificador a partir de él mismo o del nombre, o "" si no se conoce."""
        key = text.strip().casefold()
        return next((i for i, (name, _) in self.ascendancies.items() if key and key in (i.casefold(), name.casefold())), "")


@dataclass
class Gem:
    name: str
    kind: str  # "s" asistencia, "l" asistencia de linaje, que no se graba con gemas sin tallar, "m" metagema
    level: int  # nivel del personaje para usarla
    family: str = ""  # las de asistencia que hacen lo mismo
    tier: int = 0  # el de la gema sin tallar con la que se graba; 0 si no se conoce
    id: str = ""  # identificador completo, si es el propio del juego
    weights: tuple[int, ...] = (0, 0, 0)  # cuánto pesa cada atributo en lo que exige
    levels: tuple[int, ...] = ()  # nivel de personaje que pide cada nivel de la gema


@dataclass
class Gear:
    level: int  # el que exige
    base: str  # vacío si es una base y no un único
    modifiers: list[str]
    needs: tuple[int, ...] = ()  # Strength, Dexterity e Intelligence que exige una base


def load_rows(name):
    with open(ROOT / "assets" / name, encoding="utf-8") as source:
        return [line.rstrip("\n").split("\t") for line in source]


def _integers(text):
    return tuple(int(n) for n in text.split(",") if n)


def load_tree():
    if "tree" not in _loaded:
        tree, variants = Tree(), []
        for kind, *row in load_rows("tree.tsv"):
            if kind == "N":
                key, name_id, ascendancy, flags, name, stats, near, needs, points, special = row
                node = Node(name_id, ascendancy, flags, name, stats, {int(n) for n in near.split(",") if n},
                            [int(n) for n in needs.split(",") if n], int(points), int(special))
                tree.nodes[int(key)] = node
                if name_id:
                    tree.by_id[name_id] = int(key)
                if ascendancy and "s" in flags:
                    tree.starts[ascendancy] = int(key)
            elif kind == "C":
                tree.starts[row[0]] = int(row[1])
                tree.attributes[row[0]] = tuple(map(int, row[2:]))
            elif kind == "A":
                tree.ascendancies[row[0]] = (row[1], row[2])
            elif kind == "R":
                tree.respec, tree.ascendancy_factor = tuple(int(n) for n in row[0].split(",")), int(row[1])
            else:
                variants.append(row)
        for base, owner, name_id, name, stats in variants:
            tree.variants[int(base), owner] = (name, stats)
            tree.by_id.setdefault(name_id, int(base))
        for node, choice, name, stats in load_rows("choices.tsv"):
            tree.variants[int(node), int(choice)] = (name, stats)
        for key, node in tree.nodes.items():
            for other in node.near:
                tree.nodes[other].near.add(key)
        for node in tree.nodes.values():
            node.ordered = tuple(sorted(node.near))
        _loaded["tree"] = tree
    return _loaded["tree"]


def find_gem(gem_id):
    """Datos de una gema por su identificador, o None. La carpeta no cuenta: el juego usa «Gem» y «Gems»."""
    if "gems" not in _loaded:
        _loaded["gems"] = {key: Gem(name, kind, int(level), family, int(tier), f"Metadata/Items/{folder}/{key}" if folder else "",
                                    _integers(weights), _integers(levels))
                           for key, name, kind, level, family, tier, weights, levels, folder in load_rows("gems.tsv")}
    return _loaded["gems"].get(gem_id.rsplit("/", 1)[-1])


def all_gems():
    find_gem("")
    return _loaded["gems"].values()


def simpler_supports(gem):
    """Gemas de asistencia de la misma familia que se graban con gemas sin tallar de un tier menor, de más fácil a más difícil."""
    if not gem.family or gem.kind not in ("s", "l"):
        return []
    top = gem.tier if gem.kind == "s" else 9
    found = {g.name: g for g in all_gems() if g.id and g.family == gem.family and g.kind == "s" and 0 < g.tier < top}
    return sorted(found.values(), key=lambda g: (g.tier, g.name))


def find_gear(name):
    """Datos de una base o de un objeto único, o None si no exige nivel o no se conoce."""
    if "gear" not in _loaded:
        _loaded["gear"] = {key.casefold(): Gear(int(level), base, list(filter(None, modifiers.split(" | "))), _integers(needs))
                           for key, level, base, modifiers, needs in load_rows("gear.tsv")}
    return _loaded["gear"].get(name.strip().casefold())


def gear_level(name):
    """Nivel que exige una base o un objeto único; 0 si no se conoce."""
    found = find_gear(name)
    return found.level if found else 0


def best_rune(element, level):
    """(nombre, resistencia que da en armadura) de la mejor runa de ese elemento a este nivel."""
    if "runes" not in _loaded:
        _loaded["runes"] = [(kind, int(needs), int(value), name) for kind, needs, value, name in load_rows("runes.tsv")]
    return max((value, name) for kind, needs, value, name in _loaded["runes"] if kind == element and needs <= level)[::-1]


def is_support(gem_id):
    gem = find_gem(gem_id)
    return gem.kind in ("s", "l") if gem else "/SupportGem" in gem_id


def points_at(level, quests=None):
    """Puntos de pasivas a un nivel. «quests» son los conseguidos en misiones; None, todos los que corresponden al nivel."""
    if quests is None:
        quests = next((points for start, points in QUEST_POINTS if level >= start), 0)
    return level - 1 + quests


@dataclass
class Budget:
    """Puntos disponibles. Cada conjunto de armas tiene su propio cupo.

    Con cada conjunto cuentan las pasivas comunes y las suyas: juntas no pueden pasar del total de puntos. Además, solo se pueden
    especializar los puntos de misiones y los que convierta la ascendencia. Lo gastado en un conjunto no resta a los otros.
    """
    quests: int | None = None  # None: todos los que corresponden al nivel
    extra: int = 0  # puntos que da la ascendencia
    special: int = 0  # los que convierte en especializables
    sets: int = 2
    slack: dict[int, int] = field(default_factory=dict)  # 0: total; los demás, por conjunto

    def total(self, level):
        return points_at(level, self.quests) + self.extra + self.slack.get(0, 0)

    def limit(self, level, number):
        own = points_at(level, self.quests) - (level - 1) + self.special if number <= self.sets else 0
        return own + self.slack.get(number, 0)

    def _numbers(self, taken):
        return range(1, max(self.sets, *taken.values(), 1) + 1)

    def accept(self, taken, level):
        """El personaje ya tiene estos puntos gastados: el cálculo nunca puede dar menos."""
        sets = list(taken.values())
        self.slack = {}
        slack = {n: max(0, sets.count(n) - self.limit(level, n)) for n in self._numbers(taken)}
        slack[0] = max(0, sets.count(0) + max(sets.count(n) for n in self._numbers(taken)) - self.total(level))
        self.slack = slack

    def over(self, taken, level):
        """(conjuntos que pasan de su cupo, conjuntos que con las comunes pasan del total)"""
        sets = list(taken.values())
        count = {n: sets.count(n) for n in self._numbers(taken)}
        return ({n for n, used in count.items() if used > self.limit(level, n)},
                {n for n, used in count.items() if used + sets.count(0) > self.total(level)})

    def free(self, taken, level):
        """{0: puntos libres para cualquier pasiva, conjunto: los que además le quedan solo a él}"""
        sets = list(taken.values())
        room = {n: self.total(level) - sets.count(0) - sets.count(n) for n in self._numbers(taken)}
        common = max(0, min(room.values()))
        return {0: common, **{n: max(0, min(left, self.limit(level, n) - sets.count(n)) - common) for n, left in room.items()}}


@dataclass
class Move:
    """Un avance: devolver unas pasivas y asignar las que llevan hasta «goal»."""
    level: int
    removed: dict[int, int]
    added: dict[int, int]
    goal: int
    taken: dict[int, int]  # el árbol al terminar
    stage: int = 0  # etapa de la build que sigue, desde la que toca al empezar
    since: dict[int, int] = field(default_factory=dict)  # pasiva -> nivel que da el punto para asignarla, sin esperar a los de todo el camino


@dataclass
class Route:
    moves: list[Move]
    links: dict[int, int]  # pasivas de enlace que la build no incluye
    left: dict[int, int]  # pasivas de la build que no caben o no se pueden alcanzar
    spare: dict[int, int]  # las que sobran al terminar


def _flood(tree, start, allowed):
    """Pasivas alcanzables desde el inicio, de más cerca a más lejos."""
    seen, queue = {start}, [start]
    for node in queue:
        for other in tree.nodes[node].ordered:
            if other not in seen and other in allowed:
                seen.add(other)
                queue.append(other)
    return queue[1:]


def connected(tree, start, taken):
    main = _flood(tree, start, {n for n, s in taken.items() if not s})
    for number in sorted(set(taken.values()) - {0}):
        main += [n for n in _flood(tree, start, {n for n, s in taken.items() if s in (0, number)}) if taken[n] == number]
    return main


def path_to(tree, start, allowed, node):
    """Pasivas de «allowed» por las que se llega a una, incluida ella; vacío si no se llega."""
    found = {start: (0, None)}
    _paths(tree, found, lambda n: 1 if n in allowed else None)
    return [n for n in _trace(found, node) if n != start] if node in found else []


def _paths(tree, found, cost):
    """Completa «found», {pasiva: (coste, anterior)}, con lo que se alcanza desde ella. «cost» devuelve None si no se puede pasar."""
    layers, total = {}, 0
    for node, (price, _) in found.items():
        layers.setdefault(price, []).append(node)
    while layers:
        for node in layers.pop(total, []):
            if found[node][0] < total:
                continue
            for other in tree.nodes[node].ordered:
                price = cost(other)
                if price is None or other in found and found[other][0] <= total + price:
                    continue
                found[other] = (total + price, node)
                layers.setdefault(total + price, []).append(other)
        if total not in layers:
            total = min(layers, default=0)
    return found


def _trace(found, node):
    path = []
    while node is not None:
        path.append(node)
        node = found[node][1]
    return path[::-1]


_POINT = 1000  # coste de una pasiva; las de atributo cuestan algo más, para que a igual distancia se vaya por las que dan otra cosa


def _step_cost(info):
    return _POINT + ("a" in info.flags)


def _goals_around(tree, goal):
    """{notable: [(puntos hasta otra notable de la build, la otra)]}, de más cerca a más lejos y sin salir de su conjunto de armas."""
    def around(node):
        found = _paths(tree, {node: (0, None)}, lambda n: 1 if n in goal and goal[n] in (0, goal[node]) else None)
        return sorted((price, n) for n, (price, _) in found.items() if n != node and tree.nodes[n].is_goal)

    return {n: around(n) for n in goal if tree.nodes[n].is_goal}


def ascendancy_order(tree, start, taken, target):
    """Las pasivas de ascendencia que faltan, yendo siempre a la notable más cercana. Las que no se pueden alcanzar, al final."""
    taken, order = set(taken), []
    missing = set(target) - taken

    def cost(node):
        info = tree.nodes[node]
        if node not in missing or not all(n in taken for n in info.needs):
            return 0 if node in taken else None
        return 0 if "f" in info.flags else 1

    while missing:
        found = _paths(tree, {n: (0, None) for n in (start, *sorted(taken))}, cost)
        ready = [n for n in found if n in missing]
        if not ready:
            break
        # Lo que no cuesta puntos se elige en cuanto se puede.
        best = min(ready, key=lambda n: (found[n][0] > 0, not tree.nodes[n].worth, found[n][0], n))
        path = [n for n in _trace(found, best) if n in missing]
        order += path
        taken.update(path)
        missing -= set(path)
    return order + sorted(missing)


def attribute_nodes(tree, reached, wanted):
    """Las «wanted» pasivas que dan un atributo a elegir más cercanas a un árbol que no las tiene, de más cerca a más lejos."""
    seen, queue, found = set(reached), sorted(reached), []
    for node in queue:
        for other in tree.nodes[node].ordered:
            info = tree.nodes[other]
            if other in seen or info.ascendancy or info.needs or not info.id or any(f in info.flags for f in "smf"):
                continue
            seen.add(other)
            queue.append(other)
            if "a" in info.flags:
                found.append(other)
        if len(found) >= wanted:
            break
    return found[:wanted]


def link_target(tree, start, target, current):
    """Pasivas que hay que añadir para que toda la build se alcance desde el inicio del personaje."""
    links = {}
    # Primero el árbol común: las pasivas de un conjunto de armas cuelgan de él, nunca al revés.
    for number in sorted(set(target.values()) | {0}):
        def cost(node):
            info = tree.nodes[node]
            if node in full:
                return 0 if full[node] == number else None
            if info.ascendancy or info.needs or any(f in info.flags for f in "smf") or not info.id:
                return None
            return 1 if node in current else 2  # a igual distancia, por donde ya pasa el personaje

        while True:
            full = {**links, **target}
            reached = connected(tree, start, full)
            found = _paths(tree, {n: (0, None) for n in (start, *reached) if n == start or full[n] in (0, number)}, cost)
            missing = [n for n in target if target[n] == number and n in found and found[n][0]]
            if not missing:
                break
            path = _trace(found, min(missing, key=lambda n: (found[n][0], n)))
            links.update({n: number for n in path if n not in full and n != start})

    # Una pasiva de un conjunto de armas puede cortar el único paso hacia otras: entonces tiene que ser común.
    def crossing(node):
        info = tree.nodes[node]
        if info.ascendancy or info.needs or any(f in info.flags for f in "smf") or not info.id:
            return 0 if full.get(node) == 0 else None
        return 0 if full.get(node) == 0 else 3 if node in full else 1 if node in current else 2

    while True:
        full = {**target, **links}
        reached = connected(tree, start, full)
        missing = set(full) - set(reached)
        found = _paths(tree, {n: (0, None) for n in (start, *reached) if n == start or not full[n]}, crossing) if missing else {}
        missing = [n for n in missing if n in found]
        if not missing:
            return links
        path = _trace(found, min(missing, key=lambda n: (found[n][0], n)))
        links.update({n: 0 for n in path if n != start and full.get(n) != 0 and (n != path[-1] or not full[n])})


def plan_route(tree, start, level, current, target, order, unlocked=frozenset(), budget=None, until=MAX_LEVEL, first=True):
    """Pasos para llegar de «current» a «target» sin dejar nunca pasivas desconectadas ni gastar puntos que no hay.

    Va antes a las notables y claves, empezando por las que salen a menos puntos cada una contando las que tienen cerca; las pasivas
    pequeñas que no llevan a ninguna quedan para el final. Primero se reasignan los puntos que ya hay, cada conjunto de armas con los suyos; cuando no bastan, se espera al nivel que da
    los siguientes. «order» es {pasiva: prioridad}, menor antes; las negativas van las primeras aunque sean pequeñas. «unlocked» son las pasivas de ascendencia con las que se contará.
    «until» es el último nivel de esta ruta. «first» es falso si sigue a otra: entonces vale el margen de puntos que se calculó al empezar.
    """
    budget = budget or Budget()
    if first:
        budget.accept(current, level)
    links = link_target(tree, start, target, current)
    goal = {**target, **links}
    taken, began = dict(current), level
    # Puede haber pasivas sin conexión por efectos especiales: esas no obligan a mantener ningún camino.
    loose = set(taken) - set(connected(tree, start, taken))
    around = _goals_around(tree, goal)
    returned, moves, removed, last = set(), [], {}, None
    waiting = set()  # conjuntos (0: comunes) que no pueden avanzar hasta el siguiente nivel
    saving = False  # si alguno espera a tener puntos para una notable
    longest = {}  # en el último nivel, cuántos puntos seguidos caben en cada uno

    def take_out(node):
        nonlocal last
        if taken[node] == goal.get(node):
            returned.add(node)
        removed[node] = taken.pop(node)
        last = node

    def cut_off(taken):
        return set(taken) - loose - set(connected(tree, start, taken))

    def value(node, found):
        """Puntos por notable yendo a esta y siguiendo por las de alrededor mientras salga a cuenta."""
        price, worth = found[node][0] // _POINT, tree.nodes[node].worth
        for distance, other in around[node]:
            if taken.get(other) == goal[other] or order.get(other, 0) > order.get(node, 0):
                continue
            extra = min(distance, found[other][0] // _POINT) if other in found else distance
            if (price + extra) / (worth + tree.nodes[other].worth) < price / worth:
                price, worth = price + extra, worth + tree.nodes[other].worth
        return price / worth

    def next_path():
        """(conjunto, camino) hacia lo siguiente que se puede asignar, o None."""
        anchored = {n: s for n, s in goal.items() if taken.get(n) == s}
        ready = connected(tree, start, anchored)
        best, common = None, {start: (0, None)}
        for number in sorted(set(goal.values()) | {0}):
            def cost(node):
                if goal.get(node) != number:
                    return None
                if taken.get(node) == goal[node]:
                    return 0
                # Cambiar una pasiva de conjunto de armas puede dejar sin conexión a otras.
                if node in taken and cut_off({**taken, node: number}):
                    return None
                needs = tree.nodes[node].needs
                return _step_cost(tree.nodes[node]) if all(n in taken or n in unlocked for n in needs) else None

            found = _paths(tree, {**common, **{n: (0, None) for n in ready if goal[n] == number}}, cost)
            if not number:
                common = found
            if number in waiting:
                continue
            for node, (price, _) in found.items():
                if price and goal.get(node) == number and price // _POINT <= longest.get(number, MAX_LEVEL * 2):
                    info = tree.nodes[node]
                    # Entre las pequeñas sueltas, antes las que dan algo más que un atributo.
                    rank = (not info.is_goal and order.get(node, 0) >= 0, order.get(node, 0) if node in target else 0,
                            value(node, found) if info.is_goal else "a" in info.flags, price, node)
                    if best is None or rank < best[0]:
                        best = rank, number, [n for n in _trace(found, node) if n != start and taken.get(n) != goal[n]]
        return best[1:] if best else None

    def spends_savings(number, path):
        """Si unas pasivas pequeñas gastarían los puntos que se guardan para una notable. Los que solo le quedan a su conjunto de armas, no."""
        sets = list(taken.values())
        others = [sets.count(n) for n in {*goal.values()} - {0, number}]
        return not number or sets.count(number) + len(path) > max(others, default=0)

    def removable(nodes):
        """La primera que se puede quitar sin desconectar otras."""
        for node in nodes:
            if node in loose or not cut_off({n: s for n, s in taken.items() if n != node}):
                return node
        return None

    def pick_removal(own, total):
        """La siguiente pasiva que conviene devolver para que quepan los puntos, o None si devolver no sirve."""
        flood = connected(tree, start, taken)[::-1]  # de fuera hacia dentro
        near = tree.nodes[last].near if last is not None else ()
        flood = [n for n in taken if n in loose] + [n for n in flood if n in near] + [n for n in flood if n not in near]
        extras = [n for n in flood if taken[n] != goal.get(n)]
        # Si las que sobran sostienen otras que se quedan, estas se devuelven un momento, una sola vez.
        held = cut_off({n: s for n, s in taken.items() if goal.get(n) == s})
        held = [n for n in flood if n in held and goal.get(n) == taken[n] and n not in returned]
        sets = {taken[n] for n in extras}
        if own:  # solo se libera devolviendo pasivas de ese mismo conjunto
            return removable(n for n in extras + held if taken[n] in own) if own <= sets else None
        if 0 not in sets and not total <= sets:
            return None
        first = total if len(total) == 1 else {0}
        rank = [first, total | {0}, set(goal.values()) | sets]
        ordered = sorted(extras, key=lambda n: next(i for i, group in enumerate(rank) if taken[n] in group))
        return removable(ordered + held)

    def pace(path, added, first):
        """{pasiva: nivel desde el que ya se puede asignar}, siguiendo el camino punto a punto. «first» es el nivel del avance anterior."""
        if removed or any(n in taken for n in path):  # antes hay que devolver algo: todo a la vez
            return dict.fromkeys(path, level)
        found, so_far, reached = {}, dict(taken), first
        for node in path:
            so_far[node] = added[node]
            while reached < level and any(budget.over(so_far, reached)):
                reached += 1
            found[node] = reached
        return found

    def pick_conversion():
        """La siguiente que devolver para que otra pueda cambiar de conjunto de armas."""
        for node, number in taken.items():
            if node in goal and goal[node] != number and (hanging := cut_off({**taken, node: goal[node]})):
                hanging |= cut_off({n: s for n, s in taken.items() if n not in hanging})  # y lo que a su vez sostienen
                found = removable(n for n in connected(tree, start, taken)[::-1] if n in hanging and n not in returned)
                if found is not None:
                    return found
        return None

    while True:
        step = next_path()
        if not step:
            node = pick_conversion()
            if node is not None:
                take_out(node)
            elif waiting and level < until:
                level += 1
                waiting.clear()
                saving = False
            else:
                break
            continue
        number, path = step
        big = tree.nodes[path[-1]].is_goal or order.get(path[-1], 0) < 0
        if saving and not big and level < until and spends_savings(number, path):
            waiting.add(number)
            continue
        added = {n: goal[n] for n in path}
        own, total = budget.over({**taken, **added}, level)
        if own or total:
            node = pick_removal(own, total)
            if node is not None:
                take_out(node)
            elif level < until:
                waiting.add(number)
                saving = saving or big and not own
            else:
                longest[number] = len(path) - 1
            continue
        since = pace(path, added, moves[-1].level if moves else began)
        taken.update(added)
        moves.append(Move(level, removed, added, path[-1], dict(taken), since=since))
        removed = {}
    if removed:  # no cabía nada más: lo devuelto sin usar se queda como estaba
        taken.update({n: s for n, s in removed.items() if n not in taken})
    left = {n: s for n, s in target.items() if taken.get(n) != goal[n]}
    return Route(moves, {n: s for n, s in links.items() if n not in target}, left, {n: s for n, s in taken.items() if n not in goal})
