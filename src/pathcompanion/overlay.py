"""Panel independiente dibujado por el compositor; no toca la ventana del juego."""
import ctypes
import time

# Debe cargarse antes que GTK: https://github.com/wmww/gtk4-layer-shell/blob/main/linking.md
ctypes.CDLL("libgtk4-layer-shell.so.0")

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer, Pango

from pathcompanion import equipment
from pathcompanion.clipboard import KeyPressGate, read_once
from pathcompanion.db import open_database
from pathcompanion.item import parse_item
from pathcompanion.sync import refresh
from pathcompanion.tray import show_tray_icon

HIDE_AFTER_SECONDS = 15
RARITY_CLASSES = {"Normal", "Magic", "Rare", "Unique"}
KINDS = {"implicit": "Implícito", "rune": "Runa", "enchant": "Encantamiento"}
FLAGS = {"Corrupted": "Corrupto", "Mirrored": "Reflejado", "Unidentified": "Sin identificar",
         "Fractured Item": "Fracturado", "Sanctified": "Santificado"}
CSS = """
window.companion { background: transparent; }
.panel { background: #14161a; color: #d8dade; border: 1px solid #3a3f47; border-radius: 6px; padding: 14px 16px; font-size: 14px; }
.name { font-size: 17px; font-weight: 600; }
.Magic { color: #8f9bff; } .Rare { color: #f2e27a; } .Unique { color: #d8803f; }
.dim { color: #9aa0aa; font-size: 12px; }
.better { color: #7fc98a; } .worse { color: #e58a80; }
.keycap { border: 1px solid alpha(currentColor, 0.25); border-radius: 6px; padding: 3px 8px; font-size: 13px; }
.paste { border: 1px solid alpha(currentColor, 0.25); }
.number { font-weight: 600; font-feature-settings: "tnum"; }
"""


def label(text, *classes, width=46):
    widget = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=width, css_classes=list(classes))
    widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return widget


def row(left, right):
    box = Gtk.Box(spacing=16)
    left.set_hexpand(True)
    box.append(left)
    right.set_valign(Gtk.Align.START)
    right.set_wrap(False)
    box.append(right)
    return box


def describe_kind(modifier):
    if "Prefix" in modifier.kind:
        text = "Prefijo"
    elif "Suffix" in modifier.kind:
        text = "Sufijo"
    elif "Implicit" in modifier.kind:
        text = "Implícito"
    else:
        text = KINDS.get(modifier.kind, modifier.kind)
    for word, translated in (("Fractured", "fracturado"), ("Crafted", "artesanal"), ("Desecrated", "profanado")):
        if word in modifier.kind:
            text += f" {translated}"
    return text


def comparison_rows(item, equipped):
    for slot in equipment.slots_to_compare(item, equipped):
        current = equipped[slot]
        yield Gtk.Separator()
        yield label(f"Frente a {current.name} ({slot})", "dim")
        for name, change in equipment.compare(item, current).items():
            if change is None:
                yield row(label(name), label("sin dato", "dim"))
                continue
            change = round(change)
            tone = ["better"] if change > 0 else ["worse"] if change < 0 else []
            unit = "%" if name.startswith("Res.") else ""
            yield row(label(name), label(f"{change:+d}{unit}" if change else "igual", "number", *tone))
        if current.approximate:
            yield label("Valores aproximados. Actualiza esa pieza copiándola en el juego.", "dim")


def modifier_detail(modifier):
    detail = [f"T{modifier.tier}"] if modifier.tier is not None else []
    if modifier.roll is not None:
        detail.append(f"{modifier.roll}%")
    return "  ".join(detail)


def item_view(item, equipped=None, warning="", modifiers=True):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["panel"])
    rarity = [item.rarity] if item.rarity in RARITY_CLASSES else []
    box.append(label(item.name, "name", *rarity))
    facts = [item.base, f"Nivel de objeto {item.level}" if item.level else "", *(FLAGS[f] for f in item.flags)]
    box.append(label(" · ".join(filter(None, facts)), "dim"))

    if warning:
        box.append(label(warning, "worse"))

    if item.dps:
        physical, other, total = item.dps
        box.append(row(label("DPS"), label(f"{total:.0f}", "number")))
        if physical and other:
            box.append(label(f"{physical:.0f} físico, {other:.0f} elemental o caos", "dim"))
    for name, value in item.totals.items():
        unit = "" if name == "Vida" else "%"
        box.append(row(label(f"{name} total"), label(f"{value:+g}{unit}", "number")))
    if item.open_affixes:
        prefixes, suffixes = item.open_affixes
        box.append(row(label("Huecos libres"), label(f"Prefijos {prefixes}, sufijos {suffixes}", "number")))

    for widget in comparison_rows(item, equipped or {}):
        box.append(widget)

    if not modifiers:
        return box
    if item.modifiers:
        box.append(Gtk.Separator())
    for modifier in item.modifiers:
        box.append(row(label("\n".join(modifier.lines) or modifier.name), label(modifier_detail(modifier), "number")))
        if kind := describe_kind(modifier):
            box.append(label(kind, "dim"))
    return box


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    box.append(label(text))
    return box


