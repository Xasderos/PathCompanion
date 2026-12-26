"""Árbol de pasivas dibujado como en el juego: se mueve arrastrando, se acerca con la rueda y, si se puede editar, se cambia pulsando."""
import re

import cairo
from gi.repository import Adw, Gdk, GLib, Gtk

from pathcompanion.art import ART, load_map, portrait, surface
from pathcompanion.itemview import column, label

PORTRAIT = 1390  # radio del círculo central, en unidades del árbol
NEAREST, FARTHEST = 0.62, 0.022
DETAIL = 0.095  # desde esta escala se ven los iconos; más lejos, puntos
CELL = 500
MARGIN = 0.4  # parte de la vista que se dibuja de más por cada lado, para que moverla sea fluido
TURN = 6.283185307179586
GOLD, BRIGHT, DARK = (0.80, 0.62, 0.34), (1.0, 0.86, 0.55), (0.30, 0.26, 0.21)
SETS = {0: BRIGHT, 1: (0.95, 0.42, 0.33), 2: (0.42, 0.72, 0.98), 3: (0.62, 0.88, 0.45)}
ADD, REMOVE = (0.55, 0.95, 0.50), (1.0, 0.33, 0.26)


class TreeCanvas(Gtk.DrawingArea):
    """«goal» es un GoalTree. Con «changed» se puede editar: se llama con las pasivas añadidas y las quitadas."""

    def __init__(self, goal, changed=None):
        super().__init__(hexpand=True, vexpand=True, focusable=True, css_classes=["tree-canvas"])
        self.goal, self._changed = goal, changed
        self.weapon_set = 0
        self._map = load_map()
        self._zoom, self._x, self._y = 0.05, 0.0, 0.0
        self._size = 0, 0
        self._still = None  # (imagen, escala, x, y, ancho, alto) de lo dibujado, que se reutiliza al moverse
        self._sharpen = 0
        self._hover, self._plan = None, (set(), set())
        self._matches = set()
        self._pointer = 0, 0
        self._flight = None
        self.set_draw_func(self._draw)
        self.connect("resize", self._resized)
        self.connect("unrealize", lambda _: self._cancel_sharpen())
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: setattr(self, "_from", (self._x, self._y)))
        drag.connect("drag-update", self._drag)
        drag.connect("drag-end", self._drop)
        self.add_controller(drag)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._motion)
        motion.connect("leave", lambda _: self._point(None))
        self.add_controller(motion)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self._tooltip)
        self.refresh()

    # Datos

    def refresh(self):
        """Vuelve a mirar qué se ve y qué está asignado."""
        goal = self.goal
        self._nodes = {n for n in self._map.places if goal.visible(n)}
        self._cells = {}
        for node in self._nodes:
            x, y = self._map.places[node]
            self._cells.setdefault((int(x // CELL), int(y // CELL)), []).append(node)
        self._loose = goal.loose()
        self._point(None)
        self._still = None
        self.queue_draw()

    def search(self, text):
        """Resalta las pasivas cuyo nombre o efecto contiene el texto. Devuelve cuántas hay."""
        words = text.casefold().split()
        found = set()
        if words:
            for node in self._nodes:
                name, stats = self.goal.tree.text(node, self.goal.ascendancy, self.goal.class_name)
                if all(w in f"{name} {stats}".casefold() for w in words):
                    found.add(node)
        self._matches = found
        self._still = None
        self.queue_draw()
        if found:
            self.show_nodes(found)
        return len(found)

    # Vista

    def _resized(self, _, width, height):
        first = self._size == (0, 0)
        self._size = width, height
        self._still = None
        if first and width and height:
            self.show_nodes(self.goal.taken or self._nodes, animate=False)

    def show_nodes(self, nodes, animate=True):
        """Encuadra esas pasivas."""
        points = [self._map.places[n] for n in nodes if n in self._map.places]
        width, height = self._size
        if not points or not width:
            return
        xs, ys = zip(*points)
        zoom = min(0.3, NEAREST, width / (max(xs) - min(xs) + 1500), height / (max(ys) - min(ys) + 1500))
        self._fly(max(FARTHEST, zoom), (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, animate)

    def zoom_by(self, factor):
        self._fly(min(NEAREST, max(FARTHEST, self._zoom * factor)), self._x, self._y)

    def _fly(self, zoom, x, y, animate=True):
        if self._flight:
            self._flight.pause()
        start = self._zoom, self._x, self._y

        def step(t):
            self._zoom, self._x, self._y = (a + (b - a) * t for a, b in zip(start, (zoom, x, y)))
            self._moved()

        if not animate:
            step(1)
            return
        self._flight = Adw.TimedAnimation(widget=self, value_from=0, value_to=1, duration=420, easing=Adw.Easing.EASE_IN_OUT_CUBIC,
                                          target=Adw.CallbackAnimationTarget.new(step))
        self._flight.play()

    def _moved(self):
        self.queue_draw()
        # Mientras cambia la escala se estira la imagen anterior; al parar, se dibuja nítida.
        if self._still and self._still[1] != self._zoom:
            self._cancel_sharpen()
            self._sharpen = GLib.timeout_add(110, self._redraw)

    def _cancel_sharpen(self):
        if self._sharpen:
            GLib.source_remove(self._sharpen)
            self._sharpen = 0

    def _redraw(self):
        self._sharpen = 0
        self._still = None
        self.queue_draw()
        return GLib.SOURCE_REMOVE

    def _drag(self, gesture, dx, dy):
        if self._flight:
            self._flight.pause()
        self._x, self._y = self._from[0] - dx / self._zoom, self._from[1] - dy / self._zoom
        self._moved()

    def _drop(self, gesture, dx, dy):
        if abs(dx) + abs(dy) > 6:
            return
        found, x, y = gesture.get_start_point()
        node = self._at(x, y) if found else None
        self.grab_focus()
        if node is None or not self._changed:
            return
        added, removed = self.goal.toggle(node, self.weapon_set)
        if added or removed:
            self.refresh()
            self._changed(added, removed)

    def _scroll(self, _, _dx, dy):
        if self._flight:
            self._flight.pause()
        x, y = self._world(*self._pointer)
        zoom = min(NEAREST, max(FARTHEST, self._zoom * 1.18 ** -dy))
        self._x, self._y = x - (x - self._x) * self._zoom / zoom, y - (y - self._y) * self._zoom / zoom
        self._zoom = zoom
        self._moved()
        return True

    def _world(self, x, y):
        return self._x + (x - self._size[0] / 2) / self._zoom, self._y + (y - self._size[1] / 2) / self._zoom

    # Ratón

    def _radius(self, node):
        flags = self.goal.tree.nodes[node].flags
        return 105 if "k" in flags else 74 if "n" in flags or "j" in flags else 48

    def _at(self, x, y):
        x, y = self._world(x, y)
        reach = 9 / self._zoom  # de lejos, basta con acercarse
        best = None
        span = range(-1, 2) if reach < CELL else range(-2, 3)
        for i in span:
            for j in span:
                for node in self._cells.get((int(x // CELL) + i, int(y // CELL) + j), ()):
                    place = self._map.places[node]
                    distance = ((place[0] - x) ** 2 + (place[1] - y) ** 2) ** 0.5
                    if distance <= max(self._radius(node), reach) and (not best or distance < best[0]) and "m" not in self.goal.tree.nodes[node].flags:
                        best = distance, node
        return best and best[1]

    def _motion(self, _, x, y):
        self._pointer = x, y
        node = self._at(x, y)
        if node != self._hover:
            self._point(node)

    def _point(self, node):
        self._hover = node
        self._plan = self.goal.preview(node, self.weapon_set) if node is not None and self._changed else (set(), set())
        self.set_cursor(Gdk.Cursor.new_from_name("pointer") if any(self._plan) else None)
        self.trigger_tooltip_query()
        self.queue_draw()

    def _tooltip(self, _, x, y, keyboard, tooltip):
        node = None if keyboard else self._at(x, y)
        if node is None:
            return False
        goal, info = self.goal, self.goal.tree.nodes[node]
        name, stats = goal.tree.text(node, goal.ascendancy, goal.class_name)
        box = column(3, "node-tip")
        box.append(label(name, "name", "rarity-unique" if "k" in info.flags else "rarity-rare" if info.is_goal else "rarity-normal", width=38))
        for line in stats.split("; ") if stats else []:
            box.append(label(line, "affix", width=44))
        state = []
        if node in goal.taken:
            state.append(f"Allocated for weapon set {goal.taken[node]}" if goal.taken[node] else "Allocated")
            if node in self._loose:
                state.append("not connected to the start")
        added, removed = self._plan if node == self._hover else ((), ())
        if self._changed and (added or removed):
            count = len(added or removed)
            state.append(f"click to {'allocate' if added else 'remove'} {count} {'passive' if count == 1 else 'passives'}")
        if state:
            box.append(label(". ".join(s[0].upper() + s[1:] for s in state), "dim", width=44))
        tooltip.set_custom(box)
        place = Gdk.Rectangle()
        place.x, place.y, place.width, place.height = int(x) - 12, int(y) - 12, 24, 24
        tooltip.set_tip_area(place)
        return True

    # Dibujo

    def _draw(self, _, cr, width, height):
        cr.set_source_rgb(0.035, 0.031, 0.027)
        cr.paint()
        if not self._still or not self._covers(width, height):
            if not self._still or self._still[1] == self._zoom:
                self._render(width, height)
        image, zoom, x, y, wide, high = self._still
        scale = self._zoom / zoom
        cr.save()
        cr.translate(width / 2 + (x - self._x) * self._zoom, height / 2 + (y - self._y) * self._zoom)
        cr.scale(scale, scale)
        cr.set_source_surface(image, -wide / 2, -high / 2)
        cr.paint()
        cr.restore()
        self._draw_plan(cr, width, height)

    def _covers(self, width, height):
        _, zoom, x, y, wide, high = self._still
        return (abs(self._x - x) * zoom + width / 2 <= wide / 2 and abs(self._y - y) * zoom + height / 2 <= high / 2) or zoom != self._zoom

    def _render(self, width, height):
        factor = self.get_scale_factor()
        wide, high = int(width * (1 + 2 * MARGIN)), int(height * (1 + 2 * MARGIN))
        image = cairo.ImageSurface(cairo.Format.ARGB32, wide * factor, high * factor)
        image.set_device_scale(factor, factor)
        cr = cairo.Context(image)
        cr.translate(wide / 2, high / 2)
        cr.scale(self._zoom, self._zoom)
        cr.translate(-self._x, -self._y)
        reach = wide / self._zoom / 2 + 300, high / self._zoom / 2 + 300
        places = self._map.places
        shown = [n for n in self._nodes if abs(places[n][0] - self._x) < reach[0] and abs(places[n][1] - self._y) < reach[1]]
        self._draw_centre(cr)
        self._draw_edges(cr, set(shown))
        (self._draw_icons if self._zoom >= DETAIL else self._draw_dots)(cr, shown)
        if self._matches:
            cr.set_source_rgba(1, 0.95, 0.4, 0.95)
            cr.set_line_width(max(10, 2.2 / self._zoom))
            for node in self._matches.intersection(shown):
                self._circle(cr, node, max(self._radius(node) * 1.35, 7 / self._zoom))
            cr.stroke()
        image.flush()
        self._still = image, self._zoom, self._x, self._y, wide, high

    def _draw_centre(self, cr):
        path = portrait(self.goal.class_name, self.goal.ascendancy)
        image = surface(path) if path else None
        cr.save()
        cr.arc(0, 0, PORTRAIT, 0, TURN)
        cr.clip()
        if image:
            scale = 2 * PORTRAIT / image.get_width()
            cr.scale(scale, scale)
            cr.set_source_surface(image, -image.get_width() / 2, -image.get_height() / 2)
            # Apagado, para que se lean las pasivas de la ascendencia que van encima.
            cr.paint_with_alpha(0.5 if self._zoom >= DETAIL else 0.85)
        cr.restore()
        for radius, line, color in ((PORTRAIT + 14, 40, (0.10, 0.08, 0.05)), (PORTRAIT + 14, 18, GOLD), (PORTRAIT + 14, 5, BRIGHT)):
            cr.new_sub_path()
            cr.arc(0, 0, radius, 0, TURN)
            cr.set_source_rgb(*color)
            cr.set_line_width(line)
            cr.stroke()

    def _edge(self, cr, first, last, arc):
        cr.new_sub_path()
        if arc:
            cr.arc(*arc)
        else:
            cr.move_to(*self._map.places[first])
            cr.line_to(*self._map.places[last])

    def _draw_edges(self, cr, shown):
        taken, starts = self.goal.taken, set(self.goal.roots())
        groups = {}
        for first, last, arc in self._map.edges:
            if first in self._nodes and last in self._nodes and (first in shown or last in shown):
                ends = [taken.get(n, 0 if n in starts else None) for n in (first, last)]
                groups.setdefault(max(ends) if None not in ends else None, []).append((first, last, arc))
        cr.set_line_cap(cairo.LineCap.ROUND)
        thin = max(9, 0.8 / self._zoom)
        for number in sorted(groups, key=lambda n: (n is not None, n or 0)):
            for width, color, alpha in (((thin, DARK, 1),) if number is None else ((thin * 3.4, SETS[number], 0.22), (thin * 1.7, SETS[number], 1))):
                for edge in groups[number]:
                    self._edge(cr, *edge)
                cr.set_source_rgba(*color, alpha)
                cr.set_line_width(width)
                cr.stroke()

    def _circle(self, cr, node, radius):
        cr.new_sub_path()
        cr.arc(*self._map.places[node], radius, 0, TURN)

    def _draw_dots(self, cr, shown):
        taken, nodes = self.goal.taken, self.goal.tree.nodes
        for node in shown:
            if node not in taken and "m" not in nodes[node].flags:
                self._circle(cr, node, max(self._radius(node) * 0.62, 0.9 / self._zoom))
        cr.set_source_rgb(0.42, 0.36, 0.28)
        cr.fill()
        for number, color in SETS.items():
            mine = [n for n in shown if taken.get(n) == number]
            for grow, alpha in ((2.1, 0.25), (1.0, 1)):
                for node in mine:
                    self._circle(cr, node, max(self._radius(node), 2.6 / self._zoom) * grow)
                cr.set_source_rgba(*color, alpha)
                cr.fill()
        self._draw_loose(cr, shown)

    def _draw_loose(self, cr, shown):
        for node in self._loose.intersection(shown):
            self._circle(cr, node, max(self._radius(node) * 1.3, 4.5 / self._zoom))
        cr.set_source_rgb(*REMOVE)
        cr.set_line_width(max(12, 1.6 / self._zoom))
        cr.stroke()

    def _draw_icons(self, cr, shown):
        goal, nodes, taken = self.goal, self.goal.tree.nodes, self.goal.taken
        icons, frames = surface(str(ART / "skills.jpg")), surface(str(ART / "frame.png"))
        near = set() if not self._changed else {other for n in (*taken, *goal.roots()) for other in nodes[n].near}
        for node in shown:
            info = nodes[node]
            if "m" in info.flags:
                continue
            x, y = self._map.places[node]
            state = "on" if node in taken else "near" if node in near else "off"
            kind = "keystone" if "k" in info.flags else "jewel" if "j" in info.flags else "notable" if "n" in info.flags else "normal"
            frame = "start" if "s" in info.flags else f"asc-{'notable' if kind == 'notable' else 'normal'}" if info.ascendancy else kind
            if "s" in info.flags and not info.ascendancy:
                continue  # el inicio de la clase es el propio círculo
            if state == "on":
                glow = self._radius(node) * 1.75
                shade = cairo.RadialGradient(x, y, self._radius(node) * 0.7, x, y, glow)
                shade.add_color_stop_rgba(0, *SETS[taken[node]], 0.65)
                shade.add_color_stop_rgba(1, *SETS[taken[node]], 0)
                self._circle(cr, node, glow)
                cr.set_source(shade)
                cr.fill()
            number = self._map.icons[node]
            place = self._map.pictures.get((number, kind)) or self._map.pictures.get((number, "normal")) or self._map.pictures.get((number, "notable"))
            if place and icons and frame not in ("start", "jewel"):
                self._stamp(cr, icons, place, x, y, 2 * self._radius(node) * (0.70 if kind == "normal" else 0.66), 1 if state == "on" else 0.45, True)
            place = self._map.frames.get(f"{frame}.{state}") or self._map.frames.get(f"{frame}.on")
            if place and frames:
                self._stamp(cr, frames, place, x, y, 2 * self._radius(node) * 1.03, 1)
        self._draw_loose(cr, shown)

    @staticmethod
    def _stamp(cr, image, place, x, y, size, alpha, rounded=False):
        left, top, width, height = place
        scale = size / width
        cr.save()
        cr.translate(x, y)
        cr.scale(scale, scale)
        cr.new_path()
        if rounded:
            cr.arc(0, 0, width / 2, 0, TURN)
        else:
            cr.rectangle(-width / 2, -height / 2, width, height)
        cr.clip()
        if alpha < 1:
            cr.set_source_rgb(0.03, 0.03, 0.03)
            cr.paint()
        cr.set_source_surface(image, -width / 2 - left, -height / 2 - top)
        cr.paint_with_alpha(alpha)
        cr.restore()

    def _draw_plan(self, cr, width, height):
        """Lo que cambiaría al pulsar donde está el ratón."""
        added, removed = self._plan
        if self._hover is None or self._hover not in self._nodes:
            return
        cr.translate(width / 2, height / 2)
        cr.scale(self._zoom, self._zoom)
        cr.translate(-self._x, -self._y)
        cr.set_source_rgb(*(ADD if added else REMOVE if removed else BRIGHT))
        cr.set_line_width(max(14, 2.2 / self._zoom))
        for node in added | removed or {self._hover}:
            self._circle(cr, node, max(self._radius(node) * 1.12, 4 / self._zoom))
        cr.stroke()
        held = self.goal.taken.keys() | set(self.goal.roots())
        for first, last, arc in self._map.edges if added else ():
            if first in added and last in added | held or last in added and first in held:
                self._edge(cr, first, last, arc)
        cr.stroke()


def ascendancy_name(tree, identifier):
    name = tree.ascendancies[identifier][0]
    # Algunas aún no tienen nombre en los datos.
    return name if name and name != "None" else re.sub(r"(\d)", r" \1", identifier)
