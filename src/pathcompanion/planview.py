"""Ventana del plan: progreso hacia la build y los pasos de cada fase."""
from gi.repository import Adw, GLib, Gtk

from pathcompanion.gemview import describe_step
from pathcompanion.passives import MAX_QUEST_POINTS
from pathcompanion.plan import gold_text, orders
from pathcompanion.itemview import material_icons
from pathcompanion.progress import DONE, LATER, POSTPONED, SPARE, WAITING, doubtful, keys
from pathcompanion.release import release, released, swap


def step_tag(state):
    """Lo que hay que saber de un paso antes de abrirlo, en dos palabras."""
    if state.status == LATER:
        return f"Level {state.level}"
    if state.status == SPARE:
        return "Not needed"
    if state.status == POSTPONED:
        return "Postponed"
    if state.total > 1 and (state.done or state.postponed) and state.status != DONE:
        return f"{state.done} of {state.total}" + (f" · {state.postponed} postponed" if state.postponed else "")
    return "Optional" if state.optional and state.status != DONE else ""


def phase_tag(state):
    fixed = {DONE: "Done", POSTPONED: "Postponed", LATER: f"From level {state.level}"}
    return fixed.get(state.status, f"{state.done} of {state.total}")


def ahead_text(step, some):
    """Esa parte de un paso, para la lista de los próximos niveles."""
    rest = set(step.parts) - set(some)
    found = orders(step, rest) if step.key.startswith(("in:", "ascend-in:")) else []
    text = "; ".join(f"{verb} {names}" if not i else f"{verb.lower()} {names}" for i, (verb, names) in enumerate(found))
    text = f"{text}{f' (towards {step.goal})' if step.goal and step.goal not in text else ''}" if text else step.title
    return ". ".join([text, *gold_text(step, rest).splitlines()])


def orders_text(step, checks):
    """Lo que queda por hacer en un paso, una orden por línea, y el oro que cuesta."""
    return "\n".join(filter(None, (*(f"{verb}: {names}" for verb, names in orders(step, checks)), gold_text(step, checks))))


def finished_phases(before, after):
    """Las fases que se han completado, o en las que ya solo queda lo pospuesto, entre dos progress.Overview del mismo plan."""
    return [n for n, (a, b) in enumerate(zip(before.phases, after.phases))
            if b.status == DONE != a.status or b.status == POSTPONED and a.status not in (DONE, POSTPONED)]


def before_text(state):
    """De qué otro paso depende, si está pendiente o lo ha pospuesto."""
    if not state.after or state.status not in (WAITING, POSTPONED):
        return ""
    return f"First: {state.after}" if state.status == WAITING else f"Postponed with: {state.after}"


def finished_text(phase, state):
    return f"Phase done: {phase.title}" if state.status == DONE else f"Only what you postponed is left in: {phase.title}"


def postponed_text(title, before, after):
    """El aviso al posponer algo, con los pasos que ha arrastrado: compara los «along» de los dos progress.Overview."""
    known = {name for names in before.along.values() for name in names}
    more = [name for names in after.along.values() for name in names if name not in known]
    return f"Postponed: {title}" + (f", with {' and '.join(more)}" if 0 < len(more) < 3 else f", with {len(more)} related steps" if more else "")


def postpone_button(title, act):
    """(botón, función que lo ajusta a si eso ya está pospuesto). act(posponer) se llama al pulsarlo."""
    button = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["flat"])
    now = [False]

    def show(postponed):
        now[0] = postponed
        text = "Resume" if postponed else "Postpone"
        button.set_icon_name("edit-undo-symbolic" if postponed else "alarm-symbolic")
        (button.add_css_class if postponed else button.remove_css_class)("postponed")
        button.set_tooltip_text("Resume: put it back in the plan" if postponed else "Postpone: leave it for later")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{text}: {title}"])

    button.connect("clicked", lambda _: act(not now[0]))
    show(False)
    return button, show


def _plain(row, title, detail):
    # Los textos vienen de archivos: nunca se interpretan como formato.
    row.set_use_markup(False)
    row.set_title(title)
    row.set_subtitle(detail)
    return row


