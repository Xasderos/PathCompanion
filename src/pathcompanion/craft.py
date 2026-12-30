"""Cómo fabricar una pieza con los modificadores que pide la build. Solo calcula.

Las reglas son las del glosario del propio juego (1.0.1): un modificador Crafted y uno Desecrated por objeto, y qué deja salir el nivel
mínimo de las monedas Greater y Perfect. Las probabilidades usan los pesos de assets/mods.json, que son estimaciones de la comunidad.
Elige la forma que gasta materiales más fáciles de conseguir jugando; si recibe precios (market.Prices), la de menor coste medio.
"""
import re
from dataclasses import dataclass, field

from pathcompanion.affixes import group_lines, load_craft, load_data, load_pool, template, values
from pathcompanion.equipment import ONE_HAND, TWO_HAND
from pathcompanion.passives import gear_level

SIDES = ("prefix", "suffix")
_SIDE_OMEN = {"prefix": "Sinistral", "suffix": "Dextral"}
_LORD_OMEN = {"Ulaman": "Omen of the Sovereign", "Amanamu": "Omen of the Liege", "Kurgal": "Omen of the Blackblooded"}
_JEWELLERY = {"Rings", "Amulets"}
# Nivel mínimo de los modificadores que añaden: (Transmutation y Augmentation, Regal y Exalted).
_FLOORS = {"": (0, 0), "Greater ": (44, 35), "Perfect ": (70, 50)}
_GNAWED_LEVEL = 64  # nivel de objeto máximo de los huesos Gnawed
# Lo que cuenta gastar uno de cada rareza. Escala propia: GGG no publica con qué frecuencia aparece cada material ni hay muestras fiables.
_RARITIES = {"common": 1, "uncommon": 4, "rare": 15, "very rare": 60, "extremely rare": 250}
_BASE = "base"
# La primera que encaja. Los precios no sirven de guía: dependen también de cuánto se usa cada cosa.
_RARITY = [(re.compile(pattern), rarity) for pattern, rarity in (
    (r"^Orb of (Transmutation|Augmentation)$", "common"),
    (r"^Greater Orb of ", "uncommon"), (r"^Perfect Orb of ", "very rare"),
    (r"^Chaos Orb$", "rare"), (r"^Greater Chaos ", "very rare"), (r"^Perfect Chaos ", "extremely rare"), (r"^Orb of Annulment$", "very rare"),
    (r"^(Regal|Exalted) Orb$", "uncommon"), (r"^Greater (Regal|Exalted) ", "rare"), (r"^Perfect (Regal|Exalted) ", "extremely rare"),
    (r"^(Lesser Essence|Essence of (the (Body|Mind|Infinite)|Enhancement|Abrasion|Flames|Ice|Electricity|Ruin|Battle|Sorcery|Haste|Alacrity|Seeking|"
     r"Insulation|Thawing|Grounding|Opulence|Command)$)", "uncommon"),
    (r"^Greater Essence", "rare"), (r"Essence", "very rare"),  # Perfect y las corruptas
    (r"^Fracturing Orb$", "extremely rare"), (r"^Vaal Orb$", "rare"),
    (r"^(Crimson Iron|Scarlet Hide|Vermilion Gold)$", "uncommon"), (r"^(Sanguine Iron|Incurable Hide|Auric Gold)$", "very rare"),
    (r"^Omen of (Whittling|.* (Annulment|Erasure))$", "very rare"), (r"^Omen of .* Exaltation$", "rare"), (r"^Omen of .* (Crystallisation|Necromancy)$", "very rare"), (r"^Omen ", "rare"),
    (r"^(Gnawed|Preserved) ", "uncommon"), (r"^Ancient ", "extremely rare"), (r"^Divine Orb$", "very rare"))]
