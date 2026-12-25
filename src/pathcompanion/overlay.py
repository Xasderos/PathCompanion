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
from pathcompanion.item import parse_item, plain_line
from pathcompanion.keyring import load_key
from pathcompanion.market import Market, Quote, exalts
from pathcompanion.net import Client
from pathcompanion.price import is_explicit, ranked, search_filters
from pathcompanion.search import search
from pathcompanion.settings import load_settings
from pathcompanion.sync import refresh
from pathcompanion.theme import Theme
from pathcompanion.tray import show_tray_icon

RARITY_CLASSES = {"Normal", "Magic", "Rare", "Unique"}
KINDS = {"implicit": "Implícito", "rune": "Runa", "enchant": "Encantamiento"}
FLAGS = {"Corrupted": "Corrupto", "Mirrored": "Reflejado", "Unidentified": "Sin identificar",
         "Fractured Item": "Fracturado", "Sanctified": "Santificado"}
CSS = """
window.companion { background: transparent; }
.panel { background: var(--window-bg-color); color: var(--window-fg-color); border: 1px solid alpha(currentColor, 0.2); border-radius: 6px; padding: 14px 16px; font-size: 14px; }
.name { font-size: 17px; font-weight: 600; }
.dim { color: alpha(var(--window-fg-color), 0.7); font-size: 12px; }
.better { color: var(--success-color); } .worse { color: var(--error-color); }
.keycap { border: 1px solid alpha(currentColor, 0.25); border-radius: 6px; padding: 3px 8px; font-size: 13px; }
.paste { border: 1px solid alpha(currentColor, 0.25); }
.close { color: var(--window-fg-color); }
.price { font-size: 17px; font-weight: 600; }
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
    elif "Unique" in modifier.kind:
        text = "Único"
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


def search_controls(modifiers, settings, chosen=None):
    """(casillas, etiqueta): una casilla por modificador y los filtros de los marcados."""
    chosen = chosen or [is_explicit(m) or bool(settings["check_others"]) for m in modifiers]
    checks = [Gtk.CheckButton(active=active, valign=Gtk.Align.CENTER) for active in chosen]
    filters = label("")

    def update(*_):
        marked = [m for m, c in zip(modifiers, checks) if c.get_active()]
        lines = [text if minimum is None else f"{text}   (mín. {minimum:g})"
                 for text, minimum in search_filters(marked, settings["min_percent"])]
        filters.set_label("\n".join(lines) or "No has marcado ningún modificador.")

    for check, modifier in zip(checks, modifiers):
        check.update_property([Gtk.AccessibleProperty.LABEL], ["\n".join(modifier.lines) or modifier.name])
        check.connect("toggled", update)
    update()
    return checks, filters


def found_text(found):
    """Qué ha tenido que relajar la búsqueda, para poder juzgar el precio."""
    count = len(found.matches)
    lines = [f"{count} {'objeto' if count == 1 else 'objetos'} con {len(found.used)} de {len(found.used) + len(found.dropped)} "
             f"modificadores marcados, desde el {found.percent}% de tu valor."]
    if found.dropped:
        lines.append("Sin tener en cuenta: " + "; ".join(plain_line(line) for m in found.dropped for line in m.lines or [m.name]))
    return lines


def price_view(market, item, raw, settings, modifiers, checks, resized=lambda: None):
    """Caja que se rellena cuando llega el precio y sigue a las casillas, o None si este objeto no se consulta."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.append(row(label("Precio"), label("Buscando…", "dim")))
    received = []

    def draw(*_):
        if not received:
            return
        result = received[-1]
        while child := box.get_first_child():
            box.remove(child)
        if isinstance(result, Quote):
            draw_quote(result)
        else:
            box.append(label(result, "dim"))
        resized()

    def draw_quote(quote):
        marked = [m for m, c in zip(modifiers, checks) if c.get_active()]
        found = search(marked, quote.comparables, settings["min_percent"], settings["min_results"], bool(settings["adapt"]))
        listed = found.matches if found else quote.comparables
        if found:
            box.append(row(label("Según lo marcado"), label(f"≈ {exalts(found.price, quote.per_divine)}", "price")))
            if len(listed) > 1:
                box.append(label(f"Entre {exalts(listed[0].price, quote.per_divine)} y {exalts(listed[-1].price, quote.per_divine)}", "dim"))
            for line in found_text(found):
                box.append(label(line, "dim"))
        if quote.price:
            box.append(row(label("Objeto completo" if found else "Precio"), label(quote.price, "number" if found else "price")))
        for detail in quote.details:
            box.append(label(detail, "dim"))
        if quote.comparables and not found:
            box.append(label("Ningún objeto con precio se parece bastante en lo marcado. Los más cercanos:" if marked
                             else "Marca algún modificador para buscar por él. Los más cercanos:", "dim"))
        elif found:
            box.append(label("Con lo marcado", "dim"))
        for other in listed[:5]:
            box.append(row(label(other.name + (" (visto por ti)" if other.seen else ""), width=30),
                           label(exalts(other.price, quote.per_divine), "number")))

    def arrived(result):
        received.append(result)
        draw()

    for check in checks:
        check.connect("toggled", draw)
    return box if market.price(item, raw, arrived) else None


