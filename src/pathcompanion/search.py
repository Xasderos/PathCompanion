"""Búsqueda adaptativa: elige entre objetos con precio los que se parecen en los modificadores marcados."""
import re
from dataclasses import dataclass

from pathcompanion.price import search_filters

LOWER_PERCENTS = (80, 60)


@dataclass
class Comparable:
    name: str
    price: float  # en exalted
    ratios: dict[str, float]  # modificador que comparte con el objeto: su valor entre el del objeto
    seen: bool = False  # anotado por el usuario, no recibido de un servicio


@dataclass
class Found:
    matches: list[Comparable]  # de más barato a más caro
    percent: int
    used: list
    dropped: list

    @property
    def price(self):
        middle = len(self.matches) // 2
        return (self.matches[middle].price + self.matches[~middle].price) / 2


def normalize(text):
    """Forma común de un modificador, venga del juego o de StashSage."""
    return re.sub(r"[+-]?(?:\d+(?:\.\d+)?|#)", "#", text).strip().lower()


def add_values(pairs):
    """{modificador: valor o None}; suma los repetidos."""
    result = {}
    for text, value in pairs:
        key = normalize(text)
        if value is not None:
            value = float(value) + (result.get(key) or 0)
        result[key] = value if value is not None else result.get(key)
    return result


def item_values(item):
    return add_values(search_filters(item.modifiers))


def ratios(theirs, mine):
    """Los modificadores sin número, o con valor negativo, solo cuentan como presentes."""
    return {key: theirs[key] / value if value and value > 0 and theirs[key] is not None else 1.0
            for key, value in mine.items() if key in theirs}


def search(modifiers, comparables, percent=100, wanted=3, adapt=True):
    """Found o None. modifiers va de más a menos importante.

    Si no hay bastantes resultados, baja el mínimo y después quita modificadores, primero los que
    nadie tiene y luego los menos importantes, sin bajar nunca de la mitad de los marcados.
    """
    if not modifiers:
        return None
    keys = [[normalize(text) for text, _ in search_filters([m])] for m in modifiers]

    def matching(indexes, minimum):
        needed = [key for i in indexes for key in keys[i]]
        return [c for c in comparables if all(c.ratios.get(key, float("-inf")) >= minimum / 100 - 1e-9 for key in needed)]

    def result(indexes, minimum, matches):
        return Found(sorted(matches, key=lambda c: c.price), minimum, [modifiers[i] for i in indexes],
                     [m for i, m in enumerate(modifiers) if i not in indexes])

    percents = [percent, *(p for p in LOWER_PERCENTS if p < percent)] if adapt else [percent]
    active = list(range(len(modifiers)))
    if adapt:
        active = [i for i in active if matching([i], percents[-1])]
    best = None
    while active and len(active) >= len(modifiers) / 2:
        for minimum in percents:
            matches = matching(active, minimum)
            if matches and (best is None or len(matches) > len(best.matches)):
                best = result(active, minimum, matches)
            if len(matches) >= wanted:
                return best
        if not adapt:
            break
        active = active[:-1]
    return best
