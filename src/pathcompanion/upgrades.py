"""Qué mejorar antes por ser más fácil: resistencias elementales y piezas que sirven mientras no se consigue la definitiva.

Solo calcula. Los tiers y el nivel de objeto desde el que salen vienen de assets/mods.json; lo demás, de passives.py.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import load_data, base_name, load_pool, template, values
from pathcompanion.attributes import effect_of
from pathcompanion.equipment import OFF_HAND, ONE_HAND, SINGLE, TWO_HAND
from pathcompanion.item import Item, Modifier, plain_line, resistances
from pathcompanion.passives import QUEST_POINTS, best_rune, find_gear, gear_level, load_tree

ELEMENTS = ("Fire", "Cold", "Lightning")
CAMPAIGN_END = QUEST_POINTS[0][0]
MAX_RESISTANCE = 75  # la máxima, si nada la cambia
TOP_RESISTANCE = 90  # el juego no deja subirla más
LADDER_GAP = 12  # niveles entre una pieza provisional y la siguiente del mismo hueco
MAX_PIECES = 4  # piezas que se propone cambiar solo por las resistencias
_CLASSES = {slot: item_class for item_class, slot in SINGLE.items()} | {f"Ring {n}": "Rings" for n in (1, 2, 3)}
_BY_KIND = {"Rings", "Amulets", "Belts", "Sceptres", "Charms", "Life Flasks", "Mana Flasks"}
_ARMOUR = ("Helmet", "Body Armour", "Gloves", "Boots")
# Anillos cuyo implícito da +(20-30)% a un elemento.
_RINGS = {"Fire": "Ruby Ring", "Cold": "Sapphire Ring", "Lightning": "Topaz Ring"}
# Elemento -> (acto que da +10%, nivel al que se suele empezar, nivel al que se suele acabar)
_QUESTS = {"Cold": ("Act 1", 1, 16), "Lightning": ("Act 2", 16, 33), "Fire": ("Act 3", 33, 46)}
_MAXIMUM = re.compile(r"([+-]\d+)% to (all maximum(?: elemental)?|maximum (?:fire|cold|lightning|chaos)) resistances?", re.IGNORECASE)
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")


def penalty(level):
    """Resistencia elemental que quita la campaña: 10 puntos por acto superado, con los niveles orientativos de cada uno."""
    return 10 * sum(level >= start for start, _ in QUEST_POINTS)


def goal_at(goal, level, cap=MAX_RESISTANCE):
    """El objetivo a un nivel. «cap» es la resistencia máxima, y un objetivo de 75 la pide entera, sea la que sea.

    Durante la campaña sube en una curva suave, despacio al principio, cuando hay pocos recursos: 9 al nivel 16, 36 al 40, 57 al 54.
    """
    full = cap if goal >= MAX_RESISTANCE else min(goal, cap)
    return full if level >= CAMPAIGN_END else round(full * (level / CAMPAIGN_END) ** 1.5)


def maximum_resistances(lines):
    """{resistencia: su máximo} con lo que esas líneas le suman o le quitan, sin contar las condicionales."""
    total = dict.fromkeys((*ELEMENTS, "Chaos"), MAX_RESISTANCE)
    for line in lines:
        if match := _MAXIMUM.fullmatch(settle(line)):
            names = {"all maximum elemental": ELEMENTS, "all maximum": total}.get(match[2].lower()) or (match[2].split()[-1].capitalize(),)
            for name in names:
                total[name] += int(match[1])
    return {name: min(value, TOP_RESISTANCE) for name, value in total.items()}


def settle(line):
    """La línea sin rangos: con el valor que haya salido o, si no se sabe, con el del medio."""
    return _RANGE.sub(lambda m: f"{(float(m[1]) + float(m[2])) / 2:.0f}", plain_line(line))


def add_up(lines):
    """Une las líneas que dan lo mismo, como la vida de un modificador simple y la de uno híbrido: en trade y en el objeto cuentan juntas."""
    groups = {}
    for line in lines:
        groups.setdefault(template(line), []).append(line)
    found = []
    for same in groups.values():
        numbers = [values(settle(line)) for line in same]
        if len(same) > 1 and all(len(n) == 1 for n in numbers):
            total = sum(n[0][1] for n in numbers)
            same = [re.sub(r"-?\d+(\.\d+)?", f"{total:g}", settle(same[0]), count=1)]
        found += same
    return found


def line_resistances(lines):
    total = dict.fromkeys((*ELEMENTS, "Chaos"), 0)
    for line in lines:
        for name, value in resistances(settle(line)).items():
            total[name] += value
    return total


def amount_given(row, lines):
    """(cuánto dan esas líneas de lo que pide una, qué parte de lo pedido es)"""
    row = _RANGE.sub(lambda m: m[1], plain_line(row))
    if wanted := resistances(row):
        given = line_resistances(lines)
        pairs = [(given[name], amount) for name, amount in wanted.items()]
    elif any(flat := effect_of([row]).flat):
        pairs = [(have, want) for have, want in zip(effect_of(lines).flat, flat) if want]
    else:
        form, numbers = template(row), values(row)
        same = [line for line in map(settle, lines) if template(line) == form]
        want = sum(v[1] for v in numbers) / len(numbers) if numbers else 0
        if want <= 0:  # sin número, o un valor negativo: basta con tenerlo
            return float(bool(same)), float(bool(same))
        pairs = [(sum(sum(v[1] for v in values(line)) / len(numbers) for line in same), want)]
    return min(have for have, _ in pairs), sum(min(1, max(0, have / want)) if want > 0 else 0 for have, want in pairs) / len(pairs)


def amounts_given(rows, lines):
    """amount_given de cada fila, contando las resistencias juntas: lo que cubre «+9% to all Elemental Resistances» no vale también para
    «+37% to Lightning Resistance». Y a todos los elementos es a todos: cuenta el que menos tenga."""
    lines = list(lines)
    given, found = line_resistances(lines), {}
    wanted = {i: resistances(_RANGE.sub(lambda m: m[1], plain_line(row))) for i, row in enumerate(rows)}
    for i in sorted(wanted, key=lambda i: -len(wanted[i])):
        if asked := wanted[i]:
            have, want = min(given[name] for name in asked), next(iter(asked.values()))
            found[i] = have, min(1, max(0, have / want)) if want > 0 else 0
            for name in asked:
                given[name] -= max(0, min(have, want))
    return [found[i] if i in found else amount_given(row, lines) for i, row in enumerate(rows)]


def item_lines(item):
    return [line for m in item.modifiers for line in m.lines] if item else []


# Como lo escribe el juego. Distingue en el texto de una build lo que dan las runas, que no viene con la pieza al comprarla ni al fabricarla.
_RUNE_MARK = " (rune)"


def marked_lines(item):
    """Las líneas de un objeto, con las de sus runas señaladas."""
    return [line + _RUNE_MARK * ("rune" in m.kind.lower()) for m in item.modifiers for line in map(plain_line, m.lines)]


def without_mark(line):
    return line.removesuffix(_RUNE_MARK)


@dataclass
class Resistances:
    values: dict[str, float]  # con la penalización ya restada
    quests: list[str]  # elementos cuya misión falta
    caps: dict[str, int] = field(default_factory=lambda: maximum_resistances(()))  # la máxima de cada una


def character_resistances(character, quests=None):
    """Lo que dan el equipo, las joyas, las pasivas y las misiones con el primer conjunto de armas."""
    tree = load_tree()
    lines = [line for slot, item in character.equipment.items() if not slot.endswith(("Swap", "Set 3")) for line in item_lines(item)]
    rewards, known = {}, False
    for node, weapon_set in character.passives.items():
        info = tree.nodes.get(node)
        if info and weapon_set in (0, 1):
            lines += tree.text(node, character.choices.get(node))[1].split("; ")
            known |= "f" in info.flags and not info.ascendancy
    for node, info in tree.nodes.items():
        found = resistances(info.stats) if "f" in info.flags and not info.ascendancy else {}
        if len(found) == 1:  # las que dan a todos los elementos son una elección entre varias
            rewards[next(iter(found))] = node
    missing = []
    for element, (_, start, end) in _QUESTS.items():
        done = rewards[element] in character.passives
        if not known and quests is None and character.level >= end:
            # La importación no trae las recompensas de misiones: se suponen hechas, como los puntos de pasivas.
            done = True
            lines.append(f"+10% to {element} Resistance")
        if not done and character.level >= start:
            missing.append(element)
    total = line_resistances(lines)
    for element in ELEMENTS:
        total[element] -= penalty(character.level)
    return Resistances(total, missing, maximum_resistances(lines))


# Modificadores que se pueden conseguir

def find_base(name):
    """(clase, base) si el nombre es el de una base, o None."""
    return next(((item_class, name) for item_class, bases in load_data()["bases"].items() if name in bases), None)


def slot_base(slot, item):
    """(clase, base) de lo que se lleva en un hueco o, si no se sabe, de una pieza cualquiera que vaya en él."""
    item_class = _CLASSES.get(slot)
    if item:
        if not item_class:
            return find_base(item.base)
        found = base_name(Item(item_class, item.rarity, item.name, item.base))
        if found in load_data()["bases"][item_class]:
            return item_class, found
    return (item_class, next(iter(load_data()["bases"][item_class]))) if item_class else None


def similar_base(item_class, base, level, wearable=lambda base: True):
    """La base más avanzada del mismo tipo que se puede usar a este nivel, o "" si no se sabe."""
    bases = load_data()["bases"][item_class]
    if item_class in ("Rings", "Amulets", "Belts"):  # se eligen por su implícito, no por su nivel
        return base if gear_level(base) <= level and find_gear(base) else ""
    options = [b for b in bases if bases[b] == bases[base] and 0 < gear_level(b) <= level and not b.startswith("Rune")]
    return next(filter(wearable, sorted(options, key=gear_level, reverse=True)), "")


def base_ladder(item_class, base, last):
    """[(nivel, base)] de las del mismo tipo que se van pudiendo llevar hasta ese nivel, una por nivel. Vacío en lo que se elige por lo que hace y no por su nivel."""
    bases = load_data()["bases"].get(item_class, {})
    if item_class in _BY_KIND or base not in bases:
        return []
    found = {}
    for name in sorted(bases):
        if bases[name] == bases[base] and 0 < gear_level(name) <= last and find_gear(name) and not name.startswith("Rune"):
            found.setdefault(gear_level(name), name)
    return sorted(found.items())


def milestones(item_class, base, now, last):
    """Los niveles, entre esos dos, en los que conviene cambiar a una base mejor: ni en cada una, ni justo antes de la definitiva."""
    found = []
    for level, _ in base_ladder(item_class, base, last - LADDER_GAP // 2):
        if level >= (found[-1] if found else now) + LADDER_GAP:
            found.append(level)
    return found


@dataclass
class Reach:
    text: str  # con el valor mínimo del tier
    value: float
    number: int
    total: int
    level: int  # nivel de objeto desde el que sale

    @property
    def detail(self):
        return f"Tier {self.number} of {self.total}, from item level {self.level}"


def affix_ladder(item_class, base, line, side=""):
    """Los tiers que puede tener una línea en esa base, de peor a mejor, o None si no es un afijo normal. «side»: solo prefix o suffix."""
    pool = load_pool(load_data()["bases"][item_class][base])
    form = template(line)
    return next((tiers for tiers in (*(pool.prefix if side != "suffix" else ()), *(pool.suffix if side != "prefix" else ())) if len(tiers[0].lines) == 1 and template(tiers[0].lines[0]) == form), None)


def easy_tier(item_class, base, line, level, cap=None):
    """Lo que se encuentra sin mucho esfuerzo a este nivel: el segundo mejor tier que ya puede salir. «cap»: no hace falta más."""
    tiers = affix_ladder(item_class, base, line)
    options = [t for t in tiers or [] if t.level <= level]
    if not options:
        return None
    index = max(0, len(options) - 2)
    while cap is not None and index and values(options[index - 1].lines[0])[0][2] >= cap:
        index -= 1
    tier = options[index]
    text = _RANGE.sub(lambda m: m[1], tier.lines[0])
    return Reach(text, values(text)[0][0], len(tiers) - index, len(tiers), tier.level)


def needed_tier(item_class, base, line):
    """Nivel de objeto del primer tier que llega al valor pedido; 0 si no es un afijo normal o basta cualquiera."""
    tiers, wanted = affix_ladder(item_class, base, line), values(line)
    if not tiers or not wanted:
        return 0
    return next((t.level for t in tiers if values(t.lines[0])[0][2] >= wanted[0][1]), tiers[-1].level)


def search_for(item_class, base, lines, least_dps=0):
    """Objeto inventado que sirve de plantilla para buscar otros parecidos en trade."""
    return Item(item_class, "Rare", "", base, least_dps=least_dps, modifiers=[Modifier("Suffix Modifier", lines=[line]) for line in lines])


def sample_unique(name, item_class, base, lines):
    """Un único de muestra. Los rangos de los datos, «(20-40)», pasan a la forma del juego, «20(20-40)», desde su mínimo."""
    lines = [re.sub(r"(?<![\d.])\((-?[\d.]+)([-–])(-?[\d.]+)\)", r"\1(\1\2\3)", line) for line in lines]
    return Item(item_class, "Unique", name, base, modifiers=[Modifier("Unique Modifier", lines=[line]) for line in lines])


def modifiers_met(own, slot, stated, current, match):
    """Lo que pide la build que ya da la pieza que se lleva, sin contar sus runas. Una rara nunca tendrá el nombre de la de la build."""
    if not current or current.rarity == "Unique":
        return []
    if stated:
        item_class, base = slot_base(slot, current) or (current.item_class, base_name(current))
        # En un arma, los mismos modificadores en una base peor dan menos daño.
        if item_class != stated[0] or item_class in ONE_HAND | TWO_HAND and gear_level(base) < gear_level(stated[1]):
            return []
    lines = [line for m in current.modifiers if "rune" not in m.kind.lower() for line in m.lines]
    return [row for row, (_, share) in zip(own, amounts_given(own, lines)) if share >= match]


# Resistencias

@dataclass
class Rune:
    slot: str
    name: str
    value: int
    element: str
    replaces: bool


@dataclass
class Piece:
    slot: str
    item: Item | None
    base: str
    wanted: list[tuple[str, str]]  # (modificador, detalle)
    search: Item
    change: dict[str, float]
    lines: list[str]
    kept: object = None  # preserve.Kept, si se mira lo que se perdería con el cambio


def fill_attributes(item_class, base, texts, wanted, level, lack):
    """Añade a la pieza los atributos que faltarían para seguir llevando todo. Devuelve si ha sido posible."""
    for attribute, amount in lack().items():
        reach = easy_tier(item_class, base, f"+1 to {attribute}", level, amount) if attribute != "grip" else None
        # Resistencias y atributos son sufijos, y solo caben tres.
        if not reach or reach.value < amount or sum(_ladder_is_suffix(item_class, base, t) for t in texts) >= 3:
            return False
        texts.append(reach.text)
        wanted.append((reach.text, "Needed to keep everything equipped"))
    return not lack()


def _ladder_is_suffix(item_class, base, line):
    return any(template(tiers[0].lines[0]) == template(line) for tiers in load_pool(load_data()["bases"][item_class][base]).suffix)


def _worst(need):
    return max(ELEMENTS, key=lambda e: need[e])


def choose_runes(character, need, allowed):
    """Runas para los huecos libres y, si no bastan, en lugar de las que no dan resistencias. Descuenta de «need» lo que aportan.

    «allowed(hueco, cuántas, de cuántas)» dice si se pueden perder esas runas y seguir llevando todo el equipo.
    """
    chosen = []
    worn = character.equipment
    pieces = [(slot, worn[slot]) for slot in (*_ARMOUR, "Weapon 2") if slot in worn and (slot in _ARMOUR or any(worn[slot].defences.values()))]
    for replaces in (False, True):
        for slot, item in pieces:
            count = item.free_sockets
            if replaces:
                given = line_resistances([line for m in item.modifiers if "rune" in m.kind.lower() for line in m.lines])
                count = 0 if any(given.values()) else item.sockets.count("S") - count
            for position in range(1, count + 1):
                element = _worst(need)
                if need[element] <= 0:
                    return chosen
                if replaces and not allowed(slot, position, count):
                    break
                # Las Perfect cuestan mucho más y dan poco más.
                name, value = best_rune(element, min(character.level, 49))
                need[element] -= value
                chosen.append(Rune(slot, name, value, element, replaces))
    return chosen


def _piece(character, slot, need, lack, preserve=None):
    """La mejora fácil de un hueco: dos resistencias que falten, sin perder la vida que ya da."""
    item, level = character.equipment.get(slot), character.level
    found = slot_base(slot, item)
    if not found:
        return None
    item_class, base = found
    had = line_resistances(line for m in (item.modifiers if item else []) if "rune" not in m.kind.lower() for line in m.lines)
    short = {e: need[e] + had[e] for e in ELEMENTS}  # sin la pieza actual
    change, wanted, texts, given = {e: -had[e] for e in ELEMENTS}, [], [], []
    if item_class == "Rings":
        element = _worst(short)
        base = _RINGS[element]
        if gear_level(base) <= level:
            change[element] += 20
            short[element] -= 20
            given.append(f"+20% to {element} Resistance")
            wanted.append((base, f"Its implicit gives +(20-30)% to {element} Resistance"))
    for element in sorted(ELEMENTS, key=lambda e: -short[e])[:2]:
        if short[element] > 0 and (reach := easy_tier(item_class, base, f"+1% to {element} Resistance", level)):
            change[element] += reach.value
            wanted.append((reach.text, reach.detail))
            texts.append(reach.text)
    if not texts:
        return None
    if not fill_attributes(item_class, base, texts, wanted, level, lambda: lack(slot, item_class, base, texts)):
        return None
    life = item.totals.get("Life", 0) if item else 0
    if life and (reach := easy_tier(item_class, base, "+1 to maximum Life", level, life)):
        text = f"+{min(reach.value, life):.0f} to maximum Life"
        wanted.append((text, f"Yours gives +{life:.0f}"))
        texts.append(text)
    if item_class != "Rings" and (
            better := similar_base(item_class, base, level, lambda b: not lack(slot, item_class, b, texts))):
        wanted.append((better, f"Or a similar base. Requires level {gear_level(better)}"))
        base = better
    if not preserve:
        return Piece(slot, item, base, wanted, search_for(item_class, base, texts), change, texts)
    kept = preserve(slot, item_class, base, texts, need, given)
    total = line_resistances([*given, *kept.lines])
    return Piece(slot, item, base, wanted, search_for(item_class, base, kept.lines), {e: total[e] - had[e] for e in ELEMENTS}, kept.lines, kept)


def choose_pieces(character, need, keep, lack, chosen_piece, preserve=None):
    """Piezas que conviene cambiar, de la que más ayuda a la que menos. «keep»: huecos que ya tienen la de la build.

    «lack(hueco, clase, base, líneas)» son los atributos que faltarían con esa pieza; «chosen_piece», a quién avisar de cada elegida;
    «preserve(hueco, clase, base, líneas, lo que falta, lo que da el implícito)», el preserve.Kept para no perder nada con el cambio.
    """
    slots = [*_ARMOUR, "Belt", "Amulet", "Ring 1", "Ring 2"]
    off_hand = slot_base("Weapon 2", character.equipment.get("Weapon 2"))
    if off_hand and (off_hand[0] in OFF_HAND - {"Quivers"} or "Shield" in off_hand[0]):
        slots.append("Weapon 2")
    chosen = []

    def missing(change=None):
        return sum(max(0, need[e] - (change[e] if change else 0)) for e in ELEMENTS)

    # Durante la campaña unos pocos puntos no merecen un cambio; después, cada uno por debajo de la máxima se nota.
    least = 8 if character.level < CAMPAIGN_END else 1
    while missing() >= 1 and len(chosen) < MAX_PIECES:
        options = [p for slot in slots if slot not in keep and (p := _piece(character, slot, need, lack, preserve))]
        best = min(options, key=lambda p: missing(p.change), default=None)
        if not best or missing() - missing(best.change) < min(least, missing()):
            break
        chosen.append(best)
        chosen_piece(best)
        slots.remove(best.slot)
        for element in ELEMENTS:
            need[element] -= best.change[element]
    return chosen


# Piezas intermedias

@dataclass
class StandIn:
    base: str
    wanted: list[tuple[str, str]]
    search: Item
    lines: list[str]


def stand_in(item_class, base, rows, current, level, lack):
    """Una pieza rara con lo que se pueda conseguir ya de «rows», o None si no hay nada parecido la actual ya sirve o no se podría
    llevar. «lack(clase, base, líneas)» son los atributos que faltarían."""
    found = []
    single = [row.replace("all Elemental Resistances", f"{e} Resistance") for row in rows if row.endswith("% to all Elemental Resistances") for e in ELEMENTS]
    whole = [row for row in rows if easy_tier(item_class, base, row, level)]
    # Pocas piezas raras dan todas las resistencias a la vez: si no puede ser, por separado.
    for row in whole + [row for row in single if row not in whole]:
        numbers = values(row)
        reach = easy_tier(item_class, base, row, level, numbers[0][1] if numbers else None)
        if reach and all(template(reach.text) != template(f.text) for f in found):
            found.append(reach)
    found = found[:4]  # con más, casi no se encuentran
    covered = sum(share >= 0.8 for _, share in amounts_given([f.text for f in found], item_lines(current)))
    if not found or covered * 2 >= len(found):
        return None
    wanted, texts = [(f.text, f.detail) for f in found], [f.text for f in found]
    usable = base if gear_level(base) <= level else ""
    better = similar_base(item_class, base, level, lambda b: not lack(item_class, b, texts))
    if not better:
        better = similar_base(item_class, base, level) or usable
        if better and not fill_attributes(item_class, better, texts, wanted, level, lambda: lack(item_class, better, texts)):
            return None
    if better:
        wanted.append((better, f"Or a similar base. Requires level {gear_level(better)}"))
    return StandIn(better or base, wanted, search_for(item_class, better or base, texts), texts)
