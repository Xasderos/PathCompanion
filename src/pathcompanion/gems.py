"""Qué gemas de asistencia sirven para cada habilidad, y las metagemas de una build.

La compatibilidad sale de assets/supports.tsv con las reglas de Path of Building. Es orientativa: sirve para avisar, no para prohibir.
El formato .build no admite metagemas. Se apuntan en su descripción, que es texto libre: el juego las muestra como una nota más.
"""
from pathcompanion.builds import field_text
from pathcompanion.passives import all_gems, find_gem, load_rows

MAX_SOCKETS = 5
META = "Meta gem: "
_WITH, _AND = " with ", " + "
_loaded = {}


def _load():
    if "gems" not in _loaded:
        _loaded["gems"] = _read_file()
    return _loaded["gems"]


def _read_file():
    skills, supports, alias = {}, {}, {}
    for kind, gem, *row in load_rows("supports.tsv"):
        lists = [tuple(filter(None, cell.split(","))) for cell in row]
        if kind == "A":
            skills.setdefault(gem, []).append((frozenset(lists[0]), frozenset(lists[1])))
        elif kind == "S":
            supports.setdefault(gem, []).append((*lists[:3], row[3] == "1"))
        else:
            alias[gem] = row[0]
    return skills, supports, alias


def _find(table, gem_id):
    key = gem_id.rsplit("/", 1)[-1]
    return table.get(key) or table.get(_load()[2].get(key), [])


def _matches(expression, types):
    stack = []
    for word in expression:
        if word == "NOT":
            stack.append(not stack.pop())
        elif word in ("AND", "OR"):
            second, first = stack.pop(), stack.pop()
            stack.append(first and second if word == "AND" else first or second)
        else:
            stack.append(word in types)
    return any(stack)  # las que quedan sueltas son alternativas


def _accepts(support, types, minion):
    needs, excludes, _, own_only = support
    return not _matches(excludes, types) and (not needs or _matches(needs, types if own_only else types | minion))


def _added(gem_ids, types, minion):
    """Los tipos de una habilidad más los que le añaden otras gemas de asistencia, estén en el orden que estén."""
    pending = [support for gem_id in gem_ids for support in _find(_load()[1], gem_id)]
    while useful := [s for s in pending if _accepts(s, types, minion)]:
        pending = [s for s in pending if s not in useful]
        types = types.union(*(s[2] for s in useful))
    return types


def is_meta(gem_id):
    gem = find_gem(gem_id)
    return bool(gem) and gem.kind == "m"


def _is_support(gem_id):
    gem = find_gem(gem_id)
    return bool(gem) and gem.kind in ("s", "l")


def compatible(owner, gem_id, others=()):
    """Si una gema funciona engarzada en una habilidad o metagema junto a las demás. También es cierto si no hay datos."""
    skills, supports, _ = _load()
    mine, targets = _find(supports, gem_id), _find(skills, owner)
    if not _is_support(gem_id):  # una habilidad dentro de una metagema
        meta, forms = _find(supports, owner), _find(skills, gem_id)
        return not meta or not forms or any(_accepts(m, *form) for m in meta for form in forms)
    others = [other for other in others if other != gem_id]
    helpers = [other for other in others if _is_support(other)]
    reached = [(types, minion, helpers) for types, minion in targets]
    for other in others if is_meta(owner) else ():
        if not _is_support(other):  # lo que lanza la metagema es otra habilidad, con los tipos que esta le añade
            reached += [(types, minion, [*helpers, owner]) for types, minion in _find(skills, other)]
    if not mine or not reached:
        return True
    return any(_accepts(support, _added(gems, types, minion), minion) for types, minion, gems in reached for support in mine)


def misfits(skill):
    """Identificadores de las gemas engarzadas que no funcionan con su habilidad."""
    gems = [entry["id"] for entry in skill.get("support_skills", [])]
    return [gem for gem in gems if not compatible(skill["id"], gem, gems)]


# Metagemas

def _by_name():
    """({nombre: metagema}, {nombre: otra gema}). Con nombres repetidos, la de asistencia y la que no es de un único."""
    if "names" in _loaded:
        return _loaded["names"]
    metas, others = _loaded["names"] = {}, {}
    for gem in sorted((g for g in all_gems() if g.id), key=lambda g: (g.kind not in ("s", "l"), "Unique" in g.id, len(g.id), g.id)):
        (metas if gem.kind == "m" else others).setdefault(gem.name, gem.id)
    return metas, others


def _read(line):
    metas, others = _by_name()
    name, _, rest = line.strip().removeprefix(META).partition(_WITH)
    gems = [others.get(gem.strip()) for gem in rest.split(_AND)] if rest else []
    if not line.strip().startswith(META) or name.strip() not in metas or None in gems:
        return None
    return {"id": metas[name.strip()]} | ({"support_skills": [{"id": gem} for gem in gems]} if gems else {})


def read_metas(data):
    """Las metagemas apuntadas en la descripción, con la forma de una habilidad del .build. Las líneas que no se entienden son texto normal."""
    return list(filter(None, map(_read, field_text(data, "description").splitlines())))


def meta_lines(metas):
    return [META + find_gem(meta["id"]).name + (_WITH + _AND.join(find_gem(e["id"]).name for e in meta["support_skills"]) if meta.get("support_skills") else "")
            for meta in metas]


def write_metas(data, metas):
    """Cambia las metagemas de la descripción y deja como estaba el resto del texto."""
    lines = [line for line in field_text(data, "description").splitlines() if not _read(line)]
    if text := "\n".join([*lines, *meta_lines(metas)]):
        data["description"] = text
    else:
        data.pop("description", None)
