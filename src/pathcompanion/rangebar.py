"""Barra de un modificador: tiers, valor del objeto y, si se puede buscar, el rango que se pide, que se ajusta arrastrando."""
from gi.repository import Gdk, Gtk

EDGE = 8  # margen lateral, para que los tiradores no se corten
TRACK = 12  # altura a la que va la línea; encima queda la marca del valor


def move_limit(found, which, value):
    """Cambia el límite «low» o «high» de un filtro. Los límites no se cruzan: el que se mueve empuja al otro."""
    value = found.low + round((value - found.low) / found.step) * found.step
    value = round(min(found.high, max(found.low, value)), 2)
    if which == "low":
        found.minimum = value
        if found.maximum is not None and found.maximum < value:
            found.maximum = value
    else:
        found.maximum = value if value < found.high - 1e-9 else None  # al final de la barra no hay límite
        if found.minimum is not None and found.minimum > value:
            found.minimum = value


def nearest_limit(found, value):
    low = found.low if found.minimum is None else found.minimum
    high = found.high if found.maximum is None else found.maximum
    if low == high:
        return "low" if value < low or low >= found.high else "high"
    return "low" if abs(value - low) <= abs(value - high) else "high"


class RangeBar(Gtk.DrawingArea):
    """Con changed es interactiva; sin él, solo muestra dónde cae el valor. active indica si el filtro se busca."""

    def __init__(self, found, active=lambda: False, changed=None):
        super().__init__(content_height=22, content_width=150, hexpand=True, valign=Gtk.Align.CENTER, css_classes=["rangebar"],
                         accessible_role=Gtk.AccessibleRole.SLIDER if changed else Gtk.AccessibleRole.IMG)
        self._found, self._active, self._changed = found, active, changed
        self._which = "low"
        self.set_draw_func(self._draw)
        if not changed:
            return
        self.set_focusable(True)
        self.set_cursor(Gdk.Cursor.new_from_name("ew-resize"))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        self.add_controller(drag)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self._describe()

    def _describe(self):
        found = self._found
        self.update_property(
            [Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.VALUE_MIN, Gtk.AccessibleProperty.VALUE_MAX, Gtk.AccessibleProperty.VALUE_NOW],
            [f"Minimum: {found.text}", float(found.low), float(found.high), float(found.low if found.minimum is None else found.minimum)])

    def _move(self, which, value):
        move_limit(self._found, which, value)
        self._describe()
        self._changed()
        self.queue_draw()

    def _value_at(self, x):
        width = max(1, self.get_width() - 2 * EDGE)
        return self._found.low + (x - EDGE) / width * (self._found.high - self._found.low)

    def _begin(self, _gesture, x, _y):
        self.grab_focus()
        self._which = nearest_limit(self._found, self._value_at(x))
        self._move(self._which, self._value_at(x))

    def _update(self, gesture, offset, _y):
        _, start, _ = gesture.get_start_point()
        self._move(self._which, self._value_at(start + offset))

    def _key(self, _controller, key, _code, state):
        """Flechas para el mínimo; con Mayús, para el máximo."""
        direction = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1}.get(key)
        if not direction:
            return False
        found = self._found
        if state & Gdk.ModifierType.SHIFT_MASK:
            self._move("high", (found.high if found.maximum is None else found.maximum) + direction * found.step)
        else:
            self._move("low", (found.low if found.minimum is None else found.minimum) + direction * found.step)
        return True

    def _draw(self, _area, cr, width, _height):
        found, active = self._found, self._active()
        color, ink = self.get_color(), self.get_parent().get_color()

        def paint(source, alpha):
            cr.set_source_rgba(source.red, source.green, source.blue, alpha)

        def position(value):
            return EDGE + (value - found.low) / (found.high - found.low) * (width - 2 * EDGE)

        def line(start, end, thickness):
            cr.set_line_width(thickness)
            cr.move_to(start, TRACK)
            cr.line_to(end, TRACK)
            cr.stroke()

        cr.set_line_cap(1)  # extremos redondeados
        paint(ink, 0.2)
        line(EDGE, width - EDGE, 4)
        value = position(found.value)
        if active:
            low = position(found.low if found.minimum is None else found.minimum)
            high = position(found.high if found.maximum is None else found.maximum)
            paint(color, 0.85)
            line(low, high, 4)
        elif not self._changed:
            paint(color, 0.6)
            line(EDGE, value, 4)
        paint(ink, 0.45)
        for start, _ in found.steps:  # donde empieza cada tier
            if found.low < start < found.high:
                cr.rectangle(round(position(start)), TRACK + 4, 1, 4)
                cr.fill()
        if active and self._changed:
            for x in (low, high):
                paint(color, 1)
                cr.arc(x, TRACK, 5.5, 0, 6.2832)
                cr.fill()
        paint(ink, 1 if active or not self._changed else 0.6)
        cr.move_to(value - 4, 0)
        cr.line_to(value + 4, 0)
        cr.line_to(value, 6)
        cr.close_path()
        cr.fill()