# Bases que casi nunca caen o que solo salen de un sitio concreto: las «Exotic Bases» del filtro de NeverSink, que no dependen de su precio.
_EXOTIC = {name: rarity for rarity, names in {
    "very rare": "Aberrant Sledge|Abyssal Signet|Ancient Gauntlets|Ancient Leggings|Ancient Mail|Ancient Visor|Glacial Fortress|Heartwood Shortbow|Loaded Belt|"
                 "Ornate Ringmail|Pearlescent Amulet|Perching Staff|Primal Markings|Primordial Blade|Reflecting Staff|Runic Fork|Sacrificial Regalia|Scarlet Pendant|"
                 "Tenebrous Crown|Twisted Wand|Two-Stone Ring|Venerable Defender|Veridical Chain|Warding Quarterstaff|Dusk Amulet|Dusk Ring|Gloam Amulet|Gloam Ring|"
                 "Penumbra Amulet|Penumbra Ring|Tenebrous Amulet|Tenebrous Ring|Absent Amulet|Grasping Mail|Refined Breach Ring",
    "rare": "Biostatic Ring|Corona Amulet|Distorted Amulet|Enriched Bloodstone Amulet|Enriched Crimson Amulet|Forking Belt|Grasping Ring|Invoking Belt|Kinetic Ring|"
            "Lament Amulet|Mnemonic Ring|Oneiric Ring|Portent Amulet|Sinew Belt|Stalking Belt|Twisted Amulet|Vitalic Ring|Breach Ring"}.items() for name in names.split("|")}
_EFFORTS = [(100, "low"), (500, "moderate"), (2000, "high")]  # por encima, "very high"
_WORTH = 500  # con más esfuerzo se recomienda mirar antes en trade
_ENHANCEMENT = re.compile(r"#% increased (armour|evasion rating|energy shield)(( and |, )(armour|evasion rating|energy shield))*")


@dataclass
class Recipe:
    summary: str
    steps: list[tuple[str, str]] = field(default_factory=list)  # (qué hacer, detalle)
    materials: list[tuple[str, ...]] = field(default_factory=list)  # los de cada paso, en el mismo orden
    request: tuple = ()  # argumentos de craft(), para rehacerla con precios


@dataclass
class _Way:
    """Una forma de hacer la pieza y lo que se espera de ella por cada base que se empieza."""
    chosen: object  # lo que garantiza la esencia, o None
    essence: str
    magic: str  # "", Greater o Perfect
    rare: str
    omens: bool  # si los Exalted se dirigen a un lado
    gate: int  # cuántos lados tienen que acertar en el objeto mágico para seguir
    level: int
    odds: object
    rarity: str  # la de la base con ese nivel de objeto
    total: float | None = None  # de conseguirlo todo en un intento, sin descartar bases
    keep: float = 0  # de que la base merezca seguir
    success: float = 0  # de seguir y completarla
    uses: dict = field(default_factory=dict)  # material -> cuántos hacen falta de media hasta completarla
    effort: float | None = None  # los anteriores según su rareza
    cost: float | None = None  # y según su precio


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


def _rarity(name):
    return next((rarity for pattern, rarity in _RARITY if pattern.search(name)), "very rare")


def base_rarity(base, level, quality=0, extra=False):
    """(rareza de una base sin modificadores, por qué), en la misma escala que los materiales y sin mirar su precio.

    «level» es el nivel de objeto; «extra», si tiene más huecos de runa de los normales. Los umbrales son nuestros: GGG no publica las probabilidades.
    """
    scale, asked = list(_RARITIES), gear_level(base)
    late, last = level >= 65 or asked >= 65, level >= 82 or asked >= 80
    found = [(late + last, "it only drops in the hardest areas" if last else "it only drops in endgame" if late else "it drops almost everywhere")]
    if base in _EXOTIC:
        found.append((scale.index(_EXOTIC[base]), "this type of base hardly ever drops"))
    if base.startswith(("Runeforged ", "Runemastered ")):
        found.append((scale.index("rare"), "it has to be made at the Verisium Anvil"))
    if extra or quality > 20:
        found.append((scale.index("very rare" if extra or quality >= 27 else "rare"), "it dropped with more rune slots than usual" if extra else "it dropped with more than 20% quality"))
    most, reason = max(found, key=lambda f: f[0])
    # Dos rarezas a la vez casi no se ven.
    if sum(step >= scale.index("rare") for step, _ in found[1:]) > 1:
        most = min(len(scale) - 1, most + 1)
    return scale[most], reason


