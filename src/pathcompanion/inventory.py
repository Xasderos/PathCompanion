"""Equipo dibujado como el inventario del juego: cada pieza en su hueco, con su icono y el color de su rareza."""
from dataclasses import dataclass

from gi.repository import Gtk, Pango

from pathcompanion.art import slot_icon
from pathcompanion.pictures import paint

UNIT = 54
# (x, y, ancho, alto) en casillas. Las armas de los otros conjuntos comparten el hueco con las del primero.
PLACES = {"Weapon 1": (0, 0.4, 2, 4), "Weapon 2": (7, 0.4, 2, 4), "Helmet": (3.5, 0, 2, 2), "Body Armour": (3.5, 2.15, 2, 3),
          "Gloves": (1.25, 4.6, 2, 2), "Boots": (5.75, 4.6, 2, 2), "Belt": (3.5, 5.35, 2, 1), "Amulet": (5.75, 1.9, 1, 1),
          "Ring 3": (2.25, 1.9, 1, 1), "Ring 1": (2.25, 3.1, 1, 1), "Ring 2": (5.75, 3.1, 1, 1),
          "Flask 1": (1.6, 6.85, 1, 2), "Flask 2": (6.4, 6.85, 1, 2),
          "Charm 1": (2.95, 7.35, 1, 1), "Charm 2": (4, 7.35, 1, 1), "Charm 3": (5.05, 7.35, 1, 1),
          "Charm 4": (2.95, 7.9, 1, 1), "Charm 5": (4, 7.9, 1, 1), "Charm 6": (5.05, 7.9, 1, 1)}
SETS = {"I": "", "II": " Swap", "III": " Set 3"}
EXTRA_CHARMS = {"Charm 4", "Charm 5", "Charm 6"}  # segunda fila, que sube un poco la primera
OPTIONAL = {"Ring 3"} | EXTRA_CHARMS  # solo se dibuja si hay algo


@dataclass
class Tile:
    name: str
    rarity: str  # normal, magic, rare o unique
    icon: str
    note: str = ""  # aviso breve
    bad: bool = False
    art: str = ""  # nombre de su imagen real, de art_name()


class _Art(Gtk.Picture):
    """Imagen real que llena el hueco y, cuando llega, tapa el icono."""

    def __init__(self, icon):
        super().__init__(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, can_target=False, margin_top=3, margin_bottom=3, margin_start=3, margin_end=3)
        self._icon = icon

    def set_from_paintable(self, texture):
        self.set_paintable(texture)
        self._icon.set_opacity(0)


class Inventory(Gtk.Box):
    """«pressed» recibe el hueco pulsado; «tip», el hueco, y devuelve el widget que se muestra al pasar por encima, o None."""

    def __init__(self, pressed, tip, empty="Empty"):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.START, css_classes=["inventory"])
        self._pressed, self._tip, self._empty = pressed, tip, empty
        self._tiles, self._chosen, self._set, self._third = {}, None, "I", False
        self._sets = Gtk.Box(halign=Gtk.Align.CENTER, css_classes=["linked", "weapon-sets"])
        self._fixed = Gtk.Fixed(halign=Gtk.Align.CENTER)
        self._jewels = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8, min_children_per_line=4, halign=Gtk.Align.CENTER)
        for child in (self._sets, self._fixed, self._jewels):
            self.append(child)

    def show_tiles(self, tiles, chosen=None, third=False):
        """«tiles» es {hueco: Tile}. «third» ofrece el tercer conjunto de armas aunque esté vacío."""
        self._tiles, self._chosen = tiles, chosen
        self._third = third or any("Set 3" in slot for slot in tiles)
        if self._set == "III" and not self._third:
            self._set = "I"
        self._draw()

    def _draw(self):
        while child := self._fixed.get_first_child():
            self._fixed.remove(child)
        for name, suffix in SETS.items():
            if self._chosen and self._chosen in (f"Weapon 1{suffix}", f"Weapon 2{suffix}"):
                self._set = name
        extra = not EXTRA_CHARMS.isdisjoint(self._tiles)
        for place, (x, y, wide, high) in PLACES.items():
            if extra and place in ("Charm 1", "Charm 2", "Charm 3"):
                y = 6.85
            slot = place + SETS[self._set] if place.startswith("Weapon") else place
            if place in OPTIONAL and slot not in self._tiles:
                continue
            self._fixed.put(self._button(slot, wide, high), x * UNIT, y * UNIT)
        while child := self._sets.get_first_child():
            self._sets.remove(child)
        for name in SETS:
            if name != "III" or self._third:
                button = Gtk.ToggleButton(label=name, active=name == self._set, tooltip_text=f"Weapon set {name}")
                button.connect("clicked", lambda _, name=name: self._swap(name))
                self._sets.append(button)
        self._jewels.remove_all()
        for slot in sorted((s for s in self._tiles if s.startswith("Jewel")), key=lambda s: int(s.rsplit(" ", 1)[-1])):
            self._jewels.append(self._button(slot, 1, 1))
        self._jewels.set_visible(any(s.startswith("Jewel") for s in self._tiles))

    def _swap(self, name):
        self._set, self._chosen = name, None
        self._draw()

    def _button(self, slot, wide, high):
        tile = self._tiles.get(slot)
        classes = ["slot", *([f"tile-{tile.rarity}"] if tile else ["empty"]), *(["chosen"] if slot == self._chosen else []), *(["bad"] if tile and tile.bad else [])]
        width, height = int(wide * UNIT) - 4, int(high * UNIT) - 4
        button = Gtk.Button(width_request=width, height_request=height, css_classes=classes, overflow=Gtk.Overflow.HIDDEN)
        icon = Gtk.Image(icon_name=tile.icon if tile else slot_icon(slot), pixel_size=int(min(width, height) * (0.92 if min(wide, high) == 1 or high > 2 else 0.8)),
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        view = Gtk.Overlay(child=icon)
        if tile and tile.art:
            view.add_overlay(paint(_Art(icon), tile.art))
        if wide > 1 and high > 1:
            text = Gtk.Label(label=tile.name if tile else self._empty, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END, max_width_chars=12, width_chars=10,
                             justify=Gtk.Justification.CENTER, valign=Gtk.Align.END, css_classes=["slot-name", *([f"rarity-{tile.rarity}"] if tile else ["dim"])])
            view.add_overlay(text)
        if tile and tile.note:
            view.add_overlay(Gtk.Label(label=tile.note, valign=Gtk.Align.START, halign=Gtk.Align.END, css_classes=["slot-note"]))
        button.set_child(view)
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{slot}: {tile.name if tile else 'empty'}"])
        button.connect("clicked", lambda _: self._pressed(slot))
        button.set_has_tooltip(True)
        button.connect("query-tooltip", lambda *args: self._show_tip(slot, args[-1]))
        return button

    def _show_tip(self, slot, tooltip):
        content = self._tip(slot)
        if content is None:
            tooltip.set_text(slot)
        else:
            tooltip.set_custom(content)
        return True
