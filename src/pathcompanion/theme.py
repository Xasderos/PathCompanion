"""Aspecto de la aplicación y del panel: colores propios, o los del sistema seguidos en directo."""
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

# Deben leerse sobre fondo claro y oscuro. edge: bordes; gold: títulos y mejores tiers; affix: modificadores.
PALETTE = {True: {"normal": "#d6d2c8", "magic": "#9a9cff", "rare": "#f0e27a", "unique": "#d27a3c", "currency": "#b9ab86",
                  "edge": "#5f4c2f", "gold": "#d9b877", "affix": "#a9b0ff"},
           False: {"normal": "#4a463d", "magic": "#3b49c4", "rare": "#7a6400", "unique": "#a04c10", "currency": "#6b5d36",
                   "edge": "#b49a6a", "gold": "#7d5a16", "affix": "#3b49c4"}}
OWN_COLORS = {
    "window_bg_color": "#0f0d0a", "window_fg_color": "#d9d2c3", "view_bg_color": "#0b0a08", "view_fg_color": "#d9d2c3",
    "headerbar_bg_color": "#17130e", "headerbar_fg_color": "#d9d2c3", "headerbar_backdrop_color": "#120f0b",
    "card_bg_color": "#1a1611", "card_fg_color": "#d9d2c3", "dialog_bg_color": "#120f0b", "dialog_fg_color": "#d9d2c3",
    "popover_bg_color": "#1e1913", "popover_fg_color": "#d9d2c3", "accent_bg_color": "#7a5a28", "accent_fg_color": "#fff6e2",
    "accent_color": "#d9b877", "destructive_bg_color": "#8f2d24", "destructive_fg_color": "#ffffff",
    "error_bg_color": "#8f2d24", "error_fg_color": "#ffffff", "error_color": "#ff8a78", "success_color": "#8fc77c",
}
CSS = """
window.companion { background: transparent; }
.panel { background: var(--window-bg-color); color: var(--window-fg-color); border: 1px solid @pc_edge; border-radius: 3px; font-size: 13px; }
.panel .body { padding: 8px 12px 12px 12px; }
.item-header { padding: 6px 44px; border-bottom: 1px solid @pc_edge; }
.name { font-family: "Fontin SmallCaps", "Noto Serif", serif; font-size: 17px; font-weight: 600; }
.base { font-family: "Fontin SmallCaps", "Noto Serif", serif; font-size: 13px; }
preferencesgroup > box > box.header label.heading { font-family: "Fontin SmallCaps", "Noto Serif", serif; color: @pc_gold; }
.panel separator { min-height: 1px; background: linear-gradient(to right, transparent, @pc_edge 30%, @pc_edge 70%, transparent); }
.dim { color: alpha(var(--window-fg-color), 0.72); font-size: 12px; }
.affix { color: @pc_affix; }
.rangebar { color: @pc_gold; border-radius: 3px; }
.rangebar:focus-visible { outline: 1px solid @pc_gold; }
.dots { color: @pc_gold; letter-spacing: 2px; }
.flag { border: 1px solid @pc_edge; border-radius: 2px; padding: 0 5px; font-size: 12px; }
.flag.bad { color: var(--error-color); border-color: alpha(var(--error-color), 0.5); }
.better { color: var(--success-color); } .worse { color: var(--error-color); }
.mixed, .headline.same { color: @pc_gold; }
.verdict { border: 1px solid alpha(@pc_edge, 0.7); border-radius: 3px; padding: 6px 9px; font-size: 12px; }
.verdict .section { color: @pc_gold; margin-top: 5px; }
.headline { font-size: 14px; font-weight: 600; }
.plan-panel .done { opacity: 0.5; }
.plan-panel .step { padding: 3px 0; }
.plan-panel .body button.flat { border: none; padding: 3px 8px; }
.tier { border: 1px solid @pc_edge; border-radius: 2px; padding: 0 5px; font-size: 12px; font-weight: 600; font-feature-settings: "tnum"; }
.tier.top { border-color: @pc_gold; color: @pc_gold; background: alpha(@pc_gold, 0.14); }
.tier.good { border-color: alpha(@pc_gold, 0.6); color: @pc_gold; }
.price { font-size: 18px; font-weight: 600; color: @pc_gold; }
.number { font-weight: 600; font-feature-settings: "tnum"; }
.keycap { border: 1px solid @pc_edge; border-radius: 3px; padding: 3px 8px; font-size: 13px; }
.paste { border: 1px solid @pc_edge; }
.corner { color: var(--window-fg-color); }
.panel button, .actions button { border-radius: 3px; }
.panel button.text-button, .actions button.text-button { border: 1px solid @pc_edge; }
.panel .body button { padding: 3px 12px; min-height: 24px; }
.panel .body button.suggested-action { border: 1px solid var(--accent-bg-color); }
.card, list.boxed-list { border-radius: 4px; }
"""


class Theme:
    def __init__(self, display):
        self._system = True
        self._reload = 0
        base = Gtk.CssProvider()
        base.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(display, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._colors = Gtk.CssProvider()
        self._palette = Gtk.CssProvider()
        # Por encima de gtk.css, que GTK solo lee al arrancar.
        for provider in (self._colors, self._palette):
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self._folder = Path(GLib.get_user_config_dir()) / "gtk-4.0"
        self._monitor = Gio.File.new_for_path(str(self._folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self._monitor.connect("changed", self._changed)
        self._style = Adw.StyleManager.get_default()
        self._style.connect("notify::dark", lambda *_: self._load_palette())

    def apply(self, system):
        self._system = system
        self._style.set_color_scheme(Adw.ColorScheme.DEFAULT if system else Adw.ColorScheme.FORCE_DARK)
        file = self._folder / "gtk.css"
        if not system:
            # También como variables, porque el gtk.css del usuario puede definirlas y tendrían preferencia.
            colors = "".join(f"@define-color {k} {v};\n" for k, v in OWN_COLORS.items())
            variables = "".join(f"--{k.replace('_', '-')}: {v}; " for k, v in OWN_COLORS.items())
            self._colors.load_from_string(f"{colors}:root {{ {variables}}}\n")
        elif file.is_file():
            self._colors.load_from_path(str(file))
        else:
            self._colors.load_from_string("")
        self._load_palette()

    def _load_palette(self):
        css = ""
        for name, color in PALETTE[self._style.get_dark()].items():
            css += f"@define-color pc_{name} {color};\n"
            if name not in ("edge", "gold", "affix"):
                css += (f".rarity-{name} {{ color: {color}; }}\n.item-header.rarity-{name} {{ border-bottom-color: alpha({color}, 0.55);"
                        f" background: linear-gradient(to bottom, alpha({color}, 0.22), alpha({color}, 0.05)); }}\n")
        self._palette.load_from_string(css)

    def _changed(self, *_):
        # Un cambio de tema escribe varios archivos: se espera a que terminen.
        if self._reload:
            GLib.source_remove(self._reload)
        self._reload = GLib.timeout_add(300, self._changed_once)

    def _changed_once(self):
        self._reload = 0
        self.apply(self._system)
        return GLib.SOURCE_REMOVE