def _amount(count):
    return "1" if count < 1.05 else f"{count:.1f}".removesuffix(".0") if count < 10 else f"{float(f'{count:.2g}'):,.0f}"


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


def _essences_for(goal, item_class):
    """Esencias que garantizan el modificador sobre un objeto mágico, de Lesser a Greater."""
    form, found = template(goal.text), []
    for name, on_rare, mod, _, lines in load_craft()["essences"].get(item_class, []):
        if on_rare:
            continue
        # Enhancement mejora las defensas que tenga la base.
        defences = "DisplayDefences" in mod and _ENHANCEMENT.fullmatch(form) and values(lines[0])[0][2] >= (goal.wanted or 0)
        if defences or any(_reaches(line, form, goal.wanted) for line in lines):
            found.append(name)
    return found


class _Odds:
    """Probabilidades de cada lado de una base con un nivel de objeto."""

    def __init__(self, item_class, base, level):
        self.level = level
        self.pool = load_pool(load_data()["bases"][item_class][base])
        self._open, self._sums = {}, {}  # cada peso se consulta miles de veces al comparar recetas

    def _weights(self, tiers, floor):
        """[(posición, peso)] de los tiers que pueden salir."""
        key = id(tiers), floor
        if key not in self._open:
            self._open[key] = tiers, self._find_weights(tiers, floor)  # con «tiers», para que su id() no se reutilice
        return self._open[key][1]

    def _find_weights(self, tiers, floor):
        open_tiers = [(i, t) for i, t in enumerate(tiers) if t.level <= self.level]
        # El nivel mínimo no excluye del todo ningún modificador: si no llega, queda su mejor tier.
        return [(i, t.weight or 0) for i, t in open_tiers if t.level >= floor] or [(i, t.weight or 0) for i, t in open_tiers[-1:]]

    def _total(self, side, floor):
        if (side, floor) not in self._sums:
            self._sums[side, floor] = sum(w for tiers in getattr(self.pool, side) for _, w in self._weights(tiers, floor))
        return self._sums[side, floor]

    def known(self, goals):
        return all(g.tiers and all(t.weight is not None for t in g.tiers[g.need:]) for g in goals)

    def one_of(self, side, goals, floor):
        """Probabilidad de que un modificador nuevo de ese lado sea alguno de los buscados, o None si no hay pesos."""
        total = self._total(side, floor)
        if not goals or not total or not self.known(goals):
            return None
        return sum(w for g in goals for i, w in self._weights(g.tiers, floor) if i >= g.need) / total

    def branches(self, side, goals, floors):
        """[(probabilidad, acierto, éxito, tiradas)] según lo que dé el primer modificador del lado, o None si no hay pesos.

        «floors» es el nivel mínimo de cada modificador nuevo. «éxito» es la probabilidad de acabar con todos los buscados y «tiradas»
        cuántos más se añaden de media, parando al tenerlos o al ser ya imposible.
        """
        if not goals:
            return [(1.0, False, 1.0, 0.0)]
        if not self.known(goals):
            return None

        def split(missing, taken, left):
            floor, rest = left[0], left[1:]
            total = self._total(side, floor) - sum(w for g in taken for _, w in self._weights(g.tiers, floor))
            if total <= 0:
                return [(1.0, False, 0.0, 0.0)]
            result, blocked, other = [], 0.0, 1.0
            for goal in missing:
                weights = self._weights(goal.tiers, floor)
                hit = sum(w for i, w in weights if i >= goal.need) / total
                every = sum(w for _, w in weights) / total
                other -= every
                blocked += every - hit
                if hit:
                    result.append((hit, True, *draw([g for g in missing if g is not goal], [*taken, goal], rest)))
            # Si sale con un tier peor, ocupa su sitio y ya no puede salir bien.
            return [*result, (blocked, False, 0.0, 0.0), (max(0.0, other), False, *draw(missing, taken, rest))]

        def draw(missing, taken, left):
            if not missing:
                return 1.0, 0.0
            if len(missing) > len(left):
                return 0.0, 0.0
            found = split(missing, taken, left)
            return sum(p * success for p, _, success, _ in found), 1 + sum(p * draws for p, _, _, draws in found)

        return split(list(goals), [], tuple(floors)) if len(goals) <= len(floors) else [(1.0, False, 0.0, 0.0)]

    def all_of(self, side, goals, floors):
        """Probabilidad de conseguirlos todos, con un modificador nuevo por cada nivel mínimo de «floors»."""
        found = self.branches(side, goals, floors)
        return None if found is None else sum(p * success for p, _, success, _ in found)


