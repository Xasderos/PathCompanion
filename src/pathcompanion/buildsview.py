"""Pestaña «Builds»: lista de archivos .build y su editor."""
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from pathcompanion.art import portrait
from pathcompanion.builds import FIELDS, GENERAL, BuildError, Library, entry_summary, entry_title, field_text, set_field, snapshot
from pathcompanion.passives import load_tree
from pathcompanion.release import swap
from pathcompanion.treeview import ascendancy_name

LABELS = {
    "name": "Name", "author": "Author", "ascendancy": "Ascendancy (identifier)", "link": "Link", "description": "Description",
    "id": "Game identifier", "inventory_id": "Slot (for example, Helm1, Weapon1 or Ring1)", "unique_name": "Unique item",
    "level_interval": "Levels (for example, 1-30)", "weapon_set": "Weapon set (0, 1 or 2)",
    "slot_x": "Horizontal position in the slot", "slot_y": "Vertical position in the slot", "additional_text": "Notes",
}
LISTS = {"passives": ("Passives", "Passive"), "skills": ("Skills", "Skill"),
         "support_skills": ("Support gems", "Support gem"), "inventory_slots": ("Gear", "Item")}
MULTILINE = {"description", "additional_text"}
FOLDER_HELP = ("The game reads .build files from Documents/My Games/Path of Exile 2/BuildPlanner, "
               "inside the Proton prefix. It could not be used automatically.")


def _row(title, subtitle=""):
    # Los textos vienen de archivos: nunca se interpretan como formato.
    row = Adw.ActionRow(use_markup=False, activatable=True, title_lines=1, subtitle_lines=2)
    row.set_title(title)
    row.set_subtitle(subtitle)
    return row


def _icon_button(icon, tooltip, action):
    button = Gtk.Button(icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=["flat"])
    button.connect("clicked", lambda _: action())
    return button


def _ascendancy(identifier):
    tree = load_tree()
    return ascendancy_name(tree, identifier) if identifier in tree.ascendancies else identifier


def _listed(names):
    names = [f"“{name}”" for name in names]
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _saved_plans(plans):
    """Lo que se dice en la fila de una build de sus planes guardados: con qué nombre buscarlos en el juego."""
    kinds = [(True, "follows your phase", "follow your phase"), (False, "does not change", "do not change")]
    found = ((_listed([b.path.stem for b, follows in plans if follows == kind]), one if sum(f == kind for _, f in plans) == 1 else many)
             for kind, one, many in kinds if any(f == kind for _, f in plans))
    return " · ".join(f"In the game: {names} {what}" if n == 0 else f"{names} {what}" for n, (names, what) in enumerate(found))


