"""Ventana del plan: progreso hacia la build y los pasos de cada fase."""
from gi.repository import Adw, GLib, Gtk

from pathcompanion.gemview import describe_step
from pathcompanion.passives import MAX_QUEST_POINTS
from pathcompanion.itemview import material_icons


def _plain(row, title, detail):
    # Los textos vienen de archivos: nunca se interpretan como formato.
    row.set_use_markup(False)
    row.set_title(title)
    row.set_subtitle(detail)
    return row


class PlanDialog(Adw.Dialog):
    """«load» devuelve (nombre del personaje, plan, pasos marcados); «check» guarda una marca; «export», el plan entero como .build.

    «trade» crea el buscador en trade de algo parecido a un objeto (itemview.sample_search). «price» busca lo que cuesta una receta (goal.price_recipe). «options» es (puntos de misiones o None si se suponen todos, pasivas por fase, límites de estas, si va directo al árbol final) y «save» guarda todas menos los límites. «drop» quita un objeto guardado (kept.Fit).
    """

    def __init__(self, build_name, load, check, export, trade, price, options, save, drop):
        super().__init__(title=f"Plan towards {build_name}", content_width=680, content_height=720)
        self._load = load
        self._check = check
        self._export = export
        self._trade, self._searches = trade, {}  # paso -> lo ajustado en su búsqueda
        self._price = price
        self._drop = drop
        self._shown = None
        self._scroll = Adw.Bin()
        self._toasts = Adw.ToastOverlay(child=self._scroll)
        view = Adw.ToolbarView(content=self._toasts)
        header = Adw.HeaderBar()
        whole = Gtk.Button(label="Save .build", tooltip_text="Creates a single build with every phase, to follow in the game's Build Planner")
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
        state = self._load()
        if state != self._shown:
            self._shown = state
            self._stages.set_visible(state[1].staged)
            self._banner.set_title(state[1].warning)
            self._banner.set_revealed(bool(state[1].warning))
            self._scroll.set_child(self._page(*state))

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

    def toast(self, text):
        toast = Adw.Toast(use_markup=False)
        toast.set_title(text)
        self._toasts.dismiss_all()
        self._toasts.add_toast(toast)

    def _page(self, character, plan, checks):
        page = Adw.PreferencesPage()
        summary = Adw.PreferencesGroup(title="Progress", description=(
            "The plan is rebuilt when you equip an item here or the character changes in Path of Building. Tick the other steps you complete meanwhile."))
        page.add(summary)
        for name, done, total in plan.progress:
            row = _plain(Adw.ActionRow(), name, "")
            bar = Gtk.ProgressBar(fraction=done / total if total else 1, valign=Gtk.Align.CENTER, width_request=180)
            bar.update_property([Gtk.AccessibleProperty.LABEL], [name])
            row.add_suffix(bar)
            row.add_suffix(Gtk.Label(label=f"{done} of {total}", css_classes=["number"], width_chars=10, xalign=1))
            summary.add(row)
        for note in plan.notes:
            row = _plain(Adw.ActionRow(title_lines=0), note, "")
            row.add_prefix(Gtk.Image(icon_name="dialog-information-symbolic"))
            summary.add(row)
        if plan.kept:
            page.add(self._kept(plan.kept))
        for number, phase in enumerate(plan.phases):
            page.add(self._phase(number, phase, checks))
        if not plan.phases:
            done = Adw.PreferencesGroup()
            done.add(_plain(Adw.ActionRow(), "Nothing left to do", f"{character} already has everything the build specifies that can be checked."))
            page.add(done)
        return page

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

    def _phase(self, number, phase, checks):
        group = Adw.PreferencesGroup(title=f"{number + 1}. {phase.title}", description=phase.detail)
        for step in phase.steps:
            group.add(self._step(step, step.key in checks))
        return group

    def _step(self, step, done):
        row = _plain(Adw.ExpanderRow(subtitle_lines=2) if step.lines or step.search or step.craft else Adw.ActionRow(subtitle_lines=3), step.title, step.detail)
        box = Gtk.CheckButton(active=done, valign=Gtk.Align.CENTER, tooltip_text="Done")
        box.update_property([Gtk.AccessibleProperty.LABEL], [f"Done: {step.title}"])
        box.connect("toggled", lambda box: self._toggle(step.key, box.get_active()))
        row.add_prefix(box)
        describe_step(row, step, step.title)
        for title, detail in step.lines:
            line = _plain(Adw.ActionRow(title_lines=0, subtitle_lines=0), title, detail)
            describe_step(line, step, title)
            row.add_row(line)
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

    def _toggle(self, key, done):
        self._check(key, done)
        (self._shown[2].add if done else self._shown[2].discard)(key)
