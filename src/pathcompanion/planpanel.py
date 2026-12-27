"""Panel del plan para tener a la vista sobre el juego: una fase cada vez, con sus pasos para marcar."""
from gi.repository import Gtk

from pathcompanion.gemview import describe_step
from pathcompanion.itemview import column, label, material_icons, message_view

WIDTH = 44


class PlanPanel(Gtk.Box):
    """«load» devuelve un goal.Found o lanza ValueError con el motivo; «check» guarda la marca de un paso; «price» busca lo que cuesta una receta (goal.price_recipe); «trade» crea el buscador en trade (itemview.sample_search); «resized» avisa de que cambia el alto."""

    def __init__(self, load, check, price, trade, resized):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=["plan-panel"], width_request=380)
        self._load, self._check, self._price, self._trade, self._resized = load, check, price, trade, resized
        self._searches = {}  # paso -> lo ajustado en su búsqueda
        self._phase = None  # la que se ve
        self._open = {}  # paso -> si se ven sus detalles, cuando el usuario lo ha cambiado
        self._shown = None
        self._show(message_view("Working out your plan…"))

    def _show(self, view):
        while child := self.get_first_child():
            self.remove(child)
        self.append(view)
        self._resized()

    def reload(self):
        try:
            found = self._load()
        except ValueError as error:
            self._shown = None
            self._show(message_view(str(error)))
            return
        if self._shown and self._shown.plan is found.plan and self._shown.checks == found.checks:
            return
        phases = found.plan.phases
        if not self._shown or self._shown.build != found.build or self._phase is None:
            self._phase = self._first_pending(found)
        elif self._shown.plan is not found.plan:  # al rehacer el plan, la fase que se veía puede haber cambiado de sitio o estar ya completa
            title = self._shown.plan.phases[self._phase].title if self._shown.plan.phases else ""
            self._phase = next((i for i, p in enumerate(phases) if p.title == title and any(s.key not in found.checks for s in p.steps)), self._first_pending(found))
        self._shown = found
        self._draw()

    @staticmethod
    def _first_pending(found):
        return next((i for i, p in enumerate(found.plan.phases) if any(s.key not in found.checks for s in p.steps)), 0)

    def _draw(self):
        plan, checks = self._shown.plan, self._shown.checks
        panel = column(0, "panel")
        header = column(0, "item-header", "rarity-currency")
        title = label(self._shown.data["name"], "name", "rarity-currency", width=34)
        title.set_xalign(0.5)
        title.set_justify(Gtk.Justification.CENTER)
        header.append(title)
        panel.append(header)
        body = column(6, "body")
        panel.append(body)
        if plan.warning:
            body.append(label(plan.warning, "worse", width=WIDTH))
        if not plan.phases:
            body.append(label("Nothing left to do: you already have everything the build specifies that can be checked.", width=WIDTH))
            self._show(panel)
            return
        phase = plan.phases[self._phase]
        body.append(self._navigation(len(plan.phases)))
        body.append(label(phase.title, "base", "mixed", width=WIDTH))
        if phase.detail:
            body.append(label(phase.detail, "dim", width=WIDTH))
        body.append(Gtk.Separator())
        first = next((s.key for s in phase.steps if s.key not in checks), None)
        for step in phase.steps:
            body.append(self._step(step, step.key in checks, step.key == first))
        self._show(panel)

    def _navigation(self, total):
        box = Gtk.Box(spacing=4)

        def go(phase):
            self._phase = phase
            self._draw()

        phase = self._shown.plan.phases[self._phase]
        done = sum(s.key in self._shown.checks for s in phase.steps)
        text = Gtk.Label(label=f"Phase {self._phase + 1} of {total} · {done} of {len(phase.steps)} done", hexpand=True, css_classes=["dim"])
        for icon, tooltip, target in (("go-previous-symbolic", "Previous phase", self._phase - 1), ("go-next-symbolic", "Next phase", self._phase + 1)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tooltip, css_classes=["flat"], sensitive=0 <= target < total)
            button.connect("clicked", lambda _, target=target: go(target))
            box.append(button)
        box.insert_child_after(text, box.get_first_child())
        return box

    def _step(self, step, done, first):
        line = Gtk.Box(spacing=8, css_classes=["step", *(["done"] if done else [])])
        check = Gtk.CheckButton(active=done, valign=Gtk.Align.START, tooltip_text="Done")
        check.update_property([Gtk.AccessibleProperty.LABEL], [f"Done: {step.title}"])
        check.connect("toggled", lambda box: self._toggle(step.key, box.get_active()))
        line.append(check)
        texts = column(1)
        texts.set_hexpand(True)
        title = label(step.title, width=WIDTH - 6)
        describe_step(title, step, step.title)
        texts.append(title)
        if step.detail:
            texts.append(label(step.detail, "dim", width=WIDTH - 6))
        line.append(texts)
        if step.lines:
            lines = column(1)
            for title, detail in step.lines:
                item = label(f"• {title}", "affix", width=WIDTH - 6)
                describe_step(item, step, title)
                lines.append(item)
                if detail:
                    lines.append(label(detail, "dim", width=WIDTH - 6))
            lines.set_visible(self._open.get(step.key, first))
            if step.craft:
                lines.append(self._recipe(step))
            texts.append(lines)
            more = Gtk.Button(icon_name="pan-down-symbolic", tooltip_text="Details", valign=Gtk.Align.START, css_classes=["flat"])

            def toggle(_):
                self._open[step.key] = not lines.get_visible()
                lines.set_visible(self._open[step.key])
                self._resized()

            more.connect("clicked", toggle)
            line.append(more)
        if step.search and not done:  # a la vista aunque los detalles estén plegados
            texts.append(self._trade(step.search, self._searches.setdefault(step.key, {})))
        return line

    def _recipe(self, step):
        """Los pasos para fabricarla, plegados hasta que se piden."""
        key = "craft", step.key
        box = column(2)
        steps = column(2)
        summary = label("", "dim", width=WIDTH - 6)

        def fill(recipe, note=""):
            while child := steps.get_first_child():
                steps.remove(child)
            summary.set_label(recipe.summary)
            for number, ((title, detail), materials) in enumerate(zip(recipe.steps, recipe.materials), 1):
                steps.append(label(f"{number}. {title}", "affix", width=WIDTH - 6))
                if detail:
                    steps.append(label(detail, "dim", width=WIDTH - 6))
                if icons := material_icons(materials, 24):
                    icons.set_halign(Gtk.Align.START)
                    steps.append(icons)
            if note:
                steps.append(label(note, "dim", width=WIDTH - 6))

        def arrived(recipe, note):
            fill(recipe, note)
            self._resized()

        fill(step.craft)
        steps.set_visible(self._open.get(key, False))
        button = Gtk.Button(label="How to craft it", halign=Gtk.Align.START, css_classes=["flat"])

        def toggle(_):
            self._open[key] = not steps.get_visible()
            steps.set_visible(self._open[key])
            self._resized()
            if self._open[key]:
                self._price(step.craft, arrived)

        if steps.get_visible():  # se ha redibujado la fase con la receta a la vista
            self._price(step.craft, arrived)
        button.connect("clicked", toggle)
        for child in (button, summary, steps):
            box.append(child)
        return box

    def _toggle(self, key, done):
        self._check(self._shown.build, key, done)
        self.reload()