def _more_button(actions):
    """Menú con las acciones menos usadas, para que el nombre de la build tenga sitio."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    popover = Gtk.Popover(child=box)
    for icon, label, action in actions:
        content = Gtk.Box(spacing=10)
        content.append(Gtk.Image(icon_name=icon))
        content.append(Gtk.Label(label=label, xalign=0))
        button = Gtk.Button(child=content, css_classes=["flat"])
        button.connect("clicked", lambda _, action=action: (popover.popdown(), action()))
        box.append(button)
    return Gtk.MenuButton(icon_name="view-more-symbolic", tooltip_text="More actions", valign=Gtk.Align.CENTER, css_classes=["flat"], popover=popover)


def folder_dialog(window, on_path):
    def chosen(chooser, result):
        try:
            file = chooser.select_folder_finish(result)
        except GLib.Error:
            return  # cancelado
        if file.get_path():
            on_path(file.get_path())

    Gtk.FileDialog(title="Choose the BuildPlanner folder").select_folder(window, None, chosen)


class BuildsPage(Adw.Bin):
    def __init__(self, window, folder, choose_folder, plan, customise, goal, set_goal, renamed, import_goal, group, item_filter):
        super().__init__()
        self._window = window
        self._folder = folder
        self._choose_folder = choose_folder
        self._plan = plan
        self._customise = customise
        self._goal = goal
        self._set_goal = set_goal
        self._renamed = renamed
        self._import_goal = import_goal
        self._group = group  # goal.Plans.group
        self._item_filter = item_filter  # window._filter_group
        self._library = None
        self._shown = None

    def reload(self):
        folder, problem, builds = self._folder(), "", []
        self._library = None
        if folder:
            try:
                self._library = Library(folder)
                builds = self._group(self._library.builds())
            except BuildError as error:
                self._library, problem = None, str(error)
        state = (folder, problem, builds, self._goal(), self._item_filter(None))
        if state == self._shown:
            return
        self._shown = state
        swap(self, self._list(builds) if self._library else self._setup(problem))

    def _setup(self, problem):
        button = Gtk.Button(label="Choose folder", halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
        button.connect("clicked", lambda _: self._choose_folder())
        return Adw.StatusPage(icon_name="pc-tome", title="Choose your builds folder", child=button,
                              description=f"{problem} {FOLDER_HELP} You can also paste the path in “Settings”.".strip())

    def _list(self, builds):
        page = Adw.PreferencesPage()
        head = Adw.PreferencesGroup(title="Build Planner builds", description=(
            "Click one to customise its gear, passives and gems, or “Plan” to bring your character closer to it. The star marks your goal: "
            "the one shown in the plan panel and used to judge items." if builds else
            "The folder is empty. Import a build from Path of Building, add a downloaded .build file or create a new one."))
        buttons = Gtk.Box(spacing=6)
        for label, action in (("Import from PoB", self._import_goal), ("Add file", self._add), ("New", self._create)):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _, action=action: action())
            buttons.append(button)
        head.add(buttons)
        page.add(head)
        if builds:
            group = Adw.PreferencesGroup()
            for build, plans in builds:
                group.add(self._build_row(build, plans))
            page.add(group)
            page.add(self._item_filter(self._goal()))
        return page

    def _build_row(self, build, plans):
        data = build.data
        if data:
            counts = [f"{len(data[kind])} {LISTS[kind][0].lower()}" for kind in ("passives", "skills") if data.get(kind)]
            about = " · ".join(filter(None, (field_text(data, "author"), _ascendancy(field_text(data, "ascendancy")), *counts)))
            row = _row(data["name"], "\n".join(filter(None, (about, _saved_plans(plans)))))
            row.set_subtitle_lines(5 if plans else 2)  # los nombres de los archivos se tienen que leer enteros
            row.connect("activated", lambda _: self._open(build.path, self._customise))
            if picture := portrait("", field_text(data, "ascendancy")):
                row.add_prefix(Adw.Clamp(maximum_size=52, width_request=52, height_request=52, overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.CENTER, css_classes=["portrait", "small"],
                                         child=Gtk.Picture(paintable=Gdk.Texture.new_from_filename(picture), content_fit=Gtk.ContentFit.COVER)))
            is_goal = build.path.name == self._goal()
            row.add_prefix(_icon_button("starred-symbolic" if is_goal else "non-starred-symbolic", "Stop using it as your goal" if is_goal else "Set as your goal",
                                        lambda: self._change_goal("" if is_goal else build.path.name, data["name"])))
            plan = Gtk.Button(label="Plan", valign=Gtk.Align.CENTER, tooltip_text="See the steps to bring your character closer to this build")
            plan.connect("clicked", lambda _: self._plan(build.path))
            plan.add_css_class("suggested-action")
            customise = Gtk.Button(label="Customise", valign=Gtk.Align.CENTER, tooltip_text="Change bases, modifiers, passives and gems before planning")
            customise.connect("clicked", lambda _: self._open(build.path, self._customise))
            row.add_suffix(customise)
            row.add_suffix(plan)
            row.add_suffix(_more_button((
                ("document-properties-symbolic", "Edit names, notes and levels", lambda: self._open(build.path, self._edit)),
                ("document-edit-symbolic", "Rename", lambda: self._rename(build)),
                ("edit-copy-symbolic", "Duplicate", lambda: self._duplicate(build.path)),
                ("user-trash-symbolic", "Delete", lambda: self._delete(build, plans)),
                *(("user-trash-symbolic", f"Delete “{saved.path.stem}”", lambda saved=saved: self._delete(saved)) for saved, _ in plans))))
        else:
            row = _row(build.path.name, build.problem)
            row.set_activatable(False)
            row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
            row.add_suffix(_icon_button("user-trash-symbolic", "Delete", lambda: self._delete(build)))
        return row

    def _run(self, work, done):
        """Hace un cambio en la carpeta. Devuelve el motivo si no se puede."""
        problem = ""
        try:
            if not self._library:
                raise BuildError("Choose the builds folder first.")
            work(self._library)
        except BuildError as error:
            problem = str(error)
        self.reload()
        self._window.toast(problem or done)
        return problem

    def _change_goal(self, name, title):
        problem = self._set_goal(name)
        self.reload()
        self._window.toast(problem or (f"{title} is now your goal" if name else "You have no goal build now"))

    def named(self, name):
        """Contenido de la build que ya tiene ese nombre de archivo, o None."""
        try:
            build = self._library and self._library.named(name)
        except BuildError:
            return None
        return build.data if build else None

    def create(self, data, replace=False):
        """Crea una build con ese contenido. Devuelve el archivo creado o lanza BuildError si no se puede. «replace» sustituye la que tenga ese nombre."""
        if not self._library:
            raise BuildError("Choose the builds folder first.")
        return self._library.replace_data(data) if replace else self._library.add_data(data)

    def _add(self):
        builds = Gtk.FileFilter(name="Path of Exile 2 builds")
        builds.add_pattern("*.build")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(builds)

        def chosen(chooser, result):
            try:
                file = chooser.open_finish(result)
            except GLib.Error:
                return  # cancelado
            if file.get_path():
                self._run(lambda library: library.add(file.get_path()), "Build added")

        Gtk.FileDialog(title="Add build", filters=filters).open(self._window, None, chosen)

    def _create(self):
        self._ask_name("New build", "Create", "", lambda name: self._run(lambda library: library.create(name), f"{name} created"))

    def _duplicate(self, path):
        self._run(lambda library: library.duplicate(path), "Build duplicated")

    def _rename(self, build):
        self._ask_name("Rename build", "Rename", build.data["name"], lambda name: self._run(
            lambda library: self._renamed(build.path.name, library.rename(build.path, name).name), f"Renamed to {name}"))

    def _ask_name(self, heading, action, name, accept):
        """Pide un nombre. «accept» devuelve el motivo si no sirve, y entonces se puede corregir."""
        entry = Adw.EntryRow(title="Name", text=name, activates_default=True)
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        box.append(entry)
        dialog = Adw.AlertDialog(heading=heading, extra_child=box, default_response="accept", close_response="cancel")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("accept", action)
        dialog.set_response_appearance("accept", Adw.ResponseAppearance.SUGGESTED)

        def changed(*_):
            text = entry.get_text().strip()
            dialog.set_response_enabled("accept", bool(text) and text != name)

        def answered(_, response):
            text = entry.get_text().strip()
            if response == "accept" and text and accept(text):
                self._ask_name(heading, action, text, accept)

        entry.connect("changed", changed)
        changed()
        dialog.connect("response", answered)
        dialog.present(self._window)
        entry.grab_focus()

    def _delete(self, build, plans=()):
        """La mueve a la papelera, con sus planes guardados."""
        name, files = build.data["name"] if build.data else build.path.name, [*(saved for saved, _ in plans), build]

        def work(library):
            for file in files:
                library.delete(file.path)

        dialog = Adw.AlertDialog(heading=f"Delete {name}?", close_response="cancel",
                                 body=f"{_listed([b.path.name for b in files])} will be moved to the bin and will no longer appear in the game.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, response: response == "delete" and self._run(
            work, f"{name} moved to the bin"))
        dialog.present(self._window)

    def _open(self, path, editor):
        try:
            build = self._library.load(path)
        except BuildError as error:
            self.reload()
            self._window.toast(str(error))
            return
        editor(build)

    def _edit(self, build):
        BuildEditor(build, self.save).present(self._window)

    def save(self, build):
        """Guarda los cambios de una build. Devuelve el motivo si no se puede."""
        return self._run(lambda library: self._renamed(build.path.name, library.save(build).name), "Build saved")

    def add_copy(self, data):
        return self._run(lambda library: library.add_data(data), f"{data['name']} created")


class BuildEditor(Adw.Dialog):
    """Edita una copia en memoria: el archivo solo cambia al pulsar «Guardar»."""

    def __init__(self, build, save):
        super().__init__(title="Edit build", content_width=560, content_height=640)
        self._build = build
        self._save_build = save
        self._original = snapshot(build.data)
        self._invalid = {}  # campo no válido -> cómo recuperar su valor anterior
        self._navigation = Adw.NavigationView()
        self._navigation.connect("popped", self._popped)
        self._save_button = Gtk.Button(label="Save", halign=Gtk.Align.CENTER, margin_top=10, margin_bottom=10,
                                       css_classes=["pill", "suggested-action"])
        self._save_button.connect("clicked", lambda _: self._save())
        self._toasts = Adw.ToastOverlay(child=self._navigation)
        view = Adw.ToolbarView(content=self._toasts)
        view.add_bottom_bar(self._save_button)
        self.set_child(view)
        self._navigation.push(self._general_page())
        self.connect("close-attempt", lambda _: self._confirm_close())
        self._changed()

    def _changed(self):
        dirty = snapshot(self._build.data) != self._original
        self._save_button.set_sensitive(dirty and not self._invalid)
        self.set_can_close(not dirty and not self._invalid)

    def _popped(self, _navigation, page):
        # Al salir de una página con un campo no válido, ese campo vuelve al valor que tenía al abrirla.
        for widget in [w for w in self._invalid if w.is_ancestor(page)]:
            self._invalid.pop(widget)()
            self._toast("An invalid value was discarded")
        self._changed()

    def _toast(self, text):
        toast = Adw.Toast(use_markup=False)
        toast.set_title(text)
        self._toasts.dismiss_all()
        self._toasts.add_toast(toast)

    def _save(self):
        if problem := self._save_build(self._build):
            self._toast(problem)
        else:
            self.force_close()

    def _confirm_close(self):
        dialog = Adw.AlertDialog(heading="Discard changes?", body="The build will stay as it was.", close_response="cancel")
        dialog.add_response("cancel", "Keep editing")
        dialog.add_response("discard", "Discard")
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, response: response == "discard" and self.force_close())
        dialog.present(self)

    def _page(self, title, *groups):
        content = Adw.PreferencesPage()
        for group in groups:
            content.add(group)
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(Adw.HeaderBar())
        return Adw.NavigationPage(title=title or "Untitled", child=view)

    def _general_page(self):
        data = self._build.data
        contents = Adw.PreferencesGroup(title="Contents")
        for kind in ("passives", "skills", "inventory_slots"):
            contents.add(self._list_row(data, kind))
        return self._page("Edit build", *self._fields(data, GENERAL), contents)

    def _list_row(self, owner, kind, changed=lambda: None):
        row = _row(LISTS[kind][0])
        count = Gtk.Label(css_classes=["dimmed", "number"])
        row.add_suffix(count)
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))

        def update():
            count.set_label(str(len(owner.get(kind, []))))
            changed()

        update()
        row.connect("activated", lambda _: self._navigation.push(self._list_page(owner, kind, update)))
        return row

    def _list_page(self, owner, kind, changed):
        plural, singular = LISTS[kind]
        group = Adw.PreferencesGroup()

        def add_row(entry):
            row = _row(entry_title(entry), entry_summary(entry))

            def update():
                row.set_title(entry_title(entry))
                row.set_subtitle(entry_summary(entry))

            def remove():
                owner[kind] = [e for e in owner[kind] if e is not entry]
                group.remove(row)
                changed()
                self._changed()

            def open_entry():
                self._navigation.push(self._entry_page(entry, kind, update))

            row.connect("activated", lambda _: open_entry())
            row.add_suffix(_icon_button("user-trash-symbolic", f"Remove {entry_title(entry)}", remove))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            group.add(row)
            return open_entry

        def add_entry():
            entry = {FIELDS[kind][0]: ""}
            owner[kind] = [*owner.get(kind, []), entry]
            open_entry = add_row(entry)
            changed()
            self._changed()
            open_entry()

        for entry in owner.get(kind, []):
            add_row(entry)
        button = Gtk.Button(label="Add", valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _: add_entry())
        group.set_title(singular if len(owner.get(kind, [])) == 1 else plural)
        group.set_header_suffix(button)
        return self._page(plural, group)

    def _entry_page(self, entry, kind, changed):
        groups = self._fields(entry, FIELDS[kind], changed)
        if kind == "skills":
            supports = Adw.PreferencesGroup()
            supports.add(self._list_row(entry, "support_skills", changed))
            groups.append(supports)
        return self._page(LISTS[kind][1], *groups)

    def _fields(self, owner, keys, changed=lambda: None):
        group = Adw.PreferencesGroup()
        groups = [group]
        for key in keys:
            if key in MULTILINE:
                groups.append(self._text_group(owner, key, changed))
            else:
                group.add(self._entry_row(owner, key, changed))
        return groups

    def _store(self, widget, owner, key, text, changed, original):
        """Guarda el valor en memoria. Devuelve el motivo si no es válido."""
        try:
            set_field(owner, key, text)
            problem = ""
            self._invalid.pop(widget, None)
        except BuildError as error:
            problem = str(error)

            def restore():
                owner.pop(key, None)
                owner.update(original)
                changed()

            self._invalid[widget] = restore
        changed()
        self._changed()
        return problem

    def _entry_row(self, owner, key, changed):
        original = {key: owner[key]} if key in owner else {}
        row = Adw.EntryRow(title=LABELS[key], text=field_text(owner, key))

        def edited(_):
            problem = self._store(row, owner, key, row.get_text(), changed, original)
            row.set_title(f"{LABELS[key]}: {problem}" if problem else LABELS[key])
            (row.add_css_class if problem else row.remove_css_class)("error")

        row.connect("changed", edited)
        return row

    def _text_group(self, owner, key, changed):
        group = Adw.PreferencesGroup(title=LABELS[key])
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                            top_margin=12, bottom_margin=12, left_margin=12, right_margin=12)
        view.update_property([Gtk.AccessibleProperty.LABEL], [LABELS[key]])
        hint = "Supports the game's formatting, such as <red>{text}." if key == "additional_text" else ""
        group.set_description(GLib.markup_escape_text(hint))
        buffer = view.get_buffer()
        original = {key: owner[key]} if key in owner else {}
        buffer.set_text(field_text(owner, key))

        def edited(_):
            problem = self._store(view, owner, key, buffer.get_text(*buffer.get_bounds(), False), changed, original)
            group.set_description(GLib.markup_escape_text(f"Cannot save: {problem}." if problem else hint))

        buffer.connect("changed", edited)
        group.add(Gtk.ScrolledWindow(child=view, height_request=120, css_classes=["card", "paste"]))
        return group
