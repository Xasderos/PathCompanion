"""Qué runas pide la build en cada pieza y cuáles más baratas poner mientras tanto. Solo calcula.

Los datos son assets/augments.tsv, que genera scripts/build_tree.py: el grado va de 1, las «Lesser», a 4, las «Perfect»; 0 si no tiene varios.
"""
from dataclasses import dataclass

from pathcompanion.affixes import template, values
from pathcompanion.equipment import ONE_HAND, TWO_HAND
from pathcompanion.passives import load_rows

MAX_SOCKETS = 4
_CASTER = {"Wands": ("wand", "caster"), "Staves": ("staff", "caster"), "Sceptres": ("sceptre", "caster")}
_ARMOUR = {"Helmets": ("helmet",), "Body Armours": ("body armour",), "Gloves": ("gloves",), "Boots": ("boots",), "Foci": ("focus",),
           "Tower Shields": ("shield", "tower shield"), "Crest Shields": ("shield", "crest shield"), "Bucklers": ("shield", "buckler"), "Targes": ("shield", "targe")}
_MARTIAL = {"One Hand Maces": "one hand mace", "Two Hand Maces": "two hand mace", "One Hand Swords": "one hand sword", "Two Hand Swords": "two hand sword",
            "Bows": "bow", "Crossbows": "crossbow", "Spears": "spear", "Quarterstaves": "quarterstaff", "Daggers": "dagger", "Talismans": "talisman", "Traps": "trap"}
_loaded = []


@dataclass(frozen=True)
class Augment:
    name: str
    family: str
    grade: int
    level: int
    kind: str
    lines: tuple[str, ...]

    @property
    def text(self):
        return " · ".join(self.lines)

    @property
    def hard(self):
        """Las «Perfect» y las que solo hay de un tipo cuestan mucho más que las otras."""
        return self.grade in (0, 4)


@dataclass(frozen=True)
class Wanted:
    count: int
    rune: Augment

    @property
    def title(self):
        return f"{self.count}× {self.rune.name}" if self.count > 1 else self.rune.name


def _kinds(item_class):
    """Los tipos de pieza de los datos que valen para esa clase; vacío si no tiene huecos."""
    if item_class in _CASTER:
        return _CASTER[item_class]
    if item_class in _ARMOUR:
        return "armour", *_ARMOUR[item_class]
    return ("weapon", _MARTIAL.get(item_class, "")) if item_class in ONE_HAND | TWO_HAND else ()


def fitting(item_class):
    if not _loaded:
        _loaded.extend(Augment(name, family, int(grade), int(level), kind, tuple(lines.split(" | ")))
                       for name, family, grade, level, kind, lines in load_rows("augments.tsv"))
    kinds = _kinds(item_class)
    return [a for a in _loaded if a.kind in kinds]


def _amount(line):
    return [sum(v[1:]) / 2 for v in values(line)]


def _times(line, wanted):
    """Cuántas veces hay que poner una línea para sumar la pedida, o 0 si no cuadra."""
    pairs = list(zip(_amount(line), _amount(wanted)))
    if not pairs:
        return 1
    times = {round(have / one, 3) for one, have in pairs if one}
    count = next(iter(times)) if len(times) == 1 else 0
    return int(count) if count == int(count) and 1 <= count <= MAX_SOCKETS else 0


def asked(rows, item_class):
    """[Wanted] de las líneas que dan las runas en la pieza de la build. El juego suma las iguales en una sola línea."""
    found, left = [], list(rows)
    options = fitting(item_class)
    for augment in options:  # también puede decirlas por su nombre
        if count := sum(row.casefold() == augment.name.casefold() for row in left):
            found.append(Wanted(count, augment))
            left = [row for row in left if row.casefold() != augment.name.casefold()]
    while left:
        line = left.pop(0)
        if line.startswith("Bonded"):  # solo lo aprovecha quien tiene la pasiva: es otra línea de una runa que ya está
            continue
        same = [a for a in options if any(template(own) == template(line) for own in a.lines)]
        fits = []
        for augment in same:
            own = next(own for own in augment.lines if template(own) == template(line))
            rest = [template(o) for o in augment.lines if o != own]
            if (count := _times(own, line)) and all(any(template(row) == other for row in left) for other in rest):
                fits.append((count, augment.grade == 0, augment.name, augment, rest))
        if fits:
            count, _, _, augment, rest = min(fits, key=lambda f: f[:3])
            left = [row for row in left if template(row) not in rest]
        else:  # mezcla de grados, o un efecto aumentado: las que se acercan más
            same = [a for a in same if a.grade and _amount(a.lines[0]) and _amount(a.lines[0])[0]]
            if not same or not _amount(line):
                continue
            augment = max(same, key=lambda a: a.grade)
            count = min(MAX_SOCKETS, max(1, int(_amount(line)[0] / _amount(augment.lines[0])[0] + 0.95)))
        found.append(Wanted(count, augment))
    return found


def cheaper(rune, item_class, level):
    """La de su familia que se puede poner ya sin gastar en una de las caras: siempre por debajo de la definitiva. None si no hay."""
    options = [a for a in fitting(item_class) if a.family == rune.family and rune.grade and a.kind == rune.kind and a.grade < min(rune.grade, 4) and a.level <= level]
    return max(options, key=lambda a: a.grade, default=None)


def usual(item_class, words, level):
    """Una sencilla que siempre ayuda, cuando la build no dice ninguna: vida en la armadura y daño en las armas. None si no tiene huecos."""
    if not _kinds(item_class):
        return None
    family = "Body Rune"
    if item_class in ONE_HAND | TWO_HAND:
        elements = {"fire": "Desert Rune", "cold": "Glacial Rune", "lightning": "Storm Rune"}
        best = max(elements, key=lambda e: words.get(e, 0))
        family = elements[best] if words.get(best, 0) > words.get("physical", 0) else "Iron Rune"
    return max((a for a in fitting(item_class) if a.family == family and a.grade < 4 and a.level <= level), key=lambda a: a.grade, default=None)