def item_view(item, equipped=None, warning="", modifiers=True, search=None, price=None):
    """Con search (modificadores ordenados, casillas, filtros), incluye los controles de búsqueda."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["panel"])
    rarity = [item.rarity] if item.rarity in RARITY_CLASSES else []
    box.append(label(item.name, "name", *rarity))
    facts = [item.base, f"Nivel de objeto {item.level}" if item.level else "", *(FLAGS[f] for f in item.flags)]
    box.append(label(" · ".join(filter(None, facts)), "dim"))

    if warning:
        box.append(label(warning, "worse"))

    if price:
        box.append(price)
        box.append(Gtk.Separator())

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
    shown, checks, filters = search or (item.modifiers, [], None)
    for index, modifier in enumerate(shown):
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texts.append(row(label("\n".join(modifier.lines) or modifier.name), label(modifier_detail(modifier), "number")))
        if kind := describe_kind(modifier):
            texts.append(label(kind, "dim"))
        if search:
            texts.set_hexpand(True)
            line = Gtk.Box(spacing=10)
            line.append(checks[index])
            line.append(texts)
            box.append(line)
        else:
            box.append(texts)
    if search and shown:
        box.append(Gtk.Separator())
        box.append(label("Para buscar en la web de trade", "dim"))
        box.append(filters)
    return box


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    box.append(label(text))
    return box


class Companion(Adw.Application):
    def __init__(self, read=read_once, application_id="io.github.pathcompanion", open_db=open_database, market=None):
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._read = read
        self._open_db = open_db
        self.market = market or Market(open_db, Client(), load_key)
        self._gates = {"inspect": KeyPressGate(), "equip": KeyPressGate()}
        self._window = None
        self._main = None
        self._timer = 0
        self._shown = None  # texto del objeto visible en el panel
        self._hide_after = None  # segundos, o None si el panel no se oculta solo

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # residente, para que cada consulta sea inmediata
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._theme = Theme(Gdk.Display.get_default())
        self.reload_theme()
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        if connection := self.get_dbus_connection():
            show_tray_icon(connection, self.activate)

    def reload_theme(self):
        db = self._open_db()
        try:
            self._theme.apply(bool(load_settings(db)["system_theme"]))
        finally:
            db.close()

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
                self.inspect(item, raw)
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

    def inspect(self, item, raw):
        db = self._open_db()
        try:
            settings = load_settings(db)
            if settings["toggle"] and self._shown == raw:
                self.hide()
                return
            character = equipment.active_character(db)
            warning = refresh(db, character) if character else ""
            equipped = equipment.load_equipment(db, character) if character else {}
        finally:
            db.close()
        modifiers = ranked(item)
        checks, filters = search_controls(modifiers, settings)
        view = item_view(item, equipped, warning, modifiers=item.rarity != "Currency", search=(modifiers, checks, filters),
                         price=price_view(self.market, item, raw, settings, modifiers, checks, self._fit_window))
        view.append(self._panel_buttons(item, raw, checks, bool(character)))
        self.show(view, interactive=True)
        self._shown = raw

    def _fit_window(self):
        # GTK no agranda sola una ventana ya visible cuando crece su contenido.
        if self._window:
            self._window.set_default_size(-1, -1)

    def _panel_buttons(self, item, raw, checks, can_equip):
        buttons = Adw.WrapBox(child_spacing=8, line_spacing=8, margin_top=6)

        def add(text, action):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _: action())
            buttons.append(button)

        for slot in equipment.possible_slots(item.item_class) if can_equip else ():
            add(f"Guardar en {slot}", lambda slot=slot: self.show(message_view(self.equip(item, raw, slot))))
        add("Abrir en la ventana", lambda: self._open_in_window(raw, [c.get_active() for c in checks]))
        return buttons

    def _open_in_window(self, raw, chosen):
        self.hide()
        self.activate()
        self._main.show_item(raw, chosen)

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
                return f"Puede ir en {' o '.join(options)}. Inspecciónalo y elige el hueco en el panel."
            equipment.equip(db, character, slot, raw)
        finally:
            db.close()
        if self._main:
            self._main.reload()
        return f"{item.name} guardado como equipado en {slot}."

    def show(self, content, interactive=False):
        """El panel interactivo acepta clics; los avisos los dejan pasar. Ninguno recibe el teclado."""
        self.hide()
        db = self._open_db()
        try:
            settings = load_settings(db)
        finally:
            db.close()
        # Los avisos no tienen botón de cerrar, así que se ocultan siempre.
        self._hide_after = settings["hide_after"] if settings["auto_hide"] or not interactive else None
        if interactive:
            content = self._with_close_button(content, settings["margin"])
        window = Gtk.Window(application=self, child=content, decorated=False, css_classes=["companion"])
        Layer.init_for_window(window)
        Layer.set_namespace(window, "pathcompanion")
        Layer.set_layer(window, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(window, Layer.KeyboardMode.NONE)
        for edges, position in (((Layer.Edge.LEFT, None, Layer.Edge.RIGHT), settings["horizontal"]),
                                ((Layer.Edge.TOP, None, Layer.Edge.BOTTOM), settings["vertical"])):
            if (edge := edges[position]) is not None:  # sin anclar, el compositor lo centra
                Layer.set_anchor(window, edge, True)
                Layer.set_margin(window, edge, settings["margin"])
        if interactive:
            self._keep_while_used(window)
        else:
            window.connect("map", self._let_clicks_through)
        self._window = window
        window.present()
        self._start_timer()

    def _with_close_button(self, content, margin):
        heights = [m.get_geometry().height for m in Gdk.Display.get_default().get_monitors()]
        scroll = Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                    propagate_natural_height=True, max_content_height=max(200, min(heights, default=720) - 2 * max(margin, 48)))
        content.get_first_child().set_margin_end(36)  # deja sitio al botón
        close = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Cerrar", css_classes=["flat", "circular", "close"],
                           halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=8, margin_end=8)
        close.connect("clicked", lambda _: self.hide())
        view = Gtk.Overlay(child=scroll)
        view.add_overlay(close)
        return view

    def _keep_while_used(self, window):
        """No se oculta con el ratón encima; tras un clic, se queda hasta que se cierre."""
        pinned = []
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self._stop_timer())
        motion.connect("leave", lambda *_: pinned or self._start_timer())
        window.add_controller(motion)
        click = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)

        def pressed(*_):
            pinned.append(True)
            self._stop_timer()

        click.connect("pressed", pressed)
        window.add_controller(click)

    def _start_timer(self):
        self._stop_timer()
        if self._window and self._hide_after:
            self._timer = GLib.timeout_add_seconds(self._hide_after, self._expire)

    def _stop_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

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
        self._stop_timer()
        self._shown = None
        if self._window:
            window, self._window = self._window, None
            window.destroy()