def _names(goals):
    return " · ".join(g.text for g in goals)


def _materials(item_class, great):
    """(material de forja, frasco de sangre, hueso) de la clase."""
    if item_class in ONE_HAND | TWO_HAND or item_class == "Quivers":
        return "Sanguine Iron" if great else "Crimson Iron", "Bloodvial of Komaki", "Jawbone"
    if item_class in _JEWELLERY:
        return "Auric Gold" if great else "Vermilion Gold", "Bloodvial of Rithva", "Collarbone"
    return "Incurable Hide" if great else "Scarlet Hide", "Bloodvial of Eldra", "Collarbone" if item_class == "Belts" else "Rib"


def base_price(rarity, prices):
    """Lo que se cuenta por una base de esa rareza, en lugar de su precio de mercado: lo mismo que por un material igual de raro que un Exalted Orb."""
    return prices.base * _RARITIES[rarity] / _RARITIES[_rarity("Exalted Orb")]


def _measure(way, goals, crafted, prices):
    """Rellena las probabilidades de «way» y lo que se gasta de media si se empieza de nuevo en cada fallo."""
    magic_floor, rare_floor = _FLOORS[way.magic][0], _FLOORS[way.rare][1]
    sides, room = [], 0
    for side in SIDES:
        taken = sum(g is way.chosen or bool(g.source) for g in goals[side])
        # Uno sale en el objeto mágico y los demás, con el Regal y los Exalted.
        free = max(0, 2 - taken)
        room += free
        pending = [g for g in goals[side] if g is not way.chosen and not g.source]
        found = way.odds.branches(side, pending, [magic_floor, *[rare_floor] * free] if taken < 3 else [])
        if found is None:
            return
        sides.append(found)
    way.total = 1.0
    for found in sides:
        way.total *= sum(p * success for p, _, success, _ in found)
    draws = [0.0, 0.0]
    for (p, hit, success, more), (q, hit2, success2, more2) in [(a, b) for a in sides[0] for b in sides[1]]:
        # Una base a la que ya no le puede salir todo tampoco se sigue.
        if hit + hit2 >= way.gate and success * success2:
            way.keep += p * q
            way.success += p * q * success * success2
            draws[0] += p * q * more
            draws[1] += p * q * success * more2
    if not way.success:
        return
    # Lo que se gasta de media por cada base que se empieza.
    uses = {_BASE: 1.0, f"{way.magic}Orb of Transmutation": 1.0}
    if way.gate:
        uses[f"{way.magic}Orb of Augmentation"] = 1.0
    uses[way.essence or f"{way.rare}Regal Orb"] = way.keep
    if crafted and crafted.detail:
        uses |= {crafted.detail: way.keep, f"Omen of {_SIDE_OMEN[crafted.side]} Crystallisation": way.keep}
    exalt = f"{way.rare}Exalted Orb"
    if way.omens:
        if not way.chosen and sum(draws):  # el Regal ya es una de las tiradas
            spare = max(0.0, 1 - way.keep / sum(draws))
            draws = [count * spare for count in draws]
        uses[exalt] = sum(draws)
        uses |= {f"Omen of {_SIDE_OMEN[side]} Exaltation": count for side, count in zip(SIDES, draws)}
    elif way.gate:
        uses[exalt] = way.keep * max(0, room - (not way.chosen))
    way.uses = {name: count / way.success for name, count in uses.items() if count}
    way.effort = sum(count * _RARITIES[way.rarity if name == _BASE else _rarity(name)] for name, count in way.uses.items())
    if prices:
        each = {name: base_price(way.rarity, prices) if name == _BASE else prices.of(name) for name in way.uses}
        if None not in each.values():
            way.cost = sum(count * each[name] for name, count in way.uses.items())


