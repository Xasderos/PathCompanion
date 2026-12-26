"""Si un objeto acerca al personaje a su build: que se pueda llevar, resistencias que faltan y modificadores que pide.

Solo calcula. No valora el daño ni otras defensas.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import base_name, template, values
from pathcompanion.attributes import BIG, effect_of, wear
from pathcompanion.equipment import ONE_HAND, TWO_HAND, WEAPON_SLOTS, possible_slots
from pathcompanion.item import plain_line, resistances
from pathcompanion.passives import best_rune, gear_level
from pathcompanion.upgrades import ELEMENTS, character_resistances, goal_at, item_lines, line_resistances, settle, slot_base

_ORDER = ("better", "mixed", "same", "worse")
_ENOUGH_RESISTANCE = 3  # puntos que faltaban y que importan
_ENOUGH_MATCH = 0.25  # parte de un modificador de la build
_LOW = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")


@dataclass
class Verdict:
    slot: str
    kind: str  # better, mixed, same o worse
    title: str
    current: str  # nombre de la pieza con la que se compara
    lines: list[tuple[str, str, str]] = field(default_factory=list)  # (texto, detalle, better, worse o "")
    blocked: bool = False  # todavía no se puede llevar
    gain: float = 0


def _class(slot, item):
    return (slot_base(slot, item) or ("",))[0] if item else ""


def _slots(item, me, plan):
    """Huecos donde tiene sentido ponerlo, con los otros conjuntos de armas si el personaje o la build los usan."""
    options = list(possible_slots(item.item_class))
    if item.item_class in BIG and _class("Weapon 2", me.equipment.get("Weapon 2")) in BIG:
        options.append("Weapon 2")  # dos armas a dos manos
    if item.item_class == "Rings":
        options += [slot for slot in ("Ring 3",) if slot in me.equipment or slot in plan.targets]
    for slot in [s for s in options if s in WEAPON_SLOTS]:
        for other in (f"{slot} Swap", f"{slot} Set 3"):
            wanted = plan.targets.get(other)
            if item.item_class in (wanted and wanted.item_class, _class(other, me.equipment.get(other))):
                options.append(other)
    return options


def _amount(row, lines):
    """(cuánto dan esas líneas de lo que pide una, qué parte de lo pedido es)"""
    row = _LOW.sub(lambda m: m[1], plain_line(row))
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


def judge(item, me, plan, goal, quests=None):
    """[Verdict] por hueco, del que más mejora al que menos. Vacío si el plan no trata esa clase de objeto."""
    slots = _slots(item, me, plan)
    if slots and "Unidentified" in item.flags:
        return [Verdict(slots[0], "same", "Identify it to check it against your plan", "")]
    found = [_judge(item, slot, me, plan, goal, quests) for slot in slots]
    return sorted(found, key=lambda v: (v.blocked, _ORDER.index(v.kind), -v.gain))


def _same_piece(item, current):
    if not current or (item.name, item.base) != (current.name, current.base) or item.rarity not in ("Rare", "Unique"):
        return False
    return item.rarity == "Rare" or sorted(map(settle, item_lines(item))) == sorted(map(settle, item_lines(current)))


def _judge(item, slot, me, plan, goal, quests):
    current, target = me.equipment.get(slot), plan.targets.get(slot)
    found = Verdict(slot, "same", "", current.name or current.base if current else "")
    if _same_piece(item, current):
        found.title = "You are already wearing it"
        return found
    problems, warnings = _wearable(item, slot, me, plan)
    found.blocked = bool(problems)
    resistance, resistance_lines = _resistances(item, slot, me, goal, quests)
    match, match_lines = _match(item, current, slot, target)
    found.lines = [*problems, *warnings, *resistance_lines, *match_lines]
    found.gain = resistance / 30 + match
    if room := goal and item.free_sockets:
        _, value = best_rune("Fire", min(me.level, 49))
        found.lines.append((f"{room} open rune {'slot' if room == 1 else 'slots'}", f"Up to +{value}% to one resistance each", ""))
    if item.dps:
        found.lines.append(("Damage is not judged here", "Compare the DPS in the table", ""))

    unique = target and target.unique.casefold()
    if unique and item.name.casefold() == unique and (not current or current.name.casefold() != unique):
        found.kind, found.title = "better", "The piece your build uses"
    elif target and target.owned and not (unique and item.name.casefold() == unique):
        found.kind, found.title = "worse", "You already wear the piece your build uses"
    else:
        found.kind, found.title = _decide(resistance, match, current, resistance_lines or target and target.wants)
    if found.blocked:
        found.title += ", but you cannot wear it yet" if found.kind == "better" else ". You cannot wear it yet"
    return found


def _decide(resistance, match, current, known):
    protects = (resistance >= _ENOUGH_RESISTANCE) - (resistance <= -_ENOUGH_RESISTANCE)
    closer = (match >= _ENOUGH_MATCH) - (match <= -_ENOUGH_MATCH)
    if protects * closer < 0:
        return "mixed", ("Trade-off: resistances you need, but further from the build" if protects > 0 else
                         "Trade-off: closer to the build, but you lose resistances you need")
    if protects + closer > 0:
        return "better", "Upgrade for your plan"
    if protects + closer < 0:
        return "worse", "Not an upgrade for your plan"
    if not current:
        return "better", "Better than an empty slot"
    return "same", "About the same for your plan" if known else "Your build gives no details for this slot"


def _wearable(item, slot, me, plan):
    """(lo que impide llevarlo ahora, lo que lo impedirá más adelante en el plan)"""
    problems, warnings = [], []
    base = base_name(item)
    stated = re.search(r"Level (\d+)", item.requires)
    level = max(int(stated[1]) if stated else 0, gear_level(base), gear_level(item.name) if item.rarity == "Unique" else 0)
    if level > me.level:
        problems.append((f"Requires level {level}", f"You are level {me.level}", "worse"))
    outfit = plan.outfit
    trial = outfit.worn | {slot: wear(item.name, item.item_class, base, item_lines(item))}

    def lack(index):
        """Lo que falta por culpa de esta pieza, no lo que ya faltaría con la actual."""
        before = outfit.lack(outfit.worn, index, index)
        return {a: n for a, n in outfit.lack(trial, index, index).items() if n > before.get(a, 0)}

    now = lack(0)
    if other := _other_hand(item, slot, me):
        warnings.append((f"You would have to take off {other.name or other.base}", "This weapon needs both hands", "worse"))
    if missing := _listed(now):
        problems.append((f"You would lack {missing}", "To wear it together with the rest of your gear and gems", "worse"))
    if "grip" in now:
        problems.append(("You cannot hold it with your other weapon", "Your passives do not allow both at once", "worse"))
    for index in range(1, len(outfit.states)):
        later = {a: n for a, n in lack(index).items() if n > now.get(a, 0)}
        if later:
            text = f"you would lack {_listed(later)}" if _listed(later) else "you could not hold it with your other weapon"
            place = f"From level {outfit.states[index].level}" if outfit.states[index].level > me.level else "After reassigning passives"
            warnings.append((f"{place} {text}", "Following the plan with the gear you wear now", "worse"))
            break
    return problems, warnings


def _other_hand(item, slot, me):
    """Lo que hay en la otra mano si con esta arma no cabe nada en ella. Las que sí pueden compartir manos las mira Outfit."""
    if item.item_class not in TWO_HAND - BIG:
        return None
    place = slot.replace("Weapon 1", "Weapon 2")
    other = me.equipment.get(place)
    return other if other and "Quiver" not in other.base else None


def _listed(lacking):
    return " and ".join(f"{amount:.0f} {attribute}" for attribute, amount in lacking.items() if attribute != "grip")


def _resistances(item, slot, me, goal, quests):
    """(puntos ganados de los que faltaban para el objetivo, líneas)"""
    if not goal:
        return 0, []
    goal = goal_at(goal, me.level)
    before = character_resistances(me, quests).values
    changed = type(me)(me.class_name, me.ascendancy, me.level, me.equipment | {slot: item}, me.passives, me.skills, me.attributes)
    after = character_resistances(changed, quests).values
    lines, gained = [], 0
    for element in ELEMENTS:
        useful = max(0, goal - before[element]) - max(0, goal - after[element])
        gained += useful
        if round(after[element]) != round(before[element]):
            kind = "better" if useful > 0 else "worse" if useful < 0 else ""
            lines.append((f"{element} Resistance {before[element]:.0f}% → {after[element]:.0f}%", f"Goal {goal}%", kind))
    return gained, lines


def _match(item, current, slot, target):
    """(modificadores de la build ganados o perdidos, líneas)"""
    if not target:
        return 0, []
    lines, total = [], 0
    mine = item_lines(item)
    old = item_lines(current)
    if target.item_class and target.item_class != item.item_class and (item.item_class in ONE_HAND | TWO_HAND or slot.startswith("Weapon")):
        lines.append((f"Your build uses {target.item_class} here", target.title, "worse"))
        mine = []
    if target.item_class and current and (known := _class(slot, current)) and known != target.item_class:
        old = []
    for row in target.wants:
        (have, new), (had, before) = _amount(row, mine), _amount(row, old)
        total += new - before
        if new or before:
            change = "better" if new > before else "worse" if new < before else ""
            lines.append((f"Build: {row}", f"This {have:g} · Yours {had:g}" if values(row) else "This has it" if new else "Only yours has it", change))
    if target.wants and not any(line[0].startswith("Build: ") for line in lines):
        lines.append(("None of the modifiers your build asks for", target.title, ""))
    return total, lines
