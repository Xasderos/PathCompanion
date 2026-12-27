"""Lee códigos de exportación y archivos XML de Path of Building para PoE2, sin red.

El contenido se trata como no fiable: tamaños acotados y sin entidades XML.
"""
import base64
import re
import zlib
from dataclasses import dataclass, field
from xml.etree import ElementTree

from pathcompanion.item import Item, Modifier
from pathcompanion.passives import is_support, load_tree

MAX_CODE = 2_000_000
MAX_XML = 20_000_000
_TAG = re.compile(r"\{([A-Za-z]+)(?::([^}]*))?\}")
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_PROPERTIES = {"Armour", "Evasion", "Energy Shield", "Quality"}
_COLOUR = re.compile(r"\^(?:x[0-9A-Fa-f]{6}|\d)")
_LINK = re.compile(r"\{([\w,]+)\}")  # «{1}» en el nombre de un conjunto lo une con los que llevan lo mismo
# Los modificadores a los que ayuda cada catalizador, por sus etiquetas en Path of Building.
_CATALYSTS = {"Flesh": {"life"}, "Neural": {"mana"}, "Carapace": {"defences", "armour", "evasion", "energy_shield"}, "Uul-Netol's": {"physical"},
              "Xoph's": {"fire"}, "Tul's": {"cold"}, "Esh's": {"lightning"}, "Chayula's": {"chaos"}, "Reaver": {"attack"}, "Sibilant": {"caster"},
              "Skittering": {"speed"}, "Adaptive": {"attribute"}, "Necrotic": {"minion"}}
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
    groups: list[list[str]] = field(default_factory=list)  # gemas engarzadas juntas; vacío en un personaje guardado
    comments: dict[int | str, str] = field(default_factory=dict)  # pasiva, gema o hueco -> lo que anotó el autor
    choices: dict[int, int] = field(default_factory=dict)  # pasiva que ofrece varias opciones -> la elegida


def parse_build(text):
    return Export(text).build()


class Export:
    """Una exportación, que puede traer varios árboles, conjuntos de gemas y conjuntos de objetos.

    «sets» tiene sus nombres y «active», la posición del que estaba abierto en Path of Building.
    """

    def __init__(self, text):
        self._root = _open(text)
        info, tree, skills, items = map(self._root.find, ("Build", "Tree", "Skills", "Items"))
        try:
            self.level = int(info.get("level", ""))
        except ValueError:
            self.level = 0
        if not 1 <= self.level <= 100:
            raise PobError("The export has no valid level.")
        self._info = info
        self._items = {node.get("id"): (node.text or "").strip() for node in items.findall("Item")}
        specs = tree.findall("Spec") if tree is not None else []
        skill_sets = skills.findall("SkillSet") if skills is not None else []
        self._nodes = {"tree": specs, "skills": skill_sets or ([skills] if skills is not None else []), "items": items.findall("ItemSet")}
        number = tree.get("activeSpec", "") if specs else ""
        self.active = {"tree": int(number) - 1 if number.isdecimal() and 1 <= int(number) <= len(specs) else 0,
                       "skills": _position(skill_sets, skills.get("activeSkillSet") if skills is not None else None),
                       "items": _position(self._nodes["items"], items.get("activeItemSet"))}
        self.sets = {kind: [_set_name(node) for node in nodes] for kind, nodes in self._nodes.items()}
        self.notes = _plain(self._root.findtext("Notes"))

    def matching(self, tree, strict=False):
        """Los conjuntos que acompañan a un árbol, como en los «loadouts» de Path of Building: por su nombre o por su enlace.

        Si no hay ninguno, el que estaba abierto o, con «strict», None cuando hay varios y no se sabe cuál es.
        """
        found = {"tree": tree}
        name, links = _set_name(self._nodes["tree"][tree]), _set_links(self._nodes["tree"][tree])
        for kind in ("skills", "items"):
            same = [i for i, node in enumerate(self._nodes[kind]) if links & _set_links(node)]
            same += [i for i, other in enumerate(self.sets[kind]) if other.casefold() == name.casefold()]
            found[kind] = same[0] if same else None if strict and len(self.sets[kind]) > 1 else self.active[kind]
        return found

    def build(self, **chosen):
        """La build con los conjuntos elegidos («tree», «skills» e «items», por posición; None, ninguno) o, si no se dicen, los abiertos."""
        chosen = self.active | chosen
        spec, skills, items = (self._nodes[kind][chosen[kind]] if self._nodes[kind] and chosen[kind] is not None else None for kind in ("tree", "skills", "items"))
        equipment = {}
        for slot in items.findall("Slot") if items is not None else []:
            if raw := self._items.get(slot.get("itemId")):
                equipment[slot.get("name", "")] = raw
        jewels = [self._items.get(s.get("itemId")) for s in spec.iterfind("Sockets/*")] if spec is not None else []
        equipment |= {f"Jewel {number}": raw for number, raw in enumerate(filter(None, jewels), 1)}
        class_name, ascendancy = self._info.get("className") or "", self._info.get("ascendClassName") or ""
        if chosen["tree"] != self.active["tree"]:  # la clase que dice la build es la del árbol abierto
            ascendancy, class_name = load_tree().ascendancies.get(spec.get("ascendancyInternalId"), ("", class_name))
        groups = _groups(skills)
        return Build(class_name, "" if ascendancy == "None" else ascendancy, self.level, equipment,
                     _passives(spec), _skills(groups), _attributes(spec), [[gem for gem, _ in group] for group in groups], _comments(spec, skills, items), _choices(spec))


