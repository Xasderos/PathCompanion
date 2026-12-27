"""Ventana para importar una build de Path of Building como objetivo: el código pegado o su archivo, y qué crear con ella."""
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from pathcompanion.builds import same_build
from pathcompanion.passives import MAX_LEVEL, load_tree
from pathcompanion.pob import Export, PobError, read_text
from pathcompanion.pobgoal import Stage, goal_data, suggest_stages
from pathcompanion.sync import POB_DATA

SETS = {"tree": "Passive tree", "skills": "Skills", "items": "Gear"}


def paste_box(hint, on_text):
    view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                        top_margin=12, bottom_margin=12, left_margin=12, right_margin=12)
    view.update_property([Gtk.AccessibleProperty.LABEL], [hint])
    placeholder = Gtk.Label(label=hint, css_classes=["dimmed"], can_target=False, wrap=True,
                            halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    overlay = Gtk.Overlay(child=Gtk.ScrolledWindow(child=view, height_request=112, css_classes=["card", "paste"]))
    overlay.add_overlay(placeholder)

    def changed(buffer):
        text = buffer.get_text(*buffer.get_bounds(), False)
        placeholder.set_visible(not text)
        on_text(text)

    view.get_buffer().connect("changed", changed)
    return overlay, view


class ImportDialog(Adw.Dialog):
    """«create» recibe (contenido del .build, si es el objetivo, si se guarda también el plan, si sustituye la que hay) y devuelve el motivo si no se puede.

    «named» da el contenido de la build que ya tiene un nombre, o None.
    «character» es si hay un personaje activo: sin él no se puede hacer el plan. «settings» da lo que se marca de entrada.
    """

    def __init__(self, create, named, character, settings):
        super().__init__(title="Import from Path of Building", content_width=560, content_height=680)
        self._create, self._named = create, named
        self._may_replace = bool(settings["import_replace"])
        self._old = None  # la build que ya tiene ese nombre
        self._export = None
        self._data = None
        self._file_name = ""  # el del archivo elegido, sin extensión
        self._suggested = ""  # nombre puesto por la app
        self._filling = False

        paste, self._paste = paste_box("Paste a Path of Building code here with Ctrl+V", self._pasted)
        browse = Gtk.Button(label="Choose a file", halign=Gtk.Align.CENTER, css_classes=["pill"])
        browse.connect("clicked", lambda _: self._choose_file())
        self._status = Gtk.Label(xalign=0, wrap=True, css_classes=["dimmed"])

        self._name = Adw.EntryRow(title="Build name")
        self._name.connect("changed", lambda _: self._refresh())
        self._replace = Adw.SwitchRow(title="Replace the version you already have", visible=False,
                                      subtitle="Keeps its star and the steps you ticked. The old file, with any changes you made to it, goes to the bin.")
        self._rows = {}
        for kind, title in SETS.items():
            row = self._rows[kind] = Adw.ComboRow(title=title, use_markup=False, visible=False)
            row.connect("notify::selected", lambda _, __, kind=kind: self._selected(kind))
        self._goal = Adw.SwitchRow(title="Set as your goal", subtitle="Used by the plan panel and to judge items. Replaces your current goal.",
                                   active=character and bool(settings["import_goal"]), sensitive=character)
        self._plan = Adw.SwitchRow(title="Save the plan as .build too", active=character and bool(settings["import_plan"]), sensitive=character,
                                   subtitle="Adds a second build to the list, for the game's Build Planner. The app does not need it.")
        self._notes = Adw.SwitchRow(title="Include the author's notes", subtitle="In the description of the build.", active=bool(settings["import_notes"]), visible=False)
        self._stages = Adw.SwitchRow(title="Add the levelling stages", subtitle="Tick the versions to join in the same file and the level each one starts at.",
                                     active=bool(settings["import_stages"]))
        for row in (self._notes, self._stages):
            row.connect("notify::active", lambda *_: self._changed())
        self._final = self._level_row("Chosen build")
        self._stage_rows = []  # (Suggestion, casilla, fila)
        self._stage_list = self._list(self._stages, self._final)
        self._stage_list.set_visible(False)
        self._button = Gtk.Button(label="Import", halign=Gtk.Align.CENTER, margin_top=10, margin_bottom=10, css_classes=["pill", "suggested-action"])
        self._button.connect("clicked", lambda _: self._accept())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=6, margin_bottom=18, margin_start=18, margin_end=18)
        for widget in (paste, browse, self._status, self._list(self._name, self._replace, *self._rows.values()), self._stage_list, self._list(self._notes, self._goal, self._plan)):
            box.append(widget)
        if not character:
            box.append(Gtk.Label(label="Add your character under “Character” to get a plan towards the build.", xalign=0, wrap=True, css_classes=["dimmed"]))
        self._toasts = Adw.ToastOverlay(child=Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view = Adw.ToolbarView(content=self._toasts)
        view.add_top_bar(Adw.HeaderBar())
        view.add_bottom_bar(self._button)
        self.set_child(view)
        self._refresh()

    @staticmethod
    def _list(*rows):
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for row in rows:
            box.append(row)
        return box

    def _level_row(self, title):
        row = Adw.SpinRow.new_with_range(1, MAX_LEVEL, 1)
        row.set_use_markup(False)
        row.set_title(title)
        row.set_subtitle("From level")
        row.connect("notify::value", lambda *_: self._changed())
        return row

    def _changed(self):
        if not self._filling and self._export:
            self._preview()
            self._refresh()

    def _fill_stages(self):
        """Propone las etapas anteriores al árbol elegido."""
        self._filling = True
        for _, _, row in self._stage_rows:
            self._stage_list.remove(row)
        self._stage_rows = []
        found, level = suggest_stages(self._export, self._rows["tree"].get_selected()) if self._export and len(self._export.sets["tree"]) > 1 else ([], 1)
        for number, stage in enumerate(found, 1):
            row, box = self._level_row(stage.name), Gtk.CheckButton(active=stage.fits, valign=Gtk.Align.CENTER)
            box.update_property([Gtk.AccessibleProperty.LABEL], [f"Include {stage.name}"])
            box.connect("toggled", lambda _: self._changed())
            row.set_value(stage.level)
            row.add_prefix(box)
            self._stage_list.insert(row, number)
            self._stage_rows.append((stage, box, row))
        self._final.set_value(level)
        self._stage_list.set_visible(bool(found))
        self._filling = False

    def _earlier(self):
        """Las etapas marcadas, por nivel."""
        chosen = [(int(row.get_value()), stage) for stage, box, row in self._stage_rows if box.get_active()] if self._stages.get_active() else []
        for _, _, row in self._stage_rows:
            row.set_visible(self._stages.get_active())
        self._final.set_visible(bool(chosen))
        return [Stage(stage.name, level, self._export.build(**self._export.matching(stage.tree, strict=True)))
                for level, stage in sorted(chosen, key=lambda c: c[0])]

    def _refresh(self):
        name = self._name.get_text().strip()
        self._button.set_sensitive(bool(self._data and name))
        old = self._named(name) if self._data and name else None
        self._replace.set_visible(bool(old))
        if old != self._old:  # si no, se respeta lo que haya elegido el usuario
            self._replace.set_active(bool(old and self._may_replace and same_build(old, self._data)))
        self._old = old

    def _choose_file(self):
        kinds = Gtk.FileFilter(name="Path of Building builds and codes")
        for pattern in ("*.xml", "*.txt"):
            kinds.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(chooser, result):
            try:
                file = chooser.open_finish(result)
            except GLib.Error:
                return  # cancelado
            if file.get_path():
                self.open_file(Path(file.get_path()))

        chooser = Gtk.FileDialog(title="Choose build", filters=filters)
        if POB_DATA.is_dir():
            chooser.set_initial_folder(Gio.File.new_for_path(str(POB_DATA)))
        chooser.open(self.get_root(), None, chosen)

    def open_file(self, path):
        self._paste.get_buffer().set_text("")
        try:
            text = read_text(path, (".xml", ".txt"))
        except PobError as error:
            self._load("")
            self._status.set_label(str(error))
            return
        self._load(text, path.stem)

    def _pasted(self, text):
        self._load(text)

    def _load(self, text, name=""):
        self._export = self._data = None
        self._file_name = name
        problem = ""
        if text.strip():
            try:
                self._export = Export(text)
            except PobError as error:
                problem = str(error)
        self._status.set_label(problem)
        self._fill(self._export.active if self._export else None)
        self._notes.set_visible(bool(self._export and self._export.notes))
        self._fill_stages()
        if self._export:
            self._preview()
        self._refresh()

    def _fill(self, chosen):
        """Muestra los conjuntos que se pueden elegir. Con uno solo no hay nada que preguntar."""
        self._filling = True
        for kind, row in self._rows.items():
            names = self._export.sets[kind] if chosen else []
            row.set_model(Gtk.StringList.new(names))
            row.set_visible(len(names) > 1)
            if names:
                row.set_selected(chosen[kind])
        self._filling = False

    def _selected(self, kind):
        if self._filling or not self._export:
            return
        if kind == "tree":  # las gemas y el equipo que lo acompañan
            self._filling = True
            for other, index in self._export.matching(self._rows["tree"].get_selected()).items():
                if other != "tree" and self._export.sets[other]:
                    self._rows[other].set_selected(index)
            self._filling = False
            self._fill_stages()
        self._preview()
        self._refresh()

    def _preview(self):
        chosen = {kind: row.get_selected() for kind, row in self._rows.items() if self._export.sets[kind]}
        build = self._export.build(**chosen)
        title = load_tree().ascendancies.get(load_tree().find_ascendancy(build.ascendancy), ("",))[0] or build.class_name
        try:
            earlier = self._earlier()
            self._data, notes = goal_data(build, "Imported", earlier, int(self._final.get_value()), self._export.notes if self._notes.get_active() else "")
        except PobError as error:
            self._data = None
            self._status.set_label(str(error))
            return
        notes[:0] = [f"No {what} found for “{s.name}”: they need the same name as its passive tree." for s in earlier
                     for what, there in (("skills", s.build.groups), ("gear", any(not k.startswith("Jewel") for k in s.build.equipment))) if not there]
        if earlier:
            notes.insert(0, f"{len(earlier) + 1} stages, counted together.")
        counts = [(len(self._data["passives"]), "passive"), (len(self._data["skills"]), "skill"), (len(self._data["inventory_slots"]), "item")]
        counts = ", ".join(f"{number} {word if number == 1 else f'{word}s'}" for number, word in counts)
        self._status.set_label("\n".join((f"{title or 'Unknown class'} · {counts}", *notes)))
        # El nombre que haya escrito el usuario se respeta; el sugerido, no.
        if self._name.get_text().strip() in ("", self._suggested):
            self._suggested = self._file_name or f"{title} build".strip()
            if self._name.get_text() != self._suggested:  # escribir el mismo pasa por vacío y reiniciaría «Replace»
                self._name.set_text(self._suggested)

    def _accept(self):
        data = self._data | {"name": self._name.get_text().strip()}
        if problem := self._create(data, self._goal.get_active(), self._plan.get_active(), self._replace.get_visible() and self._replace.get_active()):
            toast = Adw.Toast(use_markup=False)
            toast.set_title(problem)
            self._toasts.dismiss_all()
            self._toasts.add_toast(toast)
        else:
            self.close()
