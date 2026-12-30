"""Prepara la búsqueda y el enlace a la web oficial de trade.

La app no se conecta a esa web: solo abre el navegador cuando el usuario pulsa el botón (ver docs/COMPLIANCE.md).
"""
import base64
import functools
import json
import re
import zlib
from dataclasses import dataclass, field

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from pathcompanion.affixes import Ladder, base_name, find_pool, is_explicit, line_ladder, load_data, ranked, template, values
from pathcompanion.equipment import ONE_HAND, TWO_HAND
from pathcompanion.item import Item, Modifier, plain_line

SITE = "https://pathofexile2.com/trade/search/poe2/"
STATUSES = ["securable", "available", "any"]
_CATEGORIES = {
    "Amulets": "accessory.amulet", "Belts": "accessory.belt", "Rings": "accessory.ring",
    "Body Armours": "armour.chest", "Boots": "armour.boots", "Gloves": "armour.gloves", "Helmets": "armour.helmet",
    "Bucklers": "armour.buckler", "Crest Shields": "armour.crestshield", "Foci": "armour.focus", "Quivers": "armour.quiver",
    "Targes": "armour.focus", "Tower Shields": "armour.towershield", "Shields": "armour.shield",
    "Bows": "weapon.bow", "Claws": "weapon.claw", "Crossbows": "weapon.crossbow", "Daggers": "weapon.dagger",
    "Flails": "weapon.flail", "One Hand Axes": "weapon.oneaxe", "One Hand Maces": "weapon.onemace",
    "One Hand Swords": "weapon.onesword", "Quarterstaves": "weapon.warstaff", "Sceptres": "weapon.sceptre",
    "Spears": "weapon.spear", "Staves": "weapon.staff", "Talismans": "weapon.talisman", "Traps": "weapon.trap",
    "Two Hand Axes": "weapon.twoaxe", "Two Hand Maces": "weapon.twomace", "Two Hand Swords": "weapon.twosword", "Wands": "weapon.wand",
    "Jewels": "jewel", "Life Flasks": "flask.life", "Mana Flasks": "flask.mana",
}
_DPS = "equipment.dps"  # no es un modificador: la web lo filtra aparte, con los datos del arma
_LOCAL_WEAPON = re.compile("accuracy rating|attack speed|culling strike")
_LOCAL_ARMOUR = re.compile("armour|evasion|energy shield|block chance")
_OPPOSITES = [("reduced", "increased"), ("less", "more"), ("increased", "reduced"), ("more", "less")]


@dataclass
class Filter:
    """Una línea de un modificador como filtro. Los límites son del valor, tal como lo muestra el juego."""
    text: str
    ids: list[str] = field(default_factory=list)  # vacío si la web no tiene ese filtro; vale cualquiera de ellos
    value: float | None = None
    tier_low: float | None = None
    low: float | None = None  # extremos de la barra
    high: float | None = None
    steps: list[tuple[float, int]] = field(default_factory=list)  # (mínimo, número de tier), de peor a mejor
    negated: bool = False  # la web usa el texto contrario, con el signo cambiado
    minimum: float | None = None
    maximum: float | None = None

    @property
    def adjustable(self):
        return bool(self.ids) and None not in (self.value, self.low, self.high) and self.low < self.high

    @property
    def step(self):
        numbers = [n for n in (self.value, self.low, self.high, self.tier_low) if n is not None]
        return 1 if all(n == int(n) for n in numbers) else 0.5 if all(2 * n == int(2 * n) for n in numbers) else 0.01

    def tier_at(self, value):
        return next((number for low, number in reversed(self.steps) if value >= low - 1e-9), None)


@dataclass
class Entry:
    modifier: Modifier
    ladder: Ladder | None
    filters: list[Filter]
    active: bool

    @property
    def searchable(self):
        return any(f.ids for f in self.filters)


@dataclass
class Search:
    """Lo que se va a buscar, que el usuario ajusta antes de abrir el navegador."""
    item: Item
    entries: list[Entry]
    exact_base: bool = False  # solo esa base, en vez de cualquiera de su clase

    @property
    def base(self):
        """La base que se puede exigir, o "" si no hay elección: los únicos se buscan por nombre y lo que no es equipo, ya por su base."""
        if self.item.rarity == "Unique" or self.item.item_class not in _CATEGORIES:
            return ""
        name = base_name(self.item)
        return name if name in load_data()["bases"].get(self.item.item_class, {}) else ""


