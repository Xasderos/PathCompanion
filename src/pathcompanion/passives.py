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
    flags: str  # n notable, k clave, j joya, a atributo, f gratuita, m maestría, s inicio
    name: str
    stats: str
    near: set[int]
    needs: list[int]  # pasivas que la desbloquean
    points: int  # puntos de pasivas que concede

    @property
    def is_goal(self):
        return any(f in self.flags for f in "nkj")


@dataclass
class Tree:
    nodes: dict[int, Node] = field(default_factory=dict)
    by_id: dict[str, int] = field(default_factory=dict)
    starts: dict[str, int] = field(default_factory=dict)  # clase o ascendencia -> pasiva inicial
    ascendancies: dict[str, tuple[str, str]] = field(default_factory=dict)  # identificador -> (nombre, clase)
    variants: dict[tuple[int, str], tuple[str, str]] = field(default_factory=dict)  # (pasiva, clase) -> (nombre, efectos)

    def text(self, node, *owners):
        """(nombre, efectos) de una pasiva, que en algunas cambian según la clase o la ascendencia."""
        found = next((self.variants[node, o] for o in owners if (node, o) in self.variants), None)
        return found or (self.nodes[node].name, self.nodes[node].stats)

    def find_ascendancy(self, text):
        """Identificador a partir de él mismo o del nombre, o "" si no se conoce."""
        key = text.strip().casefold()
        return next((i for i, (name, _) in self.ascendancies.items() if key and key in (i.casefold(), name.casefold())), "")


@dataclass
class Gem:
    name: str
    kind: str  # "s" asistencia, "m" metagema
    level: int  # nivel del personaje para usarla


def _rows(name):
    with open(ROOT / "assets" / name, encoding="utf-8") as source:
        return [line.rstrip("\n").split("\t") for line in source]


def load_tree():
    if "tree" not in _loaded:
        tree, variants = Tree(), []
        for kind, *row in _rows("tree.tsv"):
            if kind == "N":
                key, name_id, ascendancy, flags, name, stats, near, needs, points = row
                node = Node(name_id, ascendancy, flags, name, stats, {int(n) for n in near.split(",") if n},
                            [int(n) for n in needs.split(",") if n], int(points))
                tree.nodes[int(key)] = node
                if name_id:
                    tree.by_id[name_id] = int(key)
                if ascendancy and "s" in flags:
                    tree.starts[ascendancy] = int(key)
            elif kind == "C":
                tree.starts[row[0]] = int(row[1])
            elif kind == "A":
                tree.ascendancies[row[0]] = (row[1], row[2])
            else:
                variants.append(row)
        for base, owner, name_id, name, stats in variants:
            tree.variants[int(base), owner] = (name, stats)
            tree.by_id.setdefault(name_id, int(base))
        for key, node in tree.nodes.items():
            for other in node.near:
                tree.nodes[other].near.add(key)
        _loaded["tree"] = tree
    return _loaded["tree"]


def find_gem(gem_id):
    """Datos de una gema por su identificador, o None. La carpeta no cuenta: el juego usa «Gem» y «Gems»."""
    if "gems" not in _loaded:
        _loaded["gems"] = {key: Gem(name, kind, int(level)) for key, name, kind, level in _rows("gems.tsv")}
    return _loaded["gems"].get(gem_id.rsplit("/", 1)[-1])


def is_support(gem_id):
    gem = find_gem(gem_id)
    return gem.kind == "s" if gem else "/SupportGem" in gem_id


def points_at(level, quests=None):
    """Puntos de pasivas a un nivel. «quests» son los conseguidos en misiones; None, todos los que corresponden al nivel."""
    if quests is None:
        quests = next((points for start, points in QUEST_POINTS if level >= start), 0)
    return level - 1 + quests


def used_points(taken):
    """Un punto de conjunto de armas vale para una pasiva en cada conjunto: solo cuenta el más usado."""
    sets = list(taken.values())
    return sets.count(0) + max((sets.count(n) for n in set(sets) if n), default=0)


@dataclass
class Move:
    """Un avance: devolver unas pasivas y asignar las que llevan hasta «goal»."""
    level: int
    removed: dict[int, int]
    added: dict[int, int]
    goal: int
    taken: dict[int, int]  # el árbol al terminar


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
        for other in sorted(tree.nodes[node].near):
            if other not in seen and other in allowed:
                seen.add(other)
                queue.append(other)
    return queue[1:]


def connected(tree, start, taken):
    main = _flood(tree, start, {n for n, s in taken.items() if not s})
    for number in sorted(set(taken.values()) - {0}):
        main += [n for n in _flood(tree, start, {n for n, s in taken.items() if s in (0, number)}) if taken[n] == number]
    return main


def _paths(tree, found, cost):
    """Completa «found», {pasiva: (coste, anterior)}, con lo que se alcanza desde ella. «cost» devuelve None si no se puede pasar."""
    layers, total = {}, 0
    for node, (price, _) in found.items():
        layers.setdefault(price, []).append(node)
    while layers:
        for node in layers.pop(total, []):
            if found[node][0] < total:
                continue
            for other in sorted(tree.nodes[node].near):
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


