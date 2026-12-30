"""Estima cuánto cambian el daño de cada habilidad y la vida al cambiar una pieza.

Es una estimación para comparar: el resultado solo vale frente a otro del mismo personaje. Suma equipo, joyas y pasivas con las
reglas de Path of Building. No cuenta gemas de asistencia, efectos condicionales, precisión, penetración ni daño continuo.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.attributes import BIG, effect_of
from pathcompanion.equipment import OFF_HAND, ONE_HAND, TWO_HAND, WEAPON_SLOTS
from pathcompanion.gemtext import gem_text
from pathcompanion.item import Item, plain_line
from pathcompanion.passives import find_gem, load_rows, load_tree
from pathcompanion.upgrades import item_lines, slot_base

TYPES = ("Physical", "Fire", "Cold", "Lightning", "Chaos")
_ELEMENTAL = ("Fire", "Cold", "Lightning")
_CASTER = {"Wands", "Staves", "Sceptres"}
_RANGED = {"Bows", "Crossbows"}
_SETS = {1: "", 2: " Swap", 3: " Set 3"}
_HANDS = ("Main hand", "Off hand")
_TAGS = {"Attack", "Spell", "Melee", "Projectile", "Area", "Slam", "Strike", "Warcry", "Totem", "Trap", "Triggered"}
_N = r"(\d+(?:\.\d+)?)"
_NUMBERS = re.compile(rf"{_N}-{_N}")
_DAMAGING = re.compile(r"damage|critical|attack speed|cast speed|skill speed|level of all", re.IGNORECASE)
_NOT_MINE = re.compile(r"^(Bonded|Minions|Allies|Companions|Enemies|Hits against you)|Thorns|taken|Leech|Damage Reduction|applies to", re.IGNORECASE)
_data = {}
_parsed = {}


@dataclass
class _Skill:
    kind: str  # attack o spell
    tags: set[str]
    weapons: set[str]  # clases que admite; vacío: cualquiera
    fixed_pace: bool  # con recuperación o activada por otra cosa: la velocidad no la acelera
    crit: float
    conversions: list[tuple[str, float]]
    levels: list


@dataclass
class _Mod:
    kind: str  # inc, more, add, gain, speed, crit, crit_base, bonus, bonus_inc o level
    value: float
    tags: frozenset = frozenset()  # las que debe tener la habilidad
    types: tuple = TYPES  # a qué daño afecta
    weapon: str = ""  # condición sobre el arma


@dataclass
class _Weapon:
    item_class: str
    damage: dict[str, float]
    crit: float
    speed: float
    bonus: float = 0


@dataclass
class Change:
    name: str
    percent: float | None  # None si solo se puede usar antes o después
    usable: bool  # después del cambio
    weapon_set: int
    planned: bool  # la pide la build y todavía no la tiene
    wanted: bool  # la usa la build


@dataclass
class SkillChange:
    """Una habilidad con uno de los conjuntos de armas, antes y después. El daño es None si no se puede usar con esas armas."""
    name: str
    before: float | None
    after: float | None
    planned: bool
    wanted: bool
    hands: list[tuple[str, float | None, float | None]] = field(default_factory=list)  # por mano, si alguna vez pega con las dos
    elsewhere: tuple[int, float] | None = None  # (conjunto, daño) si con otro, tal como está, hace más


@dataclass
class Placement:
    """El objeto en uno de los huecos de armas."""
    slot: str
    weapon_set: int
    current: Item | None
    removed: Item | None  # lo que habría que quitar de la otra mano
    weapons: list[tuple[str, str, float | None, float | None]]  # (mano, lo que lleva después, DPS antes, DPS después)
    skills: list[SkillChange]
    percent: float | None  # media de las habilidades de la build o, si no hay, de todas


def _load():
    if not _data:
        weapons, skills = {}, {}
        for kind, name, *rest in load_rows("damage.tsv"):
            if kind == "W":
                weapons[name] = [float(n) for n in rest[0].split(",")], float(rest[1]), float(rest[2])
                continue
            nature, tags, classes, cooldown, crit, changes, levels = rest
            tags = set(tags.split(","))
            rows = [float(level) if nature == "attack" else {t: float(n) for t, n in (part.split(":") for part in level.split("/"))}
                    for level in levels.split()]
            skills[name] = _Skill(nature, tags, set(map(_class_name, filter(None, classes.split(",")))), cooldown == "1" or "Triggered" in tags, float(crit),
                                  [(a, float(b)) for a, b in (c.split(":") for c in changes.split(",") if c)], rows)
        _data.update(weapons=weapons, skills=skills)
    return _data


def _class_name(name):
    return {"Quarterstaff": "Quarterstaves", "Staff": "Staves"}.get(name, f"{name}s")


# Modificadores

def _parse(line):
    """_Mod de una línea, o None si no cambia el daño o no se sabe cuándo se aplica."""
    if match := re.fullmatch(rf"Adds {_N} to {_N} (\w+) damage(?: to (Attacks|Spells))?", line, re.IGNORECASE):
        kind = match[3].capitalize()
        return _Mod("add", (float(match[1]) + float(match[2])) / 2, frozenset({match[4].capitalize()[:-1]} if match[4] else ()), (kind,)) if kind in TYPES else None
    if match := re.fullmatch(rf"Gain {_N}% of Damage as Extra (\w+) Damage", line):
        return _Mod("gain", float(match[1]), types=(match[2],)) if match[2] in TYPES else None
    if match := re.fullmatch(r"\+(\d+) to Level of all (.*?) ?Skills", line):
        words = match[2].split()
        if all(w in _TAGS or w in TYPES for w in words):
            return _Mod("level", int(match[1]), frozenset(words))
        return None
    if match := re.fullmatch(rf"\+{_N}% to Critical (Damage Bonus|Hit Chance)(.*)", line):
        condition = _condition(match[3])
        return _Mod("bonus" if match[2].startswith("Damage") else "crit_base", float(match[1]), *condition) if condition else None
    match = re.fullmatch(rf"{_N}% (increased|reduced|more|less) (.+)", line)
    if not match:
        return None
    value, subject = float(match[1]) * (1 if match[2] in ("increased", "more") else -1), match[3]
    more = match[2] in ("more", "less")
    for name, kind, tags in (("Attack and Cast Speed", "speed", ()), ("Skill Speed", "speed", ()), ("Attack Speed", "speed", ("Attack",)), ("Cast Speed", "speed", ("Spell",)),
                             ("Critical Hit Chance", "crit", ()), ("Critical Damage Bonus", "bonus_inc", ()), ("Critical Spell Damage Bonus", "bonus_inc", ("Spell",))):
        if subject.startswith(name) and (condition := _condition(subject[len(name):])):
            return None if more else _Mod(kind, value, condition[0] | set(tags), *condition[1:])
    head, found, tail = subject.partition("Damage")
    condition = _condition(tail)
    words = head.replace("Global ", "").split()
    if not found or not condition or not all(w in _TAGS or w in TYPES or w == "Elemental" for w in words):
        return None
    types = _ELEMENTAL if "Elemental" in words else tuple(w for w in words if w in TYPES) or TYPES
    return _Mod("more" if more else "inc", value, condition[0] | {w for w in words if w in _TAGS}, types, condition[2])


def _condition(text):
    """(etiquetas, tipos de daño, arma) que exige el final de una línea, o None si depende de algo que no se sabe."""
    text = text.strip()
    if not text or text == "with Hits":
        return frozenset(), TYPES, ""
    if match := re.fullmatch(r"(?:with|for) (Attack|Spell)(?:s| Damage)", text):
        return frozenset({match[1]}), TYPES, ""
    if text == "while Dual Wielding":
        return frozenset({"Attack"}), TYPES, "dual"
    if match := re.fullmatch(r"with (Two Handed|One Handed)(?: Melee)? Weapons", text):
        return frozenset({"Attack"}), TYPES, match[1] + (" Melee" if "Melee" in text else "")
    if match := re.fullmatch(r"with (Swords|Axes|Maces|Bows|Bow Skills|Crossbows|Daggers|Spears|Quarterstaves|Flails|Claws|Talismans)", text):
        return frozenset({"Attack"}), TYPES, match[1].replace("Bow Skills", "Bows")
    return None


def _mod(line):
    if line not in _parsed:
        _parsed[line] = _parse(plain_line(line))
    return _parsed[line]


def counts(line):
    """Si una línea de una pieza entra en la estimación del daño."""
    return _mod(line) is not None


def ignored(item):
    """Líneas de un objeto que parecen cambiar el daño y no se cuentan."""
    return [plain_line(line) for line in item_lines(item) if _DAMAGING.search(line) and not _NOT_MINE.search(line) and not _mod(line)]


def _holds(mod, weapon, dual):
    """Si se cumple lo que un modificador exige al arma."""
    if not mod.weapon:
        return True
    if mod.weapon == "dual":
        return dual
    if not weapon:
        return False
    if "Handed" in mod.weapon:
        classes = TWO_HAND if mod.weapon.startswith("Two") else ONE_HAND
        return weapon.item_class in classes and not ("Melee" in mod.weapon and weapon.item_class in _RANGED)
    return weapon.item_class.endswith(mod.weapon) and (mod.weapon != "Bows" or weapon.item_class == "Bows")


# Armas

def _weapon(slot, item):
    """(arma o None, líneas que valen para todo el personaje)"""
    lines, found = item_lines(item), slot_base(slot, item)
    item_class = item.item_class or (found[0] if found else "")
    if item_class not in ONE_HAND | TWO_HAND or item_class in _CASTER:
        return None, lines
    local, rest = [], []
    for line in lines:
        mod = _mod(line)
        own = mod and not mod.weapon and (mod.kind == "add" and not mod.tags or mod.kind == "inc" and mod.types == ("Physical",) and not mod.tags and "Global" not in line
                                          or mod.kind == "speed" and mod.tags == {"Attack"} or mod.kind in ("crit", "crit_base", "bonus") and not mod.tags)
        (local if own else rest).append(mod if own else line)
    shown = dict(item.properties)
    base = _load()["weapons"].get(found[1] if found else item.base)
    speed = re.match(_N, shown.get("Attacks per Second", ""))
    if speed:  # el juego ya muestra el resultado
        damage = dict.fromkeys(TYPES, 0)
        for key, value in item.properties:
            if key.endswith("Damage"):
                for low, high, kind in re.findall(rf"{_N}-{_N}(?: \((\w+)\))?", value.replace(",", "") if key != "Elemental Damage" else value):
                    name = next((n for n in (kind.capitalize(), key.split()[0]) if n in TYPES), None)
                    if name:
                        damage[name] += (float(low) + float(high)) / 2
        crit = re.match(_N, shown.get("Critical Hit Chance", ""))
        weapon = _Weapon(item_class, damage, float(crit[1]) if crit else base[1] if base else 5, float(speed[1]))
    elif base:
        def total(kind):
            return sum(m.value for m in local if m.kind == kind)

        damage = {t: base[0][i] + sum(m.value for m in local if m.kind == "add" and m.types == (t,)) for i, t in enumerate(TYPES)}
        quality = re.search(r"\d+", shown.get("Quality", ""))
        damage["Physical"] *= (1 + total("inc") / 100) * (1 + int(quality[0]) / 100 if quality else 1)
        weapon = _Weapon(item_class, damage, (base[1] + total("crit_base")) * (1 + total("crit") / 100), base[2] * (1 + total("speed") / 100))
    else:
        return None, rest
    weapon.bonus = sum(m.value for m in local if m.kind == "bonus")
    return weapon, rest


@dataclass
class _Setup:
    """El personaje con uno de sus conjuntos de armas."""
    weapons: list
    lines: list[str] = field(default_factory=list)


def _setup(me, equipment, number):
    tree, owners = load_tree(), (me.ascendancy, me.class_name)
    found = _Setup([None, None])
    hands = [f"Weapon {n}{_SETS[number]}" for n in (1, 2)]
    for slot, item in equipment.items():
        if slot in hands:
            weapon, lines = _weapon(slot, item)
            found.weapons[hands.index(slot)] = weapon
            found.lines += lines
        elif slot.startswith("Weapon"):
            holder, inside, _ = slot.partition(" Jewel")  # joya engarzada en un arma
            if inside and holder in hands:
                found.lines += item_lines(item)
        elif not slot.startswith(("Flask", "Charm")):
            found.lines += item_lines(item)
    for node, weapon_set in me.passives.items():
        if node in tree.nodes and weapon_set in (0, number):
            found.lines += tree.text(node, me.choices.get(node), *owners)[1].split("; ")
    return found


def _by_hand(skill, level, setup):
    """[(mano, 0 o 1, o None si no depende de ella; daño por segundo)], en una escala que solo sirve para comparar. Vacío si no se puede usar con estas armas."""
    mods = [m for m in map(_mod, setup.lines) if m and m.tags <= skill.tags | set(TYPES) & skill.tags]
    level = min(len(skill.levels), max(1, level) + int(sum(m.value for m in mods if m.kind == "level")))
    dual = all(setup.weapons)
    if skill.kind == "spell":
        return [(None, _hit(skill, skill.levels[level - 1], 1, skill.crit, 1, 0, [m for m in mods if _holds(m, None, dual)]))]
    hands = [(i, w) for i, w in enumerate(setup.weapons) if w and (not skill.weapons or w.item_class in skill.weapons)]
    if not hands or hands[0][0]:
        return []
    return [(i, _hit(skill, w.damage, skill.levels[level - 1], skill.crit or w.crit, w.speed, w.bonus, [m for m in mods if _holds(m, w, dual)])) for i, w in hands]


def _average(hands):
    return sum(value for _, value in hands) / len(hands) if hands else None  # con dos armas se alternan


def _estimate(skill, level, setup):
    return _average(_by_hand(skill, level, setup))


def _hit(skill, base, multiplier, crit, speed, bonus, mods):
    def total(kind, damage_type=None):
        return sum(m.value for m in mods if m.kind == kind and (damage_type is None or damage_type in m.types))

    # Lo que se añade a ataques y conjuros se multiplica igual que lo del arma.
    start = {t: (base.get(t, 0) + total("add", t)) * multiplier for t in TYPES}
    physical, whole = start["Physical"], sum(start.values())
    damage = dict(start)
    for change, percent in skill.conversions:
        name = change.strip("+")
        if change.startswith("+"):
            damage[name] += whole * percent / 100
        else:
            damage[name] += physical * percent / 100
            if not change.endswith("+"):
                damage["Physical"] = max(0, damage["Physical"] - physical * percent / 100)
    for mod in mods:
        if mod.kind == "gain":
            damage[mod.types[0]] += whole * mod.value / 100
    value = sum(amount * max(0, 1 + total("inc", t) / 100) for t, amount in damage.items())
    for mod in mods:
        if mod.kind == "more":
            value *= 1 + mod.value / 100
    chance = min(100, (crit + total("crit_base")) * max(0, 1 + total("crit") / 100)) / 100
    value *= 1 + chance * (100 + bonus + total("bonus")) / 100 * max(0, 1 + total("bonus_inc") / 100)
    return value * (1 if skill.fixed_pace else speed * max(0, 1 + total("speed") / 100))


def _skills(me, wanted):
    """[(nombre, datos, nivel, si es solo de la build, si la usa la build)] de las que hacen daño."""
    known, found = _load()["skills"], {}
    wanted = {gem.rsplit("/", 1)[-1] for gem in wanted}
    for gem, level in [(s.gem.rsplit("/", 1)[-1], s.level) for s in me.skills]:
        if gem in known:
            found[gem] = max(level, found.get(gem, 0))
    result = [(gem, level, False) for gem, level in found.items()]
    for gem in sorted(wanted - found.keys()):
        if gem in known and (info := find_gem(gem)):
            result.append((gem, max(1, sum(needed <= me.level for needed in info.levels[:20])), True))
    return [(find_gem(gem).name if find_gem(gem) else gem, known[gem], level, planned, gem in wanted) for gem, level, planned in result]


def _numbers(me):
    """Los conjuntos de armas que usa el personaje."""
    return [n for n, name in _SETS.items() if n == 1 or any(s.startswith("Weapon") and s.endswith(name) for s in me.equipment)]


def power(me, wanted):
    """{final del identificador: daño por segundo estimado, o None si no se puede usar con sus armas} de las gemas de la build que
    hacen daño. Sirve para compararlas entre sí, sin gemas de asistencia."""
    setups, known, found = [_setup(me, me.equipment, n) for n in _numbers(me)], _load()["skills"], {}
    for gem in {g.rsplit("/", 1)[-1] for g in wanted} & known.keys():
        info, text = find_gem(gem), gem_text(gem)
        level = max(1, sum(needed <= me.level for needed in info.levels[:20])) if info else 1  # todas al nivel que podrían tener
        cooldown = max((float(m[1]) for line in (text.effects if text else ()) if (m := re.match(rf"Cooldown: {_N} s", line))), default=1)
        values = [v for setup in setups if (v := _estimate(known[gem], level, setup)) is not None]
        found[gem] = max(values) / max(1, cooldown) if values else None
    return found


def compare(me, changed, slot, wanted=()):
    """[Change] de cada habilidad con el equipo «changed», que cambia ese hueco, de la que más cambia a la que menos. «wanted»: gemas de la build."""
    numbers = _numbers(me)
    if slot.startswith("Weapon"):  # solo cambia su conjunto
        numbers = [next(n for n in (3, 2, 1) if slot.endswith(_SETS[n]))]
    setups = {n: (_setup(me, me.equipment, n), _setup(me, changed, n)) for n in numbers}
    found = []
    for name, skill, level, planned, used in _skills(me, wanted):
        values = {n: tuple(_estimate(skill, level, setup) for setup in pair) for n, pair in setups.items()}
        number = max(values, key=lambda n: (values[n][0] or 0, values[n][1] or 0))  # el conjunto con el que más daño hace
        before, after = values[number]
        if before is None and after is None:
            continue
        percent = 100 * (after / before - 1) if before and after is not None else None
        found.append(Change(name, percent, after is not None, number, planned, used))
    return sorted(found, key=lambda c: (c.percent is not None, -abs(c.percent or 0)))


def weapon_dps(item):
    """(físico, otros, total) de un arma, el que muestra el juego o, si el texto no lo trae, el de su base con sus modificadores. None si no es un arma de ataque."""
    if item.dps:
        return item.dps
    weapon, _ = _weapon("Weapon 1", item)
    if not weapon:
        return None
    total = sum(weapon.damage.values()) * weapon.speed
    physical = weapon.damage["Physical"] * weapon.speed
    return physical, total - physical, total


def metrics(item):
    dps = weapon_dps(item)
    return {"DPS": dps[2] if dps else None, "Life": 0, "Elemental Res.": 0, "Chaos Res.": 0, **item.totals, **item.defences}


def differences(item, current):
    """{dato: diferencia} con la pieza que se lleva; None si no se conoce el suyo."""
    new, old = metrics(item), metrics(current)
    result = {}
    for name, value in new.items():
        if name == "DPS" and (value is None or old[name] is None):
            if value is not None:
                result[name] = None
        elif value or old[name]:
            result[name] = value - old[name]
    return result


def weapon_parts(slot, item):
    """(si es un arma de ataque, líneas que valen para todo el personaje): las demás solo cambian el arma, y ya están en su DPS."""
    weapon, lines = _weapon(slot, item)
    return bool(weapon), lines


def rearm(equipment, slot, item, grip=False):
    """(equipo con el objeto en ese hueco de arma, lo que ha habido que quitar de la otra mano). «grip»: si puede llevar dos armas a dos manos."""
    main = slot.startswith("Weapon 1")
    place = slot.replace("Weapon 1", "Weapon 2") if main else slot.replace("Weapon 2", "Weapon 1")
    changed, other = equipment | {slot: item}, equipment.get(place)
    if other:
        found = slot_base(place, other)
        kinds = item.item_class, other.item_class or (found[0] if found else "")
        big = kinds[0 if main else 1]
        if big in TWO_HAND - (BIG if grip else set()) and kinds[1 if main else 0] != "Quivers":
            return {s: i for s, i in changed.items() if s != place}, other
    return changed, None


def weapon_placements(me, item, wanted=(), planned_slots=()):
    """[Placement] con el objeto en cada mano de cada conjunto de armas, o [] si no va en ellas. «planned_slots»: huecos que usa la build."""
    if item.item_class not in ONE_HAND | TWO_HAND | OFF_HAND:
        return []
    numbers = [n for n in _SETS if n < 3 or any(s.endswith(_SETS[3]) for s in (*me.equipment, *planned_slots))]
    now = {n: _setup(me, me.equipment, n) for n in numbers}
    skills = _skills(me, wanted)
    values = {n: [_by_hand(skill, level, now[n]) for _, skill, level, _, _ in skills] for n in numbers}
    found = []
    for number in numbers:
        grip = effect_of(now[number].lines).grip
        hands = WEAPON_SLOTS if item.item_class in ONE_HAND or item.item_class in BIG and grip else \
            WEAPON_SLOTS[1:] if item.item_class in OFF_HAND else WEAPON_SLOTS[:1]
        for hand in hands:
            slot = hand + _SETS[number]
            changed, removed = rearm(me.equipment, slot, item, grip)
            then, rows = _setup(me, changed, number), []
            for position, (name, skill, level, planned, used) in enumerate(skills):
                before, after = values[number][position], _by_hand(skill, level, then)
                others = [(n, value) for n in numbers if n != number and (value := _average(values[n][position])) is not None]
                best = max(others, key=lambda o: o[1], default=None)
                if not before and not after:
                    continue
                parts = [(_HANDS[i], dict(before).get(i), dict(after).get(i)) for i in (0, 1)] if max(len(before), len(after)) > 1 else []
                own = _average(after) or 0
                # Un conjuro hace lo mismo con dos conjuntos iguales: solo se nombra el otro si se nota.
                rows.append(SkillChange(name, _average(before), _average(after), planned, used, parts, best if best and best[1] > 1.005 * own else None))
            rows.sort(key=lambda r: (not r.wanted, r.planned, -(r.after or 0)))
            weapons = []
            for position, place in enumerate(WEAPON_SLOTS):
                before, after = (gear.get(place + _SETS[number]) for gear in (me.equipment, changed))
                pair = [d[2] if i and (d := weapon_dps(i)) else None for i in (before, after)]
                if any(pair):
                    weapons.append((_HANDS[position], after.name or after.base if after else "", *pair))
            counted = [r for r in rows if r.wanted] or rows
            changes = [-100 if r.after is None else 100 * (r.after / r.before - 1) for r in counted if r.before]
            found.append(Placement(slot, number, me.equipment.get(slot), removed, weapons, rows, sum(changes) / len(changes) if changes else None))
    return found


def pool(me, equipment, strength):
    """(vida, escudo de energía) con ese equipo. No cuenta auras ni efectos condicionales."""
    lines = _setup(me, equipment, 1).lines
    text = "\n".join(map(plain_line, lines))

    def total(pattern):
        return sum(float(n) for n in re.findall(rf"^{pattern}$", text, re.MULTILINE))

    # Las piezas de armadura ya muestran su escudo con sus propios modificadores.
    armour = [item for item in equipment.values() if any(item.defences.values())]
    shield = sum(item.defences["Energy Shield"] for item in armour) + total(r"\+(\d+) to maximum Energy Shield")
    shield -= sum(float(n) for item in armour for line in item_lines(item) for n in re.findall(r"^\+(\d+) to maximum Energy Shield$", plain_line(line)))
    per_strength = 1 if "Inherent Life granted by Strength is halved" in text else 2
    life = 28 + 12 * (me.level - 1) + per_strength * strength + total(r"\+(\d+) to maximum Life")
    return life * (1 + total(r"(\d+)% increased maximum Life") / 100), shield * (1 + total(r"(\d+)% increased maximum Energy Shield") / 100)
