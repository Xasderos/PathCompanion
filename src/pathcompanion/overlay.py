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
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer

from pathcompanion import equipment
from pathcompanion.clipboard import KeyPressGate, read_once
from pathcompanion.db import open_database
from pathcompanion.item import parse_item
from pathcompanion.itemview import item_view, message_view, price_view, trade_button
from pathcompanion.market import Market
from pathcompanion.net import Client
from pathcompanion.settings import load_settings
from pathcompanion.sync import refresh
from pathcompanion.theme import Theme
from pathcompanion.trade import prepare
from pathcompanion.tray import show_tray_icon


class Companion(Adw.Application):
    def __init__(self, read=read_once, application_id="io.github.pathcompanion", open_db=open_database, market=None):
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._read = read
        self._open_db = open_db
        self.market = market or Market(open_db, Client())
        self._gates = {"inspect": KeyPressGate(), "equip": KeyPressGate()}
        self._window = None
        self._main = None
        self._timer = 0
        self._shown = None  # texto del objeto visible en el panel
        self._hide_after = None  # segundos, o None si el panel no se oculta solo

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # residente, para que cada consulta sea inmediata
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
        entries = prepare(item, settings)
        view = item_view(item, equipped, warning, entries, price_view(self.market, item, self._fit_window),
                         trade_button(self.market, item, entries, settings) if entries and item.rarity != "Currency" else None,
                         self._panel_buttons(item, raw, entries, bool(character)))
        self.show(view, interactive=True)
        self._shown = raw

    def _fit_window(self):
        # GTK no agranda sola una ventana ya visible cuando crece su contenido.
        if self._window:
            self._window.set_default_size(-1, -1)

    def _panel_buttons(self, item, raw, entries, can_equip):
        buttons = Adw.WrapBox(child_spacing=8, line_spacing=8, margin_top=6)

        def add(text, action):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _: action())
            buttons.append(button)

        for slot in equipment.possible_slots(item.item_class) if can_equip else ():
            add(f"Guardar en {slot}", lambda slot=slot: self.show(message_view(self.equip(item, raw, slot))))
        add("Abrir en la ventana", lambda: self._open_in_window(raw, entries))
        return buttons

    def _open_in_window(self, raw, entries):
        self.hide()
        self.activate()
        self._main.show_item(raw, entries)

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
