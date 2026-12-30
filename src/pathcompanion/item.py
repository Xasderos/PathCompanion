"""Interpreta el texto que el propio juego copia con Ctrl+C (cliente en inglés)."""
import re
from dataclasses import dataclass, field

MAX_LENGTH = 20_000
_NUMBER = r"\d{1,3}(?:,\d{3})+|\d+"
_HEADER = re.compile(r'^\{ (.+?)(?: "(.*?)")?(?: \(Tier: (\d+)\))?(?: [—–-] (.*))? \}$')  # el juego ha usado los dos guiones, el largo y el corto
_ROLL = re.compile(r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_LINE_KIND = re.compile(r" \((implicit|rune|enchant|crafted|fractured|desecrated)\)$")
_FLAGS = {"Corrupted", "Mirrored", "Unidentified", "Fractured Item", "Sanctified"}
_ELEMENTS = {"Fire", "Cold", "Lightning"}


@dataclass
class Modifier:
    kind: str  # texto del juego, p. ej. "Fractured Prefix Modifier"
    name: str = ""
    tier: int | None = None
    lines: list[str] = field(default_factory=list)

    @property
    def roll(self):
        """Posición media (0-100) de los valores dentro de su rango, o None."""
        rolls = []
        for match in _ROLL.finditer("\n".join(self.lines)):
            value, low, high = map(float, match.groups())
            if low != high:
                rolls.append(min(1, max(0, (value - low) / (high - low))))
        return round(100 * sum(rolls) / len(rolls)) if rolls else None


@dataclass
class Item:
    item_class: str
    rarity: str
    name: str
    base: str
    properties: list[tuple[str, str]] = field(default_factory=list)
    requires: str = ""
    sockets: str = ""
    level: int | None = None
    modifiers: list[Modifier] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    approximate: bool = False
    runes: int | None = None  # huecos ocupados, si se saben
    least_dps: int = 0  # solo en las muestras para buscar: el DPS que tiene que tener como mínimo

    @property
    def free_sockets(self):
        """Huecos de runa libres. Los de joya no cuentan. Si el texto no dice cuántos están ocupados, se supone que todos."""
        used = self.runes if self.runes is not None else 99 if any("rune" in m.kind.lower() for m in self.modifiers) else 0
        return max(0, self.sockets.count("S") - used)

    @property
    def defences(self):
        names = {"Armour": "Armour", "Evasion": "Evasion", "Evasion Rating": "Evasion", "Energy Shield": "Energy Shield"}
        result = dict.fromkeys(names.values(), 0)
        for key, value in self.properties:
            if key in names and (number := re.match(_NUMBER, value)):
                result[names[key]] = _int(number[0])
        return result

    @property
    def dps(self):
        """(físico, otros, total) con las propiedades mostradas, o None."""
        speed = next((v for k, v in self.properties if k == "Attacks per Second"), None)
        speed = re.match(r"\d+(?:\.\d+)?", speed or "")
        if not speed:
            return None
        physical = other = 0.0
        for key, value in self.properties:
            if not key.endswith("Damage"):
                continue
            hit = sum((_int(a) + _int(b)) / 2 for a, b in re.findall(rf"({_NUMBER})-({_NUMBER})", value))
            if key == "Physical Damage":
                physical += hit
            else:
                other += hit
        rate = float(speed[0])
        return physical * rate, other * rate, (physical + other) * rate

    @property
    def affix_limit(self):
        """Máximo de prefijos, igual que de sufijos, de un objeto mágico o raro."""
        return 1 if self.rarity == "Magic" else 2 if self.item_class == "Jewels" else 3

    @property
    def open_affixes(self):
        """(prefijos, sufijos) libres, o None si el texto no permite saberlo."""
        if self.rarity not in ("Magic", "Rare") or "Unidentified" in self.flags:
            return None
        prefixes = sum("Prefix" in m.kind for m in self.modifiers)
        suffixes = sum("Suffix" in m.kind for m in self.modifiers)
        if prefixes + suffixes == 0:
            return None
        return max(0, self.affix_limit - prefixes), max(0, self.affix_limit - suffixes)

    @property
    def totals(self):
        """Sumas de vida y resistencias de todos los modificadores."""
        result = {"Life": 0.0, "Elemental Res.": 0.0, "Chaos Res.": 0.0}
        for line in (line for m in self.modifiers for line in m.lines):
            line = plain_line(line)
            if match := re.fullmatch(r"([+-]\d+) to maximum Life", line):
                result["Life"] += float(match[1])
            for name, value in resistances(line).items():
                result["Chaos Res." if name == "Chaos" else "Elemental Res."] += value
        return {k: v for k, v in result.items() if v}


def resistances(line):
    """{Fire, Cold, Lightning o Chaos: valor} de una línea sin rangos; vacío si no da resistencias al personaje."""
    match = re.fullmatch(r"([+-]\d+(?:\.\d+)?)% to (.+?) Resistances?", line)
    if not match:
        return {}
    names = _ELEMENTS if match[2] == "all Elemental" else set(match[2].split(" and "))
    return dict.fromkeys(names, float(match[1])) if names <= _ELEMENTS | {"Chaos"} else {}


def plain_line(line):
    """Línea de un modificador sin rangos ni aclaraciones."""
    return re.split(r" — | [–-] (?=Unscalable Value$)", _ROLL.sub(r"\1", line))[0]


def _int(text):
    return int(text.replace(",", ""))


def parse_item(text):
    """Devuelve un Item, o None si el texto no es un objeto del juego."""
    if len(text) > MAX_LENGTH or not text.lstrip().startswith("Item Class: "):
        return None
    sections, current = [], []
    for line in map(str.strip, text.strip().splitlines()):
        if re.fullmatch(r"-{4,}", line):
            sections.append(current)
            current = []
        elif line:
            current.append(line)
    sections.append(current)

    head = sections[0]
    if len(head) < 3 or not head[1].startswith("Rarity: "):
        return None
    names = head[2:]
    item = Item(head[0].removeprefix("Item Class: "), head[1].removeprefix("Rarity: "),
                names[0], names[1] if len(names) > 1 else "")

    loose = []  # (sección, línea sin cabecera ni tipo)
    for index, section in enumerate(filter(None, sections[1:])):
        modifier = None
        # Las propiedades solo aparecen en la sección que sigue a la cabecera.
        is_properties = index == 0 and all(re.match(r"[A-Z][A-Za-z ]+: ", s) for s in section) \
            and not section[0].startswith(("Item Level: ", "Requires: ", "Sockets: ", "Grants Skill: "))
        for line in section:
            if is_properties:
                item.properties.append(tuple(line.split(": ", 1)))
            elif line in _FLAGS:
                item.flags.append(line)
            elif match := re.fullmatch(r"Item Level: (\d+)", line):
                item.level = int(match[1])
            elif line.startswith("Requires: "):
                item.requires = line.removeprefix("Requires: ")
            elif line.startswith("Sockets: "):
                item.sockets = line.removeprefix("Sockets: ")
            elif line.startswith("Note: "):
                continue
            elif match := _HEADER.match(line):
                modifier = Modifier(match[1], match[2] or "", int(match[3]) if match[3] else None)
                item.modifiers.append(modifier)
            elif modifier:
                modifier.lines.append(line)
            else:
                kind = _LINE_KIND.search(line)
                item.modifiers.append(Modifier(kind[1] if kind else "", lines=[_LINE_KIND.sub("", line)]))
                if not kind and index and not line.startswith("Grants Skill: "):
                    loose.append((index, item.modifiers[-1]))
    if item.rarity == "Unique" and loose:
        # La historia y las instrucciones van en secciones propias, detrás de los modificadores. Con cabeceras,
        # ninguna línea suelta es un modificador; sin ellas, solo lo son las de la primera sección.
        has_headers = any(_HEADER.match(line) for section in sections[1:] for line in section)
        first = None if has_headers or "Unidentified" in item.flags else loose[0][0]
        extra = [id(modifier) for index, modifier in loose if index != first]
        item.modifiers = [m for m in item.modifiers if id(m) not in extra]
    return item
