"""Lo que hace cada gema, de assets/gemtext.tsv, que genera scripts/build_gemtext.py. Origen en assets/tree-LICENSE.md.

Columnas: gema, etiquetas, descripción y una por efecto; o gema, «=» y la gema que tiene ese mismo texto. En un efecto, «#» empieza el título de
una parte y «{8*2|9|11}» son los valores por nivel: 8 en los dos primeros, 9 en el tercero y 11 desde el cuarto.
"""
import re
from dataclasses import dataclass

from pathcompanion.passives import all_gems, load_rows

LEVEL = 20  # el que se enseña si no se sabe el de la gema
_loaded = {}


@dataclass
class GemText:
    tags: str
    description: str
    effects: list[str]  # los títulos empiezan por «#»
    scales: bool  # si los efectos cambian con el nivel de la gema


def _at_level(line, level):
    def pick(match):
        left = level
        for run in match[1].split("|"):
            value, count = re.fullmatch(r"(.*?)(?:\*(\d+))?", run).groups()
            left -= int(count or 1)
            if left <= 0:
                break
        return value

    return re.sub(r"\{([^{}]*)\}", pick, line).replace(" \\n ", "\n")


def gem_text(gem_id, level=0):
    """Lo que hace una gema a ese nivel, o None si no se conoce."""
    if "text" not in _loaded:
        _loaded["text"] = {key: row for key, *row in load_rows("gemtext.tsv")}
    row = _loaded["text"].get(gem_id.rsplit("/", 1)[-1])
    if row and row[0] == "=":
        row = _loaded["text"][row[1]]
    if not row:
        return None
    tags, description, *effects = row
    lines = [line for line in (_at_level(effect, max(1, level or LEVEL)) for effect in effects) if line]
    # Un título sin efectos a este nivel sobra.
    lines = [line for line, following in zip(lines, [*lines[1:], "#"]) if not (line.startswith("#") and following.startswith("#"))]
    return GemText(tags, description, lines, any("{" in effect for effect in effects))


def gem_named(text):
    """Identificador de la gema que nombra una línea del plan, como «Add Rage I», o ""."""
    if "names" not in _loaded:
        # Con nombres repetidos, la que no es de un objeto único.
        gems = sorted((g for g in all_gems() if g.id), key=lambda g: ("Unique" in g.id, len(g.id), g.id), reverse=True)
        _loaded["names"] = {gem.name: gem.id for gem in gems}
    names = _loaded["names"]
    return names.get(text) or names.get(re.sub(r"^(?:Get|Adjust|Add|Remove|Meanwhile:|.+: get) ", "", text), "")
