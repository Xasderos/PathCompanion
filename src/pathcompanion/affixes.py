"""Tiers, rangos y rareza de los modificadores, con los datos de assets/mods.json (ver assets/mods-LICENSE.md)."""
import functools
import json
import re
from dataclasses import dataclass, field

from pathcompanion.db import ROOT

_N = r"-?\d+(?:\.\d+)?"
_VALUE = re.compile(rf"({_N})?\(({_N})-({_N})\)|((?<!\d)-?\d+(?:\.\d+)?)")
_OTHER_KINDS = {"implicit", "rune", "enchant"}


@dataclass
class Tier:
    name: str
    level: int
    lines: list[str]
    weight: float | None = None


@dataclass
class Ladder:
    """Todos los tiers que un modificador puede tener en esta base, de peor a mejor."""
    tiers: list[Tier]
    index: int  # el del objeto
    offset: int = 0  # diferencia con la numeración del juego, que es la que manda
    chance: float | None = None  # probabilidad de que un afijo nuevo salga con este tier o mejor

    def number(self, index):
        return len(self.tiers) - index + self.offset

    @property
    def total(self):
        return self.number(0)


@dataclass
class Pool:
    prefix: list[list[Tier]] = field(default_factory=list)
    suffix: list[list[Tier]] = field(default_factory=list)


@functools.cache
def load_data():
    return json.loads((ROOT / "assets" / "mods.json").read_text("utf-8"))


@functools.cache
def load_craft():
    """Esencias y modificadores que no salen al azar (ver scripts/build_craft.py)."""
    return json.loads((ROOT / "assets" / "craft.json").read_text("utf-8"))


def values(line):
    """[(valor o None, mínimo, máximo)] de cada número de una línea, del juego o de los datos."""
    result = []
    for rolled, low, high, fixed in _VALUE.findall(line):
        if fixed:
            result.append((float(fixed),) * 3)
        else:
            low, high = sorted((float(low), float(high)))
            result.append((float(rolled) if rolled else None, low, high))
    return result


def template(line):
    """Forma común de una línea, con # en lugar de cada número."""
    return re.sub(r"[+-]?#", "#", _VALUE.sub("#", line.split(" — ")[0])).strip().lower()


def base_name(item):
    """Base del objeto. En los mágicos va dentro del nombre."""
    bases = load_data()["bases"].get(item.item_class, {})
    for text in (item.base, item.name):
        if text in bases:
            return text
    return max((b for b in bases if b in (item.base or item.name)), key=len, default=item.base)


def find_pool(item):
    data = load_data()
    index = data["bases"].get(item.item_class, {}).get(base_name(item))
    return load_pool(index) if index is not None else None


@functools.cache
def load_pool(index):
    data = load_data()

    def tier(name, weight):
        affix, level, text = data["mods"][name]
        return Tier(affix, level, text.split("\n"), weight)

    return Pool(**{kind: [[tier(*t) for t in ladder] for ladder in ladders] for kind, ladders in data["pools"][index].items()})


def find_ladder(modifier, pool, item_level=None):
    """Ladder del modificador, o None si no es un afijo normal de esta base."""
    kind = "prefix" if "Prefix" in modifier.kind else "suffix" if "Suffix" in modifier.kind else None
    if not pool or not kind or not modifier.name:
        return None
    wanted = sorted(map(template, modifier.lines))
    for tiers in getattr(pool, kind):
        for index, tier in enumerate(tiers):
            if tier.name == modifier.name and sorted(map(template, tier.lines)) == wanted:
                ladder = Ladder(tiers, index)
                if modifier.tier is not None:
                    ladder.offset = modifier.tier - ladder.number(index)
                    if ladder.number(len(tiers) - 1) < 1:
                        return None  # los datos no cuadran con el juego
                ladder.chance = _chance(getattr(pool, kind), tiers, index, item_level)
                return ladder
    return None


def _chance(ladders, tiers, index, item_level):
    level = max(item_level or 100, tiers[index].level)
    if tiers[index].weight is None:
        return None
    total = sum(t.weight or 0 for ladder in ladders for t in ladder if t.level <= level)
    return sum(t.weight or 0 for t in tiers[index:] if t.level <= level) / total if total else None


def is_explicit(modifier):
    return modifier.kind not in _OTHER_KINDS and not re.search("Implicit|Rune|Enchant", modifier.kind)


def ranked(item):
    """[(modificador, Ladder o None)] de mejor a peor.

    Los afijos van primero, ordenados por lo difícil que es conseguirlos. Si falta el peso de alguno,
    todos se ordenan por tier, porque las dos medidas no se pueden mezclar. A igualdad, por tirada.
    """
    pool = find_pool(item)
    pairs = [(m, find_ladder(m, pool, item.level)) for m in item.modifiers]
    tiered = [ladder for m, ladder in pairs if is_explicit(m) and m.tier is not None]
    by_chance = bool(tiered) and all(ladder and ladder.chance is not None for ladder in tiered)

    def key(pair):
        modifier, ladder = pair
        infinite = float("inf")
        measure = ladder.chance if by_chance and ladder else modifier.tier if modifier.tier is not None else infinite
        return not is_explicit(modifier), measure, -(modifier.roll if modifier.roll is not None else -1)

    return sorted(pairs, key=key)