@functools.cache
def _stats(group):
    """{forma común: [(texto de la web, identificadores)]}"""
    result = {}
    for text, ids in load_data()["stats"][group].items():
        result.setdefault(template(text), []).append((text, [f"{group}.{i}" for i in ids]))
    return result


def _groups(kind):
    kind = kind.lower()
    for group in ("fractured", "crafted", "desecrated"):
        if group in kind:
            return [group, "explicit"]
    return [next((g for g in ("implicit", "enchant", "rune") if g in kind), "explicit")]


def _lookup(line, group, item_class):
    """(texto de la web, identificadores) que corresponden a la línea, o None."""
    form = template(line)
    local = _LOCAL_WEAPON if item_class in ONE_HAND | TWO_HAND else \
        _LOCAL_ARMOUR if _CATEGORIES.get(item_class, "").startswith("armour.") and item_class != "Quivers" else None
    numbers = [v[0] for v in values(line)]
    for wanted in ([f"{form} (local)"] if local and local.search(form) else []) + [form]:
        for text, ids in _stats(group).get(wanted, []):
            # Los números que la web escribe tal cual deben coincidir con los del objeto.
            fixed = re.findall(r"#|\d+(?:\.\d+)?", text)
            if len(fixed) == len(numbers) and all(f == "#" or float(f) == n for f, n in zip(fixed, numbers)):
                return text, ids
    return None


def _measure(numbers, text):
    """(valor, mínimo, máximo) que filtra la web: el primer número variable, o la media en «# to #»."""
    marks = re.findall(r"#|\d+(?:\.\d+)?", text)
    found = [n for n, mark in zip(numbers, marks) if mark == "#"]
    if not found:
        return None, None, None
    if len(found) > 1 and "# to #" in text:
        return tuple(None if None in pair else sum(pair) / 2 for pair in zip(*found[:2]))
    return found[0]


def make_filter(line, modifier, ladder, item_class, settings, unique=False):
    line = line.split(" — ")[0]
    result = Filter(plain_line(line))
    text = None
    for negated, version in [(False, line)] + [(True, line.replace(a, b, 1)) for a, b in _OPPOSITES if re.search(rf"\b{a}\b", line)]:
        for group in _groups(modifier.kind):
            if found := _lookup(version, group, item_class):
                text = text or found[0]
                result.ids += found[1]
        if result.ids:
            result.negated = negated
            break
    if not result.ids:
        return result

    result.value, result.tier_low, high = _measure(values(line), text)
    if result.value is None:
        return result
    has_range, best = result.tier_low < high, 0
    if ladder:
        for index, tier in enumerate(ladder.tiers):
            same = next((t for t in tier.lines if template(t) == template(line)), None)
            if same:
                _, low, top = _measure(values(same), text)
                result.steps.append((low, ladder.number(index)))
                best = max(best, top)
        high = max(high, best)
    result.low, result.high = min([result.tier_low, result.value, *(low for low, _ in result.steps)]), max(high, result.value)
    if not has_range and result.value > 0:
        # Sin rangos en el texto solo se conoce el valor: la barra se mueve a su alrededor.
        if not ladder:
            result.low, result.high = round(result.value / 2), round(result.value * 1.5)
        elif result.value > best:  # suma de varios modificadores, por encima del mejor tier de uno solo
            result.high = round(result.value * 1.5)
    if (has_range or ladder and modifier.name) and not settings["unique_from_value" if unique else "min_from_value"]:
        result.minimum = result.tier_low
    else:
        percent = settings["min_percent"] / 100 if result.value > 0 else 1
        result.minimum = max(result.low, round(result.value * percent, 2))
    return result


def prepare(item, settings):
    """Modificadores del objeto como filtros, de mejor a peor, con los más destacados marcados."""
    entries, marked = [], 0
    unique = item.rarity == "Unique"
    # En un único, los modificadores sin rango son iguales en todas las copias: no hace falta buscarlos.
    only_rolled = unique and any(m.roll is not None for m in item.modifiers)
    for modifier, ladder in ranked(item):
        filters = [make_filter(line, modifier, ladder, item.item_class, settings, unique) for line in modifier.lines]
        entry = Entry(modifier, ladder, filters, False)
        if is_explicit(modifier):
            entry.active = entry.searchable and marked < settings["mark_best"] and (not only_rolled or modifier.roll is not None)
            marked += entry.active
        else:
            entry.active = entry.searchable and bool(settings["check_others"])
        entries.append(entry)
    return entries


