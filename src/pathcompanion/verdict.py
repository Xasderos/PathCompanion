"""Si un objeto mejora al personaje y lo acerca a su build: resistencias que faltan, daño de cada habilidad, vida y modificadores
que pide la build. Solo calcula. El daño y la vida son estimaciones de damage.py. Cuándo se puede llevar lo dice moment.py.
"""
import re
from dataclasses import dataclass, field, replace

from pathcompanion.affixes import base_name, template, values
from pathcompanion.attributes import BIG, Outfit, State, put, wear
from pathcompanion.damage import compare, ignored, pool, rearm
from pathcompanion.equipment import ONE_HAND, TWO_HAND, WEAPON_SLOTS, possible_slots
from pathcompanion.item import plain_line
from pathcompanion.passives import best_rune, gear_level, load_tree
from pathcompanion.granted import needing
from pathcompanion.upgrades import ELEMENTS, amounts_given, character_resistances, goal_at, item_lines, line_resistances, settle, slot_base

_ORDER = ("better", "mixed", "same", "worse")
# Cuánto cuenta cada cosa: con 1 ya es un cambio claro. Las resistencias que faltan pesan más, como en el plan.
_RESISTANCE = 1 / 10  # por punto de los que faltaban
_DAMAGE = 1 / 10  # por 1 % de media entre las habilidades
_LIFE = 1 / 10  # por 1 % de vida y escudo de energía
_MATCH = 1 / 2  # por modificador de la build; menos, porque suelen notarse también en lo demás
_CLEAR = 0.3  # a partir de aquí, un cambio se nota
_WORTH_SAYING = 0.5  # a partir de aquí, una mejora no tapa una pérdida, ni al revés


@dataclass
class Verdict:
    slot: str
    kind: str  # better, mixed, same o worse
    title: str
    current: str  # nombre de la pieza con la que se compara
    lines: list[tuple[str, str, str]] = field(default_factory=list)  # (texto, detalle, better, worse o "")
    gain: float = 0
    skills: list[tuple[str, str, str]] = field(default_factory=list)  # lo mismo que lines, por habilidad
    problems: list[tuple[str, str, str]] = field(default_factory=list)  # lo que impide llevarlo ahora
    settled: bool = False  # no hay más que decir: ya lo lleva, o lleva el de la build
    # Lo que añade moment.py
    advice: str = ""  # si compensa y cuándo; sin ella, vale «title»
    when: str = ""  # now, later, maybe (solo si falta la de la build), no o never
    temporary: bool = False
    level: int = 0  # al que se ha comparado, si no es el actual
    moments: list[tuple[str, str, str]] = field(default_factory=list)  # por qué no antes y por qué deja de servir

    @property
    def useful(self):
        return self.kind == "better" or self.kind == "mixed" and self.gain > _CLEAR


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


def judge(item, me, plan, goal, quests=None):
    """[Verdict] por hueco, del que más mejora al que menos. Vacío si el plan no trata esa clase de objeto.

    Solo lo que aporta: si se puede llevar y cuándo lo miran moment.py y kept.py.
    """
    slots = _slots(item, me, plan)
    if slots and "Unidentified" in item.flags:
        return [Verdict(slots[0], "same", "Identify it to check it against your plan", "", settled=True)]
    found = [judge_in(item, slot, me, plan, goal, quests) for slot in slots]
    return sorted(found, key=lambda v: (_ORDER.index(v.kind), -v.gain))


def _runes(item):
    """{forma: valores} de lo que dan sus runas, sumando las iguales. Sin «Bonded», que no se cuenta en nada."""
    total = {}
    for line in (settle(line) for m in item.modifiers if "rune" in m.kind.lower() for line in m.lines if not line.startswith("Bonded")):
        numbers, form = [v[1] for v in values(line)], template(line)
        total[form] = [a + b for a, b in zip(total.get(form, [0] * len(numbers)), numbers)]
    return total


def same_piece(item, current):
    """Si es la que ya lleva, con las mismas runas. De una rara no se compara lo demás: PoB no aplica los catalizadores."""
    if not current or (item.name, item.base) != (current.name, current.base) or item.rarity not in ("Rare", "Unique"):
        return False
    if item.rarity == "Rare":
        return _runes(item) == _runes(current)
    return sorted(map(settle, item_lines(item))) == sorted(map(settle, item_lines(current)))


