"""Convierte una build de Path of Building en el contenido de un .build, para usarla como objetivo del plan.

Sigue la forma en que lo exporta el propio Path of Building. Lo que el formato no admite (joyas y metagemas) va en la descripción.
Si GGG lo admite algún día, el cambio empieza en goal_data: ver «Pendiente» en CLAUDE.md.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import base_name
from pathcompanion.attributes import ATTRIBUTES
from pathcompanion.gems import is_meta, meta_lines
from pathcompanion.goalmodel import rare_name, slot_classes
from pathcompanion.item import Item
from pathcompanion.passives import MAX_LEVEL, find_gem, is_support, load_tree, points_at
from pathcompanion.plan import SLOTS, gem_name
from pathcompanion.pob import Build, PobError, parse_pob_item
from pathcompanion.upgrades import find_base, item_lines

_PLACES = {}  # hueco -> (inventory_id, slot_x)
for _place, _slot in SLOTS.items():
    _PLACES.setdefault(_slot, _place)


_CHOICES = {f"Allocate {name}" for name in ATTRIBUTES}
MAX_NOTES = 20_000  # caracteres: una guía larga entera, sin que el archivo crezca sin límite
_LEVELS = re.compile(r"\bl(?:e?ve?)?ls?\b\D{0,3}(\d{1,3})\s*(?:-|–|to)\s*(\d{1,3})\b", re.IGNORECASE)


@dataclass
class Stage:
    """Una versión de la build para una parte de la subida de nivel."""
    name: str
    level: int  # desde el que se usa, hasta el de la siguiente
    build: Build


@dataclass
class Suggestion:
    tree: int  # posición en la exportación
    name: str
    level: int
    fits: bool  # si parece una etapa anterior a la build final, y no una alternativa


@dataclass
class _Contents:
    passives: list
    skills: list
    metas: list
    gear: list
    jewels: list
    comments: list  # notas de huecos y de metagemas, que no caben en su elemento
    notes: list = field(default_factory=list)


def goal_data(build, name, earlier=(), level=1, text=""):
    """(contenido del .build, [avisos de lo que no se ha podido llevar tal cual])

    «earlier» son las etapas anteriores, que se usan hasta que empieza la siguiente; «level», cuándo empieza la build final; «text», las
    notas generales del autor.
    """
    stages = [*earlier, Stage("", level if earlier else 1, build)]
    levels = [stage.level for stage in stages]
    if any(second <= first for first, second in zip(levels, levels[1:])):
        raise PobError("Each stage has to start at a higher level than the one before it.")
    ends = [*(start - 1 for start in levels[1:]), MAX_LEVEL]
    spans = list(zip(levels, ends))
    contents = [_contents(stage.build) for stage in stages]
    last = contents[-1]
    if not any((last.passives, last.skills, last.metas, last.gear)):
        raise PobError("This build is empty: it has no passives, skills or gear.")
    data = {"name": name.strip()}
    if ascendancy := load_tree().find_ascendancy(build.ascendancy):
        data["ascendancy"] = ascendancy
    data["passives"] = _merge([c.passives for c in contents], spans)
    data["skills"] = _merge([c.skills for c in contents], spans)
    data["inventory_slots"] = _merge([c.gear for c in contents], spans)

    lines = [f"Stages: {', '.join(f'{s.name or 'final build'} ({start}-{end})' for s, (start, end) in zip(stages, spans))}"] if earlier else []
    for content, (start, end) in zip(contents[:-1], spans):
        # Con otro comienzo de línea, el plan no las toma por las de la build final.
        lines += [f"Levels {start}-{end}: {line}" for line in (*meta_lines(content.metas), *content.jewels, *content.comments)]
    lines += [*meta_lines(last.metas), *last.jewels, *last.comments]
    notes = list(dict.fromkeys(note for content in contents[::-1] for note in content.notes))
    if text:
        lines += ["", _braceless(text[:MAX_NOTES])]
        if len(text) > MAX_NOTES:
            notes.append("The notes are very long: only the first part is included.")
    if lines:
        data["description"] = "\n".join(lines).strip()
    if any(c.jewels for c in contents):
        notes.append("The .build format does not support jewels: they are listed in the description.")
    if any(c.metas for c in contents):
        notes.append("The .build format does not support meta gems: they are listed in the description, and the plan counts them.")
    return data, notes


def _contents(build):
    notes = []
    passives = _passives(build, notes)
    skills, metas = _skills(build, notes)
    gear, jewels = _gear(build)
    inside = {gem["id"] for meta in metas for gem in (meta, *meta.get("support_skills", []))}
    comments = [f"{owner if owner in _PLACES else gem_name(owner)}: {_braceless(text)}" for owner, text in build.comments.items()
                if isinstance(owner, str) and (owner in _PLACES or _identifier(owner) in inside)]
    return _Contents(passives, skills, metas, gear, jewels, comments, notes)


def _merge(lists, spans):
    """Une los elementos de cada etapa. Lo que no cambia de una a otra es un solo elemento con todos sus niveles y su última nota."""
    found, open_ = [], []
    for entries, (start, end) in zip(lists, spans):
        now = []
        for entry in entries:
            same = next((run for run in open_ if _bare(run[0]) == _bare(entry)), None)
            if same:
                open_.remove(same)
                same[0], same[2] = same[0] | entry, end
            else:
                same = [entry, start, end]
                found.append(same)
            now.append(same)
        open_ = now
    return [entry if (start, end) == (1, MAX_LEVEL) else entry | {"level_interval": [start, end]} for entry, start, end in found]


def _bare(entry):
    """El elemento sin las notas del autor. El texto de una pieza y el atributo elegido en una pasiva no son notas."""
    if "inventory_id" in entry:
        return entry
    bare = {key: value for key, value in entry.items() if key != "additional_text"}
    if "support_skills" in bare:
        bare["support_skills"] = [_bare(gem) for gem in bare["support_skills"]]
    first = entry.get("additional_text", "").partition("\n")[0]
    return bare | ({"attribute": first} if first in _CHOICES else {})


def suggest_stages(export, final):
    """([Suggestion] de los demás árboles, nivel al que empieza la build final).

    Sale de los niveles que diga su nombre («Level 1-30») o, si no, de los puntos: una etapa acaba cuando el personaje ya puede tener su árbol.
    """
    target = export.build(tree=final)
    ready, found = _ready_at(target), []
    for tree, name in enumerate(export.sets["tree"]):
        build = export.build(tree=tree)
        if tree == final or build.class_name != target.class_name or not build.passives:
            continue
        stated = _LEVELS.search(name)
        start, end = map(int, stated.groups()) if stated else (0, _ready_at(build))
        found.append((end, start, tree, name))
    suggestions, previous = [], 0
    for end, start, tree, name in sorted(found):
        level = max(1, start or previous + 1)
        fits = previous < level <= end < (ready if not start else MAX_LEVEL)
        suggestions.append(Suggestion(tree, name, min(level, MAX_LEVEL), fits))
        if fits:
            previous = end
    return suggestions, previous + 1


def _ready_at(build):
    """Primer nivel con puntos para todo el árbol, sin contar la ascendencia."""
    nodes = load_tree().nodes
    sets = [s for n, s in build.passives.items() if n in nodes and not nodes[n].ascendancy and nodes[n].near and not any(f in nodes[n].flags for f in "sf")]
    used = sets.count(0) + max(sets.count(number) for number in (1, 2, 3))
    return next((level for level in range(1, MAX_LEVEL) if points_at(level) >= used), MAX_LEVEL)


def _braceless(text):
    """El formato del juego usa las llaves para dar estilo."""
    return text.replace("{", "").replace("}", "")


def _passives(build, notes):
    tree, found, unknown = load_tree(), [], 0
    for node, weapon_set in sorted(build.passives.items()):
        info = tree.nodes.get(node)
        if info and "s" in info.flags:
            continue  # el inicio de la clase o de la ascendencia
        if not info or not info.id:
            unknown += 1
            continue
        entry = {"id": info.id}
        if weapon_set:
            entry["weapon_set"] = weapon_set
        texts = f"Allocate {build.attributes[node]}" if node in build.attributes else "", _braceless(build.comments.get(node, ""))
        if any(texts):
            entry["additional_text"] = "\n".join(filter(None, texts))
        found.append(entry)
    if unknown:
        notes.append(f"{unknown} {'passive' if unknown == 1 else 'passives'} not recognised and left out. The build may be from another version of the tree.")
    return found


def _identifier(gem_id):
    """El del juego, que a veces cambia la carpeta."""
    gem = find_gem(gem_id)
    return gem.id if gem and gem.id else gem_id


def _skills(build, notes):
    """(habilidades, metagemas), sin repetir las que van igual en varios grupos."""
    skills, metas, lost = [], [], 0
    comments = {_identifier(owner): _braceless(text) for owner, text in build.comments.items() if isinstance(owner, str)}

    def noted(gem):
        return {"id": gem} | ({"additional_text": comments[gem]} if gem in comments else {})

    for group in build.groups:
        gems = [_identifier(gem) for gem in group]
        supports = [gem for gem in gems if is_support(gem)]
        if owners := [gem for gem in gems if is_meta(gem)]:
            # La descripción guarda los nombres: una gema desconocida haría ilegible la línea entera.
            inside = [gem for gem in gems if gem not in owners and find_gem(gem) and find_gem(gem).id]
            lost += len(gems) - len(owners) - len(inside)
            found, target = [_entry(owners[0], inside), *(_entry(gem, []) for gem in owners[1:])], metas
        else:
            found, target = [noted(gem) | ({"support_skills": list(map(noted, supports))} if supports else {}) for gem in gems if gem not in supports], skills
        target += [entry for entry in found if entry not in target]
    if lost:
        notes.append(f"{lost} {'gem' if lost == 1 else 'gems'} inside meta gems not recognised and left out.")
    return skills, metas


def _entry(gem, others):
    return {"id": gem} | ({"support_skills": [{"id": other} for other in others]} if others else {})


def _gear(build):
    """(piezas, líneas con las joyas)"""
    found, jewels = [], []
    for slot, raw in build.equipment.items():
        item = parse_pob_item(raw)
        if not item:
            continue
        # Primero los afijos: el editor y las recetas llenan con ellos los prefijos y sufijos, y un implícito puede parecer uno.
        item.modifiers.sort(key=lambda m: bool(m.kind))
        lines = list(map(_braceless, item_lines(item)))
        if slot not in _PLACES:
            if "Jewel" in slot:
                jewels.append(f"Jewel: {', '.join(filter(None, (item.name, item.base)))}: {'; '.join(lines)}")
            continue
        inventory, position = _PLACES[slot]
        entry = {"inventory_id": inventory} | ({"slot_x": position} if position else {})
        if item.rarity == "Unique":
            entry["unique_name"] = item.name
        else:
            lines = [*_title(slot, item), *lines]
        if lines:
            entry["additional_text"] = "\n".join(lines)
        found.append(entry)
    return found, jewels


def _title(slot, item):
    """Nombre y base de una pieza que no es única."""
    item_class, base = find_base(item.base) or _magic_base(slot, item) or ("", item.base)
    # Path of Building llama «New Item» a las piezas creadas en él.
    name = item.name if item.name != "New Item" else rare_name(item_class)
    return list(dict.fromkeys(filter(None, (name, base))))


def _magic_base(slot, item):
    """(clase, base) de una pieza mágica o normal, que la lleva dentro del nombre."""
    found = [(c, base) for c in slot_classes(slot) if (base := base_name(Item(c, item.rarity, item.name, "")))]
    return max(found, key=lambda place: len(place[1]), default=None)