def sample(item, settings):
    """Search de un objeto de muestra del plan: todo lo que pide la build o, si es un único, solo su nombre.

    La barra de cada modificador llega hasta el mejor tier que puede salir en esa base, aunque el plan pida menos.
    """
    entries = prepare(item, settings)
    unique = item.rarity == "Unique"
    pool = None if unique else find_pool(item)
    for entry in entries:
        if not entry.ladder and len(entry.modifier.lines) == 1 and (ladder := line_ladder(entry.modifier.lines[0], pool)):
            entry.ladder = ladder
            entry.filters = [make_filter(entry.modifier.lines[0], entry.modifier, ladder, item.item_class, settings)]
        entry.active = entry.searchable and not unique
    if item.least_dps:
        dps = item.least_dps
        found = Filter(f"Total DPS: {dps}", [_DPS], dps, dps, round(dps / 2), round(dps * 2), minimum=round(dps * settings["min_percent"] / 100))
        entries.insert(0, Entry(Modifier("", lines=[found.text]), None, [found], True))
    return Search(item, [e for e in entries if e.searchable] if unique else entries)


def can_search(item, entries):
    return item.rarity == "Unique" or bool(entries) and item.rarity != "Currency"


def _limits(found):
    """Suma los filtros de un mismo dato: la web compara con el total del objeto."""
    low = sum(f.minimum for f in found) if all(f.minimum is not None for f in found) else None
    high = sum(f.maximum for f in found) if all(f.maximum is not None for f in found) else None
    if found[0].negated:
        low, high = -high if high is not None else None, -low if low is not None else None
    return {k: int(v) if v == int(v) else round(v, 2) for k, v in (("min", low), ("max", high)) if v is not None}


def build_query(item, entries, status="available", base=""):
    """«base» limita la búsqueda a esa base; sin ella, vale cualquiera de la clase del objeto."""
    together = {}
    for found in (f for e in entries if e.active for f in e.filters if f.ids):
        together.setdefault((tuple(found.ids), found.negated), []).append(found)
    required, groups, shown = [], [], {}
    for (ids, _), found in together.items():
        limits = _limits(found)
        if ids == (_DPS,):
            shown["dps"] = limits
            continue
        filters = [{"id": i} | ({"value": limits} if limits else {}) for i in ids]
        if len(filters) == 1:
            required += filters
        else:  # la web distingue variantes que el texto no permite separar: basta con una
            groups.append({"type": "count", "value": {"min": 1}, "filters": filters})
    query = {"status": {"option": status}, "stats": [{"type": "and", "filters": required}, *groups]}
    category = _CATEGORIES.get(item.item_class)
    if item.rarity == "Unique":
        # Sin identificar, el juego solo da la base.
        query |= {"name": item.name, "type": item.base} if item.base else {"type": base_name(item)}
        query["filters"] = {"type_filters": {"filters": {"rarity": {"option": "unique"}}}}
    elif category:
        query["filters"] = {"type_filters": {"filters": {"category": {"option": category}, "rarity": {"option": "nonunique"}}}}
        if shown:
            query["filters"]["equipment_filters"] = {"filters": shown}
        if base:
            query["type"] = base
    elif base := base_name(item):
        query["type"] = base
    return query


def build_link(query, league):
    """La búsqueda entera va en la dirección: JSON comprimido con gzip, en base64 para URL y sin relleno."""
    packer = zlib.compressobj(9, zlib.DEFLATED, 31)
    packed = packer.compress(json.dumps(query, separators=(",", ":")).encode()) + packer.flush()
    return SITE + GLib.uri_escape_string(league, None, False) + "/" + base64.urlsafe_b64encode(packed).decode().rstrip("=")


def open_link(link, window, failed):
    """Abre el navegador del usuario. Solo se llama al pulsar el botón."""
    if not link.startswith(SITE):
        raise ValueError("Address not allowed")

    def finished(launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error:
            failed("Could not open the browser.")

    Gtk.UriLauncher(uri=link).launch(window, None, finished)