def judge_in(item, slot, me, plan, goal, quests=None):
    current, target = me.equipment.get(slot), plan.targets.get(slot)
    found = Verdict(slot, "same", "", current.name or current.base if current else "")
    if same_piece(item, current):
        found.title, found.settled = "You are already wearing it", True
        return found
    found.problems, _, helps = _wearable(item, slot, me, plan.outfit)
    hands = []
    if other := other_hand(item, slot, me):
        hands.append((f"You would have to take off {other.name or other.base}", "A two-handed weapon leaves no room for the other", "worse"))
    changed = rearm(me.equipment, slot, item, True)[0] if slot.startswith("Weapon") else me.equipment | {slot: item}
    resistance, resistance_lines = _resistances(changed, me, goal, quests)
    drops = resistance_drops(changed, me, goal, quests)
    match, match_lines = _match(item, current, slot, target)
    damage, damage_lines, found.skills = _damage(changed, slot, me, plan)
    life, life_lines = _life(item, slot, changed, me, plan)
    found.lines = [*hands, *drops, *helps, *resistance_lines, *damage_lines, *life_lines, *match_lines]
    parts = {"resistances": resistance * _RESISTANCE, "damage": damage * _DAMAGE, "life": life * _LIFE, "build modifiers": match * _MATCH,
             "attributes for gear to come": 1 if helps else 0}
    found.gain = sum(parts.values())
    if room := goal and item.free_sockets:
        _, value = best_rune("Fire", min(me.level, 49))
        found.lines.append((f"{room} open rune {'slot' if room == 1 else 'slots'}", f"Up to +{value}% to one resistance each", ""))
    if unknown := ignored(item):
        found.lines.append((f"Not counted: {unknown[0]}" + (f" and {len(unknown) - 1} more" if len(unknown) > 1 else ""), "Judge it yourself", ""))

    unique = target and target.unique.casefold()
    if unique and item.name.casefold() == unique and (not current or current.name.casefold() != unique):
        found.kind, found.title = "better", "The piece your build uses"
    elif target and target.owned and not (unique and item.name.casefold() == unique) and (item.name, item.base) != (current.name, current.base):
        found.kind, found.title, found.settled = "worse", "You already wear the piece your build uses", True
    else:
        found.kind, found.title = _decide(parts, current, resistance_lines or found.skills or target and target.wants)
        if drops and found.kind in ("better", "same"):  # aunque lo demás compense, no puede pasar inadvertido
            found.kind, found.title = "mixed", f"Trade-off{', overall better' if found.gain > _CLEAR else ''}: less resistance than you need"
    return found


def _decide(parts, current, known):
    """(resultado, frase) con todo junto. Si algo mejora y algo empeora claramente, se dice hacia dónde se inclina."""
    total = sum(parts.values())
    gains = [name for name, value in parts.items() if value >= _WORTH_SAYING]
    losses = [name for name, value in parts.items() if value <= -_WORTH_SAYING]
    if gains and losses:
        lean = "better" if total > _CLEAR else "worse" if total < -_CLEAR else "even"
        return "mixed", f"Trade-off, {'' if lean == 'even' else 'overall '}{lean}: more {_names(gains)}, less {_names(losses)}"
    if total >= _CLEAR:
        return "better", "Upgrade for your plan"
    if total <= -_CLEAR:
        return "worse", "Not an upgrade for your plan"
    if not current:
        return "better", "Better than an empty slot"
    return "same", "About the same for your plan" if known else "Your build gives no details for this slot"


def _names(names):
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _damage(changed, slot, me, plan):
    """(% medio que cambia el daño, línea general, líneas por habilidad)"""
    changes = compare(me, changed, slot, plan.skills)
    lines, counted = [], []
    several = len({c.weapon_set for c in changes}) > 1 or slot.startswith("Weapon") and any(s.endswith(("Swap", "Set 3")) for s in me.equipment)
    # En el conjunto cuentan las que usa la build; si no tiene ninguna de ellas, todas.
    wanted = [c for c in changes if c.wanted] or changes
    for change in sorted(changes, key=lambda c: (not c.wanted, c.planned)):
        about = " · ".join(filter(None, (several and f"Weapon set {change.weapon_set}", change.planned and "You do not have it yet",
                                         plan.skills and not change.wanted and "Not in your build")))
        if change.percent is None:
            value, kind = ("Becomes usable", "better") if change.usable else ("Cannot be used with it", "worse")
        else:
            percent = round(change.percent)
            value, kind = f"{percent:+d}%" if percent else "same", "better" if percent > 0 else "worse" if percent < 0 else ""
        lines.append((f"{change.name}{f' ({about})' if about else ''}", value, kind))
        if change in wanted and (change.percent is not None or not change.usable):
            counted.append(-100 if change.percent is None else change.percent)
    if not counted:
        return 0, [], lines
    average = sum(counted) / len(counted)
    kind = "better" if round(average) > 0 else "worse" if round(average) < 0 else ""
    skills = "1 skill" if len(counted) == 1 else f"{len(counted)} skills"
    return average, [(f"Damage {average:+.0f}%" if round(average) else "Damage: same", f"Estimated average of {skills}", kind)], lines


