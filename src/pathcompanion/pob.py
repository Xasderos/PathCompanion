"""Lee códigos de exportación y archivos XML de Path of Building para PoE2, sin red.

El contenido se trata como no fiable: tamaños acotados y sin entidades XML.
"""
import base64
import re
import zlib
from dataclasses import dataclass, field
from xml.etree import ElementTree

from pathcompanion.item import Item, Modifier
from pathcompanion.passives import is_support

MAX_CODE = 2_000_000
MAX_XML = 20_000_000
_TAG = re.compile(r"\{([A-Za-z]+)(?::([^}]*))?\}")
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_PROPERTIES = {"Armour", "Evasion", "Energy Shield", "Quality"}
_FLAGS = {"Corrupted": "Corrupted", "Twice Corrupted": "Corrupted", "Mirrored": "Mirrored", "Sanctified": "Sanctified"}


class PobError(ValueError):
    pass


@dataclass
class Skill:
    gem: str  # identificador del juego
    supports: list[str] = field(default_factory=list)
    level: int = 0  # 0: no se conoce


@dataclass
class Build:
    class_name: str
    ascendancy: str
    level: int
    equipment: dict[str, str]  # hueco -> texto del objeto
    passives: dict[int, int] = field(default_factory=dict)  # pasiva -> conjunto de armas (0: todos)
    skills: list[Skill] = field(default_factory=list)
    attributes: dict[int, str] = field(default_factory=dict)  # pasiva que da un atributo a elegir -> el elegido