def _choose(item_class, base, goals, needed, crafted, prices):
    """La mejor forma: la más barata si hay precios; si no, la de menos esfuerzo; sin pesos, la de la esencia más útil."""
    everything = goals["prefix"] + goals["suffix"]
    # La esencia ocupa el único modificador Crafted: solo si no lo necesita otro.
    options = [] if crafted else [(g, name) for g in everything if not g.source for name in _essences_for(g, item_class)]
    reserved = any(g.source == "desecrated" for g in everything)
    known = {}

    def way(chosen, essence, magic, rare, omens, gate):
        level = max(needed, _FLOORS[magic][0], _FLOORS[rare][1])
        odds = known[level] = known.get(level) or _Odds(item_class, base, level)
        loose = {g.side for g in everything if g is not chosen and not g.source}
        if gate > len(loose) or loose and not gate or not loose and (magic or rare or omens):
            return None
        result = _Way(chosen, essence, magic, rare, omens, 0 if not loose else gate, level, odds, base_rarity(base, level)[0])
        _measure(result, goals, crafted, prices)
        return result

    # Las Greater solo aparecen en zonas altas: una pieza de campaña no debe pedirlas.
    tiers = _FLOORS if prices or needed >= _FLOORS["Greater "][1] else [""]
    # Para profanar hace falta dejar un hueco en su lado, y eso exige dirigir los Exalted.
    ways = [way(*option, magic, rare, omens, gate) for option in [*options, (None, "")] for magic in tiers for rare in tiers
            for omens in ((True,) if reserved else (False, True)) for gate in (1, 2)]
    ways += [way(*option, "", "", False, 0) for option in [*options, (None, "")]]
    for value in ("cost", "effort"):
        if found := [w for w in ways if w and getattr(w, value) is not None]:
            return min(found, key=lambda w: getattr(w, value))
    usual = "Greater " if needed >= _FLOORS["Greater "][1] else ""
    first = {}
    for goal, name in options:
        first.setdefault(id(goal), (goal, name))
    ways = [way(*option, usual, usual, True, 1) or way(*option, "", "", False, 0) for option in first.values() or [(None, "")]]
    return max(ways, key=lambda w: (w.total or 0, w.chosen.need / len(w.chosen.tiers) if w.chosen else 0, w.chosen.level if w.chosen else 0))


def read_goals(item_class, base, lines):
    """({lado: [_Goal]}, [_Goal que no caben con los demás], [líneas que no son un afijo de esta base]) de lo que se pide a una pieza."""
    goals, extra, unknown, seen = {side: [] for side in SIDES}, [], [], set()
    for rows, side, tiers, need in group_lines(item_class, base, lines):
        line = " / ".join(rows)
        goal = _Goal(line, side, None, tiers, need, level=tiers[need].level) if side else _find_goal(item_class, base, line)
        if not goal or template(line) in seen:
            if not goal:
                unknown.append(line)
            continue
        seen.add(template(line))
        # Un solo modificador Crafted (esencia o aleación), uno Desecrated y uno Bloodforged por objeto.
        kind = "crafted" if goal.source in ("essence", "alloy") else goal.source
        if len(goals[goal.side]) >= 3 or kind and kind in seen:
            extra.append(goal)
            continue
        seen.add(kind)
        goals[goal.side].append(goal)
    return goals, extra, unknown