def link_target(tree, start, target, current):
    """Pasivas que hay que añadir para que toda la build se alcance desde el inicio del personaje."""
    links = {}
    # Primero el árbol común: las pasivas de un conjunto de armas cuelgan de él, nunca al revés.
    for number in sorted(set(target.values()) | {0}):
        def cost(node):
            info = tree.nodes[node]
            if node in links or node in target:
                return 0 if {**links, **target}[node] == number else None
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
    return links


def plan_route(tree, start, level, current, target, order, unlocked=frozenset(), extra=0, quests=None):
    """Pasos para llegar de «current» a «target» sin dejar nunca pasivas desconectadas.

    Primero se reasignan los puntos que ya hay; cuando no bastan, se espera al nivel que da los siguientes.
    «order» es {pasiva: prioridad}, menor antes. «unlocked» son las pasivas de ascendencia con las que se contará.
    """
    links = link_target(tree, start, target, current)
    goal = {**links, **target}
    taken = dict(current)
    # Puede haber pasivas sin conexión por efectos especiales: esas no obligan a mantener ningún camino.
    loose = set(taken) - set(connected(tree, start, taken))
    extra += max(0, used_points(taken) - points_at(level, quests) - extra)  # nunca menos puntos que los ya usados
    returned, moves, removed, last = set(), [], {}, None

    def take_out(node):
        nonlocal last
        if taken[node] == goal.get(node):
            returned.add(node)
        removed[node] = taken.pop(node)
        last = node

    def safe(node):
        """Si se puede cambiar una pasiva de conjunto de armas sin dejar otras sin conexión."""
        after = {**taken, node: goal[node]}
        return len(set(connected(tree, start, after)) - loose) == len(set(after) - loose)

    def next_path():
        anchored = {n: s for n, s in goal.items() if taken.get(n) == s}
        ready = connected(tree, start, anchored)
        best, common = None, {start: (0, None)}
        for number in sorted(set(goal.values()) | {0}):
            def cost(node):
                if goal.get(node) != number:
                    return None
                if taken.get(node) == goal[node]:
                    return 0
                if node in taken and not safe(node):
                    return None
                needs = tree.nodes[node].needs
                return 1 if all(n in taken or n in unlocked for n in needs) else None

            found = _paths(tree, {**common, **{n: (0, None) for n in ready if goal[n] == number}}, cost)
            if not number:
                common = found
            for node, (price, _) in found.items():
                if price and goal.get(node) == number:
                    # Los objetivos son los nodos importantes; los pequeños sueltos quedan para el final.
                    rank = (not tree.nodes[node].is_goal, order.get(node, 0) if node in target else 0, price, node)
                    if best is None or rank < best[0]:
                        best = rank, [n for n in _trace(found, node) if n != start and taken.get(n) != goal[n]]
        return best[1] if best else None

    def pick_removal():
        flood = connected(tree, start, taken)
        extras = [n for n in taken if taken[n] != goal.get(n)]
        if not extras:
            return None
        order_out = [n for n in extras if n in loose]
        beside = [n for n in reversed(flood) if last is not None and n in tree.nodes[last].near]
        wanted = [n for n in (*beside, *reversed(flood)) if n in extras]
        # Si las que sobran sostienen otras que se quedan, estas se devuelven un momento, una sola vez.
        wanted += [n for n in reversed(flood) if n in current and n not in extras and n not in returned]
        # Antes las que liberan un punto: quitar una del conjunto de armas menos usado no libera nada.
        sets = [s for s in taken.values() if s]
        most = max(map(sets.count, sets), default=0)
        for node in sorted((*order_out, *wanted), key=lambda n: taken[n] and sets.count(taken[n]) < most):
            rest = {n: s for n, s in taken.items() if n != node}
            if node in loose or len(connected(tree, start, rest)) == len(flood) - 1:
                return node
        return None

    while True:
        path = next_path()
        if not path:
            # Quizá solo falte retirar lo que depende de una pasiva que cambia de conjunto de armas.
            node = pick_removal() if any(n in goal and goal[n] != s for n, s in taken.items()) else None
            if node is None:
                break
            take_out(node)
            continue
        if used_points({**taken, **{n: goal[n] for n in path}}) > points_at(level, quests) + extra:
            node = pick_removal()
            if node is not None:
                take_out(node)
                continue
            if level == MAX_LEVEL:
                break
            level += 1
            continue
        added = {n: goal[n] for n in path}
        taken.update(added)
        moves.append(Move(level, removed, added, path[-1], dict(taken)))
        removed = {}
    if removed:  # no cabía nada más: lo devuelto sin usar se queda como estaba
        taken.update(removed)
    left = {n: s for n, s in target.items() if taken.get(n) != s}
    return Route(moves, links, left, {n: s for n, s in taken.items() if n not in goal})
