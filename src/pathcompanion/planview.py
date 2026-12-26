"""Ventana del plan: progreso hacia la build y los pasos de cada fase."""
from gi.repository import Adw, GLib, Gtk

from pathcompanion.passives import MAX_QUEST_POINTS


def _plain(row, title, detail):
    # Los textos vienen de archivos: nunca se interpretan como formato.
    row.set_use_markup(False)
    row.set_title(title)
    row.set_subtitle(detail)
    return row


class PlanDialog(Adw.Dialog):
    """«load» devuelve (nombre del personaje, plan, pasos marcados); «check» guarda una marca; «export», una fase como .build.

    «options» es (puntos de misiones o None si se suponen todos, pasivas por fase, límites de estas) y «save» guarda las dos primeras.
    """

    def __init__(self, build_name, load, check, export, options, save):
        super().__init__(title=f"Plan hacia {build_name}", content_width=680, content_height=720)
        self._load = load
        self._check = check
        self._export = export
        self._shown = None
        self._scroll = Adw.Bin()
        self._toasts = Adw.ToastOverlay(child=self._scroll)
        view = Adw.ToolbarView(content=self._toasts)
        header = Adw.HeaderBar()
        header.pack_start(Gtk.MenuButton(label="Opciones", popover=self._options(*options, save)))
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
            self._banner.set_title(state[1].warning)
            self._banner.set_revealed(bool(state[1].warning))
            self._scroll.set_child(self._page(*state))

    def _options(self, quests, size, limits, save):
        done = Adw.SwitchRow(title="Misiones hechas", subtitle="Cuenta con todos los puntos de pasivas que dan hasta cada nivel.",
                             active=quests is None)
        points = Adw.SpinRow.new_with_range(0, MAX_QUEST_POINTS, 1)
        points.set_title("Puntos de misiones que tienes")
        points.set_subtitle("Son los que se pueden especializar en cada conjunto de armas. El plan no contará con más.")
        points.set_value(quests or 0)
        phase = Adw.SpinRow.new_with_range(*limits, 1)
        phase.set_title("Pasivas por fase")
        phase.set_value(size)
        points.set_visible(quests is not None)

        def apply():
            self._pending = 0
            save(None if done.get_active() else int(points.get_value()), int(phase.get_value()))
            self.reload()
            return GLib.SOURCE_REMOVE

        def changed(*_):
            points.set_visible(not done.get_active())
            # Espera a que se deje de pulsar: cada cambio rehace el plan.
            if self._pending:
                GLib.source_remove(self._pending)
            self._pending = GLib.timeout_add(350, apply)

        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"], width_request=380)
        for row, signal in ((done, "notify::active"), (points, "notify::value"), (phase, "notify::value")):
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
        summary = Adw.PreferencesGroup(title="Progreso", description=(
            "El plan se rehace cuando el personaje cambia en Path of Building. Marca los pasos que completes mientras tanto."))
        page.add(summary)
        for name, done, total in plan.progress:
            row = _plain(Adw.ActionRow(), name, "")
            bar = Gtk.ProgressBar(fraction=done / total if total else 1, valign=Gtk.Align.CENTER, width_request=180)
            bar.update_property([Gtk.AccessibleProperty.LABEL], [name])
            row.add_suffix(bar)
            row.add_suffix(Gtk.Label(label=f"{done} de {total}", css_classes=["number"], width_chars=10, xalign=1))
            summary.add(row)
        for note in plan.notes:
            row = _plain(Adw.ActionRow(title_lines=0), note, "")
            row.add_prefix(Gtk.Image(icon_name="dialog-information-symbolic"))
            summary.add(row)
        for number, phase in enumerate(plan.phases):
            page.add(self._phase(number, phase, checks))
        if not plan.phases:
            done = Adw.PreferencesGroup()
            done.add(_plain(Adw.ActionRow(), "No queda nada pendiente", f"{character} ya tiene todo lo que la build indica y se puede comprobar."))
            page.add(done)
        return page

    def _phase(self, number, phase, checks):
        group = Adw.PreferencesGroup(title=f"{number + 1}. {phase.title}", description=phase.detail)
        save = Gtk.Button(label="Guardar .build", valign=Gtk.Align.CENTER, css_classes=["flat"],
                          tooltip_text="Crea una build con el objetivo de esta fase, para verla en el planificador del juego")
        save.connect("clicked", lambda _: self.toast(self._export(number)))
        group.set_header_suffix(save)
        for step in phase.steps:
            group.add(self._step(step, step.key in checks))
        return group

    def _step(self, step, done):
        row = _plain(Adw.ExpanderRow(subtitle_lines=2) if step.lines else Adw.ActionRow(subtitle_lines=3), step.title, step.detail)
        box = Gtk.CheckButton(active=done, valign=Gtk.Align.CENTER, tooltip_text="Hecho")
        box.update_property([Gtk.AccessibleProperty.LABEL], [f"Hecho: {step.title}"])
        box.connect("toggled", lambda box: self._toggle(step.key, box.get_active()))
        row.add_prefix(box)
        for title, detail in step.lines:
            row.add_row(_plain(Adw.ActionRow(title_lines=0, subtitle_lines=0), title, detail))
        return row

    def _toggle(self, key, done):
        self._check(key, done)
        (self._shown[2].add if done else self._shown[2].discard)(key)