def parse_build(text):
    text = text.strip()
    if text.startswith("<"):
        xml = text
    else:
        xml = _decode(text)
    if len(xml) > MAX_XML or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise PobError("The content is not a valid Path of Building export.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise PobError("The content is not a valid Path of Building export.") from None
    if root.tag == "PathOfBuilding":
        raise PobError("This is a PoE1 build. Only PoE2 is supported for now.")
    info, items = root.find("Build"), root.find("Items")
    if root.tag != "PathOfBuilding2" or info is None or items is None:
        raise PobError("The content is not a Path of Building export for PoE2.")
    try:
        level = int(info.get("level", ""))
    except ValueError:
        level = 0
    if not 1 <= level <= 100:
        raise PobError("The export has no valid level.")

    by_id = {node.get("id"): (node.text or "").strip() for node in items.findall("Item")}
    sets = items.findall("ItemSet")
    active = next((s for s in sets if s.get("id") == items.get("activeItemSet")), sets[0] if sets else None)
    equipment = {}
    for slot in active.findall("Slot") if active is not None else []:
        if raw := by_id.get(slot.get("itemId")):
            equipment[slot.get("name", "")] = raw
    spec = _active_spec(root.find("Tree"))
    jewels = [by_id.get(s.get("itemId")) for s in spec.iterfind("Sockets/*")] if spec is not None else []
    equipment |= {f"Jewel {number}": raw for number, raw in enumerate(filter(None, jewels), 1)}
    ascendancy = info.get("ascendClassName") or ""
    return Build(info.get("className") or "", "" if ascendancy == "None" else ascendancy, level, equipment,
                 _passives(spec), _skills(root.find("Skills")), _attributes(spec))


def _active_spec(tree):
    specs = tree.findall("Spec") if tree is not None else []
    active = tree.get("activeSpec", "") if specs else ""
    return specs[int(active) - 1] if active.isdecimal() and 1 <= int(active) <= len(specs) else specs[0] if specs else None


def _passives(spec):
    if spec is None:
        return {}
    found = dict.fromkeys(_numbers(spec), 0)
    for number in (1, 2, 3):
        for node in spec.findall(f"WeaponSet{number}"):
            found.update(dict.fromkeys(_numbers(node), number))
    return found


def _attributes(spec):
    found = {}
    for node in spec.iterfind("Overrides/AttributeOverride") if spec is not None else ():
        for key, name in (("strNodes", "Strength"), ("dexNodes", "Dexterity"), ("intNodes", "Intelligence")):
            found.update(dict.fromkeys(_numbers(node, key), name))
    return found


def _numbers(node, key="nodes"):
    return [int(n) for n in node.get(key, "").split(",") if re.fullmatch(r"[0-9]{1,9}", n)]


def _skills(node):
    if node is None:
        return []
    sets = node.findall("SkillSet")
    active = next((s for s in sets if s.get("id") == node.get("activeSkillSet")), sets[0] if sets else node)
    found = []
    for group in active.findall("Skill"):
        # Con «source», la habilidad la da el arma, una pasiva o un objeto: no es una gema.
        if group.get("source") or group.get("enabled") == "false":
            continue
        gems = [(g.get("gemId", ""), g.get("level", "")) for g in group.findall("Gem") if g.get("gemId") and g.get("enabled") != "false"]
        supports = [g for g, _ in gems if is_support(g)]
        found += [Skill(g, supports, int(level) if re.fullmatch(r"[0-9]{1,2}", level) else 0) for g, level in gems if not is_support(g)]
    return found


def read_build_file(path):
    # Settings.xml contiene la sesión de PoB: no se abre nunca.
    if path.suffix.lower() != ".xml" or path.name.lower() == "settings.xml":
        raise PobError("Specify the .xml file of a build saved in Path of Building.")
    try:
        with open(path, encoding="utf-8") as source:
            text = source.read(MAX_XML + 1)
    except (OSError, UnicodeDecodeError):
        raise PobError(f"Cannot read {path}") from None
    return parse_build(text)


def _decode(code):
    code = "".join(code.split())
    if not code or len(code) > MAX_CODE or not re.fullmatch(r"[A-Za-z0-9_+/=-]+", code):
        raise PobError("That does not look like a Path of Building code.")
    code = code.rstrip("=").replace("-", "+").replace("_", "/")
    try:
        inflater = zlib.decompressobj()
        data = inflater.decompress(base64.b64decode(code + "=" * (-len(code) % 4)), MAX_XML)
        if not inflater.eof:
            raise PobError("The code is incomplete or too large.")
        return data.decode("utf-8")
    except (ValueError, zlib.error) as error:
        if isinstance(error, PobError):
            raise
        raise PobError("The code is damaged or incomplete.") from None


def parse_pob_item(raw):
    """Convierte el texto de un objeto de PoB. PoB no exporta el DPS de las armas."""
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if len(lines) < 2 or not lines[0].startswith("Rarity: "):
        return None
    rarity = lines[0].removeprefix("Rarity: ").capitalize()
    rarity = "Unique" if rarity == "Relic" else rarity
    titled = rarity in ("Rare", "Unique") and len(lines) > 2
    item = Item("", rarity, lines[1], lines[2] if titled else "")

    start = next((i for i, line in enumerate(lines) if line.startswith("Implicits: ")), len(lines))
    variant = None
    for line in lines[3 if titled else 2:start]:
        key, _, value = line.partition(": ")
        if key in _PROPERTIES:
            item.properties.append((key, value))
        elif key == "Item Level" and value.isdigit():
            item.level = int(value)
        elif key == "Sockets":
            item.sockets = value
            item.runes = 0
        elif key == "Rune":
            item.runes = (item.runes or 0) + (value != "None")
        elif key == "Selected Variant":
            variant = value
        elif key == "CatalystQuality":
            item.approximate = True  # PoB guarda los valores sin el catalizador

    for line in lines[start + 1:]:
        if line in _FLAGS:
            item.flags.append(_FLAGS[line])
            continue
        tags = dict(_TAG.findall(line))
        if "disabled" in tags or ("variant" in tags and variant not in tags["variant"].split(",")):
            continue
        text = _TAG.sub("", line)
        if _RANGE.search(text) or tags.keys() & {"version", "group", "base", "corruptedRange"}:
            item.approximate = True
            text = _apply_range(text, tags.get("range"))
        item.modifiers.append(Modifier("rune" if "rune" in tags else "", lines=[text]))
    return item


def _apply_range(text, fraction):
    try:
        fraction = float((fraction or "0.5").split(",")[0])
    except ValueError:
        fraction = 0.5

    def value(match):
        low, high = match.groups()
        decimals = max(len(n.partition(".")[2]) for n in (low, high))
        return f"{float(low) + fraction * (float(high) - float(low)):.{decimals}f}"

    return _RANGE.sub(value, text).replace("+-", "-")
