"""Imágenes de la app: arte oficial del árbol (assets/art, ver tree-LICENSE.md), texturas (assets/look) e iconos propios (assets/icons)."""
import cairo
from gi.repository import Gdk, Gtk

from pathcompanion.db import ROOT
from pathcompanion.passives import find_gem, load_rows, load_tree

ART, LOOK, ICONS = ROOT / "assets" / "art", ROOT / "assets" / "look", ROOT / "assets" / "icons"
_CLASS_ICONS = {
    "Amulets": "amulet", "Belts": "belt", "Body Armours": "body", "Boots": "boots", "Bows": "bow", "Bucklers": "buckler", "Charms": "charm",
    "Claws": "claw", "Crest Shields": "shield", "Crossbows": "crossbow", "Daggers": "dagger", "Flails": "flail", "Foci": "focus",
    "Gloves": "gloves", "Helmets": "helmet", "Jewels": "jewel", "Life Flasks": "life-flask", "Mana Flasks": "mana-flask",
    "One Hand Axes": "axe", "One Hand Maces": "mace", "One Hand Swords": "sword", "Quarterstaves": "quarterstaff", "Quivers": "quiver",
    "Rings": "ring", "Sceptres": "sceptre", "Shields": "shield", "Skill Gems": "gem-any", "Spears": "spear", "Staves": "staff",
    "Support Gems": "support-any", "Talismans": "talisman", "Targes": "shield", "Tower Shields": "shield", "Traps": "trap",
    "Two Hand Axes": "greataxe", "Two Hand Maces": "greatmace", "Two Hand Swords": "greatsword", "Wands": "wand"}
_SLOT_ICONS = {"Weapon 1": "sword", "Weapon 2": "shield", "Helmet": "helmet", "Body Armour": "body", "Gloves": "gloves", "Boots": "boots",
               "Amulet": "amulet", "Ring": "ring", "Belt": "belt", "Flask 1": "life-flask", "Flask 2": "mana-flask", "Charm": "charm", "Jewel": "jewel"}
_loaded = {}


def class_icon(item_class):
    """Nombre del icono de una clase de objeto. Lo que no se equipa son divisas y similares."""
    return f"pc-{_CLASS_ICONS.get(item_class, 'orb')}"


def slot_icon(slot):
    return f"pc-{next((icon for key, icon in _SLOT_ICONS.items() if slot.startswith(key)), 'orb')}"


def gem_icon(gem_id):
    """Icono de una gema con el color del atributo que más pide."""
    gem = find_gem(gem_id)
    kind = "support" if gem and gem.kind in ("s", "l") else "gem"
    weights = gem.weights if gem else ()
    color = ("str", "dex", "int")[weights.index(max(weights))] if weights and max(weights) else "any"
    return f"pc-{kind}-{color}"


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