def craft(item_class, base, lines, exact=True, prices=None):
    """Receta para una pieza rara, o None si no hay nada que fabricar. «exact»: la build pide esa base, no una parecida."""
    if base not in load_craft()["bases"].get(item_class, {}):
        return None
    goals, extra, _ = read_goals(item_class, base, lines)
    everything = goals["prefix"] + goals["suffix"]
    if not everything:
        return None

    needed = max(g.level for g in everything)
    special = {g.source: g for g in everything if g.source}
    crafted = special.get("essence") or special.get("alloy")
    way = _choose(item_class, base, goals, needed, crafted, prices)
    level, odds, chosen = way.level, way.odds, way.chosen
    random = {side: [g for g in goals[side] if g is not chosen and not g.source] for side in SIDES}
    loose = random["prefix"] + random["suffix"]
    recipe = Recipe("", request=(item_class, base, lines, exact))

    def add(title, detail="", *materials):
        if materials:
            known = [name for name in materials if "Orb" in name or "Essence" in name or name.startswith("Omen") or name.split()[0] in ("Gnawed", "Preserved", "Ancient")]
            rarest = max((_rarity(name) for name in known), key=_RARITIES.get, default="")
            notes = [f"{'Rarity' if len({_rarity(name) for name in known}) == 1 else 'Rarest material'}: {rarest}"] if known else []
            if prices and (each := prices.of(*materials)) is not None:
                notes.append(f"Costs {prices.text(each)} each time")
            if notes:
                detail = f"{detail}{'. ' if detail else ''}{'. '.join(notes)}"
        recipe.steps.append((title, detail))
        recipe.materials.append(materials)

    add(f"Get a Normal {base}{'' if exact else ' or similar'}, item level {level} or higher",
        " ".join(filter(None, (
            level > 1 and f"Item level {level} is the lowest that allows every modifier below{' and the orbs of this recipe' if level > needed else ''}.",
            base.startswith(("Runeforged ", "Runemastered ")) and "This kind of base is made at the Verisium Anvil."))))
    if loose:
        orbs = f"{way.magic}Orb of Transmutation", f"{way.magic}Orb of Augmentation"
        wanted = (f"Keep it only if it gets one of these prefixes ({_names(random['prefix'])}) and one of these suffixes ({_names(random['suffix'])})"
                  if way.gate == 2 else f"Keep it if it gets any of these; otherwise try another base: {_names(loose)}")
        if len(loose) > 1:
            wanted += ". Discard it if one of them comes with a lower value: it blocks the good one"
        add(", then ".join(orbs), wanted + (f". Odds per base: {percent(way.keep)}" if way.total is not None else ""), *orbs)
    else:
        add("Orb of Transmutation", "Any modifier will do, unless it is the one the next step gives", "Orb of Transmutation")
    if chosen:
        add(f"Use {way.essence}", f"Makes it Rare and guarantees {chosen.text}", way.essence)
    else:
        add(f"{way.rare}Regal Orb", "Makes it Rare and adds a random modifier", f"{way.rare}Regal Orb")
    if crafted:
        name, omen = crafted.detail or "the Alloy that gives it", f"Omen of {_SIDE_OMEN[crafted.side]} Crystallisation"
        add(f"Use {name} with an {omen}",
            f"Guarantees {crafted.text}, but removes a random {crafted.side}. Do it while the item has a {crafted.side} you do not want", name, omen)
    exalt = f"{way.rare}Exalted Orb"
    per_orb = {side: odds.one_of(side, random[side], _FLOORS[way.rare][1]) for side in SIDES}
    if loose and not way.omens:
        add(f"{exalt} until the item is full", f"You need {_names(loose)}. Without omens each orb picks the side by itself, "
            "but the item ends up with the same three prefixes and three suffixes", exalt)
    for side in SIDES if way.omens else ():
        if not random[side]:
            continue
        omen = f"Omen of {_SIDE_OMEN[side]} Exaltation"
        add(f"{exalt} with an {omen}, for the {side}es",
            f"Until you have {_names(random[side])}" + (f". Odds per orb: {percent(per_orb[side])}" if per_orb[side] is not None else "")
            + (". Leave one slot open for the desecration below" if "desecrated" in special and special["desecrated"].side == side else ""), exalt, omen)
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
        age = "Preserved" if level > _GNAWED_LEVEL else "Gnawed"
        lord = f" and an {_LORD_OMEN[cursed.detail]}" if cursed and cursed.detail and bone != "Rib" else ""
        omens = [f"Omen of {_SIDE_OMEN[side]} Necromancy", *([_LORD_OMEN[cursed.detail]] if lord else [])]
        if cursed and way.effort is not None:  # un intento, aunque puede no salir
            for name in (f"{age} {bone}", *omens):
                way.uses[name] = 1.0
                way.effort += _RARITIES[_rarity(name)]
                price = prices and prices.of(name)
                way.cost = None if way.cost is None or price is None else way.cost + price
        add(f"{'Finish' if cursed else 'If a ' + side + ' is still missing, finish'} with an open {side}: {age} {bone} with an Omen of {_SIDE_OMEN[side]} Necromancy{lord}",
            f"Choose one of three modifiers at the Well of Souls{', looking for ' + cursed.text if cursed else ''}. Only one per item. "
            "If the item is full, a random modifier is lost. Ancient bones give better modifiers, but are much rarer", f"{age} {bone}", *omens)
    add("Divine Orb if the values are low", "Rerolls the numbers, not the modifiers. Never touches fractured ones", "Divine Orb")
    if extra:
        add("Not included", f"They do not fit with the rest on one item, or come from implicits or runes: {_names(extra)}")

    apart = [name for source, name in (("bloodforged", "the Bloodmark"), ("desecrated", "further tries at the desecration")) if source in special]
    if way.effort is None:
        recipe.summary = "The weights for this base have not been measured, so the effort is unknown. Compare it with buying it on trade" \
            if way.total is None else "These modifiers cannot be completed by chance on one item. Look for it on trade"
        return recipe
    if special.get("alloy"):
        apart.append("the Alloy")
    if crafted and random[crafted.side]:
        apart.append(f"the {crafted.side}es you may lose to {crafted.detail or 'it'}")
    if loose:
        apart.append("reforging")
    left = f". Not counting {', '.join(apart[:-1])}{' or ' if len(apart) > 1 else ''}{apart[-1]}" if apart else ""
    recipe.summary = f"Effort: {next((name for limit, name in _EFFORTS if way.effort < limit), 'very high')}"
    if way.cost is not None:
        recipe.summary += f". Costs about {prices.text(way.cost)} on average, counting each base as {prices.text(base_price(way.rarity, prices))} for its rarity"
    elif prices:
        recipe.summary += ". No cost estimate: poe.ninja has no price for some of the materials"
    recipe.summary += left
    if way.effort >= _WORTH:
        recipe.summary += ". Buying it on trade is probably less work"
    elif not apart:
        recipe.summary += ". Worth crafting yourself"
    recipe.steps.insert(0, ("Gather, on average" + (", starting over with another base when it fails" if loose else ""),
                            " · ".join(f"{_amount(count)} × {name if name != _BASE else base} ({way.rarity if name == _BASE else _rarity(name)})" for name, count in way.uses.items())))
    recipe.materials.insert(0, tuple(name for name in way.uses if name != _BASE))
    return recipe
