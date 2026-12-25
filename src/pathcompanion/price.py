"""Prepara a mano una búsqueda de precio: ordena los modificadores y los traduce a filtros.

Los precios los consulta market.py; la web de trade solo la usa el usuario a mano (ver docs/COMPLIANCE.md).
"""
import re

from pathcompanion.item import plain_line

_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
_OTHER_KINDS = {"implicit", "rune", "enchant"}


def is_explicit(modifier):
    return modifier.kind not in _OTHER_KINDS and not re.search("Implicit|Rune|Enchant", modifier.kind)


def ranked(item):
    """Modificadores de más a menos destacados: afijos primero, mejor tier (T1) y mejor tirada."""
    def key(modifier):
        return (not is_explicit(modifier),
                modifier.tier if modifier.tier is not None else float("inf"),
                -(modifier.roll if modifier.roll is not None else -1))
    return sorted(item.modifiers, key=key)


def search_filters(modifiers, percent=100):
    """[(texto con # en lugar de los números, valor mínimo o None)], con el mínimo al percent % del valor."""
    result = []
    for line in (plain_line(line) for m in modifiers for line in m.lines):
        numbers = [float(n) for n in _NUMBER.findall(line)]
        if re.match(r"Adds \S+ to \S+ ", line) and len(numbers) == 2:
            minimum = sum(numbers) / 2  # el daño añadido se filtra por su media
        else:
            minimum = numbers[0] if numbers else None
        if minimum and minimum > 0:
            minimum = round(minimum * percent / 100, 1 if percent < 100 else 2)
        result.append((_NUMBER.sub("#", line), minimum))
    return result
