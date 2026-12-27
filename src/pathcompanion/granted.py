"""Las habilidades que dan un objeto, la ascendencia o el propio tipo de arma: abren sus huecos con su nivel, sin orbes. Solo calcula.

De las bases y los únicos lo dice assets/granted.tsv, que genera scripts/build_granted.py. Origen en assets/tree-LICENSE.md.
"""
import re
from dataclasses import dataclass, replace

from pathcompanion.passives import find_gem, load_rows, load_tree
from pathcompanion.upgrades import item_lines, slot_base

# Hueco: (nivel de la habilidad que lo abre, nivel del personaje al que corresponde).
OPENS = {3: (10, 36), 4: (15, 64), 5: (20, 90)}
_ITEM = re.compile(r"Grants Skill: Level \(?(\d+)[^ ]* (.+)")  # sin nivel («Parry»), sube con el personaje: la reconoce _own
_NODE = re.compile(r"Grants Skill: (.+)")
_loaded = {}


@dataclass
class Grant:
    by: str  # lo que la da; vacío si no se sabe o es de cualquier arma de su clase
    owned: bool  # si el personaje ya la tiene
    item: bool = False  # si la da un objeto: su nivel es el del objeto. Las demás suben con el personaje
    level: int = 0  # el que tiene ahora; 0 si no se conoce

    def opens(self, number, now):
        """Nivel de personaje desde el que se cuenta con un hueco; 0 si ya."""
        if number < min(OPENS):
            return 0
        needed, character = OPENS[min(number, max(OPENS))]
        return 0 if self.level >= needed or character <= now else character

    def explain(self, number):
        """Qué hace falta para tener ese hueco, o "" si nada."""
        if number < min(OPENS):
            return ""
        needed, _ = OPENS[min(number, max(OPENS))]
        if not self.item:
            return f"Opens by itself at skill level {needed}, as you level up"
        have = f" (yours is {self.level})" if self.level else ""
        return "" if self.level >= needed else f"Opens by itself at skill level {needed}: use an item that grants it at that level{have}"


def _clean(name):
    """El nombre de la gema: algunos objetos y pasivas lo alargan."""
    return name.strip().removesuffix(" Minion").partition(",")[0]


def _listed(name):
    if "items" not in _loaded:
        _loaded["items"] = {key: names.split("|") for key, names in load_rows("granted.tsv")}
    return [_clean(skill) for skill in _loaded["items"].get(name, [])]


def item_grants(slot, item):
    """{habilidad: nivel} de las que da un objeto; 0 si no se conoce."""
    base = slot_base(slot, item)
    found = {name: 0 for key in (item.name, item.base, base[1] if base else "") for name in _listed(key)}
    return found | {_clean(m[2]): int(m[1]) for line in item_lines(item) if (m := _ITEM.fullmatch(line))}


def _own(gem):
    """Si no es una gema que se pueda grabar, porque no exige atributos: ataques básicos, ascendencias y efectos de objetos."""
    return bool(gem) and not gem.kind and not any(gem.weights)


def grants(me, wanted=(), rows=()):
    """{nombre de la habilidad: Grant}. «wanted»: identificadores de las gemas de la build; «rows»: [líneas] de cada pieza de la build."""
    found = {}
    for gem in filter(_own, map(find_gem, (*(s.gem for s in me.skills), *wanted))):
        found[gem.name] = Grant("", True)
    tree = load_tree()
    passives = [(node, 0, info.name, info.stats) for node, info in tree.nodes.items() if info.ascendancy]
    passives += [(node, option, *text) for (node, option), text in tree.variants.items() if isinstance(option, int) and tree.nodes[node].ascendancy]
    for node, option, title, stats in passives:
        for stat in stats.split("; "):
            if not (m := _NODE.fullmatch(stat)) or (name := _clean(m[1])) not in found:
                continue
            owned = node in me.passives and option in (0, me.choices.get(node, 0))
            if owned or not (found[name].by and found[name].owned):  # varias opciones pueden dar la misma
                found[name] = Grant(f"{title}, an option of {tree.nodes[node].name}" if option else title, owned)
    for lines in rows:
        for line in lines:
            m = _ITEM.fullmatch(line)
            for name in [_clean(m[2])] if m else _listed(line):
                found[name] = Grant(lines[0], False, True)
    levels = {}
    for skill in me.skills:
        if gem := find_gem(skill.gem):
            levels[gem.name] = max(skill.level, levels.get(gem.name, 0))
    for slot, item in me.equipment.items():
        for name, level in item_grants(slot, item).items():
            if not (name in found and found[name].owned and found[name].item and found[name].level >= level):
                found[name] = Grant(f"{slot}: {item.name or item.base}", True, True, level or levels.get(name, 0))
    return found


@dataclass
class Option:
    level: int  # desde el que la pide la build
    choice: int
    title: str
    skill: str  # la que pide la build y da esta opción


def asked_options(wanted, ascendancy, now=0, chosen=None):
    """({pasiva: [Option]}, {habilidad: (pasiva, la que se elige)}) de las pasivas de ascendencia que dan a elegir entre varias habilidades.

    Un .build no dice la opción: se deduce de sus habilidades, «wanted». Si pide a la vez las de dos opciones, que es imposible, se elige la que
    lleva más gemas de asistencia y, si empatan, la que ya se tiene; las otras son las del segundo resultado. «chosen»: opciones del personaje.
    """
    tree, offers = load_tree(), {}
    for (node, choice), (title, stats) in tree.variants.items():
        if isinstance(choice, int) and ascendancy and tree.nodes[node].ascendancy == ascendancy:
            for stat in stats.split("; "):
                if m := _NODE.fullmatch(stat):
                    offers.setdefault(node, []).append((choice, title, _clean(m[1])))
    found, left = {}, {}
    for node, options in offers.items():
        asked = [(item, option) for item in wanted if (gem := find_gem(item.entry["id"])) for option in options if option[2] == gem.name]
        before = (chosen or {}).get(node, 0)
        for level in sorted({max(now, item.start) for item, _ in asked}):
            active = [(len(item.entry.get("support_skills", [])), option[0] == before, option) for item, option in asked if item.start <= level <= item.end]
            if active:
                choice, title, skill = max(active, key=lambda a: a[:2])[2]
                if node not in found or choice != before:
                    found.setdefault(node, []).append(Option(level, choice, title, skill))
                before = choice
        kept = {o.skill for o in found.get(node, ())}
        left |= {option[2]: (node, found[node][-1]) for _, option in asked if node in found and option[2] not in kept}
    return found, left


def needing(me):
    """Las habilidades del personaje para mirar los atributos: la que da un objeto no exige los de su gema, pero sus gemas de asistencia sí."""
    given = grants(me)
    return [replace(s, gem="") if (gem := find_gem(s.gem)) and gem.name in given and given[gem.name].item else s for s in me.skills]
