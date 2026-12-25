"""Colores de la aplicación y del panel: los del sistema, seguidos en directo, o los propios."""
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

# Los colores de rareza deben leerse sobre fondo claro y oscuro.
RARITIES = {True: {"Magic": "#8f9bff", "Rare": "#f2e27a", "Unique": "#d8803f"},
            False: {"Magic": "#3b49c4", "Rare": "#7a6400", "Unique": "#a04c10"}}
OWN_COLORS = {
    "window_bg_color": "#14161a", "window_fg_color": "#d8dade", "view_bg_color": "#14161a", "view_fg_color": "#d8dade",
    "headerbar_bg_color": "#14161a", "headerbar_fg_color": "#d8dade", "headerbar_backdrop_color": "#14161a",
    "card_bg_color": "#1d2126", "card_fg_color": "#d8dade", "dialog_bg_color": "#14161a", "dialog_fg_color": "#d8dade",
    "popover_bg_color": "#1d2126", "popover_fg_color": "#d8dade", "accent_bg_color": "#3a6ea5", "accent_fg_color": "#ffffff",
    "accent_color": "#8fbcec", "destructive_bg_color": "#b3363c", "destructive_fg_color": "#ffffff",
    "error_bg_color": "#b3363c", "error_fg_color": "#ffffff",
}


class Theme:
    def __init__(self, display):
        self._system = True
        self._reload = 0
        self._colors = Gtk.CssProvider()
        self._rarities = Gtk.CssProvider()
        # Por encima de gtk.css, que GTK solo lee al arrancar.
        for provider in (self._colors, self._rarities):
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self._folder = Path(GLib.get_user_config_dir()) / "gtk-4.0"
        self._monitor = Gio.File.new_for_path(str(self._folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self._monitor.connect("changed", self._changed)
        self._style = Adw.StyleManager.get_default()
        self._style.connect("notify::dark", lambda *_: self._load_rarities())

    def apply(self, system):
        self._system = system
        self._style.set_color_scheme(Adw.ColorScheme.DEFAULT if system else Adw.ColorScheme.FORCE_DARK)
        file = self._folder / "gtk.css"
        if not system:
            self._colors.load_from_string("".join(f"@define-color {k} {v};\n" for k, v in OWN_COLORS.items()))
        elif file.is_file():
            self._colors.load_from_path(str(file))
        else:
            self._colors.load_from_string("")
        self._load_rarities()

    def _load_rarities(self):
        colors = RARITIES[self._style.get_dark()]
        self._rarities.load_from_string("".join(f".{k} {{ color: {v}; }}\n" for k, v in colors.items()))

    def _changed(self, *_):
        # Un cambio de tema escribe varios archivos: se espera a que terminen.
        if self._reload:
            GLib.source_remove(self._reload)
        self._reload = GLib.timeout_add(300, self._changed_once)

    def _changed_once(self):
        self._reload = 0
        self.apply(self._system)
        return GLib.SOURCE_REMOVE
