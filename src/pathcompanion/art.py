"""Imágenes de la app: arte oficial del árbol (assets/art, ver tree-LICENSE.md), texturas (assets/look) e iconos propios (assets/icons)."""
import re

import cairo
from gi.repository import Gdk, Gtk

from pathcompanion.db import ROOT
from pathcompanion.gemtext import gem_text
from pathcompanion.passives import find_gear, find_gem, load_rows, load_tree

ART, LOOK, ICONS = ROOT / "assets" / "art", ROOT / "assets" / "look", ROOT / "assets" / "icons"
_CLASS_ICONS = {
    "Amulets": "amulet", "Belts": "belt", "Body Armours": "body", "Boots": "boots", "Bows": "bow", "Bucklers": "buckler", "Charms": "charm",
    "Claws": "claw", "Crest Shields": "crest", "Crossbows": "crossbow", "Daggers": "dagger", "Flails": "flail", "Foci": "focus",
    "Gloves": "gloves", "Helmets": "helmet", "Jewels": "jewel", "Life Flasks": "life-flask", "Mana Flasks": "mana-flask",
    "One Hand Axes": "axe", "One Hand Maces": "mace", "One Hand Swords": "sword", "Quarterstaves": "quarterstaff", "Quivers": "quiver",
    "Rings": "ring", "Sceptres": "sceptre", "Shields": "shield", "Skill Gems": "gem-any", "Spears": "spear", "Staves": "staff",
    "Support Gems": "support-any", "Talismans": "talisman", "Targes": "targe", "Tower Shields": "tower", "Traps": "trap",
    "Two Hand Axes": "greataxe", "Two Hand Maces": "greatmace", "Two Hand Swords": "greatsword", "Wands": "wand"}
_SLOT_ICONS = {"Weapon 1": "sword", "Weapon 2": "shield", "Helmet": "helmet", "Body Armour": "body", "Gloves": "gloves", "Boots": "boots",
               "Amulet": "amulet", "Ring": "ring", "Belt": "belt", "Flask 1": "life-flask", "Flask 2": "mana-flask", "Charm": "charm", "Jewel": "jewel"}
# Lo que lleva engarzado una joya, por una palabra de su base. Si no hay dibujo con esa piedra, se usa el normal.
_STONES = [(re.compile(rf"\b({words})\b"), stone) for words, stone in (
    ("Ruby|Scarlet|Crimson|Bloodstone|Staunching|Thawing", "ruby"), ("Sapphire|Azure|Dousing", "sapphire"), ("Emerald", "emerald"),
    ("Topaz|Solar|Corona|Grounding|Golden Charm", "topaz"), ("Amethyst", "amethyst"), ("Amber", "amber"), ("Jade", "jade"), ("Lapis|Lazuli", "lapis"),
    ("Pearl|Pearlescent|Lunar", "pearl"), ("Diamond|Prismatic|Stellar|Silver", "diamond"), ("Iron", "iron"),
    ("Dusk|Gloam|Penumbra|Tenebrous|Abyssal|Absent|Stone", "onyx"))]
