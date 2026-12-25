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
from gi.repository import Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer, Pango

from pathcompanion.clipboard import KeyPressGate, read_once
from pathcompanion.item import parse_item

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


def item_view(item):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["panel"])
    rarity = [item.rarity] if item.rarity in RARITY_CLASSES else []
    box.append(label(item.name, "name", *rarity))
    facts = [item.base, f"Nivel de objeto {item.level}" if item.level else "", *(FLAGS[f] for f in item.flags)]
    box.append(label(" · ".join(filter(None, facts)), "dim"))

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

    if item.modifiers:
        box.append(Gtk.Separator())
    for modifier in item.modifiers:
        detail = []
        if modifier.tier is not None:
            detail.append(f"T{modifier.tier}")
        if modifier.roll is not None:
            detail.append(f"{modifier.roll}%")
        box.append(row(label("\n".join(modifier.lines) or modifier.name), label("  ".join(detail), "number")))
        if kind := describe_kind(modifier):
            box.append(label(kind, "dim"))
    return box


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    box.append(label(text))
    return box


class Companion(Gtk.Application):
    def __init__(self, read=read_once, application_id="io.github.pathcompanion"):
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._read = read
        self._gate = KeyPressGate()
        self._window = None
        self._timer = 0

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()  # residente, para que cada consulta sea inmediata
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_command_line(self, command_line):
        command = command_line.get_arguments()[1]
        if command == "quit":
            self.quit()
        elif command == "hide":
            self.hide()
        elif command == "inspect" and self._gate.accept(time.monotonic()):
            self.inspect()
        return 0

    def do_activate(self):
        pass

    def inspect(self):
        item = parse_item(self._read())
        # El texto que no es un objeto se descarta sin mostrarlo ni guardarlo.
        self.show(item_view(item) if item else
                  message_view("No hay ningún objeto copiado. Pon el cursor encima y pulsa Ctrl+C en el juego."))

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
