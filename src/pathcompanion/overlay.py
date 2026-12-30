"""Panel independiente dibujado por el compositor; no toca la ventana del juego."""
import ctypes
import hashlib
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

from pathcompanion import equipment, pictures
from pathcompanion.builds import BuildError
from pathcompanion.clipboard import CopyWatcher, KeyPressGate, read_once
from pathcompanion.crafting import Crafting
from pathcompanion.craftview import guide_view
from pathcompanion.db import IS_WORKTREE, ROOT, open_database
from pathcompanion.filterupdate import FilterUpdates
from pathcompanion.goal import Plans, price_recipe
from pathcompanion.item import parse_item
from pathcompanion.itemview import comparison_view, item_view, message_view, price_view, sample_search, trade_button
from pathcompanion.market import Market
from pathcompanion.net import Client
from pathcompanion.planpanel import PlanPanel
from pathcompanion.release import release
from pathcompanion.settings import load_settings
from pathcompanion.sync import BuildWatcher, linked_version, refresh
from pathcompanion.theme import Theme
from pathcompanion.trade import Search, can_search, prepare
from pathcompanion.tray import show_tray_icon
from pathcompanion.verdict import displaced
from pathcompanion.window import TABS, MainWindow

APPLICATION_ID = "io.github.pathcompanion"
if IS_WORKTREE:  # con el mismo nombre, las órdenes llegarían a la app abierta por el usuario
    APPLICATION_ID += ".dev" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]


