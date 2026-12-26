"""Pestaña «Builds»: lista de archivos .build y su editor."""
from gi.repository import Adw, Gio, GLib, Gtk

from pathcompanion.builds import FIELDS, GENERAL, BuildError, Library, entry_summary, entry_title, field_text, set_field, snapshot

LABELS = {
    "name": "Nombre", "author": "Autor", "ascendancy": "Ascendencia (identificador)", "link": "Enlace", "description": "Descripción",
    "id": "Identificador del juego", "inventory_id": "Hueco (por ejemplo, Helm1, Weapon1 o Ring1)", "unique_name": "Objeto único",
    "level_interval": "Niveles (por ejemplo, 1-30)", "weapon_set": "Conjunto de armas (0, 1 o 2)",
    "slot_x": "Posición horizontal en el hueco", "slot_y": "Posición vertical en el hueco", "additional_text": "Notas",
}
LISTS = {"passives": ("Pasivas", "Pasiva"), "skills": ("Habilidades", "Habilidad"),
         "support_skills": ("Gemas de asistencia", "Gema de asistencia"), "inventory_slots": ("Equipo", "Pieza de equipo")}
MULTILINE = {"description", "additional_text"}
FOLDER_HELP = ("El juego lee los archivos .build de Documents/My Games/Path of Exile 2/BuildPlanner, "
               "dentro del prefijo de Proton. No se ha podido usar automáticamente.")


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


def folder_dialog(window, on_path):
    def chosen(chooser, result):
        try:
            file = chooser.select_folder_finish(result)
        except GLib.Error:
            return  # cancelado
        if file.get_path():
            on_path(file.get_path())

    Gtk.FileDialog(title="Elegir la carpeta BuildPlanner").select_folder(window, None, chosen)


class BuildsPage(Adw.Bin):
    def __init__(self, window, folder, choose_folder, plan):
        super().__init__()
        self._window = window
        self._folder = folder
        self._choose_folder = choose_folder
        self._plan = plan
        self._library = None
        self._shown = None

    def reload(self):
        folder, problem, builds = self._folder(), "", []
        self._library = None
        if folder:
            try:
                self._library = Library(folder)
                builds = self._library.builds()
            except BuildError as error:
                self._library, problem = None, str(error)
        state = (folder, problem, builds)
        if state == self._shown:
            return
        self._shown = state
        self.set_child(self._list(builds) if self._library else self._setup(problem))

    def _setup(self, problem):
        button = Gtk.Button(label="Elegir carpeta", halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
        button.connect("clicked", lambda _: self._choose_folder())
        return Adw.StatusPage(icon_name="folder-symbolic", title="Elige tu carpeta de builds", child=button,
                              description=f"{problem} {FOLDER_HELP} También puedes pegar la ruta en «Ajustes».".strip())

    def _list(self, builds):
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Builds del planificador", description=(
            "Pulsa una para modificarla, o «Planificar» para acercar a ella tu personaje." if builds else
            "La carpeta está vacía. Añade un archivo .build descargado o crea una build nueva."))
        buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        for label, action in (("Añadir archivo", self._add), ("Nueva", self._create)):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _, action=action: action())
            buttons.append(button)
        group.set_header_suffix(buttons)
        for build in builds:
            group.add(self._build_row(build))
        page.add(group)
        return page

    def _build_row(self, build):
        data = build.data
        if data:
            counts = [f"{len(data[kind])} {LISTS[kind][0].lower()}" for kind in ("passives", "skills") if data.get(kind)]
            row = _row(data["name"], " · ".join(filter(None, (field_text(data, "author"), field_text(data, "ascendancy"), *counts))))
            row.connect("activated", lambda _: self._edit(build.path))
            plan = Gtk.Button(label="Planificar", valign=Gtk.Align.CENTER, tooltip_text="Ver los pasos para acercar tu personaje a esta build")
            plan.connect("clicked", lambda _: self._plan(build.path))
            row.add_suffix(plan)
            row.add_suffix(_icon_button("edit-copy-symbolic", "Duplicar", lambda: self._duplicate(build.path)))
            row.add_suffix(_icon_button("document-edit-symbolic", "Renombrar", lambda: self._rename(build)))
        else:
            row = _row(build.path.name, build.problem)
            row.set_activatable(False)
            row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
        row.add_suffix(_icon_button("user-trash-symbolic", "Eliminar", lambda: self._delete(build)))
        return row

    def _run(self, work, done):
        """Hace un cambio en la carpeta. Devuelve el motivo si no se puede."""
        problem = ""
        try:
            if not self._library:
                raise BuildError("Elige primero la carpeta de builds.")
            work(self._library)
        except BuildError as error:
            problem = str(error)
        self.reload()
        self._window.toast(problem or done)
        return problem

    def load(self, path):
        """Contenido actual de una build de la carpeta."""
        if not self._library:
            raise BuildError("Elige primero la carpeta de builds.")
        return self._library.load(path).data

    def add_data(self, data):
        """Crea una build con ese contenido. Devuelve el resultado para mostrarlo."""
        try:
            if not self._library:
                raise BuildError("Elige primero la carpeta de builds.")
            path = self._library.add_data(data)
        except BuildError as error:
            return str(error)
        self.reload()
        return f"Se ha creado {path.name}"

    def _add(self):
        builds = Gtk.FileFilter(name="Builds de Path of Exile 2")
        builds.add_pattern("*.build")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(builds)

        def chosen(chooser, result):
            try:
                file = chooser.open_finish(result)
            except GLib.Error:
                return  # cancelado
            if file.get_path():
                self._run(lambda library: library.add(file.get_path()), "Build añadida")

        Gtk.FileDialog(title="Añadir build", filters=filters).open(self._window, None, chosen)

    def _create(self):
        self._ask_name("Nueva build", "Crear", "", lambda name: self._run(lambda library: library.create(name), f"{name} se ha creado"))

    def _duplicate(self, path):
        self._run(lambda library: library.duplicate(path), "Build duplicada")

    def _rename(self, build):
        self._ask_name("Renombrar build", "Renombrar", build.data["name"], lambda name: self._run(
            lambda library: library.rename(build.path, name), f"Ahora se llama {name}"))

    def _ask_name(self, heading, action, name, accept):
        """Pide un nombre. «accept» devuelve el motivo si no sirve, y entonces se puede corregir."""
        entry = Adw.EntryRow(title="Nombre", text=name, activates_default=True)
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        box.append(entry)
        dialog = Adw.AlertDialog(heading=heading, extra_child=box, default_response="accept", close_response="cancel")
        dialog.add_response("cancel", "Cancelar")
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

    def _delete(self, build):
        name = build.data["name"] if build.data else build.path.name
        dialog = Adw.AlertDialog(heading=f"¿Eliminar {name}?", close_response="cancel",
                                 body=f"El archivo «{build.path.name}» se moverá a la papelera y dejará de aparecer en el juego.")
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("delete", "Eliminar")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, response: response == "delete" and self._run(
            lambda library: library.delete(build.path), f"{name} está en la papelera"))
        dialog.present(self._window)

    def _edit(self, path):
        try:
            build = self._library.load(path)
        except BuildError as error:
            self.reload()
            self._window.toast(str(error))
            return
        BuildEditor(build, self._save).present(self._window)

    def _save(self, build):
        return self._run(lambda library: library.save(build), "Build guardada")


