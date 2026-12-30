"""Qué pedirle a una pieza nueva para no perder resistencias, daño ni atributos de la que sustituye. Solo calcula.

El daño es una estimación de damage.py, con las habilidades de la build. Las runas de la pieza actual no se cuentan: se vuelven a poner.
"""
from dataclasses import dataclass, field, replace

from pathcompanion.affixes import group_lines, load_data, template, values
from pathcompanion.attributes import ATTRIBUTES, effect_of
from pathcompanion.damage import compare, counts, ignored, weapon_dps, weapon_parts
from pathcompanion.equipment import OFF_HAND, ONE_HAND, TWO_HAND
from pathcompanion.item import Item, Modifier
from pathcompanion.upgrades import ELEMENTS, affix_ladder, line_resistances, maximum_resistances, settle, slot_base

SIDE_LIMIT = 3  # prefijos, igual que sufijos, de una pieza rara
_NOTICED = 0.5  # % de daño: con menos, es el mismo


@dataclass
class Kept:
    lines: list[str]  # todo lo que se le pide a la pieza
    added: list[str] = field(default_factory=list)  # de ello, lo que se añade o se sube para no perder nada
    lost: list[str] = field(default_factory=list)  # lo que se perdería aun así
    missing: dict[str, int] = field(default_factory=dict)  # de los atributos que se buscan, lo que no cabe en ella
    least_dps: int = 0  # el que tiene ahora el arma