def _life(item, slot, changed, me, plan):
    """(% que cambian la vida y el escudo de energía, líneas)"""
    outfit = plan.outfit
    trial = _with(item, slot, outfit)
    before = pool(me, me.equipment, outfit.has(0, 1)[0])
    after = pool(me, changed, outfit.has(0, 1, trial)[0])
    lines = [(f"{name} {old:,.0f} → {new:,.0f}", "Estimated", "better" if new > old else "worse")
             for name, old, new in zip(("Life", "Energy Shield"), before, after) if round(old) != round(new)]
    return 100 * (sum(after) / sum(before) - 1), lines


def outfit_now(me):
    """El personaje como está, sin plan: para comprobar los atributos cuando no hay una build objetivo."""
    tree = load_tree()
    nodes = {n: s for n, s in me.passives.items() if n in tree.nodes}
    ascendancy = frozenset(n for n in nodes if tree.nodes[n].ascendancy)
    worn = {slot: wear(i.name, *(slot_base(slot, i) or ("", "")), item_lines(i)) for slot, i in me.equipment.items()}
    state = State(me.level, {n: s for n, s in nodes.items() if n not in ascendancy}, ascendancy)
    return Outfit(me.class_name, tree.find_ascendancy(me.ascendancy), [state], me.attributes, worn, needing(me), me.choices)


def wear_checks(item, me, outfit, goal=0, quests=None):
    """{hueco: líneas con lo que impediría llevar todo el equipo, ahora o más adelante, y las resistencias que dejaría cortas}. Sin líneas, no hay problema."""
    found = {}
    for slot in possible_slots(item.item_class):
        problems, warnings, helps = ([], [], []) if same_piece(item, me.equipment.get(slot)) else _wearable(item, slot, me, outfit)
        found[slot] = [*problems, *warnings, *helps]
        if goal and not same_piece(item, me.equipment.get(slot)):
            found[slot] += resistance_drops(with_item(item, slot, me), me, goal, quests)
    return found


def _with(item, slot, outfit):
    return put(outfit.worn, slot, wear(item.name, item.item_class, base_name(item), item_lines(item)))


def required_level(item):
    stated = re.search(r"Level (\d+)", item.requires)
    return max(int(stated[1]) if stated else 0, gear_level(base_name(item)), gear_level(item.name) if item.rarity == "Unique" else 0)


def _wearable(item, slot, me, outfit):
    """(lo que impide llevarlo ahora, lo que impedirá llevarlo todo más adelante, atributos que da para piezas por venir)"""
    problems, warnings, helps = [], [], []
    level = required_level(item)
    if level > me.level:
        problems.append((f"Requires level {level}", f"You are level {me.level}", "worse"))
    trial = _with(item, slot, outfit)

    def lack(index):
        """Lo que falta por culpa de esta pieza, no lo que ya faltaría con la actual."""
        before = outfit.lack(outfit.worn, index, index, index > 0)
        return {a: n for a, n in outfit.lack(trial, index, index, index > 0).items() if n > before.get(a, 0)}

    now = lack(0)
    if missing := listed(now):
        already = outfit.unmet(outfit.worn)
        names = [name for name in outfit.unmet(trial) if name not in already] or ["the rest of your gear and gems"]
        problems.append((f"You would lack {missing}", f"Needed for {', '.join(names[:3])}{' and more' if len(names) > 3 else ''}", "worse"))
    if "grip" in now:
        problems.append(("You cannot hold it with your other weapon", "Your passives do not allow both at once", "worse"))
    for index in range(1, len(outfit.states)):
        later = {a: n for a, n in lack(index).items() if n > now.get(a, 0)}
        if later:
            text = f"you would lack {listed(later)}" if listed(later) else "you could not hold it with your other weapon"
            place = f"From level {outfit.states[index].level}" if outfit.states[index].level > me.level else "After reassigning passives"
            warnings.append((f"{place} {text}", "Following the plan with the gear you wear now", "worse"))
            break
    worse, better = outfit.ahead(trial, slot)
    for coming, more in worse:
        if more := {a: n for a, n in more.items() if n > now.get(a, 0)}:
            text = f"Later you would lack {listed(more)}" if listed(more) else "Later you could not hold both weapons"
            warnings.append((text, f"When you equip the next piece of your plan, {coming.piece.name}", "worse"))
            break
    if better and not problems and not warnings and (given := listed(better[0][1])):
        helps.append((f"Gives {given} you will need", f"For the next piece of your plan, {better[0][0].piece.name}", "better"))
    return problems, warnings, helps