# Familia de dibujo por una palabra de la base; la primera que coincide. Sin nada, el dibujo principal de su clase. Los dibujos, en scripts/build_icons.py.
_FAMILIES = {icon: [(re.compile(rf"\b({words})\b"), family) for words, family in rows] for icon, rows in {
    "helmet": [("Hood", "dex"), ("Mask", "mask"), ("Cap", "cap"), ("Greathelm|Visage|Visor", ""), ("Crown", "crown"), ("Helm", "horned"),
               ("Tiara", "int"), ("Circlet|Wreath", "circlet")],
    "body": [("Mantle|Fur|Pelt", "mantle"), ("Mail|Ringmail|Platemail|Armour", "mail"), ("Plate|Cuirass", ""), ("Vestments|Regalia", "vestment"),
             ("Vest", "dex"), ("Coat|Jacket", "coat"), ("Garb|Garment|Markings", "garb"), ("Robe", "int"), ("Raiment", "raiment")],
    "boots": [("Greaves|Caligae|Cuisses", ""), ("Sabatons", "sabatons"), ("Leggings", "leggings"), ("Boots", "dex"), ("Shoes", "shoes"),
              ("Slippers", "int"), ("Sandals", "sandals")],
    "gloves": [("Gauntlets|Manchettes", ""), ("Mitts|Fists", "mitts"), ("Cuffs|Bands", "cuffs"), ("Bracers", "dex"), ("Wraps", "wraps"), ("Gloves", "int")],
    "sword": [("Scimitar|Sickle|Cutlass|Kopis|Falchion|Sabre|Messer|Machete", "curved"), ("Shortsword|Broadsword|Blade", "short")],
    "greatsword": [("Arced|Lithe|Khanda|Energy", "curved"), ("Saw|Flamberge|Dread|Cursed|Hungering|Tyrant|Rippled|Primordial", "saw")],
    "dagger": [("Kris|Dirk|Hexed", "kris"), ("Knife|Shank|Cinquedea|Piercer|Breaker", "knife")],
    "claw": [("Crude|Wolfbone|Hooked|Sharktooth|Talon", "hook")],
    "axe": [("Crescent|Bearded|Battle", "crescent"), ("Cleaver", "cleaver")],
    "greataxe": [("Halberd", "halberd"), ("Glaive", "glaive")],
    "mace": [("Hammer|Forgehammer", "hammer"), ("Club|Morning Star", "club"), ("Pick|Warpick", "pick")],
    "greatmace": [("Maul|Sledge", "maul"), ("Greatclub", "club")],
    "spear": [("Forked|Pronged|Crossblade|Winged|Branched|Guardian", "forked"),
              ("Barbed|Jagged|Spiked|Hunting|Bladed|Akoyan|Stalking|Seaglass", "barbed")],
    "flail": [("Twin|Ring|Chain|Tearing", "twin")],
    "sceptre": [("Rattling|Lupine|Omen|Devouring|Wrath", "bone")],
    "wand": [("Bone|Withered|Torture|Offering|Siphoning", "bone"), ("Twisted|Attuned|Primordial|Fork|Acrid|Volatile", "twisted")],
    "staff": [("Druidic|Rotwood|Perching|Pyrophyte|Chiming|Ashen", "crook"), ("Reaping|Dark|Ravenous|Rending|Paralysing|Roaring", "skull")],
    "quarterstaff": [("Crescent|Lunar|Waxing|Arcing|Gothic|Sinister", "crescent"), ("Bladed|Slicing|Razor|Steelpoint|Barbarous|Striking", "bladed")],
    "bow": [("Recurve|Composite|Tribal|Rider|Cavalry|Zealot|Cultist", "recurve"),
            ("Greatbow|Warbow|Heavy|Obliterator|Dualstring|Double|Twin|Gemini|Artillery|Warmonger|Fanatic", "great")],
    "crossbow": [("Cannon|Cannonade|Bombard|Siege|Instrument|Construct|Cumbrous", "cannon")],
    "tower": [("Stone|Effigial|Ancestor|Vaal|Tawhoan|Aged|Glacial", "stone"),
              ("Rampart|Bulwark|Phalanx|Defiant|Blacksteel|Fortress|Royal|Noble|Heraldric|Metalworked|Goldworked|Cultist", "spiked")],
    "targe": [("Pelage|Fur-lined|Feathered|Mammoth|Soaring|Avian|Hardwood", "hide")],
    "crest": [("Sectarian|Seer|Descry|Empyreal|Deified|Glowering|Sekheman|Vaal|Jingling|Omen", "sun")],
    "buckler": [("Spiked|Spikeward|Gutspike|Edged|Bladeguard|Wooden|Oak|Iron|Plated", "spiked")],
    "focus": [("Twig|Antler|Staghorn|Druidic|Voodoo|Plumed|Woven|Wreath", "antler"), ("Crystal|Leyline|Radiant|Tonal|Arrayed|Attuned|Oracular", "crystal")],
    "belt": [("Plate|Mail|Heavy|Ornate|Double", "plate"), ("Linen|Long|Fine|Obi|Invoking|Sinew", "sash")],
}.items()}
_WORN, _FINE = 33, 65  # niveles que exige una base: por debajo, gastada; desde el segundo, noble
# Símbolo de una gema: el primero que coincide con sus etiquetas.
_SIGILS = [("minion", {"Minion", "Undead", "Companion"}), ("fire", {"Fire"}), ("cold", {"Cold"}), ("lightning", {"Lightning"}), ("chaos", {"Chaos"}),
           ("projectile", {"Projectile", "Ammunition", "Grenade"}), ("melee", {"Melee", "Strike", "Slam", "Attack", "Warcry"}),
           ("buff", {"Buff", "Aura", "Persistent", "Curse", "Meta"}), ("spell", {"Spell", "AoE", "Nova", "Trigger", "Channelling"})]
_loaded = {}


def class_icon(item_class, name="", unique=False):
    """Nombre del icono de una clase de objeto. Lo que no se equipa son divisas y similares.

    Con su base o el nombre de un único, el dibujo de su familia, según cómo se llama la base, con el acabado de su nivel; o la joya con su piedra.
    """
    icon = _CLASS_ICONS.get(item_class, "orb")
    gear = find_gear(name)
    if gear and gear.base:
        name, unique = gear.base, True
        gear = find_gear(name)
    if icon in ("ring", "amulet", "charm", "jewel"):
        kind = next((stone for pattern, stone in _STONES if pattern.search(name)), "")
    else:
        kind = next((family for pattern, family in _FAMILIES.get(icon, ()) if pattern.search(name)), None)
        if kind is None:  # sin familia conocida, por el atributo que más exige
            needs = gear.needs if gear and icon in ("helmet", "body", "gloves", "boots") else ()
            kind = ("", "dex", "int")[needs.index(max(needs))] if needs else ""
    found = f"pc-{icon}-{kind}" if kind and _exists(f"pc-{icon}-{kind}") else f"pc-{icon}"
    level = gear.level if gear else 0
    finishes = ("unique" if unique else "", "rune" if name.startswith(("Runeforged ", "Runemastered ")) else "",
                "worn" if name and level < _WORN else "fine" if level >= _FINE else "")
    return next((f"{found}_{finish}" for finish in finishes if finish and _exists(f"{found}_{finish}")), found)


