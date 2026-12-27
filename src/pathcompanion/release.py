"""Libera los controles que ya no se enseñan. Sin esto se quedarían en memoria cada panel y cada diálogo que se cierra."""
from gi.repository import Adw, GLib, Gtk

# Los que usa la app y admiten desmontarse. Otros no: AdwViewSwitcherButton, por ejemplo, cierra la aplicación de golpe.
# En los que no están aquí ni se entra: sus piezas internas se liberan con ellos.
_SAFE = {"GtkWindow", "GtkBox", "GtkGrid", "GtkOverlay", "GtkScrolledWindow", "GtkViewport", "GtkStack", "GtkListBox", "GtkListBoxRow",
         "GtkFlowBox", "GtkFlowBoxChild", "GtkRevealer", "GtkFixed", "GtkButton", "GtkToggleButton", "GtkCheckButton", "GtkLabel", "GtkImage", "GtkDrawingArea",
         "AdwDialog", "AdwBin", "AdwWrapBox", "AdwClamp", "AdwViewStack", "AdwBreakpointBin", "AdwToolbarView", "AdwToastOverlay", "AdwPreferencesPage", "AdwPreferencesGroup",
         "AdwActionRow", "AdwExpanderRow"}


def _is_safe(widget):
    name = widget.__gtype__.name
    return name in _SAFE or "+" in name  # los de la propia app llevan «+» en el nombre


def release(widget):
    """Desmonta ese control y todo lo que contiene, ya fuera de su sitio. Si es una ventana, la cierra.

    Una función conectada a un botón, a un gesto o al dibujo suele mencionar la vista que lo contiene. GTK guarda esa referencia
    donde el recolector de Python no la ve, y ninguno de los dos se liberaría nunca.
    """
    if widget is None or not _is_safe(widget):
        return
    found = [widget]
    if isinstance(widget, Adw.Dialog) and widget.get_child():
        found.append(widget.get_child())
    for parent in found:  # antes de cerrarla: después ya no se sabría qué contenía
        child = parent.get_first_child()
        while child:
            if _is_safe(child):
                found.append(child)
            child = child.get_next_sibling()
    if isinstance(widget, Gtk.Window):
        widget.destroy()
    for old in found:
        old.released = True

    def dispose():
        if isinstance(widget, Adw.Dialog):
            widget.set_child(None)  # al cerrarse conserva su contenido
        for old in found:  # de fuera adentro: cada uno suelta a los suyos antes de que les toque
            if not old.get_parent():  # las piezas internas de algunos controles no se sueltan: se liberan con ellos
                gestures = list(old.observe_controllers())
                old.run_dispose()
                for gesture in gestures:  # siguen conectados aunque su control ya no exista
                    gesture.run_dispose()
        found.clear()
        return GLib.SOURCE_REMOVE

    GLib.idle_add(dispose)  # puede haberlo pedido uno de sus propios botones


def released(widget):
    """Si ya no se enseña: lo que llegue para él se descarta."""
    return getattr(widget, "released", False)


def swap(place, content):
    """Cambia el contenido de un Adw.Bin y libera el anterior."""
    old = place.get_child()
    place.set_child(content)
    release(old)


def release_dialogs(window):
    """Libera cada diálogo de la ventana al cerrarse, también los que abren otros diálogos."""
    def changed(dialogs, position, _removed, added):
        for dialog in [dialogs.get_item(position + i) for i in range(added)]:
            dialog.connect("closed", release)

    dialogs = window.get_dialogs()
    dialogs.connect("items-changed", changed)
    return dialogs  # hay que conservarla: sin nadie que la guarde, deja de avisar