def _open(text):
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
    if root.tag != "PathOfBuilding2" or root.find("Build") is None or root.find("Items") is None:
        raise PobError("The content is not a Path of Building export for PoE2.")
    return root


def _position(nodes, identifier):
    return next((i for i, node in enumerate(nodes) if node.get("id") == identifier), 0)


def _set_name(node):
    return _LINK.sub("", _COLOUR.sub("", node.get("title") or "")).strip() or "Default"


def _set_links(node):
    return {link for found in _LINK.findall(node.get("title") or "") for link in found.split(",") if link}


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


def _choices(spec):
    found = {}
    for node in spec.iterfind("Overrides/VariantOverride") if spec is not None else ():
        passive, option = _numbers(node, "nodeId"), _numbers(node, "effectId")
        if len(passive) == len(option) == 1:
            found[passive[0]] = option[0]
    return found


def _plain(text):
    return _COLOUR.sub("", text or "").replace("\r", "").strip()


def _comments(spec, skills, items):
    found = {}
    for node in spec.iterfind("Notes/Note") if spec is not None else ():
        if (owner := node.get("nodeId", "")).isdecimal() and (text := _plain(node.text or node.get("text"))):
            found[int(owner)] = text
    for node, key in (*((n, "gemId") for n in (skills.iter("Gem") if skills is not None else ())),
                      *((n, "name") for n in (items.findall("Slot") if items is not None else ()))):
        if node.get(key) and (text := _plain(node.get("note"))):
            found[node.get(key)] = text
    return found


def _numbers(node, key="nodes"):
    return [int(n) for n in node.get(key, "").split(",") if re.fullmatch(r"[0-9]{1,9}", n)]


def _groups(node):
    """[[(gema, nivel)]] de las gemas activadas que van engarzadas juntas."""
    found = []
    for group in node.findall("Skill") if node is not None else []:
        if group.get("enabled") == "false":
            continue
        gems = [(g.get("gemId", ""), g.get("level", "")) for g in group.findall("Gem") if g.get("gemId") and g.get("enabled") != "false"]
        # Con «source», la habilidad la da el arma, una pasiva o un objeto: solo interesa si se le han puesto gemas de asistencia.
        if gems and (not group.get("source") or any(is_support(g) for g, _ in gems)):
            found.append(gems)
    return found


def _skills(groups):
    found = []
    for gems in groups:
        supports = [g for g, _ in gems if is_support(g)]
        found += [Skill(g, supports, int(level) if re.fullmatch(r"[0-9]{1,2}", level) else 0) for g, level in gems if not is_support(g)]
    return found


def read_build_file(path):
    return parse_build(read_text(path))


def read_text(path, kinds=(".xml",)):
    """El contenido de una build guardada o, con «kinds», de un archivo que lleve un código."""
    # Settings.xml contiene la sesión de PoB: no se abre nunca.
    if path.suffix.lower() not in kinds or "settings.xml" in (path.name.lower(), path.resolve().name.lower()):
        raise PobError(f"Specify the {' or '.join(kinds)} file of a build saved in Path of Building.")
    try:
        with open(path, encoding="utf-8") as source:
            return source.read(MAX_XML + 1)
    except (OSError, UnicodeDecodeError):
        raise PobError(f"Cannot read {path}") from None


def _decode(code):
    if "://" in code:
        raise PobError("That is a link. Open it in your browser, copy the Path of Building code and paste it here.")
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
    variant, boosted, quality = None, set(), 0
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
        elif key == "Catalyst":
            boosted = _CATALYSTS.get(value, set())
        elif key == "CatalystQuality" and re.fullmatch(r"[0-9]{1,3}", value):
            quality = int(value)
            item.approximate = True  # PoB guarda los valores sin el catalizador, que se aplica abajo

    count = lines[start].removeprefix("Implicits: ") if start < len(lines) else ""
    implicits = int(count) if re.fullmatch(r"[0-9]{1,3}", count) else 0  # con runas y encantamientos
    for number, line in enumerate(lines[start + 1:]):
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
        if quality and boosted & set((tags.get("tags") or "").split(",")):
            text = _boost(text, quality)
        item.modifiers.append(Modifier("rune" if "rune" in tags else "implicit" if number < implicits else "", lines=[text]))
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


def _boost(text, quality):
    """La línea con lo que añade el catalizador, sin redondear hacia arriba. Solo cambia la cantidad del principio, no las condiciones."""
    def value(match):
        decimals = len(match[0].partition(".")[2])
        return f"{round(float(match[0]) * 10 ** decimals) * (100 + quality) // 100 / 10 ** decimals:.{decimals}f}"

    amount = re.match(r"(?:Adds \d+ to \d+|[+-]?\d+(?:\.\d+)?)(?=[% ])", text)
    return re.sub(r"\d+(?:\.\d+)?", value, amount[0]) + text[amount.end():] if amount else text