def _exists(icon):
    if "icons" not in _loaded:
        _loaded["icons"] = {file.stem for file in ICONS.glob("*.png")}
    return icon in _loaded["icons"]


def slot_icon(slot):
    return f"pc-{next((icon for key, icon in _SLOT_ICONS.items() if slot.startswith(key)), 'orb')}"


def gem_icon(gem_id):
    """Icono de una gema: el color es del atributo que más pide y el símbolo, de sus etiquetas."""
    gem = find_gem(gem_id)
    kind = "support" if gem and gem.kind in ("s", "l") else "gem"
    weights = gem.weights if gem else ()
    color = ("str", "dex", "int")[weights.index(max(weights))] if weights and max(weights) else "any"
    return f"pc-{kind}-{color}{_sigil(gem_id)}"


def _sigil(gem_id):
    found = _loaded.setdefault("sigils", {})
    if gem_id not in found:
        text = gem_text(gem_id)
        tags = set(text.tags.split(", ")) if text else set()
        found[gem_id] = next((f"-{sigil}" for sigil, words in _SIGILS if words & tags), "")
    return found[gem_id]


def add_icons(display):
    Gtk.IconTheme.get_for_display(display).add_search_path(str(ICONS))


def portrait(class_name, ascendancy=""):
    """Ruta del retrato de una ascendencia, por nombre o identificador, o el de su clase; "" si no hay."""
    found = load_tree().find_ascendancy(ascendancy)
    # La variante de una ascendencia lleva una letra detrás del identificador de la original.
    for name in (found, found.rstrip("abcdefghijklmnopqrstuvwxyz"), class_name):
        path = ART / f"{name}.jpg"
        if name and path.is_file():
            return str(path)
    return ""


def surface(path):
    """Imagen como superficie de cairo, o None si no se puede leer."""
    if path not in _loaded:
        try:
            texture = Gdk.Texture.new_from_filename(path)
        except Exception:  # noqa: BLE001  sin la imagen, se dibuja sin ella
            _loaded[path] = None
            return None
        loader = Gdk.TextureDownloader.new(texture)
        loader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)
        pixels, stride = loader.download_bytes()
        _loaded[path] = cairo.ImageSurface.create_for_data(
            bytearray(pixels.get_data()), cairo.Format.ARGB32, texture.get_width(), texture.get_height(), stride)
    return _loaded[path]


class TreeMap:
    """Dónde va cada pasiva, cómo se unen y qué trozo de imagen usa."""

    def __init__(self):
        self.places = {}  # pasiva -> (x, y)
        self.icons = {}  # pasiva -> número de icono
        self.edges = []  # (pasiva, pasiva, (x, y, radio, ángulos) del arco o None)
        self.pictures = {}  # (número de icono, "normal", "notable" o "keystone") -> recorte
        self.frames = {}  # marco -> recorte
        tree, spans = load_tree(), {}
        for kind, *row in load_rows("treemap.tsv"):
            if kind == "N":
                node = int(row[0])
                self.places[node] = float(row[1]), float(row[2])
                self.icons[node] = int(row[3]) if row[3] else None
                if name := tree.nodes[node].ascendancy:
                    spans.setdefault(name, []).append(self.places[node])
            elif kind == "E":
                self.edges.append((int(row[0]), int(row[1]), tuple(map(float, row[2:])) if row[2] else None))
            elif kind == "I":
                self.pictures[int(row[0]), row[1]] = tuple(map(int, row[2:]))
            else:
                self.frames[row[0]] = tuple(map(int, row[1:]))
        # Cada ascendencia se dibuja en el círculo central, sobre el retrato, como en el juego.
        self.shifts = {name: tuple((min(v) + max(v)) / 2 for v in zip(*points)) for name, points in spans.items()}
        for node, (x, y) in self.places.items():
            if name := tree.nodes[node].ascendancy:
                self.places[node] = x - self.shifts[name][0], y - self.shifts[name][1]
        self.edges = [(a, b, self._moved(arc, tree.nodes[a].ascendancy)) for a, b, arc in self.edges]

    def _moved(self, arc, ascendancy):
        if not arc or not ascendancy:
            return arc
        return arc[0] - self.shifts[ascendancy][0], arc[1] - self.shifts[ascendancy][1], *arc[2:]


def load_map():
    if "map" not in _loaded:
        _loaded["map"] = TreeMap()
    return _loaded["map"]
