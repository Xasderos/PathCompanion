"""Cuándo es viable cada hueco de gema de asistencia y qué gemas lo reciben antes: las que más daño hacen. Solo calcula."""
import re
from dataclasses import dataclass

from pathcompanion.damage import power
from pathcompanion.gems import compatible
from pathcompanion.gemtext import gem_text
from pathcompanion.passives import MAX_LEVEL, find_gem, is_support, simpler_supports

FREE = 2  # huecos con los que sale cualquier gema
ORBS = {3: "Lesser Jeweller's Orb", 4: "Greater Jeweller's Orb", 5: "Perfect Jeweller's Orb"}
REST = {4: 5, 5: 10}  # niveles tras el quinto hueco de las principales en que se completan las demás; solo para el .build
WORTH = 1.25  # lo que se supone que multiplica cada gema de asistencia de daño que la build dedica a una habilidad
_HELPS = re.compile(r"\bmore\b[^|]*\b(damage|speed)|extra [^|]*damage|damage as extra|(attack|cast|skill) speed|critical|"
                    r"ignore[^|]*resistance|additional projectile|level of supported", re.IGNORECASE)


@dataclass
class Rules:
    """Nivel desde el que se cuenta con cada hueco, y cuántas gemas reciben antes el cuarto y el quinto."""
    third: int = 30
    fourth: int = 70
    fifth: int = 85
    main: int = 3

    def level(self, number, is_main):
        """Nivel de un hueco, o None si es de los que se completan al final."""
        if number <= FREE:
            return 0
        if number > 3 and not is_main:
            return None
        return max((self.third, self.fourth, self.fifth)[:min(number, 5) - 2])


@dataclass
class Place:
    number: int
    level: int | None  # desde el que se cuenta con él; 0 si ya, None si se deja para el final


def helps_damage(gem_id):
    """Si una gema de asistencia parece aumentar el daño, por su texto."""
    text = gem_text(gem_id)
    return bool(text and any(_HELPS.search(line.replace("\n", " ")) for line in text.effects))


def _names(entry):
    return [e["id"] for e in entry.get("support_skills", [])]


def _tail(gem_id):
    return gem_id.rsplit("/", 1)[-1]


def rank(me, entries):
    """{gema: daño estimado} de las habilidades y metagemas de la build. 0, las que no hacen daño.

    No se puede estimar el de los esbirros ni el de las que necesitan un arma que aún no se lleva: cuentan como la mejor de las demás.
    """
    inside = {_tail(e["id"]): [g for g in _names(e) if not is_support(g)] for e in entries}
    known = power(me, [gem for e in entries for gem in (e["id"], *inside[_tail(e["id"])])])
    best = max((v for v in known.values() if v), default=1)

    def value(gem_id):
        if _tail(gem_id) in known:
            return known[_tail(gem_id)] or best
        text = gem_text(gem_id)
        tags = set(text.tags.split(", ")) if text else set()
        return best if "Minion" in tags and not tags & {"Buff", "Aura", "Curse"} else 0

    found = {}
    for entry in entries:
        gem = _tail(entry["id"])
        count = sum(is_support(g) and helps_damage(g) for g in _names(entry))
        found[gem] = max(found.get(gem, 0), max(map(value, (entry["id"], *inside[gem]))) * WORTH ** count)
    return found


def main_gems(wanted, ranking, level, count):
    """Las «count» gemas que más daño hacen de las que la build usa a ese nivel. «wanted» tiene entry, start y end."""
    gems = dict.fromkeys(_tail(w.entry["id"]) for w in wanted if w.start <= level <= w.end)
    return sorted((g for g in gems if ranking.get(g)), key=lambda g: -ranking[g])[:count]


def _ordered(owner, supports, owned, damaging):
    """De la que antes conviene engarzar a la última: lo que lanza una metagema, lo que ya lleva, lo que da daño y, si no, el orden de la build."""
    def key(support):
        gem_id = support.entry["id"]
        gem = find_gem(gem_id)
        names = {gem.name, *(g.name for g in simpler_supports(gem))} if gem else set()
        return is_support(gem_id), not names & owned, not (damaging and helps_damage(gem_id))

    left, found = sorted(supports, key=key), []
    while left:
        # Alguna solo funciona junto a otra: va detrás de ella.
        chosen = [s.entry["id"] for s in found]
        found.append(next((s for s in left if compatible(owner, s.entry["id"], chosen)), left[0]))
        left = [s for s in left if s is not found[-1]]
    return found


def assign(item, supports, gems, now, rules, mains, damaging, grant=None):
    """[Place] de cada gema de asistencia, en el mismo orden. «gems», los nombres de las que lleva la habilidad; «mains», las gemas
    principales a un nivel. Las que la build usa a niveles distintos comparten hueco. «grant», si la habilidad la da
    un objeto o la ascendencia (granted.Grant)."""
    taken, found = [], {}
    for support in _ordered(item.entry["id"], supports, set(gems), damaging):
        place = next((i for i, others in enumerate(taken) if all(support.end < o.start or o.end < support.start for o in others)), len(taken))
        if place == len(taken):
            taken.append([])
        taken[place].append(support)
        number, level = place + 1, 0
        if number > max(FREE, len(gems)):  # los que ya tiene ocupados existen
            if grant:
                level = grant.opens(number, now)
            else:
                opens = rules.level(number, True)
                level = rules.level(number, _tail(item.entry["id"]) in mains(max(opens, item.start, now)))
            level = level if level is None or level > now else 0
        found[id(support)] = Place(number, level)
    return [found[id(support)] for support in supports]


def file_level(place, rules, now):
    """El nivel de un hueco para el .build, donde lo que se deja para el final también necesita uno."""
    if place.level is not None:
        return place.level
    level = min(MAX_LEVEL, rules.level(5, True) + REST[min(place.number, 5)])
    return level if level > now else 0
