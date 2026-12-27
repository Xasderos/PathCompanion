"""Panel del plan para tener a la vista sobre el juego: una fase cada vez, con sus pasos para marcar."""
from gi.repository import Gtk

from pathcompanion.gemview import describe_step
from pathcompanion.itemview import column, label, material_icons, message_view
from pathcompanion.planview import ahead_text, before_text, finished_phases, finished_text, phase_tag, postpone_button, postponed_text, step_tag
from pathcompanion.progress import DONE, LATER, POSTPONED, SPARE, doubtful, keys
from pathcompanion.release import release, released

WIDTH = 44
MAX_NEWS = 5


class PlanPanel(Gtk.Box):
    """«load» devuelve un goal.Found o lanza ValueError con el motivo; «check» marca o desmarca unas claves (progress.keys); «postpone» las deja para más adelante o las recupera; «dismiss» da por visto lo conseguido; «price» busca lo que cuesta una receta (goal.price_recipe); «trade» crea el buscador en trade (itemview.sample_search); «resized» avisa de que cambia el alto."""

    def __init__(self, load, check, postpone, dismiss, price, trade, resized):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=["plan-panel"], width_request=380)
        self._load, self._check, self._postpone, self._dismiss, self._price, self._trade, self._resized = load, check, postpone, dismiss, price, trade, resized
        self._searches = {}  # paso -> lo ajustado en su búsqueda
        self._phase = None  # la que se ve
        self._open = {}  # paso -> si se ven sus detalles, cuando el usuario lo ha cambiado
        self._shown = self._view = None
        self._closed = None  # (título de la fase, aviso de lo que se acaba de completar en ella o posponer, cómo deshacerlo)
        self._show(message_view("Working out your plan…"))

    def _show(self, view):
        while child := self.get_first_child():
            self.remove(child)
            release(child)
        self.append(view)
        self._resized()

    def reload(self):
        try:
            found = self._load()
        except ValueError as error:
            self._shown = None
            self._show(message_view(str(error)))
            return
        if found.same(self._shown):
            return
        view, phases = found.overview(), found.plan.phases
        if not self._shown or self._shown.build != found.build or self._phase is None:
            self._phase, self._closed = view.current, None
        elif self._shown.plan is not found.plan:  # al rehacer el plan, la fase que se veía puede haber cambiado de sitio o estar ya completa
            title = self._shown.plan.phases[self._phase].title if self._shown.plan.phases else ""
            self._phase = next((i for i, p in enumerate(phases) if p.title == title and view.phases[i].status != DONE), view.current)
            self._closed = None
        self._shown, self._view = found, view
        self._draw()

    def _draw(self):
        plan, view = self._shown.plan, self._view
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
        if self._shown.news:
            body.append(self._achieved())
        if not plan.phases:
            body.append(label("Nothing left to do: you already have everything the build specifies that can be checked.", width=WIDTH))
            self._show(panel)
            return
        phase = plan.phases[self._phase]
        bar = Gtk.ProgressBar(fraction=view.done / view.total if view.total else 1, tooltip_text=f"{view.done} of {view.total} steps of the whole plan")
        bar.update_property([Gtk.AccessibleProperty.LABEL], ["Whole plan"])
        body.append(bar)
        if self._closed:
            body.append(self._undo())
        if not view.next and view.phases[self._phase].status != DONE:  # no queda nada para el nivel actual
            waits = any(s.status == LATER for s in view.steps.values())
            body.append(label(f"{view.headline}." + (" If you are there already, update your character in Path of Building." if waits else ""), "dim", width=WIDTH))
        body.append(self._navigation(len(plan.phases)))
        body.append(label(phase.title, "base", "mixed", width=WIDTH))
        if phase.detail:
            body.append(label(phase.detail, "dim", width=WIDTH))
        body.append(Gtk.Separator())
        first = next((s.key for s in phase.steps if view.steps[s.key].status not in (DONE, SPARE, POSTPONED)), None)
        for step in phase.steps:
            body.append(self._step(step, step.key == first))
        for widget in self._meanwhile():
            body.append(widget)
        self._show(panel)

    def _achieved(self):
        box = Gtk.Box(spacing=8)
        texts = column(1)
        texts.set_hexpand(True)
        texts.append(label("Achieved since you last looked", "base", width=WIDTH - 8))
        news = self._shown.news
        for text in news[:MAX_NEWS]:
            texts.append(label(f"✓ {text}", "affix", width=WIDTH - 8))
        if len(news) > MAX_NEWS:
            texts.append(label(f"And {len(news) - MAX_NEWS} more", "dim"))
        button = Gtk.Button(label="Got it", valign=Gtk.Align.START, css_classes=["flat"])

        def clicked(_):
            self._dismiss(self._shown.build)
            self.reload()

        button.connect("clicked", clicked)
        box.append(texts)
        box.append(button)
        return box

    def _undo(self):
        title, notice, undo = self._closed
        box = Gtk.Box(spacing=8)
        text = label(notice, "affix", width=WIDTH - 8)
        text.set_hexpand(True)
        button = Gtk.Button(label="Undo", valign=Gtk.Align.CENTER, css_classes=["flat"])

        def clicked(_):
            self._phase = next((i for i, p in enumerate(self._shown.plan.phases) if p.title == title), self._phase)
            self._closed = None
            undo()

        button.connect("clicked", clicked)
        box.append(text)
        box.append(button)
        return box

    def _go(self, phase):
        self._phase, self._closed = phase, None
        self._draw()

    def _meanwhile(self):
        """Lo que se puede ir haciendo sin acabar esta fase: lo de otras y lo que trae cada nivel."""
        rows, others = [], [(n, step) for n, step in self._view.next if n != self._phase]
        if others:
            rows += [Gtk.Separator(), label("Also possible now", "base", "mixed", width=WIDTH)]
        for number, step in others:
            button = Gtk.Button(child=label(f"{step.title} · phase {number + 1}", width=WIDTH - 6), tooltip_text="Show that phase", css_classes=["flat"])
            button.connect("clicked", lambda _, number=number: self._go(number))
            rows.append(button)
        # Los pasos de la fase que se ve ya dicen el nivel de cada cosa.
        levels = [(level, some) for level, found in self._view.ahead if (some := [f for f in found if f[0] != self._phase])]
        if levels:
            rows += [Gtk.Separator(), label("As you level up", "base", "mixed", width=WIDTH)]
        for level, found in levels:
            line = Gtk.Box(spacing=8, css_classes=["step"])
            line.append(self._box(f"Level {level}", [key for _, _, some in found for key in some]))
            texts = column(1)
            texts.set_hexpand(True)
            texts.append(label(f"Level {level}", width=WIDTH - 6))
            for _, step, some in found:
                texts.append(label(ahead_text(step, some), "dim", width=WIDTH - 6))
            line.append(texts)
            rows.append(line)
        return rows

    def _navigation(self, total):
        box = Gtk.Box(spacing=4)

        state, current = self._view.phases[self._phase], self._view.current
        text = Gtk.Label(label=f"Phase {self._phase + 1} of {total} · {phase_tag(state)}", hexpand=True, css_classes=["dim"])
        for icon, tooltip, target in (("go-previous-symbolic", "Previous phase", self._phase - 1), ("go-next-symbolic", "Next phase", self._phase + 1)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tooltip, css_classes=["flat"], sensitive=0 <= target < total)
            button.connect("clicked", lambda _, target=target: self._go(target))
            box.append(button)
        box.insert_child_after(text, box.get_first_child())
        if self._phase != current:
            back = Gtk.Button(label="Go to current", tooltip_text=f"Phase {current + 1}: {self._shown.plan.phases[current].title}", css_classes=["flat"])
            back.connect("clicked", lambda _: self._go(current))
            box.append(back)
        return box

    def _box(self, title, some, partial=False):
        check = Gtk.CheckButton(active=all(key in self._shown.checks for key in some), inconsistent=partial, valign=Gtk.Align.START, tooltip_text="Done")
        check.update_property([Gtk.AccessibleProperty.LABEL], [f"Done: {title}"])
        check.connect("toggled", lambda box: self._mark(some, box.get_active()))
        return check

    def _delay(self, title, some, postponed):
        """Botón para dejar para más adelante lo que quede de esas claves o, si ya lo está, recuperarlo."""
        left = some if postponed else [key for key in some if key not in self._shown.checks | self._shown.postponed]
        button, show = postpone_button(title, lambda value: self._put_off(title, left, value))
        button.set_valign(Gtk.Align.START)
        show(postponed)
        return button

    def _step(self, step, first):
        state = self._view.steps[step.key]
        done, resting = state.status == DONE, state.status in (DONE, POSTPONED)
        line = Gtk.Box(spacing=8, css_classes=["step", *(["done"] if state.status in (DONE, SPARE) else ["postponed"] if state.status == POSTPONED else [])])
        line.append(self._box(step.title, keys(step), 0 < state.done < state.total))
        texts = column(1)
        texts.set_hexpand(True)
        title = label(step.title, width=WIDTH - 6)
        describe_step(title, step, step.title)
        texts.append(title)
        if missing := doubtful(step, self._shown.doubts):
            names = ", ".join(text for _, text in missing if text)
            texts.append(label(f"Ticked, but your character does not show it yet{': ' if names else ''}{names}", "worse", width=WIDTH - 6))
            answers = Gtk.Box(spacing=4)
            for text, value in (("Not done", False), ("It is done", True)):
                button = Gtk.Button(label=text, css_classes=["flat"])
                button.connect("clicked", lambda _, value=value: self._mark([key for key, _ in missing], value))
                answers.append(button)
            texts.append(answers)
        if not (state.status == POSTPONED and state.after) and (tag := step_tag(state)):  # los arrastrados lo dicen con «before_text»
            texts.append(label(tag, "base", *(["mixed"] if state.status == POSTPONED else []), width=WIDTH - 6))
        if before := before_text(state):
            texts.append(label(before, "mixed", width=WIDTH - 6))
        if state.note:
            texts.append(label(state.note, "mixed", width=WIDTH - 6))
        # De lo ya hecho o pospuesto basta con el título: deja sitio a lo que queda.
        if not resting and (detail := "\n".join(filter(None, (step.detail, state.why if first else "")))):
            texts.append(label(detail, "dim", width=WIDTH - 6))
        line.append(texts)
        dragged = state.status == POSTPONED and state.after  # se recupera con el que lo ha pospuesto
        if state.status not in (DONE, SPARE) and not dragged:
            line.append(self._delay(step.title, keys(step), state.status == POSTPONED))
        if step.lines:
            lines = column(1)
            for position, (title, detail) in enumerate(step.lines):
                split = len(step.parts) > 1
                item = label(title if split else f"• {title}", "affix", width=WIDTH - (18 if split else 6))
                describe_step(item, step, title)
                if split:
                    row = Gtk.Box(spacing=6)
                    row.append(self._box(title, [step.parts[position]]))
                    row.append(item)
                    if step.parts[position] not in self._shown.checks and state.status != SPARE and (
                            not dragged or step.parts[position] in self._shown.postponed):
                        item.set_hexpand(True)
                        row.append(self._delay(title, [step.parts[position]], step.parts[position] in self._shown.postponed))
                    lines.append(row)
                else:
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
        if step.search and not resting:  # a la vista aunque los detalles estén plegados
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
            if released(steps):
                return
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

    def _mark(self, some, done):
        changed = [key for key in some if (key in self._shown.checks) != done]
        self._change(lambda: self._check(self._shown.build, some, done), done, lambda: self._mark(changed, False))

    def _put_off(self, title, some, postponed):
        before, phase, plan = self._view, self._phase, self._shown.plan
        self._change(lambda: self._postpone(self._shown.build, some, postponed), postponed, lambda: self._put_off(title, some, False))
        if postponed and self._shown and self._shown.plan is plan:  # qué ha arrastrado, que puede estar en otra fase
            self._closed = plan.phases[phase].title, postponed_text(title, before, self._view), lambda: self._put_off(title, some, False)
            self._draw()

    def _change(self, save, forward, undo):
        """Guarda un cambio. Si con él («forward») ya no queda nada que hacer en la fase, avisa y pasa a la siguiente."""
        before, plan = self._view, self._shown.plan
        save()
        self._closed = None
        self.reload()
        if self._shown and forward and self._shown.plan is plan and self._phase in finished_phases(before, self._view):
            phase = plan.phases[self._phase]
            self._closed = phase.title, finished_text(phase, self._view.phases[self._phase]), undo
            if self._shown.settings["plan_advance"]:
                self._phase = self._view.current
            self._draw()
