"""Convierte una build de Path of Building en el contenido de un .build, para usarla como objetivo del plan.

Sigue la forma en que lo exporta el propio Path of Building. Lo que el formato no admite (joyas y metagemas) va en la descripción.
Si GGG lo admite algún día, el cambio empieza en goal_data: ver «Pendiente» en CLAUDE.md.
"""
from pathcompanion.affixes import base_name
from pathcompanion.gems import is_meta, write_metas
from pathcompanion.goalmodel import rare_name, slot_classes
from pathcompanion.item import Item
from pathcompanion.passives import find_gem, is_support, load_tree
from pathcompanion.plan import SLOTS
from pathcompanion.pob import PobError, parse_pob_item
from pathcompanion.upgrades import find_base, item_lines

_PLACES = {}  # hueco -> (inventory_id, slot_x)
for _place, _slot in SLOTS.items():
    _PLACES.setdefault(_slot, _place)


def goal_data(build, name):
    """(contenido del .build, [avisos de lo que no se ha podido llevar tal cual])"""
    notes = []
    data = {"name": name.strip()}
    if ascendancy := load_tree().find_ascendancy(build.ascendancy):
        data["ascendancy"] = ascendancy
    data["passives"] = _passives(build, notes)
    data["skills"], metas = _skills(build, notes)
    data["inventory_slots"], jewels = _gear(build)
    if not any((data["passives"], data["skills"], metas, data["inventory_slots"])):
        raise PobError("This build is empty: it has no passives, skills or gear.")
    if jewels:
        data["description"] = "\n".join(jewels)
        notes.append("The .build format does not support jewels: they are listed in the description.")
    if metas:
        write_metas(data, metas)
        notes.append("The .build format does not support meta gems: they are listed in the description, and the plan counts them.")
    return data, notes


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
        if node in build.attributes:
            entry["additional_text"] = f"Allocate {build.attributes[node]}"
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
    for group in build.groups:
        gems = [_identifier(gem) for gem in group]
        supports = [gem for gem in gems if is_support(gem)]
        if owners := [gem for gem in gems if is_meta(gem)]:
            # La descripción guarda los nombres: una gema desconocida haría ilegible la línea entera.
            inside = [gem for gem in gems if gem not in owners and find_gem(gem) and find_gem(gem).id]
            lost += len(gems) - len(owners) - len(inside)
            found, target = [_entry(owners[0], inside), *(_entry(gem, []) for gem in owners[1:])], metas
        else:
            found, target = [_entry(gem, supports) for gem in gems if gem not in supports], skills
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
        lines = [line.replace("{", "").replace("}", "") for line in item_lines(item)]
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