class Companion(Adw.Application):
    def __init__(self, read=read_once, application_id="io.github.pathcompanion", open_db=open_database):
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._read = read
        self._open_db = open_db
        self._gates = {"inspect": KeyPressGate(), "price": KeyPressGate(), "equip": KeyPressGate()}
        self._window = None
        self._main = None
        self._timer = 0

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # residente, para que cada consulta sea inmediata
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        if connection := self.get_dbus_connection():
            show_tray_icon(connection, self.activate)

    def do_command_line(self, command_line):
        command, *rest = command_line.get_arguments()[1:]
        if command == "open":
            self.activate()
        elif command == "quit":
            self.quit()
        elif command == "hide":
            self.hide()
        elif self._gates[command].accept(time.monotonic()):
            item, raw = self._read_item()
            if not item:
                # El texto que no es un objeto se descarta sin mostrarlo ni guardarlo.
                self.show(message_view("No hay ningún objeto copiado. Pon el cursor encima y pulsa Ctrl+C en el juego."))
            elif command == "inspect":
                self.inspect(item)
            elif command == "price":
                self.hide()
                self.activate()
                self._main.show_copied(raw)
            else:
                self.show(message_view(self.equip(item, raw, *rest)))
        return 0

    def do_activate(self):
        if not self._main:
            from pathcompanion.window import MainWindow
            self._main = MainWindow(self, self._open_db)
            self._main.connect("close-request", self._forget_main)
        self._main.present()

    def _forget_main(self, _window):
        # La aplicación sigue residente para el overlay; se cierra del todo desde el menú.
        self._main = None
        return False

    def _read_item(self):
        raw = self._read()
        return parse_item(raw), raw

    def inspect(self, item):
        db = self._open_db()
        try:
            character = equipment.active_character(db)
            warning = refresh(db, character) if character else ""
            equipped = equipment.load_equipment(db, character) if character else {}
        finally:
            db.close()
        self.show(item_view(item, equipped, warning))

    def equip(self, item, raw, slot=None):
        options = equipment.possible_slots(item.item_class)
        if not options:
            return "Ese tipo de objeto no se compara, así que no se guarda."
        if slot and slot not in options:
            return f"{item.name} no puede ir en {slot}."
        db = self._open_db()
        try:
            character = equipment.active_character(db)
            if not character:
                return "Primero añade tu personaje en la ventana de PathCompanion."
            # Antes de guardar, para que un cambio pendiente de PoB no pise esta pieza después.
            refresh(db, character)
            slot = slot or equipment.slot_to_replace(item, equipment.load_equipment(db, character))
            if not slot:
                return f"Puede ir en {' o '.join(options)}. Elige el hueco con: pathcompanion equip \"{options[1]}\""
            equipment.equip(db, character, slot, raw)
        finally:
            db.close()
        if self._main:
            self._main.reload()
        return f"{item.name} guardado como equipado en {slot}."

    def show(self, content):
        self.hide()
        window = Gtk.Window(application=self, child=content, decorated=False, css_classes=["companion"])
        Layer.init_for_window(window)
        Layer.set_namespace(window, "pathcompanion")
        Layer.set_layer(window, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(window, Layer.KeyboardMode.NONE)
        Layer.set_anchor(window, Layer.Edge.LEFT, True)
        Layer.set_margin(window, Layer.Edge.LEFT, 24)
        window.connect("map", self._let_clicks_through)
        self._window = window
        window.present()
        self._timer = GLib.timeout_add_seconds(HIDE_AFTER_SECONDS, self._expire)

    @staticmethod
    def _let_clicks_through(window):
        surface = window.get_surface()
        surface.set_input_region(cairo.Region())
        surface.connect("layout", lambda s, *_: s.set_input_region(cairo.Region()))

    def _expire(self):
        self._timer = 0
        self.hide()
        return GLib.SOURCE_REMOVE

    def hide(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._window:
            self._window.destroy()
            self._window = None
