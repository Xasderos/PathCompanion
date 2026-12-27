"""Cambios sobre la build objetivo: equipo, pasivas y gemas del contenido de un .build. Solo calcula: no lee ni escribe archivos.

Edita lo que la build lleva al final. Lo que solo sirve mientras se sube de nivel se conserva tal cual, igual que los campos desconocidos.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import base_name, group_lines, load_data, load_pool, template, values
from pathcompanion.builds import plain_text
from pathcompanion.equipment import OFF_HAND, ONE_HAND, TWO_HAND
from pathcompanion.gems import MAX_SOCKETS
from pathcompanion.granted import asked_options
from pathcompanion.item import Item
from pathcompanion.passives import MAX_LEVEL, Budget, connected, find_gear, load_rows, load_tree, path_to
from pathcompanion.plan import SLOTS, unnumbered, wanted_entries
from pathcompanion.upgrades import find_base, marked_lines, slot_base

SIDES = ("prefix", "suffix")
ASCENDANCY_POINTS = 8
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_SHIELDS = ["Tower Shields", "Crest Shields", "Targes", "Bucklers", "Foci", "Quivers"]
_SLOT_CLASSES = {"Helmet": ["Helmets"], "Body Armour": ["Body Armours"], "Gloves": ["Gloves"], "Boots": ["Boots"], "Amulet": ["Amulets"],
                 "Belt": ["Belts"], "Ring": ["Rings"], "Flask 1": ["Life Flasks"], "Flask 2": ["Mana Flasks"], "Charm": ["Charms"]}


def slot_classes(slot):
    """Clases de objeto que van en un hueco."""
    if slot.startswith("Weapon"):
        known = load_data()["bases"]
        hands = [c for c in known if c in ONE_HAND | TWO_HAND]
        return [*_SHIELDS, *[c for c in hands if c in ONE_HAND]] if slot.startswith("Weapon 2") else hands
    return next((classes for key, classes in _SLOT_CLASSES.items() if slot.startswith(key)), [])


def magic_base(slot, name):
    """(clase, base) de una pieza mágica o normal, que la lleva dentro del nombre, o None."""
    found = [(c, base) for c in slot_classes(slot) if (base := base_name(Item(c, "Magic", name, "")))]
    return max(found, key=lambda place: len(place[1]), default=None)


def worn_base(slot, item):
    """(clase, base) de lo que se lleva en un hueco, también si es mágico, o None."""
    return slot_base(slot, item) or magic_base(slot, item.name)


def slot_bases(slot):
    """[(clase, base)] que se pueden elegir en un hueco, por clase y de más avanzada a menos."""
    def level(base):
        found = find_gear(base)
        return found.level if found else 0

    return [(c, b) for c in slot_classes(slot) for b in sorted(load_data()["bases"].get(c, {}), key=lambda b: (-level(b), b))]


def slot_uniques(slot):
    """[(nombre, clase, base)] de los objetos únicos que van en un hueco."""
    classes, found = set(slot_classes(slot)), []
    for name, _, base, *_ in load_rows("gear.tsv"):
        place = find_base(base) if base else None
        if place and place[0] in classes:
            found.append((name, *place))
    return found


# Afijos

def _format(low, high, fraction):
    decimals = max(len(n.partition(".")[2]) for n in (low, high))
    return f"{float(low) + fraction * (float(high) - float(low)):.{decimals}f}"


@dataclass(eq=False)
class Affix:
    """Un modificador, de una línea o híbrido de varias, con todos los tiers que puede tener en su base."""
    text: str
    side: str
    tiers: list
    position: float = 0.0  # tier, de peor a mejor, más la parte recorrida de su rango

    @property
    def index(self):
        return min(int(self.position), len(self.tiers) - 1)

    @property
    def lines(self):
        return self.text.split("\n")

    @property
    def tier(self):
        """Como lo numera el juego: 1 es el mejor."""
        return len(self.tiers) - self.index

    @property
    def level(self):
        return self.tiers[self.index].level

    def move(self, position):
        self.position = min(float(len(self.tiers)), max(0.0, position))
        fraction = self.position - self.index
        text = _RANGE.sub(lambda m: _format(*m.groups(), fraction), "\n".join(self.tiers[self.index].lines))
        self.text = text.replace("+-", "-")


def ladder_text(tiers, index=0):
    return "\n".join(tiers[index].lines)


def _locate(tiers, text):
    """Posición de un modificador entre sus tiers."""
    mine = values(text)
    for index in reversed(range(len(tiers))):
        for number, (_, low, high) in enumerate(values(ladder_text(tiers, index))):
            if low != high and number < len(mine):
                if mine[number][1] >= low:
                    return index + min(1.0, (mine[number][1] - low) / (high - low)) * 0.999
                break
        else:  # sin rango: solo puede ser ese valor
            if [m[1] for m in mine] == [v[1] for v in values(ladder_text(tiers, index))]:
                return float(index)
    return 0.0


def _ladders(item_class, base):
    """[(lado, tiers)] de los modificadores que salen en una base."""
    index = load_data()["bases"].get(item_class, {}).get(base)
    if index is None:
        return []
    pool = load_pool(index)
    return [(side, tiers) for side in SIDES for tiers in getattr(pool, side)]


def read_affix(item_class, base, text, sides=SIDES):
    """Affix de un modificador, o None si no es uno normal de esa base. Alguno, como la rareza, puede ir en los dos lados."""
    form = template(text)
    for side, tiers in _ladders(item_class, base):
        if side in sides and template(ladder_text(tiers)) == form:
            return Affix(text, side, tiers, _locate(tiers, text))
    return None


# Equipo

@dataclass(eq=False)
class Piece:
    """Lo que la build pide en un hueco."""
    slot: str
    entry: dict
    title: str = ""
    unique: str = ""
    item_class: str = ""
    base: str = ""
    affixes: list[Affix] = field(default_factory=list)
    others: list[str] = field(default_factory=list)  # líneas que no son afijos normales de la base: implícitos, esencias, notas…

    @property
    def name(self):
        return self.unique or self.title or self.base or "No details"

    @property
    def lines(self):
        """Lo que se muestra de la pieza."""
        known = find_gear(self.unique) if self.unique else None
        return [line for a in self.affixes for line in a.lines] + (self.others or (known.modifiers if known else []))

    def side(self, side):
        return [a for a in self.affixes if a.side == side]

    @property
    def limit(self):
        return 1 if self.slot.startswith(("Flask", "Charm")) else 3

    def choices(self, side):
        """[tiers] de los modificadores que aún se pueden añadir a un lado; vacío si está lleno."""
        if self.unique or len(self.side(side)) >= self.limit:
            return []
        used = {template(a.text) for a in self.affixes}
        groups = {a.tiers[0].group for a in self.affixes} - {""}
        return [tiers for where, tiers in _ladders(self.item_class, self.base)
                if where == side and template(ladder_text(tiers)) not in used and tiers[0].group not in groups]

    def add(self, side, tiers):
        """Añade un modificador en su segundo mejor tier, que es exigente sin ser casi imposible."""
        affix = Affix("", side, tiers)
        affix.move(max(0, len(tiers) - 2) + 0.5)
        self.affixes.append(affix)
        return affix

    def set_base(self, item_class, base):
        """Cambia la base. Los modificadores que no salen en ella pasan a «others», para que se vean y se puedan quitar."""
        lines = [line for a in self.affixes for line in a.lines] + self.others if not self.unique else []
        # Si la pieza no tenía nombre propio, el de antes describía la base antigua.
        if self.unique or self.title in ("", self.base, rare_name(self.item_class)):
            self.title = rare_name(item_class)
        self.unique, self.item_class, self.base = "", item_class, base
        self._sort(lines)

    def set_unique(self, name, item_class, base):
        self.title, self.unique, self.item_class, self.base = name, name, item_class, base
        self.affixes, self.others = [], []

    def _sort(self, lines):
        self.affixes, self.others = self._read(lines)
        # Path of Building puede separar las líneas de un híbrido: si sobra alguna, se prueba a unirlas.
        if self.others:
            affixes, others = self._read(lines, True)
            if len(others) < len(self.others):
                self.affixes, self.others = affixes, others

    def _read(self, lines, loose=False):
        affixes, others = [], []
        for rows, *_ in group_lines(self.item_class, self.base, lines, loose):
            free = [side for side in SIDES if sum(a.side == side for a in affixes) < self.limit]
            affix = read_affix(self.item_class, self.base, "\n".join(rows), free)
            if affix and template(affix.text) not in {template(a.text) for a in affixes}:
                affixes.append(affix)
            else:
                others += rows
        return affixes, others

    def _part(self):
        """Separa los modificadores simples que, seguidos, se leerían luego como un híbrido."""
        for _ in self.affixes:
            for i, (first, second) in enumerate(zip(self.affixes, self.affixes[1:])):
                if len(group_lines(self.item_class, self.base, first.lines + second.lines)) < 2:
                    self.affixes[i:i + 2] = second, first

    def store(self):
        """Pasa los cambios al elemento del .build."""
        if self.unique:
            self.entry["unique_name"] = self.unique
            rows = self.others
        else:
            self.entry.pop("unique_name", None)
            self._part()
            rows = [self.title or rare_name(self.item_class), self.base, *(a.text for a in self.affixes), *self.others]
        if text := "\n".join(filter(None, rows)):
            self.entry["additional_text"] = text
        else:
            self.entry.pop("additional_text", None)


def rare_name(item_class):
    name = {"Foci": "Focus", "Staves": "Staff", "Quarterstaves": "Quarterstaff"}.get(item_class, item_class.removesuffix("s"))
    return f"Rare {name if item_class not in ('Boots', 'Gloves') else item_class}" if item_class else ""


def read_piece(slot, entry):
    unique = str(entry.get("unique_name") or "").strip()
    rows = [unnumbered(line.strip()) for line in plain_text(entry).splitlines() if line.strip()]
    piece = Piece(slot, entry, unique=unique)
    if unique:
        known = find_gear(unique)
        piece.title, piece.others = unique, rows
        piece.item_class, piece.base = find_base(known.base if known else "") or ("", "")
        return piece
    place = next(((i, found) for i, row in enumerate(rows[:3]) if (found := find_base(row))), None)
    if not place and (named := magic_base(slot, rows[0] if rows else "")):
        rows.insert(0, rows[0])  # el nombre se conserva como título
        place = 1, named
    if place:
        index, (piece.item_class, piece.base) = place
        piece.title = rows[0] if index else ""
        rows = rows[1:index] + rows[index + 1:]
    else:
        piece.title, rows = (rows[0] if rows else ""), rows[1:]
    piece._sort(rows)
    return piece


class GoalGear:
    def __init__(self, data):
        self._data = data
        self.pieces = {}  # hueco -> Piece que la build lleva al final
        self.earlier = {}  # hueco -> cuántas piezas anteriores tiene, para subir de nivel
        found = {}
        for item in wanted_entries(data.get("inventory_slots", [])):
            place = item.entry["inventory_id"], item.entry.get("slot_x") or 0
            if slot := SLOTS.get(place):
                found.setdefault(slot, []).append(item)
        for slot, items in found.items():
            last = max(items, key=lambda w: (w.end, w.start))
            self.pieces[slot] = read_piece(slot, last.entry)
            self.earlier[slot] = len(items) - 1

    def create(self, slot, item=None):
        """Pieza nueva para un hueco vacío. «item»: con lo que lleva el personaje."""
        same = [place for place, name in SLOTS.items() if name == slot]
        used = {entry["inventory_id"] for entry in self._data.get("inventory_slots", [])}
        inventory, position = next((place for place in same[::-1] if place[0] in used), same[0])  # los charms, donde la build ya tenga otros
        entry = {"inventory_id": inventory} | ({"slot_x": position} if position else {})
        piece = Piece(slot, entry)
        if item:
            self.copy(piece, item)
        elif classes := slot_classes(slot):
            piece.item_class, piece.base = next(p for p in slot_bases(slot) if p[0] == classes[0])
            piece.title = rare_name(piece.item_class)
        self._data["inventory_slots"] = [*self._data.get("inventory_slots", []), entry]
        self.pieces[slot] = piece
        self.earlier.setdefault(slot, 0)
        piece.store()
        return piece

    @staticmethod
    def copy(piece, item):
        """Pone en la build lo que lleva el personaje."""
        place = worn_base(piece.slot, item) or ("", item.base)
        if item.rarity == "Unique":
            piece.set_unique(item.name, *place)
        else:
            piece.title, piece.unique = item.name, ""
            piece.item_class, piece.base = place
            piece._sort(marked_lines(item))
        piece.store()

    def remove(self, slot):
        piece = self.pieces.pop(slot)
        self._data["inventory_slots"] = [e for e in self._data["inventory_slots"] if e is not piece.entry]

    @property
    def clash(self):
        """Aviso si las dos manos no parecen compatibles, o ""."""
        for swap in ("", " Swap", " Set 3"):
            main, off = self.pieces.get(f"Weapon 1{swap}"), self.pieces.get(f"Weapon 2{swap}")
            if not main or not off:
                continue
            if off.item_class == "Quivers":
                if main.item_class and main.item_class != "Bows":
                    return "A quiver only works with a bow."
            elif main.item_class in TWO_HAND:
                return f"{main.base} needs both hands. Only some passives allow a second item with it."
        return ""


# Pasivas

def _can_pass(info):
    return bool(info.id) and not any(f in info.flags for f in "sm") and ("f" not in info.flags or bool(info.ascendancy))


class GoalTree:
    """El árbol con el que acaba la build. «taken» es {pasiva: conjunto de armas}, 0 si es común."""

    def __init__(self, data, class_name="", choices=None):
        self._data = data
        self._class = class_name  # solo si no hay ascendencia que la diga
        self.tree = load_tree()
        wanted = wanted_entries(data.get("passives", []))
        self._end = max((w.end for w in wanted), default=MAX_LEVEL)
        self._entries = {}  # pasiva -> elementos del .build que la dan al final
        self.taken = {}
        for item in wanted:
            node = self.tree.by_id.get(item.entry["id"])
            if node is not None and item.end == self._end:
                weapon_set = item.entry.get("weapon_set")
                self.taken[node] = weapon_set if weapon_set in (1, 2, 3) else 0
                self._entries.setdefault(node, []).append(item.entry)
        text = data.get("ascendancy")
        self.ascendancy = self.tree.find_ascendancy(text) if isinstance(text, str) else ""
        # Las opciones del personaje. Un .build no las dice: se deducen de sus habilidades.
        self._choices = choices or {n: o[-1].choice for n, o in asked_options(wanted_entries(data.get("skills", [])), self.ascendancy)[0].items()}

    @property
    def class_name(self):
        return self.tree.ascendancies[self.ascendancy][1] if self.ascendancy else self._class

    def text(self, node):
        """(nombre, efectos) de una pasiva para esta clase, con la opción elegida si se conoce."""
        return self.tree.text(node, self._choices.get(node), self.ascendancy, self.class_name)

    def roots(self):
        starts = self.tree.starts
        return [starts[name] for name in (self.class_name, self.ascendancy) if name in starts]

    def _reached(self, taken):
        found = set()
        for root in self.roots():
            found |= {root, *connected(self.tree, root, taken)}
        return found

    def visible(self, node):
        """Si se dibuja: sin las otras ascendencias ni lo que aún no está desbloqueado."""
        info = self.tree.nodes[node]
        if info.ascendancy and info.ascendancy != self.ascendancy or not info.name or not (info.near or info.ascendancy):
            return False
        return node in self.taken or not info.needs or any(n in self.taken for n in info.needs)

    def _allowed(self, node):
        return _can_pass(self.tree.nodes[node]) and self.visible(node)

    def loose(self):
        """Pasivas que no están unidas al inicio. Las que no tienen conexiones se consiguen ungiendo el amuleto."""
        reached = self._reached(self.taken)
        return {n for n in self.taken if n not in reached and self.tree.nodes[n].near and self.visible(n) and "s" not in self.tree.nodes[n].flags}

    def preview(self, node, weapon_set=0):
        """(pasivas que se añadirían, pasivas que se quitarían) al pulsar una."""
        if node in self.taken:
            if not self.tree.nodes[node].near:
                return set(), {node}
            before = self._reached(self.taken)
            after = self._reached({n: s for n, s in self.taken.items() if n != node})
            return set(), {node} | {n for n in self.taken if n in before and n not in after}
        if not self._allowed(node):
            return set(), set()
        reached = self._reached(self.taken) if self.roots() else set(self.taken)
        ends = {n for n in reached if self.taken.get(n, 0) in (0, weapon_set)}
        # Las que cuelgan solo del otro conjunto de armas no sirven de paso.
        blocked = {n for n, s in self.taken.items() if s not in (0, weapon_set)}
        queue, previous = sorted(ends), dict.fromkeys(ends)
        for current in queue:
            if current == node:
                break
            for other in self.tree.nodes[current].ordered:
                if other not in previous and other not in blocked and self._allowed(other):
                    previous[other] = current
                    queue.append(other)
        if node not in previous:
            return set(), set()
        path = set()
        while node is not None and node not in ends:
            path.add(node)
            node = previous[node]
        return path - self.taken.keys(), set()

    def toggle(self, node, weapon_set=0):
        added, removed = self.preview(node, weapon_set)
        for other in removed:
            del self.taken[other]
        self.taken |= dict.fromkeys(added, 0 if self.tree.nodes[node].ascendancy else weapon_set)
        self._store()
        return added, removed

    def drop(self, nodes):
        self.taken = {n: s for n, s in self.taken.items() if n not in nodes}
        self._store()

    def set_ascendancy(self, identifier):
        """Cambia la clase y la ascendencia. Las pasivas de la ascendencia anterior se quitan; las demás se conservan."""
        self.ascendancy = identifier
        self._data["ascendancy"] = identifier
        self.drop({n for n in self.taken if self.tree.nodes[n].ascendancy not in ("", identifier)})

    def _store(self):
        kept = {id(e) for node in self.taken for e in self._entries.get(node, [])}
        gone = {id(e) for node, entries in self._entries.items() if node not in self.taken for e in entries}
        entries = [e for e in self._data.get("passives", []) if id(e) in kept or id(e) not in gone]
        self._entries = {n: e for n, e in self._entries.items() if n in self.taken}
        for node in sorted(self.taken.keys() - self._entries.keys()):
            entry = {"id": self.tree.nodes[node].id}
            if self.taken[node]:
                entry["weapon_set"] = self.taken[node]
            if self._end < MAX_LEVEL:  # sin esto, sería lo único que llega al final y el resto parecería provisional
                entry["level_interval"] = [1, self._end]
            entries.append(entry)
            self._entries[node] = [entry]
        self._data["passives"] = entries

    @property
    def third(self):
        """Si hay un tercer conjunto de armas: lo da una pasiva de ascendencia, o la build ya tiene pasivas en él."""
        return any(s == 3 or "w" in self.tree.nodes[n].flags for n, s in self.taken.items())

    def points(self):
        """(gastados, total, {conjunto: (gastados, máximo)}, ascendencia, máximo de ascendencia) al nivel máximo."""
        nodes = self.tree.nodes
        main = {n: s for n, s in self.taken.items() if not nodes[n].ascendancy and nodes[n].near and not any(f in nodes[n].flags for f in "sf")}
        mine = [nodes[n] for n in self.taken if nodes[n].ascendancy and "s" not in nodes[n].flags]
        budget = Budget(None, sum(n.points for n in mine), sum(n.special for n in mine), 3 if any("w" in n.flags for n in mine) else 2)
        sets = list(main.values())
        own = {n: (sets.count(n), budget.limit(MAX_LEVEL, n)) for n in range(1, max(budget.sets, *sets, 0) + 1)}
        return (sets.count(0) + max(used for used, _ in own.values()), budget.total(MAX_LEVEL), own,
                sum("f" not in n.flags for n in mine), ASCENDANCY_POINTS)

    def route(self, node):
        """Pasivas por las que se llega a una ya asignada."""
        root = self.tree.starts.get(self.tree.nodes[node].ascendancy or self.class_name)
        return path_to(self.tree, root, self.taken, node) if root is not None else []


# Gemas

def add_skill(data, gem_id):
    skill = {"id": gem_id}
    data["skills"] = [*data.get("skills", []), skill]
    return skill


def add_support(skill, gem_id):
    if len(skill.get("support_skills", [])) < MAX_SOCKETS:
        skill["support_skills"] = [*skill.get("support_skills", []), {"id": gem_id}]


def remove_entry(owner, kind, entry):
    owner[kind] = [e for e in owner[kind] if e is not entry]
    if not owner[kind] and kind == "support_skills":
        del owner[kind]


def replace_gem(entry, gem_id):
    """Cambia la gema y conserva sus niveles. La nota hablaba de la anterior."""
    entry["id"] = gem_id
    entry.pop("additional_text", None)