class Companion(Adw.Application):
    def __init__(self, read=read_once, application_id=APPLICATION_ID, open_db=open_database, market=None):
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self._read = read
        self._open_db = open_db
        client = Client()
        self.market = market or Market(open_db, client)
        self.pictures = pictures.Pictures(open_db, self.market, client) if not market else None
        pictures.use(self.pictures)
        self.plans = Plans(open_db)
        self.crafting = Crafting(open_db, self.plans, self.market)
        self.filter_updates = FilterUpdates(open_db, client, lambda: self.plans.filter_state()[0] == "own", self._filter_updated)
        self._gates = {command: KeyPressGate() for command in ("inspect", "equip", "plan")}
        self._watcher = CopyWatcher(self.copied)
        self._build_watcher = BuildWatcher(self.build_saved)
        self._last_copy = "", 0  # (texto, hora) del último objeto copiado en el juego
        self._window = None
        self._plan = None  # (ventana, panel) del plan, independiente del panel de un objeto
        self._main = None
        self._timer = 0
        self._bridge = None  # ver _free_mouse
        self._bridge_timer = 0
        self._shown = None  # (orden, argumentos, texto del objeto) que ha abierto lo que está a la vista
        self._is_panel = False  # si lo que está a la vista es el panel de un objeto y no un aviso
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
            show_tray_icon(connection, self.activate, self._tray_entries())
        self.watch_copies()
        self.watch_build()
        self.filter_updates.check()

    def do_shutdown(self):
        self._watcher.stop()
        self._build_watcher.stop()
        Adw.Application.do_shutdown(self)

    def watch_copies(self):
        """Escucha o no las copias hechas en el juego, según los ajustes. Devuelve si se ha podido."""
        if self._settings()["copy_inspects"]:
            return self._watcher.start()
        self._watcher.stop()
        return True

    def watch_build(self):
        """Vigila la build enlazada del personaje activo, o ninguna, según los ajustes."""
        db = self._open_db()
        try:
            character = equipment.active_character(db) if load_settings(db)["watch_build"] else None
            linked = linked_version(db, character) if character else None
        finally:
            db.close()
        self._build_watcher.watch(linked[0] if linked else None)

    def build_saved(self):
        """El usuario ha guardado en Path of Building la build enlazada."""
        db = self._open_db()
        try:
            character = equipment.active_character(db)
            # No se mira si ha cambiado: puede haberlo recogido ya la ventana o una consulta, y con lo mismo no se rehace nada.
            if not character or refresh(db, character):
                return  # no se puede leer: se reintenta con el siguiente cambio o consulta
        finally:
            db.close()
        if main := self._shown_main():
            main.reload()
            main.reload_plan()
        try:
            self.plans.load()  # queda hecho antes de que el usuario vuelva al juego
        except BuildError:
            return  # sin objetivo no hay plan que poner al día
        self._update_plan()

    def _tray_entries(self):
        tabs = [(text, lambda name=name: self._open_tab(name)) for name, (text, _icon) in TABS.items()]
        return [*tabs, None, ("Quit", self.quit)]

    def _open_tab(self, name):
        self.activate()
        self._main.show_tab(name)

    def reload_theme(self):
        db = self._open_db()
        try:
            settings = load_settings(db)
            self._theme.apply(bool(settings["system_theme"]), bool(settings["animations"]))
        finally:
            db.close()

    def do_command_line(self, command_line):
        command, *rest = command_line.get_arguments()[1:]
        if command == "open":
            self.activate()
        elif command == "start":
            pass  # basta con estar en marcha
        elif command == "quit":
            self.quit()
        elif command == "hide":
            self.hide() if self._window else self.hide_plan()
        elif self._gates[command].accept(time.monotonic()):
            if command == "plan":  # no lee el portapapeles
                self.toggle_plan()
                return 0
            # Con la guía de fabricación a la vista, el atajo lee el objeto otra vez; si no ha cambiado, cierra el panel.
            toggle = self._settings()["toggle"]
            if command == "inspect" and self._is_panel and toggle == 1 and not self.crafting.active:  # cerrar no lee el portapapeles
                self.hide()
                return 0
            item, raw = self._read_item()
            # Tras un aviso puede haberse copiado otro objeto: solo se cierra si no ha cambiado nada.
            source = command, rest, raw if item else ""
            if toggle and self._shown == source:
                self.hide()
                return 0
            if not item:
                # El texto que no es un objeto se descarta sin mostrarlo ni guardarlo.
                self.show(message_view("No item copied. Hover over one in game and press Ctrl+C."))
            elif command == "inspect":
                self.inspect(item, raw)
            else:
                self.show(message_view(self.equip(item, raw, *rest)))
            self._shown = source
        return 0

    def copied(self, raw):
        """El usuario ha pulsado Ctrl+C en el juego, con el ajuste «copy_inspects»."""
        item, now = parse_item(raw), time.monotonic()
        if not item:
            return  # el texto que no es un objeto se descarta
        (before, when), self._last_copy = self._last_copy, (raw, now)
        if raw == before and now - when < KeyPressGate.QUIET_SECONDS:
            return  # la misma pulsación puede avisar dos veces
        source = "inspect", [], raw
        if self._shown == source and self._settings()["toggle"]:
            self.hide()
            return
        self.inspect(item, raw)
        self._shown = source

    def do_activate(self):
        if not self._main:
            # Al cerrarla se oculta y se reutiliza: GTK no libera una ventana destruida cuyos controles la mencionan.
            # La aplicación sigue residente para el overlay; se cierra del todo desde el menú.
            self._main = MainWindow(self, self._open_db)
            self._main.set_hide_on_close(True)
        elif not self._main.get_visible():
            self._main.reopen()
        self._main.present()

    def _shown_main(self):
        """La ventana, si está abierta. Oculta no se pone al día: ya lo hace al volver a abrirse."""
        return self._main if self._main and self._main.get_visible() else None

    def _read_item(self):
        raw = self._read()
        return parse_item(raw), raw

    def inspect(self, item, raw):
        db = self._open_db()
        try:
            settings = load_settings(db)
            character = equipment.active_character(db)
            warning = refresh(db, character) if character else ""
            equipped = equipment.load_equipment(db, character) if character else None
        finally:
            db.close()
        search = Search(item, prepare(item, settings))

        def save(slot):
            self.show(message_view(self.equip(item, raw, slot)))
            self._shown = "inspect", [], raw  # el mismo atajo cierra también este aviso

        first = 3 if self.resumes(item, settings) else settings["compare_first"]
        view = item_view(item, warning, search, price_view(self.market, item, self._fit_window),
                         trade_button(self.market, search, settings) if can_search(item, search.entries) else None,
                         comparison_view(item, equipped, (lambda: self.judge(item)) if settings["judge"] else None, lambda: self.plans.wear_checks(item), save,
                                         first, self._fit_window, self.keeper(item, raw) if settings["kept_items"] else None,
                                         lambda: self.plans.weapon_placements(item), self.guide(item, settings, True)))
        self.show(view, lambda: self._open_in_window(raw, search))
        if first == 3 and self.crafting.available(item, settings):
            self._keep_guide()  # al enseñarlo se había reiniciado

    def _fit_window(self):
        # GTK no agranda sola una ventana ya visible cuando crece su contenido.
        if self._window:
            self._window.set_default_size(-1, -1)

    def _settings(self):
        db = self._open_db()
        try:
            return load_settings(db)
        finally:
            db.close()

    # Plan

    def judge(self, item):
        """[Verdict] del objeto para la build objetivo, o el motivo si no se puede."""
        try:
            return self.plans.load().judge(item)
        except BuildError as error:
            return str(error)

    def resumes(self, item, settings):
        """Si el objeto continúa una pieza que se está fabricando: su guía se enseña sin tener que pedirla."""
        return self.crafting.available(item, settings) and self.crafting.resume(item)

    def guide(self, item, settings, panel=False):
        """Lo que necesita itemview.comparison_view para enseñar la guía de fabricación, o None si no se ofrece."""
        def opened(resized):
            if panel:
                self._keep_guide()
            return guide_view(self.crafting, item, resized)

        return opened if self.crafting.available(item, settings) else None

    def _keep_guide(self):
        """El panel queda hasta que se cierre, porque se consulta mientras se fabrica, y su atajo vuelve a leer el objeto."""
        self.crafting.active, self._hide_after = True, None
        self._stop_timer()

    def keeper(self, item, raw):
        """Lo que necesita itemview.verdict_view para guardar un objeto en el plan."""
        return lambda: self.plans.load().place(item, raw), lambda kept: self._keep(item, raw, kept)

    def _keep(self, item, raw, kept):
        self.plans.keep(item, raw, kept)
        if main := self._shown_main():
            main.reload_plan()
        GLib.timeout_add(60, self._update_plan)

    def toggle_plan(self):
        if self._plan:
            self.hide_plan()
            return
        settings = self._settings()
        panel = PlanPanel(self.plans.load, self._check_step, self._postpone_step, self._dismiss_news, lambda recipe, done: price_recipe(self.market, recipe, done),
                          lambda item, state: sample_search(self.market, item, self._settings(), state, self._fit_plan), self._fit_plan)
        view = self._with_controls(panel, settings["margin"], self._open_plan, self.hide_plan)
        window = self._layer_window(view, settings["plan_horizontal"], settings["plan_vertical"], settings["margin"])
        self._plan = window, panel
        self._free_mouse(window, settings["free_mouse"])
        window.present()
        # Rehacer el plan puede tardar un par de segundos: el panel ya está a la vista.
        GLib.timeout_add(60, self._update_plan)

    def refresh_plan(self):
        """Pone al día el panel del plan, si está a la vista."""
        if self._plan:
            self._plan[1].reload()
        return GLib.SOURCE_REMOVE

    def follow_plan(self, build="", character=None):
        """Pone al día el .build del plan tras algo que ha hecho el usuario."""
        if (problem := self.plans.follow(build, character)) and (main := self._shown_main()):
            main.toast(problem)
        self.filter_updates.check()
        return GLib.SOURCE_REMOVE

    def _filter_updated(self, version):
        problem = self.plans.follow_filter(True)
        if main := self._shown_main():
            main.filter_updated(problem or f"Item filter updated to NeverSink's {version}. Reload it in the game's options")

    def _update_plan(self):
        self.refresh_plan()
        return self.follow_plan()

    def hide_plan(self):
        self._release_mouse()
        if self._plan:
            (window, _), self._plan = self._plan, None
            release(window)

    def _fit_plan(self):
        if self._plan:
            self._plan[0].set_default_size(-1, -1)

    def _dismiss_news(self, build):
        self.plans.dismiss(build)
        if main := self._shown_main():
            main.reload_plan()

    def _check_step(self, build, keys, done):
        self.plans.check(build, keys, done)
        self.follow_plan(build)
        if main := self._shown_main():
            main.reload_plan()

    def _postpone_step(self, build, keys, postponed):
        self.plans.postpone(build, keys, postponed)
        self.follow_plan(build)
        if main := self._shown_main():
            main.reload_plan()

    def _open_plan(self):
        self.hide_plan()
        self.activate()
        self._main.show_goal()

    # Panel de un objeto

    def _open_in_window(self, raw, search):
        self.hide()
        self.activate()
        self._main.show_item(raw, search)

    def equip(self, item, raw, slot=None):
        options = equipment.possible_slots(item.item_class)
        if not options:
            return "That kind of item is not compared, so it is not saved."
        if slot and slot not in options:
            return f"{item.name} cannot go in {slot}."
        db = self._open_db()
        try:
            character = equipment.active_character(db)
            if not character:
                return "Add your character in the PathCompanion window first."
            # Antes de guardar, para que un cambio pendiente de PoB no pise esta pieza después.
            refresh(db, character)
            slot = slot or equipment.slot_to_replace(item, equipment.load_equipment(db, character))
            if not slot:
                return f"It can go in {' or '.join(options)}. Inspect it and press “Compare with equipped” to choose the slot."
            lines = self.plans.wear_checks(item).get(slot, [])  # antes de guardar: después ya sería su equipo
            before = self.plans.gear_steps()
            me = equipment.load_character(db, character)[1]
            emptied = displaced(item, slot, me)
            equipment.equip(db, character, slot, raw, emptied)
        finally:
            db.close()
        self.plans.keep(item, raw, False)  # ya no está por poner
        if main := self._shown_main():
            main.reload()
            main.reload_plan()
        GLib.idle_add(self._update_plan)
        warnings = [f"{text}. {detail}." for text, detail, kind in lines if kind == "worse"]
        if emptied:
            warnings.insert(0, f"{me.equipment[emptied].name} taken off: you cannot hold both.")
        return "\n".join([f"{item.name} saved as equipped in {slot}.", *self.plans.advances(before, slot), *warnings])

    def show(self, content, open_window=None):
        """Con open_window es el panel de un objeto y acepta clics; los avisos los dejan pasar. Ninguno recibe el teclado."""
        interactive = open_window is not None
        self.hide()
        settings = self._settings()
        # Los avisos no tienen botón de cerrar, así que se ocultan siempre.
        self._hide_after = settings["hide_after"] if settings["auto_hide"] or not interactive else None
        if interactive:
            content = self._with_controls(content, settings["margin"], open_window, self.hide)
        window = self._layer_window(content, settings["horizontal"], settings["vertical"], settings["margin"])
        if interactive:
            self._keep_while_used(window)
            self._free_mouse(window, settings["free_mouse"])
        else:
            window.connect("map", self._let_clicks_through)
        self._window, self._is_panel = window, interactive
        window.present()
        self._start_timer()

    def _layer_window(self, content, horizontal, vertical, margin):
        """Superficie propia por encima del juego, que nunca recibe el teclado."""
        window = Gtk.Window(application=self, child=content, decorated=False, css_classes=["companion"])
        Layer.init_for_window(window)
        Layer.set_namespace(window, "pathcompanion")
        Layer.set_layer(window, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(window, Layer.KeyboardMode.NONE)
        for edges, position in (((Layer.Edge.LEFT, None, Layer.Edge.RIGHT), horizontal),
                                ((Layer.Edge.TOP, None, Layer.Edge.BOTTOM), vertical)):
            if (edge := edges[position]) is not None:  # sin anclar, el compositor lo centra
                Layer.set_anchor(window, edge, True)
                Layer.set_margin(window, edge, margin)
        return window

    def _with_controls(self, content, margin, open_window, close):
        heights = [m.get_geometry().height for m in Gdk.Display.get_default().get_monitors()]
        scroll = Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                    propagate_natural_height=True, max_content_height=max(200, min(heights, default=720) - 2 * max(margin, 48)))
        view = Gtk.Overlay(child=scroll)
        for icon, text, side, action in (("window-new-symbolic", "Open in the window", Gtk.Align.START, open_window),
                                         ("window-close-symbolic", "Close", Gtk.Align.END, close)):
            button = Gtk.Button(icon_name=icon, tooltip_text=text, css_classes=["flat", "circular", "corner"], halign=side,
                                valign=Gtk.Align.START, margin_top=5, margin_start=5, margin_end=5)
            button.connect("clicked", lambda _, action=action: action())
            view.add_overlay(button)
        return view

    def _free_mouse(self, panel, seconds):
        """Deja que el ratón llegue al panel aunque el juego lo retenga.

        Si el juego confina el cursor, el compositor no lo deja pasar a otra superficie y el borde del panel hace de barrera.
        El confinamiento se suspende cuando el cursor está sobre otra superficie: se pone una transparente a pantalla completa,
        que se quita al entrar en el panel, al hacer clic fuera de él o al pasar el tiempo."""
        self._release_mouse()
        if not seconds:
            return
        bridge = Gtk.Window(application=self, decorated=False, css_classes=["companion"])
        Layer.init_for_window(bridge)
        Layer.set_namespace(bridge, "pathcompanion-mouse")
        Layer.set_layer(bridge, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(bridge, Layer.KeyboardMode.NONE)
        Layer.set_exclusive_zone(bridge, -1)  # cubre también las barras del escritorio
        for edge in (Layer.Edge.LEFT, Layer.Edge.RIGHT, Layer.Edge.TOP, Layer.Edge.BOTTOM):
            Layer.set_anchor(bridge, edge, True)
        # GTK no dibuja una ventana del todo transparente y, sin dibujo, para el compositor no existe ni recibe el ratón.
        veil = Gtk.DrawingArea()
        veil.set_draw_func(self._draw_veil)
        bridge.set_child(veil)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", lambda *_: self._release_mouse())
        bridge.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self._release_mouse())
        panel.add_controller(motion)
        self._bridge = bridge
        self._bridge_timer = GLib.timeout_add_seconds(seconds, self._bridge_expired)
        bridge.present()  # antes que el panel, para quedar debajo

    @staticmethod
    def _draw_veil(_area, context, _width, _height):
        context.set_source_rgba(0, 0, 0, 1 / 255)  # el mínimo que cuenta como dibujo: no se aprecia
        context.paint()

    def _bridge_expired(self):
        self._bridge_timer = 0
        self._release_mouse()
        return GLib.SOURCE_REMOVE

    def _release_mouse(self):
        if self._bridge_timer:
            GLib.source_remove(self._bridge_timer)
            self._bridge_timer = 0
        if self._bridge:
            bridge, self._bridge = self._bridge, None
            bridge.destroy()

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
        self._release_mouse()
        self._shown, self._is_panel, self.crafting.active = None, False, False
        if self._window:
            window, self._window = self._window, None
            release(window)
