"""Cómo fabricar una pieza con los modificadores que pide la build. Solo calcula.

Las reglas son las del glosario del propio juego (1.0.1): un modificador Crafted y uno Desecrated por objeto, y qué deja salir el nivel
mínimo de las monedas Greater y Perfect. Las probabilidades usan los pesos de assets/mods.json, que son estimaciones de la comunidad.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import load_craft, load_data, load_pool, template, values
from pathcompanion.equipment import ONE_HAND, TWO_HAND

SIDES = ("prefix", "suffix")
_SIDE_OMEN = {"prefix": "Sinistral", "suffix": "Dextral"}
_LORD_OMEN = {"Ulaman": "Omen of the Sovereign", "Amanamu": "Omen of the Liege", "Kurgal": "Omen of the Blackblooded"}
_JEWELLERY = {"Rings", "Amulets"}
# Nivel mínimo de los modificadores que añaden las Greater. Las Perfect no se recomiendan: cuestan unas cien veces más.
_MAGIC_FLOOR, _RARE_FLOOR = 44, 35
_GNAWED_LEVEL = 64  # nivel de objeto máximo de los huesos Gnawed
_ANCIENT_FLOOR = 40
_HARD = 1 / 200  # con menos probabilidad de completarla a la primera, se avisa de que comprarla suele ser más fácil
_ENHANCEMENT = re.compile(r"#% increased (armour|evasion rating|energy shield)(( and |, )(armour|evasion rating|energy shield))*")


@dataclass
class Recipe:
    summary: str
    steps: list[tuple[str, str]] = field(default_factory=list)  # (qué hacer, detalle)


@dataclass(eq=False)
class _Goal:
    text: str
    side: str
    wanted: float | None
    tiers: list = field(default_factory=list)  # vacío si no sale al azar
    need: int = 0  # primer tier que llega a lo pedido
    source: str = ""  # essence, desecrated, bloodforged o alloy, si solo sale por esa vía
    level: int = 1
    detail: str = ""  # esencia o señor del abismo


def percent(chance):
    if chance >= 0.1:
        return f"about {chance:.0%}"
    return f"about 1 in {float(f'{1 / chance:.2g}'):,.0f}" if chance > 1e-6 else "less than 1 in a million"


def _reaches(line, form, wanted):
    if template(line) != form:
        return False
    numbers = values(line)
    return wanted is None or not numbers or numbers[0][2] >= wanted


def _find_goal(item_class, base, line):
    """De dónde puede salir una línea en esta base, o None si no es un afijo."""
    form, numbers = template(line), values(line)
    wanted = numbers[0][1] if numbers else None
    pool = load_pool(load_data()["bases"][item_class][base])
    for side in SIDES:
        for tiers in getattr(pool, side):
            if len(tiers[0].lines) == 1 and template(tiers[0].lines[0]) == form:
                need = next((i for i, t in enumerate(tiers) if _reaches(t.lines[0], form, wanted)), None)
                if need is not None:
                    return _Goal(line, side, wanted, tiers, need, level=tiers[need].level)
    data = load_craft()
    for name, on_rare, _, side, lines in data["essences"].get(item_class, []):
        if on_rare and side in SIDES and any(_reaches(text, form, wanted) for text in lines):
            return _Goal(line, side, wanted, source="essence", detail=name)
    special = data["pools"][data["bases"][item_class][base]]
    for source in ("desecrated", "bloodforged"):
        for side, level, lord, lines in special[source]:
            if any(_reaches(text, form, wanted) for text in lines):
                return _Goal(line, side, wanted, source=source, level=level, detail=lord)
    for side, lines in data["alloys"]:
        if any(_reaches(text, form, wanted) for text in lines):
            return _Goal(line, side, wanted, source="alloy")
    # Lo pedido supera el mejor tier (calidad, runas…): lo más parecido es ese tier.
    for side in SIDES:
        for tiers in getattr(pool, side):
            if len(tiers[0].lines) == 1 and template(tiers[0].lines[0]) == form:
                return _Goal(line, side, wanted, tiers, len(tiers) - 1, level=tiers[-1].level)
    return None


def _essence_for(goal, item_class):
    """La esencia más barata que garantiza el modificador sobre un objeto mágico, o ""."""
    form = template(goal.text)
    for name, on_rare, mod, _, lines in load_craft()["essences"].get(item_class, []):  # van de Lesser a Greater
        if on_rare:
            continue
        if any(_reaches(line, form, goal.wanted) for line in lines):
            return name
        # Enhancement mejora las defensas que tenga la base.
        if "DisplayDefences" in mod and _ENHANCEMENT.fullmatch(form) and values(lines[0])[0][2] >= (goal.wanted or 0):
            return name
    return ""


class _Odds:
    """Probabilidades de cada lado de una base con un nivel de objeto."""

    def __init__(self, item_class, base, level):
        self.level = level
        self.pool = load_pool(load_data()["bases"][item_class][base])

    def _weights(self, tiers, floor):
        """[(posición, peso)] de los tiers que pueden salir."""
        open_tiers = [(i, t) for i, t in enumerate(tiers) if t.level <= self.level]
        # El nivel mínimo no excluye del todo ningún modificador: si no llega, queda su mejor tier.
        return [(i, t.weight or 0) for i, t in open_tiers if t.level >= floor] or [(i, t.weight or 0) for i, t in open_tiers[-1:]]

    def _total(self, side, floor):
        return sum(w for tiers in getattr(self.pool, side) for _, w in self._weights(tiers, floor))

    def known(self, goals):
        return all(g.tiers and all(t.weight is not None for t in g.tiers[g.need:]) for g in goals)

    def one_of(self, side, goals, floor):
        """Probabilidad de que un modificador nuevo de ese lado sea alguno de los buscados, o None si no hay pesos."""
        total = self._total(side, floor)
        if not goals or not total or not self.known(goals):
            return None
        return sum(w for g in goals for i, w in self._weights(g.tiers, floor) if i >= g.need) / total

    def all_of(self, side, goals, floors):
        """Probabilidad de conseguirlos todos, con un modificador nuevo por cada nivel mínimo de «floors»."""
        if not goals:
            return 1.0
        if not self.known(goals):
            return None

        def draw(missing, taken, left):
            if not missing:
                return 1.0
            if len(missing) > len(left):
                return 0.0
            floor, rest = left[0], left[1:]
            total = self._total(side, floor) - sum(w for g in taken for _, w in self._weights(g.tiers, floor))
            if total <= 0:
                return 0.0
            result = 0.0
            other = 1.0
            for goal in missing:
                weights = self._weights(goal.tiers, floor)
                hit = sum(w for i, w in weights if i >= goal.need) / total
                # Si sale con un tier peor, ocupa su sitio y ya no puede salir bien.
                other -= sum(w for _, w in weights) / total
                if hit:
                    result += hit * draw([g for g in missing if g is not goal], [*taken, goal], rest)
            return result + max(0.0, other) * draw(missing, taken, rest)

        return draw(list(goals), [], tuple(floors))


def _names(goals):
    return " · ".join(g.text for g in goals)


def _materials(item_class, great):
    """(material de forja, frasco de sangre, hueso) de la clase."""
    if item_class in ONE_HAND | TWO_HAND or item_class == "Quivers":
        return "Sanguine Iron" if great else "Crimson Iron", "Bloodvial of Komaki", "Jawbone"
    if item_class in _JEWELLERY:
        return "Auric Gold" if great else "Vermilion Gold", "Bloodvial of Rithva", "Collarbone"
    return "Incurable Hide" if great else "Scarlet Hide", "Bloodvial of Eldra", "Collarbone" if item_class == "Belts" else "Rib"


def craft(item_class, base, lines, exact=True):
    """Receta para una pieza rara, o None si no hay nada que fabricar. «exact»: la build pide esa base, no una parecida."""
    if base not in load_craft()["bases"].get(item_class, {}):
        return None
    goals, extra, seen = {side: [] for side in SIDES}, [], set()
    for line in lines:
        goal = _find_goal(item_class, base, line)
        if not goal or template(line) in seen:
            continue
        seen.add(template(line))
        # Un solo modificador Crafted (esencia o aleación), uno Desecrated y uno Bloodforged por objeto.
        kind = "crafted" if goal.source in ("essence", "alloy") else goal.source
        if len(goals[goal.side]) >= 3 or kind and kind in seen:
            extra.append(goal)
            continue
        seen.add(kind)
        goals[goal.side].append(goal)
    everything = goals["prefix"] + goals["suffix"]
    if not everything:
        return None

    needed = max(g.level for g in everything)
    level = max(needed, _MAGIC_FLOOR) if needed >= _RARE_FLOOR else needed
    odds = _Odds(item_class, base, level)
    magic_floor, rare_floor = (_MAGIC_FLOOR, _RARE_FLOOR) if level >= _MAGIC_FLOOR else (0, 0)
    great = "Greater " if rare_floor else ""
    special = {g.source: g for g in everything if g.source}
    crafted = special.get("essence") or special.get("alloy")

    def whole(chosen):
        """Probabilidad de lo que depende del azar en un solo intento, sin reforjar ni profanar."""
        result = 1.0
        for side in SIDES:
            pending = [g for g in goals[side] if g is not chosen and not g.source]
            taken = sum(g is chosen or bool(g.source) for g in goals[side])
            # Uno sale en el objeto mágico y los demás, con Exalted Orbs.
            chance = odds.all_of(side, pending, [magic_floor, *[rare_floor] * (2 - taken)] if taken < 3 else [])
            if chance is None:
                return None
            result *= chance
        return result

    # La esencia ocupa el único modificador Crafted: solo si no lo necesita otro.
    options = [] if crafted else [(g, name) for g in everything if not g.source and (name := _essence_for(g, item_class))]
    chosen, essence = max(options, key=lambda o: (whole(o[0]) or 0, o[0].need / len(o[0].tiers), o[0].level), default=(None, ""))
    random = {side: [g for g in goals[side] if g is not chosen and not g.source] for side in SIDES}
    loose = random["prefix"] + random["suffix"]
    recipe = Recipe("")
    add = lambda title, detail="": recipe.steps.append((title, detail))

    add(f"Get a Normal {base}{'' if exact else ' or similar'}, item level {level} or higher",
        " ".join(filter(None, (
            level > 1 and f"Item level {level} is the lowest that allows every modifier below{' and the Greater orbs' if level > needed else ''}.",
            base.startswith(("Runeforged ", "Runemastered ")) and "This kind of base is made at the Verisium Anvil."))))
    magic = f"{great}Orb of Transmutation, then {great}Orb of Augmentation"
    if loose:
        hits = [odds.one_of(side, random[side], magic_floor) if random[side] else 0 for side in SIDES]
        detail = f"Keep it if it gets any of these; otherwise try another base: {_names(loose)}"
        if None not in hits:
            detail += f". Odds per base: {percent(1 - (1 - hits[0]) * (1 - hits[1]))}"
        add(magic, detail)
    else:
        add("Orb of Transmutation", "Any modifier will do, unless it is the one the next step gives")
    if chosen:
        add(f"Use {essence}", f"Makes it Rare and guarantees {chosen.text}")
    else:
        add(f"{great}Regal Orb", "Makes it Rare and adds a random modifier")
    if crafted:
        name = crafted.detail or "the Alloy that gives it"
        add(f"Use {name} with an Omen of {_SIDE_OMEN[crafted.side]} Crystallisation",
            f"Guarantees {crafted.text}, but removes a random {crafted.side}. Do it while the item has a {crafted.side} you do not want")
    last = "one slot open for the desecration below" if "desecrated" in special else ""
    for side in SIDES:
        if not random[side]:
            continue
        chance = odds.one_of(side, random[side], rare_floor)
        add(f"{great}Exalted Orb with an Omen of {_SIDE_OMEN[side]} Exaltation, for the {side}es",
            f"Until you have {_names(random[side])}" + (f". Odds per orb: {percent(chance)}" if chance is not None else "")
            + (f". Leave {last}" if last and special["desecrated"].side == side else ""))
    metal, vial, bone = _materials(item_class, level >= 65)
    if loose:
        add(f"Mark what you do not want with {metal} and reforge it at the Reforging Bench",
            "Each marked modifier becomes a random one on the same side, fractured for good. An item with a fractured modifier "
            "cannot be marked again, so mark them all before reforging")
    if blood := special.get("bloodforged"):
        count = len({tuple(g[3]) for g in load_craft()["pools"][load_craft()["bases"][item_class][base]]["bloodforged"]})
        add(f"{'In the same reforge, mark' if loose else 'Mark'} one suffix with a {vial}{' or of Sevira' if item_class in ('Amulets', 'Belts') else ''}",
            f"The only source of {blood.text}. It becomes one of {count} exclusive modifiers at random")
    cursed = special.get("desecrated")
    if cursed or loose:
        side = cursed.side if cursed else max(SIDES, key=lambda s: len(random[s]))
        age = "Ancient" if level > _GNAWED_LEVEL and (cursed or all(g.level >= _ANCIENT_FLOOR for g in random[side])) else \
            "Preserved" if level > _GNAWED_LEVEL else "Gnawed"
        lord = f" and an {_LORD_OMEN[cursed.detail]}" if cursed and cursed.detail and bone != "Rib" else ""
        add(f"{'Finish' if cursed else 'If a ' + side + ' is still missing, finish'} with an open {side}: {age} {bone} with an Omen of {_SIDE_OMEN[side]} Necromancy{lord}",
            f"Choose one of three modifiers at the Well of Souls{', looking for ' + cursed.text if cursed else ''}. Only one per item. "
            "If the item is full, a random modifier is lost")
    add("Divine Orb if the values are low", "Rerolls the numbers, not the modifiers. Never touches fractured ones")
    if extra:
        add("Not included", f"They do not fit with the rest on one item, or come from implicits or runes: {_names(extra)}")

    total = whole(chosen)
    if total is None:
        recipe.summary = "No odds: the weights for this base have not been measured"
    elif not loose:
        recipe.summary = "Little is left to chance: the steps below say what is guaranteed"
    else:
        apart = " and ".join(name for source, name in (("bloodforged", "the Bloodmark"), ("desecrated", "the desecration")) if source in special)
        recipe.summary = f"All of it at the first try{', not counting ' + apart if apart else ''}: {percent(total)}"
        if total < _HARD:
            recipe.summary += ". Buying is usually easier, unless you settle for less"
    return recipe