def other_hand(item, slot, me):
    """Lo que hay que quitar de la otra mano para llevar esta arma. Las que sí pueden compartir manos las mira Outfit."""
    return rearm(me.equipment, slot, item, True)[1] if slot.startswith("Weapon") else None


def listed(lacking):
    return " and ".join(f"{amount:.0f} {attribute}" for attribute, amount in lacking.items() if attribute != "grip")


def _resistances(changed, me, goal, quests):
    """(puntos ganados de los que faltaban para el objetivo, líneas)"""
    if not goal:
        return 0, []
    before, after = character_resistances(me, quests), character_resistances(replace(me, equipment=changed), quests)
    lines, gained = [], 0
    for element in ELEMENTS:
        old, new = before.values[element], after.values[element]
        goals = [goal_at(goal, me.level, found.caps[element]) for found in (before, after)]
        useful = min(new, goals[1]) - min(old, goals[0])  # lo que cuenta, también si cambia la máxima
        gained += useful
        kind = "better" if useful > 0 else "worse" if useful < 0 else ""
        if before.caps[element] != after.caps[element]:
            lines.append((f"Maximum {element} Resistance {before.caps[element]}% → {after.caps[element]}%", "", kind))
        if round(new) != round(old):
            lines.append((f"{element} Resistance {old:.0f}% → {new:.0f}%", f"Goal {goals[1]}%", kind))
    return gained, lines


def resistance_drops(changed, me, goal, quests=None):
    """Líneas con los elementos que ese equipo dejaría, por su culpa, por debajo de lo que conviene a este nivel."""
    if not goal:
        return []
    before, after = character_resistances(me, quests), character_resistances(replace(me, equipment=changed), quests)
    found = []
    for element in ELEMENTS:
        old, new = round(before.values[element]), round(after.values[element])
        aim = goal_at(goal, me.level, after.caps[element])
        if new < min(old, aim):
            found.append((f"{element} Resistance would {'drop below' if old >= aim else 'be further from'} {aim}%", f"{old}% → {new}%. Make up for it in another piece", "worse"))
    return found


def with_item(item, slot, me):
    """El equipo con el objeto en ese hueco, sin lo que haya que quitar de la otra mano."""
    changed = rearm(me.equipment, slot, item, True)[0] if slot.startswith("Weapon") else me.equipment | {slot: item}
    return {s: i for s, i in changed.items() if s != displaced(item, slot, me)}


def displaced(item, slot, me):
    """El hueco de la otra mano que el juego vacía al equipar esta arma, o ""."""
    if not slot.startswith("Weapon"):
        return ""
    place = slot.replace("Weapon 1", "Weapon 2") if slot.startswith("Weapon 1") else slot.replace("Weapon 2", "Weapon 1")
    if place not in me.equipment:
        return ""
    outfit = outfit_now(me)
    grips = "grip" in outfit.lack(outfit.worn, 0, 0) or "grip" not in outfit.lack(_with(item, slot, outfit), 0, 0)
    return "" if grips and not other_hand(item, slot, me) else place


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
    for row, (have, new), (had, before) in zip(target.wants, amounts_given(target.wants, mine), amounts_given(target.wants, old)):
        total += new - before
        if new or before:
            change = "better" if new > before else "worse" if new < before else ""
            lines.append((f"Build: {row}", f"This {have:g} · Yours {had:g}" if values(row) else "This has it" if new else "Only yours has it", change))
    if target.wants and not any(line[0].startswith("Build: ") for line in lines):
        lines.append(("None of the modifiers your build asks for", target.title, ""))
    return total, lines
