"""Dónde encajan en el plan los objetos inspeccionados que guarda el usuario: ahora, más adelante o en ningún sitio. Solo calcula."""
from dataclasses import dataclass, field, replace
from hashlib import sha1

from pathcompanion.affixes import base_name
from pathcompanion.attributes import Coming, Outfit, Worn, put, wear
from pathcompanion.item import Item
from pathcompanion.upgrades import item_lines, modifiers_met
from pathcompanion.verdict import judge, listed, other_hand, required_level

PREFIX = "kept:"  # de las claves de sus pasos


@dataclass
class View:
    """Lo que hace falta de un plan, también mientras se está haciendo."""
    targets: dict
    outfit: Outfit
    skills: list[str]


@dataclass
class Fit:
    raw: str
    item: Item
    text: str  # cuándo ponérselo o por qué no
    useful: bool = False  # si mejora lo que lleva: aunque aún no quepa, puede valer la pena guardarlo
    placed: bool = False  # si es un paso del plan
    slot: str = ""
    level: int = 0
    index: int = 0  # estado del árbol desde el que se lleva; 0, ya
    final: bool = False  # si completa lo que pide la build en ese hueco
    named: bool = False  # si además es su misma pieza
    until: str = ""  # la pieza de la build a la que espera
    replaces: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)  # qué cambia con él
    piece: Worn | None = None

    @property
    def key(self):
        return f"{PREFIX}{self.slot}:{sha1(self.raw.encode()).hexdigest()[:12]}"

    @property
    def coming(self):
        return Coming(self.key, self.slot, self.piece, self.index, self.index == 0, self.level)


def is_named(item, target):
    """Si es la misma pieza de la build, no otra que cumple lo que pide."""
    return bool(target) and item.rarity in ("Rare", "Unique") and item.name.casefold() == (target.unique or target.title).casefold()


def is_final(item, slot, target):
    """Si con ella ya no hace falta la de la build: es la misma o una rara con todo lo que pide."""
    return is_named(item, target) or bool(target and not target.unique and target.own) \
        and len(modifiers_met(target.own, slot, target.base, item, target.match)) == len(target.own)


def worn_at(worn, fits, index):
    """El equipo en un estado del árbol, con los objetos guardados que ya se lleven entonces."""
    for fit in sorted((f for f in fits if f.placed and f.index <= index), key=lambda f: f.index):
        worn = put(worn, fit.slot, fit.piece)
    return worn


def place(items, me, view, goal, quests=None):
    """[Fit] de cada objeto de {texto: Item}, contando con los demás. No cambia nada de lo que recibe.

    Primero elige lo que ya se puede llevar, de lo que más mejora a lo que menos, y después lo de más adelante, por nivel. Cada uno se
    compara con lo que se llevaría entonces, así que de dos para el mismo hueco solo queda el que aporte algo.
    """
    outfit = view.outfit
    before = outfit.worn, outfit.coming
    outfit.coming = [c for c in outfit.coming if not c.key.startswith(PREFIX)]
    try:
        return _place(items, me, replace(view, targets=dict(view.targets)), goal, quests)
    finally:
        outfit.worn, outfit.coming = before


def _place(items, me, view, goal, quests):
    outfit, worn, found = view.outfit, view.outfit.worn, {}
    left = dict(items)

    def options(raws):
        """[(Verdict, texto)] de los huecos en los que mejoran algo, y apunta el motivo de los que no."""
        useful = []
        for raw in raws:
            # Al nivel en que se llevará: las resistencias que hacen falta suben con él.
            then = replace(me, level=max(me.level, required_level(left[raw])))
            verdicts = judge(left[raw], then, view, goal, quests)
            good = [v for v in verdicts if v.useful]
            useful += [(v, raw) for v in good]
            if not good:
                found[raw] = Fit(raw, left[raw], verdicts[0].title if verdicts else "Your plan does not cover this kind of item")
        return sorted(useful, key=lambda o: (not is_final(left[o[1]], o[0].slot, view.targets.get(o[0].slot)), -o[0].gain))

    def accept(raws, latest):
        """Coloca el mejor de esos objetos, si alguno se puede llevar a tiempo. Devuelve si lo ha hecho."""
        nonlocal me
        tried = set()
        for verdict, raw in options(raws):
            fit = _fit(raw, left[raw], verdict, me, view, worn, found.values())
            if fit.placed and fit.index <= latest:
                found[raw] = fit
                equipment = me.equipment | {fit.slot: fit.item}
                if other_hand(fit.item, fit.slot, me):
                    equipment.pop(fit.slot.replace("Weapon 1", "Weapon 2"))
                me = replace(me, equipment=equipment)
                if fit.named:
                    view.targets[fit.slot] = replace(view.targets[fit.slot], owned=True)
                outfit.worn = worn_at(worn, found.values(), len(outfit.states))
                del left[raw]
                return True
            if raw not in tried:  # si no cabe en ninguno, el motivo es el de su mejor hueco
                tried.add(raw)
                found[raw] = fit
        return False

    while accept([raw for raw, item in left.items() if required_level(item) <= me.level], 0):
        pass
    last = len(outfit.states)
    for raw in sorted(left, key=lambda r: required_level(left[r])):
        accept([raw], last)
    return [found[raw] for raw in items]


def _fit(raw, item, verdict, me, view, worn, others):
    outfit, slot, target = view.outfit, verdict.slot, view.targets.get(verdict.slot)
    piece = wear(item.name or item.base, item.item_class, base_name(item), item_lines(item))
    fit = Fit(raw, item, "", True, slot=slot, piece=piece, final=is_final(item, slot, target), named=is_named(item, target), replaces=verdict.current,
              lines=[(text, detail) for text, detail, _ in verdict.lines])
    fit.until = target.title if target and not fit.final and not target.owned else ""
    states, level = outfit.states, required_level(item)
    first = next((i for i, s in enumerate(states) if s.level >= level), len(states) - 1) if level > me.level else 0

    def lack(index):
        """Lo que falta por culpa de esta pieza. Descuenta las pasivas de atributo sin elegir."""
        base = worn_at(worn, others, index)
        had = outfit.lack(base, index, index, True)
        return {a: n for a, n in outfit.lack(put(base, slot, piece), index, index, True).items() if n > had.get(a, 0)}

    ready = len(states)
    while ready > first and not (missing := lack(ready - 1)):
        ready -= 1
    if ready == len(states):
        fit.text = f"You would lack {listed(missing)} to wear everything" if listed(missing) else "Your passives do not let you hold it with your other weapon"
        return fit
    if worse := outfit.ahead(put(outfit.worn, slot, piece), slot)[0]:
        coming, more = worse[0]
        fit.text = f"You would lack {listed(more)} later, for {coming.piece.name}" if listed(more) else f"You could not hold it later with {coming.piece.name}"
        return fit
    # Si ya cabe con las pasivas de justo antes, basta con llegar al nivel que exige.
    exact = ready and ready == first and level > me.level and not lack(ready - 1)
    fit.placed, fit.index, fit.level = True, ready, max(level, states[ready].level if ready and not exact else 0, me.level)
    when = f"at level {fit.level}" if fit.level > me.level else "after reassigning passives" if ready else "now"
    fit.text = f"Equip it {when} in {slot}" + (f", until you get {fit.until}" if fit.until else ": it is the piece your build uses" if fit.named else ": it has everything your build asks for" if fit.final else "")
    return fit