class BuildEditor(Adw.Dialog):
    """Edita una copia en memoria: el archivo solo cambia al pulsar «Guardar»."""

    def __init__(self, build, save):
        super().__init__(title="Modificar build", content_width=560, content_height=640)
        self._build = build
        self._save_build = save
        self._original = snapshot(build.data)
        self._invalid = {}  # campo no válido -> cómo recuperar su valor anterior
        self._navigation = Adw.NavigationView()
        self._navigation.connect("popped", self._popped)
        self._save_button = Gtk.Button(label="Guardar", halign=Gtk.Align.CENTER, margin_top=10, margin_bottom=10,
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
            self._toast("Se ha descartado un valor no válido")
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
        dialog = Adw.AlertDialog(heading="¿Descartar los cambios?", body="La build se quedará como estaba.", close_response="cancel")
        dialog.add_response("cancel", "Seguir editando")
        dialog.add_response("discard", "Descartar")
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, response: response == "discard" and self.force_close())
        dialog.present(self)

    def _page(self, title, *groups):
        content = Adw.PreferencesPage()
        for group in groups:
            content.add(group)
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(Adw.HeaderBar())
        return Adw.NavigationPage(title=title or "Sin nombre", child=view)

    def _general_page(self):
        data = self._build.data
        contents = Adw.PreferencesGroup(title="Contenido")
        for kind in ("passives", "skills", "inventory_slots"):
            contents.add(self._list_row(data, kind))
        return self._page("Modificar build", *self._fields(data, GENERAL), contents)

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
            row.add_suffix(_icon_button("user-trash-symbolic", f"Quitar {entry_title(entry)}", remove))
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
        button = Gtk.Button(label="Añadir", valign=Gtk.Align.CENTER)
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
        hint = "Admite el formato del juego, como <red>{texto}." if key == "additional_text" else ""
        group.set_description(GLib.markup_escape_text(hint))
        buffer = view.get_buffer()
        original = {key: owner[key]} if key in owner else {}
        buffer.set_text(field_text(owner, key))

        def edited(_):
            problem = self._store(view, owner, key, buffer.get_text(*buffer.get_bounds(), False), changed, original)
            group.set_description(GLib.markup_escape_text(f"No se puede guardar: {problem}." if problem else hint))

        buffer.connect("changed", edited)
        group.add(Gtk.ScrolledWindow(child=view, height_request=120, css_classes=["card", "paste"]))
        return group