def _up(number):
    """El entero siguiente."""
    return int(-(-number // 1))


def _own_lines(item, same_base):
    """Lo que se pierde con la pieza. Con la misma base, el implícito vuelve a estar en la nueva."""
    return [settle(line) for m in item.modifiers if "rune" not in m.kind.lower() and not (same_base and "implicit" in m.kind.lower()) for line in m.lines] if item else []


class _Request:
    """Lo que se le va pidiendo a la pieza, sin pasar de lo que cabe en ella."""

    def __init__(self, item_class, base, lines, level):
        self.item_class, self.base, self.lines, self.level = item_class, base, list(lines), level
        self.known = base in load_data()["bases"].get(item_class, {})
        self.added = []

    def _room(self, tiers):
        sides = [side or next((s for s in ("prefix", "suffix") if (found := affix_ladder(self.item_class, self.base, rows[0], s))), "")
                 for rows, side, _, _ in group_lines(self.item_class, self.base, self.lines, True)]
        side = next(s for s in ("prefix", "suffix") if affix_ladder(self.item_class, self.base, tiers[0].lines[0], s))
        return sides.count(side) < SIDE_LIMIT and len(sides) < 2 * SIDE_LIMIT

    def _put(self, position, text):
        if position is None:
            self.lines.append(text)
        else:
            if self.lines[position] in self.added:
                self.added.remove(self.lines[position])
            self.lines[position] = text
        self.added.append(text)

    def _find(self, line):
        """(tiers que ya pueden salir, posición de la línea que ya lo pide). Sin tiers, esta base no puede tenerlo o no le cabe."""
        if not self.known:
            return [], None
        tiers = [t for t in affix_ladder(self.item_class, self.base, line) or [] if t.level <= self.level]
        position = next((i for i, own in enumerate(self.lines) if template(own) == template(line)), None)
        return tiers if tiers and (position is not None or self._room(tiers)) else [], position

    def more(self, form, amount):
        """Pide «amount» más de algo con un solo número. Devuelve cuánto se consigue."""
        tiers, position = self._find(form.format(1))
        if not tiers:
            return 0
        have = values(settle(self.lines[position]))[0][1] if position is not None else 0
        value = min(_up(have + amount), values(tiers[-1].lines[0])[0][2])
        if value <= have:
            return 0
        self._put(position, form.format(f"{value:g}"))
        return value - have

    def same(self, line):
        """Pide una línea entera, tal como está en la pieza actual. Devuelve si aporta algo."""
        tiers, position = self._find(line)
        if not tiers or position is not None and sum(v[1] for v in values(settle(self.lines[position]))) >= sum(v[1] for v in values(line)):
            return False
        self._put(position, line)
        return True


def _change(me, item, slot, skills):
    """% medio que cambia el daño de las habilidades de la build (o de todas, si no hay ninguna) con esa pieza."""
    found = compare(me, me.equipment | {slot: item}, slot, skills)
    percents = [c.percent if c.percent is not None else -100 for c in [c for c in found if c.wanted] or found if c.percent is not None or not c.usable]
    return sum(percents) / len(percents) if percents else 0


class _Damage:
    """El daño frente al de la pieza actual, sin sus runas."""

    def __init__(self, me, slot, current, own, skills, item_class, base, given):
        self.slot, self.skills, self.current, self.given = slot, skills, current, given
        self.item_class, self.base = item_class, base
        self.martial, rest = weapon_parts(slot, self._piece(own, current)) if slot.startswith("Weapon") else (False, own)
        self.own = [line for line in own if line in rest]
        self.local = [line for line in own if line not in rest]
        self.me = replace(me, equipment=me.equipment | {slot: self._piece(own, current)})

    @staticmethod
    def _piece(lines, like):
        return replace(like, modifiers=[Modifier("", lines=[line]) for line in lines])

    def change(self, lines):
        """% que cambia con una pieza con esas líneas. De un arma de ataque solo se mira lo que no es suyo: lo demás ya lo dice su DPS."""
        if self.martial:
            sample = Item(self.item_class, "Rare", "", self.base, modifiers=[Modifier("", lines=[line]) for line in lines])
            piece = self._piece([*self.local, *weapon_parts(self.slot, sample)[1]], self.current)
        else:
            piece = Item(self.item_class, "Rare", "", self.base, modifiers=[Modifier("", lines=[line]) for line in (*self.given, *lines)])
        return _change(self.me, piece, self.slot, self.skills)

    def worth(self, line):
        """Cuánto daño se pierde sin esa línea."""
        return -_change(self.me, self._piece([own for own in (*self.local, *self.own) if own != line], self.current), self.slot, self.skills)

    def matters(self):
        """Si alguna habilidad depende del DPS de esta arma."""
        gone = {s: i for s, i in self.me.equipment.items() if s != self.slot}
        return any(not c.usable or c.percent is not None and c.percent < -_NOTICED for c in compare(self.me, gone, self.slot, self.skills) if c.wanted or not self.skills)


def _less_maximum(own, new):
    """La resistencia máxima que se perdería. No se pide en la pieza nueva: es rara, y sin ella tampoco hace falta tanta resistencia."""
    before, after = maximum_resistances(own), maximum_resistances(new)
    return [f"{before[name] - after[name]}% maximum {name} Resistance" for name in before if before[name] > after[name]]


def preserve(me, slot, item_class, base, lines, level, need=None, skills=(), extra=None, given=()):
    """Kept con lo que hay que pedirle a una pieza con esas líneas, de esa clase y base, para el hueco.

    «need» es {elemento o "Chaos": puntos que faltan para lo que conviene tener a ese nivel, en negativo si sobran}; sin él no se miran las
    resistencias. Solo se conserva lo que haga falta para llegar a él. «extra» son los atributos que hay que ganar además, y
    «given», lo que ya da el implícito de la base.
    """
    current = me.equipment.get(slot)
    worn_class, worn_base = (current and slot_base(slot, current)) or (current.item_class if current else "", "")
    ask = _Request(item_class, base, lines, max(level, current.level or 0) if current else level)  # lo que ya lleva, se puede encontrar
    found = Kept(ask.lines, ask.added)
    own = _own_lines(current, worn_base == base and not given)
    extra = extra or {}

    def attributes(names):
        for name in names:
            position = ATTRIBUTES.index(name)
            had = effect_of(own).flat[position]
            lost = had + extra.get(name, 0) - effect_of([*ask.lines, *given]).flat[position]
            if lost > 0:
                lost -= ask.more("+{} to " + name, lost)
            if lost > 0 and extra.get(name):
                found.missing[name] = _up(lost)
            elif lost > 0:
                found.lost.append(f"{_up(lost)} {name}")

    def resistances(names):
        for name in names:
            change = line_resistances(own)[name] - line_resistances([*ask.lines, *given])[name]
            lost = min(change, need[name] + change)
            if lost > 0:
                lost -= ask.more("+{}% to " + name + " Resistance", lost)
            if lost > 0:
                found.lost.append(f"{_up(lost)}% {name} Resistance")

    attributes([a for a in ATTRIBUTES if extra.get(a)])  # lo que se busca, lo primero
    if need is not None:
        resistances(ELEMENTS)
        found.lost += _less_maximum(own, ask.lines)
    if current:
        damage = _Damage(me, slot, current, own, skills, item_class, base, given)
        same_kind = damage.martial == (item_class in ONE_HAND | TWO_HAND and weapon_parts(slot, Item(item_class, "Rare", "", base))[0])
        change = damage.change(ask.lines) if same_kind else 0
        if change < -_NOTICED:
            worth = {line: damage.worth(line) for line in damage.own if counts(line)}
            for line in sorted(worth, key=worth.get, reverse=True):
                if change >= -_NOTICED or worth[line] < 0.1:
                    break
                if ask.same(line):
                    change = damage.change(ask.lines)
        if change <= -1:
            found.lost.append(f"about {-change:.0f}% damage")
        if damage.martial and same_kind and damage.matters():
            if (worn_class in ONE_HAND) == (item_class in ONE_HAND):  # a una mano no se le puede pedir lo que da una a dos manos
                found.least_dps = int(weapon_dps(current)[2])
    attributes([a for a in ATTRIBUTES if not extra.get(a)])
    if need is not None and "Chaos" in need:
        resistances(["Chaos"])
    return found


def losses(me, slot, item, need=None, skills=()):
    """Lo que se perdería con una pieza a la que no se le puede pedir nada más, como un único."""
    current = me.equipment.get(slot)
    if not current:
        return []
    own, new, found = _own_lines(current, False), _own_lines(item, False), []
    before, after = line_resistances(own), line_resistances(new)
    for name in need or ():
        change = before[name] - after[name]
        if (lost := min(change, need[name] + change)) >= 1:
            found.append(f"{lost:.0f}% {name} Resistance")
    if need is not None:
        found += _less_maximum(own, new)
    # Lo que hacen muchos únicos no se sabe contar: sin contarlo todo, no se dice nada del daño.
    if not ignored(item) and (item.item_class not in OFF_HAND):
        change = _change(me, item, slot, skills)
        if change <= -1:
            found.append(f"about {-change:.0f}% damage")
    return found + [f"{a - b:.0f} {name}" for name, a, b in zip(ATTRIBUTES, effect_of(own).flat, effect_of(new).flat) if a - b >= 1]