class PlanDialog(Adw.Dialog):
    """«load» devuelve un goal.Found; «check» marca o desmarca unas claves (progress.keys); «postpone» las deja para más adelante o las recupera; «dismiss» da por visto lo conseguido; «export», el plan entero como .build.

    «trade» crea el buscador en trade de algo parecido a un objeto (itemview.sample_search). «price» busca lo que cuesta una receta (goal.price_recipe). «options» es (puntos de misiones o None si se suponen todos, pasivas por fase, límites de estas, si va directo al árbol final) y «save» guarda todas menos los límites. «drop» quita un objeto guardado (kept.Fit).
    """

    def __init__(self, build_name, load, check, postpone, dismiss, export, trade, price, options, save, drop):
        super().__init__(title=f"Plan towards {build_name}", content_width=680, content_height=720)
        self._load = load
        self._check, self._postpone, self._dismiss = check, postpone, dismiss
        self._opened = {}  # título de la fase -> si se ven sus pasos, cuando el usuario lo ha cambiado
        self._filled, self._updates, self._rows = {}, [], {}
        self._syncing = False
        self._export = export
        self._trade, self._searches = trade, {}  # paso -> lo ajustado en su búsqueda
        self._price = price
        self._drop = drop
        self._shown = None
        self._scroll = Adw.Bin()
        self._toasts = Adw.ToastOverlay(child=self._scroll)
        view = Adw.ToolbarView(content=self._toasts)
        header = Adw.HeaderBar()
        whole = Gtk.Button(label="Save .build", tooltip_text="Saves the plan as a build, to follow it in the game's Build Planner")
        whole.connect("clicked", lambda _: self.toast(self._export()))
        header.pack_end(whole)
        header.pack_start(Gtk.MenuButton(label="Options", popover=self._options(*options, save)))
        self._banner = Adw.Banner(use_markup=False)
        view.add_top_bar(header)
        view.add_top_bar(self._banner)
        self.set_child(view)
        self._pending = 0
        self.connect("closed", lambda _: self._pending and GLib.source_remove(self._pending))
        self.reload()

    def reload(self):
        found, before = self._load(), self._shown
        if found.same(before):
            return
        self._shown, self._view = found, found.overview()
        if not before or before.plan is not found.plan:
            self._stages.set_visible(found.plan.staged)
            self._banner.set_title(found.plan.warning)
            self._banner.set_revealed(bool(found.plan.warning))
            swap(self._scroll, self._page())
        self._sync()

    def _options(self, quests, size, limits, direct, save):
        done = Adw.SwitchRow(title="Quests done", subtitle="Counts every passive point they give up to each level.",
                             active=quests is None)
        points = Adw.SpinRow.new_with_range(0, MAX_QUEST_POINTS, 1)
        points.set_title("Quest points you have")
        points.set_subtitle("These are the ones each weapon set can specialise. The plan will not count on more.")
        points.set_value(quests or 0)
        phase = Adw.SpinRow.new_with_range(*limits, 1)
        phase.set_title("Passives per phase")
        phase.set_value(size)
        points.set_visible(quests is not None)
        # Solo de este plan. Se muestra si la build tiene etapas.
        self._stages = Adw.SwitchRow(title="Follow the levelling stages", active=not direct, visible=False,
                                     subtitle="Otherwise passives go straight to the final tree. Only for this plan.")

        def apply():
            self._pending = 0
            save(None if done.get_active() else int(points.get_value()), int(phase.get_value()), not self._stages.get_active())
            self.reload()
            return GLib.SOURCE_REMOVE

        def changed(*_):
            points.set_visible(not done.get_active())
            # Espera a que se deje de pulsar: cada cambio rehace el plan.
            if self._pending:
                GLib.source_remove(self._pending)
            self._pending = GLib.timeout_add(350, apply)

        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"], width_request=380)
        for row, signal in ((done, "notify::active"), (self._stages, "notify::active"), (points, "notify::value"), (phase, "notify::value")):
            row.connect(signal, changed)
            box.append(row)
        return Gtk.Popover(child=box)

    def toast(self, text, undo=None):
        toast = Adw.Toast(use_markup=False)
        toast.set_title(text)
        if undo:
            toast.set_button_label("Undo")
            toast.connect("button-clicked", lambda _: undo())
        self._toasts.dismiss_all()
        self._toasts.add_toast(toast)

    def _page(self):
        """La página de un plan nuevo. Lo que cambia al marcar un paso lo rellena «_sync», sin perder el sitio por el que se va."""
        plan = self._shown.plan
        page = Adw.PreferencesPage()
        self._filled, self._updates, self._rows = {}, [], {}
        self._news = Adw.PreferencesGroup(title="Achieved since you last looked", description="Your character confirms it.")
        seen = Gtk.Button(label="Got it", valign=Gtk.Align.CENTER, css_classes=["flat"])
        seen.connect("clicked", lambda _: self._forget())
        self._news.set_header_suffix(seen)
        self._doubts = Adw.PreferencesGroup(title="Check these again", description=(
            "You ticked them and your character was updated afterwards, but it still does not show them."))
        self._next = Adw.PreferencesGroup(title="Do now", description=(
            "You can do all of these at your level, in any order. Tick each one when it is done and the next one takes its place."))
        self._ahead = Adw.PreferencesGroup(title="As you level up", description=(
            "What each new level is for, whatever phase you are in. Tick it when you get there: you do not need to update the character first."))
        self._later = Adw.PreferencesGroup(title="Postponed", description="Still part of the plan. What needs them, or was only needed for them, is postponed too until you resume them.")
        self._summary = Adw.PreferencesGroup(title="Progress", description=(
            "Equip an item here or update the character in Path of Building and its steps complete by themselves. Tick the others as you go."))
        for group in (self._news, self._doubts, self._next, self._ahead, self._later, self._summary):
            page.add(group)
        if plan.kept:
            page.add(self._kept(plan.kept))
        if plan.phases:
            page.add(Adw.PreferencesGroup(title="The whole plan", description=(
                "In order of priority. You do not have to finish one phase to go on with another.")))
        for number, phase in enumerate(plan.phases):
            page.add(self._phase(number, phase))
        if not plan.phases:
            done = Adw.PreferencesGroup()
            done.add(_plain(Adw.ActionRow(), "Nothing left to do", f"{self._shown.character} already has everything the build specifies that can be checked."))
            page.add(done)
        return page

    def _sync(self):
        self._syncing = True
        self._fill(self._news, [_plain(Adw.ActionRow(title_lines=0), text, "") for text in self._shown.news])
        self._fill(self._doubts, self._doubt_rows())
        self._fill(self._next, [self._next_row(*found) for found in self._view.next])
        self._fill(self._ahead, [self._ahead_row(*found) for found in self._view.ahead])
        self._later.set_title(f"Postponed ({len(self._view.postponed) + sum(map(len, self._view.along.values()))})")
        self._fill(self._later, [self._later_row(*found) for found in self._view.postponed])
        self._fill(self._summary, self._summary_rows())
        for update in self._updates:
            update()
        self._syncing = False

    def _fill(self, group, rows):
        for old in self._filled.get(group, ()):
            group.remove(old)
            release(old)
        for row in rows:
            group.add(row)
        self._filled[group] = rows
        group.set_visible(bool(rows))

    def _summary_rows(self):
        plan, view = self._shown.plan, self._view
        waiting = (f"{view.unconfirmed} ticked {'thing' if view.unconfirmed == 1 else 'things'} not confirmed yet: "
                   "update the character in Path of Building, or equip the item here") if view.unconfirmed else ""
        rows = []
        for name, detail, done, total in ((view.headline, waiting, view.done, view.total), *((name, "", *numbers) for name, *numbers in plan.progress)):
            row = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=0), name, detail)
            if total or name != view.headline:
                bar = Gtk.ProgressBar(fraction=done / total if total else 1, valign=Gtk.Align.CENTER, width_request=160)
                bar.update_property([Gtk.AccessibleProperty.LABEL], [name])
                row.add_suffix(bar)
                row.add_suffix(Gtk.Label(label=f"{done} of {total}", css_classes=["number"], width_chars=10, xalign=1))
            rows.append(row)
        if plan.notes:
            notes = _plain(Adw.ExpanderRow(), "What this plan takes into account", f"{len(plan.notes)} {'note' if len(plan.notes) == 1 else 'notes'}")
            notes.set_expanded(self._opened.get("notes", False))
            notes.connect("notify::expanded", lambda row, _: self._opened.update(notes=row.get_expanded()))
            for note in plan.notes:
                notes.add_row(_plain(Adw.ActionRow(title_lines=0), note, ""))
            rows.append(notes)
        return rows

    def _next_row(self, number, step):
        state, phase = self._view.steps[step.key], self._shown.plan.phases[number]
        row = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=0, activatable=True, tooltip_text="Show it in the plan"), step.title,
                     "\n".join(filter(None, (orders_text(step, self._shown.checks), step.detail, state.note, state.why))))
        row.add_prefix(self._box(step.title, keys(step), state))
        if tag := step_tag(state):
            row.add_suffix(Gtk.Label(label=tag, css_classes=["dim-label"]))
        row.add_suffix(postpone_button(step.title, lambda _: self._put_off(step.title, self._left(step), True))[0])
        row.add_suffix(Gtk.Image(icon_name="go-down-symbolic"))
        row.connect("activated", lambda _: self._go_to(phase.title, step.key))
        return row

    def _ahead_row(self, level, found):
        number, first, _ = found[0]
        some = [key for _, _, part in found for key in part]
        row = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=0, activatable=True, tooltip_text="Show it in the plan"), f"Level {level}",
                     "\n".join(ahead_text(step, part) for _, step, part in found))
        row.add_prefix(self._box(f"Level {level}", some))
        row.add_suffix(Gtk.Image(icon_name="go-down-symbolic"))
        row.connect("activated", lambda _: self._go_to(self._shown.plan.phases[number].title, first.key))
        return row

    def _left(self, step):
        """Lo que queda por hacer en ese paso, sin lo ya pospuesto."""
        return [key for key in keys(step) if key not in self._shown.checks | self._shown.postponed]

    def _later_row(self, number, step):
        phase = self._shown.plan.phases[number]
        some = [key for key in keys(step) if key in self._shown.postponed and key not in self._shown.checks]
        also = self._view.along.get(step.key, [])
        names = [step.lines[i][0] for i, key in enumerate(step.parts) if key in some] if len(some) < len(keys(step)) else []
        row = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=6, activatable=True, tooltip_text="Show it in the plan"), step.title,
                     "\n".join(filter(None, (" · ".join(filter(None, (phase.title, ", ".join(names)))), also and f"Along with: {', '.join(also)}"))))
        button = Gtk.Button(label="Resume", tooltip_text="Puts it back in the plan", valign=Gtk.Align.CENTER, css_classes=["flat"])
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Resume: {step.title}"])
        button.connect("clicked", lambda _: self._put_off(step.title, some, False))
        row.add_suffix(button)
        row.connect("activated", lambda _: self._go_to(phase.title, step.key))
        return row

    def _go_to(self, phase, key):
        self._opened[phase] = True
        self._sync()
        # Cuando la fase ya se ha desplegado y tiene su tamaño. El foco solo no siempre llega a enseñar la fila entera.
        def focus():
            if row := self._rows.get(key):
                row.grab_focus()
                if view := row.get_ancestor(Gtk.ScrolledWindow):
                    place, bar = row.compute_bounds(view), view.get_vadjustment()
                    bar.set_value(bar.get_value() + place[1].get_y() - 100)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(100, focus)

    def _doubt_rows(self):
        rows, everything = [], []
        for step in (step for phase in self._shown.plan.phases for step in phase.steps):
            if not (found := doubtful(step, self._shown.doubts)):
                continue
            some = [key for key, _ in found]
            everything += some
            names = [text for _, text in found if text]
            row = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=3), step.title, f"Does not match: {', '.join(names)}" if names else "")
            for button in self._doubt_buttons(step.title, some):
                row.add_suffix(button)
            rows.append(row)
        if len(rows) > 1:
            box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
            for button in self._doubt_buttons("all of them", everything, "All not done", "All done"):
                box.append(button)
            self._doubts.set_header_suffix(box)
        else:
            self._doubts.set_header_suffix(None)
        return rows

    def _doubt_buttons(self, name, some, missing="Not done", fine="It is done"):
        for text, tooltip, done in ((missing, "Takes the tick off, so that the plan asks for it again", False),
                                    (fine, "Keeps the tick: Path of Building may be out of date", True)):
            button = Gtk.Button(label=text, tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=["flat"])
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"{text}: {name}"])
            button.connect("clicked", lambda _, done=done: self._mark(some, done))
            yield button

    def _box(self, title, some, state=None):
        """Casilla para esas claves. Con «state», el de su paso, enseña también si está a medias."""
        done = all(key in self._shown.checks for key in some)
        box = Gtk.CheckButton(active=done, inconsistent=bool(state and state.done and not done), valign=Gtk.Align.CENTER, tooltip_text="Done")
        box.update_property([Gtk.AccessibleProperty.LABEL], [f"Done: {title}"])
        box.connect("toggled", lambda box: self._syncing or self._mark(some, box.get_active()))
        return box

    def _mark(self, some, done):
        changed = [key for key in some if (key in self._shown.checks) != done]
        self._check(some, done)

        def show():
            before, plan = self._view, self._shown.plan
            self.reload()
            if done and self._shown.plan is plan and (closed := finished_phases(before, self._view)):
                left, current = self._view.done < self._view.total, self._view.current
                following = "" if current in closed else f". Next: {plan.phases[current].title}"
                self.toast(finished_text(plan.phases[closed[0]], self._view.phases[closed[0]]) + (following if left else ". That was the last one"),
                           lambda: self._mark(changed, False))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(show)  # la casilla pulsada puede ser de una fila que se va a rehacer

    def _put_off(self, title, some, postponed):
        """Deja para más adelante esas claves, o las recupera."""
        self._postpone(some, postponed)

        before = self._view

        def show():
            self.reload()
            if postponed:
                self.toast(postponed_text(title, before, self._view), lambda: self._put_off(title, some, False))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(show)  # como en «_mark»

    def _forget(self):
        self._dismiss()
        self.reload()

    def _kept(self, fits):
        group = Adw.PreferencesGroup(title="Items you kept", description="From “Compare with plan” when you inspect an item. The ones that fit have their own step.")
        for fit in fits:
            row = _plain(Adw.ActionRow(subtitle_lines=0), fit.item.name or fit.item.base, fit.text)
            button = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Take it out of your plan", valign=Gtk.Align.CENTER, css_classes=["flat"])
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"Take {fit.item.name or fit.item.base} out of your plan"])
            button.connect("clicked", lambda _, fit=fit: self._remove(fit))
            row.add_suffix(button)
            group.add(row)
        return group

    def _remove(self, fit):
        self._drop(fit)
        self.reload()

    def _phase(self, number, phase):
        group = Adw.PreferencesGroup(title=f"{number + 1}. {phase.title}")
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])  # propia, para poder ocultarla entera
        for step in phase.steps:
            rows.append(self._step(step))
        group.add(rows)
        tag = Gtk.Label(css_classes=["dim-label", "number"])
        every = Gtk.Button(label="Tick all", tooltip_text="Marks every step of this phase as done, except the postponed ones", css_classes=["flat"])
        every.connect("clicked", lambda _: self._mark([key for step in phase.steps if self._view.steps[step.key].status not in (SPARE, POSTPONED)
                                                         for key in keys(step) if key not in self._shown.postponed], True))
        more = Gtk.Button(css_classes=["flat"])
        header = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        for child in (tag, every, more):
            header.append(child)
        group.set_header_suffix(header)

        def is_open():
            return self._opened.get(phase.title, number == self._view.current)

        def update():
            state, opened = self._view.phases[number], is_open()
            tag.set_label(phase_tag(state))
            every.set_visible(opened and state.status not in (DONE, POSTPONED))
            group.set_description(phase.detail if opened else "")
            rows.set_visible(opened)
            more.set_icon_name("pan-up-symbolic" if opened else "pan-down-symbolic")
            text = "Hide the steps" if opened else f"Show {len(phase.steps)} {'step' if len(phase.steps) == 1 else 'steps'}"
            more.set_tooltip_text(text)
            more.update_property([Gtk.AccessibleProperty.LABEL], [f"{text}: {phase.title}"])

        def toggle(_):
            self._opened[phase.title] = not is_open()
            update()

        more.connect("clicked", toggle)
        self._updates.append(update)
        return group

    def _step(self, step):
        expands = step.lines or step.search or step.craft
        row = self._rows[step.key] = _plain(Adw.ExpanderRow(subtitle_lines=0) if expands else Adw.ActionRow(subtitle_lines=0), step.title, step.detail)
        some, boxes, delays = keys(step), [], []
        box = self._box(step.title, some)
        row.add_prefix(box)
        tag = Gtk.Label(css_classes=["dim-label", "number"], valign=Gtk.Align.CENTER)

        def put_off(postponed):
            self._put_off(step.title, self._left(step) if postponed else some, postponed)

        delay, show_delay = postpone_button(step.title, put_off)
        ending = Gtk.Box(spacing=6)  # juntos: las filas que se despliegan ponen los añadidos al revés que las demás
        ending.append(tag)
        ending.append(delay)
        row.add_suffix(ending)
        describe_step(row, step, step.title)
        for position, (title, detail) in enumerate(step.lines):
            line = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=0), title, detail)
            describe_step(line, step, title)
            if len(step.parts) > 1:
                boxes.append((step.parts[position], self._box(title, [step.parts[position]])))
                line.add_prefix(boxes[-1][1])
                line.set_activatable_widget(boxes[-1][1])
                part = step.parts[position]
                button, show = postpone_button(title, lambda postponed, title=title, part=part: self._put_off(title, [part], postponed))
                delays.append((part, button, show))
                line.add_suffix(button)
            row.add_row(line)

        def update():
            state = self._view.steps[step.key]
            box.set_active(state.status == DONE)
            box.set_inconsistent(0 < state.done < state.total)
            for key, part in boxes:
                part.set_active(key in self._shown.checks)
            tag.set_label(step_tag(state))
            dragged = state.status == POSTPONED and state.after  # se recupera con el que lo ha pospuesto
            delay.set_visible(state.status not in (DONE, SPARE) and not dragged)
            show_delay(state.status == POSTPONED)
            for key, button, show in delays:
                button.set_visible(state.status != SPARE and key not in self._shown.checks and (not dragged or key in self._shown.postponed))
                show(key in self._shown.postponed)
            missing = doubtful(step, self._shown.doubts)
            row.set_subtitle("\n".join(filter(None, (missing and "Ticked, but your character does not show it yet", before_text(state), state.note,
                                                        state.status != DONE and orders_text(step, self._shown.checks), step.detail))))
            (row.add_css_class if state.status in (DONE, SPARE) else row.remove_css_class)("step-done")
            for widget, name in ((row, "step-postponed"), (tag, "flag"), (tag, "postponed")):
                (widget.add_css_class if state.status == POSTPONED else widget.remove_css_class)(name)
            (tag.remove_css_class if state.status == POSTPONED else tag.add_css_class)("dim-label")

        self._updates.append(update)
        if step.craft:
            row.add_row(self._recipe(step.craft))
        if step.search:
            search = self._trade(step.search, self._searches.setdefault(step.key, {}))
            for side in ("top", "bottom", "start", "end"):
                getattr(search, f"set_margin_{side}")(10)
            row.add_row(Gtk.ListBoxRow(child=search, activatable=False))
        return row

    def _recipe(self, craft):
        """Los pasos para fabricarla. Los precios se piden al desplegarla, hasta que llegan."""
        box, rows, shown = Adw.ExpanderRow(subtitle_lines=0), [], [craft]

        def fill(recipe, note=""):
            if released(box):
                return
            shown[:] = [recipe]
            for old in rows:
                box.remove(old)
            _plain(box, "How to craft it", recipe.summary)
            rows[:] = [_plain(Adw.ActionRow(title_lines=0, subtitle_lines=0), f"{number}. {title}", detail)
                       for number, (title, detail) in enumerate(recipe.steps, 1)]
            for step, materials in zip(rows, recipe.materials):
                if icons := material_icons(materials):
                    step.add_suffix(icons)
            if note:
                rows.append(_plain(Adw.ActionRow(css_classes=["dimmed"]), note, ""))
            for new in rows:
                box.add_row(new)

        def opened(*_):
            if box.get_expanded() and shown[0] is craft:
                self._price(craft, fill)

        fill(craft)
        box.connect("notify::expanded", opened)
        return box
