"""Ventana principal. Nunca lee el portapapeles: el usuario pega con Ctrl+V."""
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from pathcompanion import equipment, sync
from pathcompanion.db import ROOT
from pathcompanion.item import parse_item
from pathcompanion.overlay import item_view
from pathcompanion.pob import PobError, parse_build

SLOT_ORDER = ["Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Ring 3", "Belt"]
DISCLAIMER = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."


def text_row(title, subtitle="", **properties):
    # Los textos vienen de archivos y del juego: nunca se interpretan como formato.
    row = Adw.ActionRow(use_markup=False, **properties)
    row.set_title(title)
    row.set_subtitle(subtitle)
    return row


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


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, open_db):
        super().__init__(application=app, title="PathCompanion", default_width=760, default_height=720)
        self._open_db = open_db
        self._shown = None
        self._pasted = None

        self._stack = Adw.ViewStack()
        self._character_page = Adw.Bin()
        self._stack.add_titled_with_icon(self._character_page, "character", "Personaje", "avatar-default-symbolic")
        self._stack.add_titled_with_icon(self._build_inspect_page(), "inspect", "Inspeccionar", "system-search-symbolic")
        self._stack.add_titled_with_icon(self._build_overlay_page(), "overlay", "Overlay", "preferences-desktop-keyboard-shortcuts-symbolic")

        for name, handler in (("link", self._choose_build), ("import", self._import_code),
                              ("remove", self._confirm_remove), ("about", self._about)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, handler=handler: handler())
            self.add_action(action)

        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=self._menu(), primary=True,
                                       tooltip_text="Menú principal"))
        self._toasts = Adw.ToastOverlay(child=self._stack)
        view = Adw.ToolbarView(content=self._toasts)
        view.add_top_bar(header)
        self.set_content(view)
        self.reload()
        # Al volver a la ventana se recogen los cambios guardados en Path of Building.
        self.connect("notify::is-active", lambda *_: self.is_active() and self.reload())

    @staticmethod
    def _menu():
        menu = Gio.Menu()
        characters = Gio.Menu()
        characters.append("Enlazar build de Path of Building", "win.link")
        characters.append("Importar código de Path of Building", "win.import")
        characters.append("Quitar personaje", "win.remove")
        menu.append_section(None, characters)
        general = Gio.Menu()
        general.append("Acerca de PathCompanion", "win.about")
        general.append("Salir", "app.quit")
        menu.append_section(None, general)
        return menu

    def _database(self, work):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def toast(self, text):
        toast = Adw.Toast(use_markup=False, timeout=4)
        toast.set_title(text)
        self._toasts.dismiss_all()
        self._toasts.add_toast(toast)

    # Personaje

    def reload(self):
        def load(db):
            active = equipment.active_character(db)
            warning = sync.refresh(db, active) if active else ""
            return (equipment.list_characters(db), warning,
                    equipment.load_equipment(db, active) if active else {},
                    equipment.exact_slots(db, active) if active else set())

        state = self._database(load)
        if state == self._shown:
            return
        self._shown = state
        characters, *rest = state
        self.lookup_action("remove").set_enabled(any(c[4] for c in characters))
        self._character_page.set_child(self._character_view(characters, *rest) if characters else self._welcome())

    def _welcome(self):
        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        buttons.append(Gtk.Button(label="Enlazar build guardada", action_name="win.link", css_classes=["pill", "suggested-action"]))
        buttons.append(Gtk.Button(label="Importar un código", action_name="win.import", css_classes=["pill"]))
        return Adw.StatusPage(icon_name="avatar-default-symbolic", title="Añade tu personaje", child=buttons,
                              description="Importa tu personaje en Path of Building, guarda la build y enlázala aquí.")

    def _character_view(self, characters, warning, equipped, exact):
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        page.add(group)
        active = next((c for c in characters if c[4]), None)

        selector = Adw.ComboRow(title="Personaje activo", model=Gtk.StringList.new([c[1] for c in characters]))
        selector.set_selected(characters.index(active) if active else Gtk.INVALID_LIST_POSITION)
        selector.connect("notify::selected", lambda row, _: self._activate(characters[row.get_selected()][0]))
        group.add(selector)
        if not active:
            return page
        _, _, class_name, level, _, path = active
        group.add(text_row(class_name or "Clase desconocida", f"Nivel {level}"))
        if path:
            source = text_row("Sincronizado con Path of Building", warning or path.replace(str(Path.home()), "~", 1))
            if warning:
                source.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
        else:
            source = text_row("Importado una vez", "Enlaza la build guardada para mantener el equipo al día.", activatable=True)
            source.set_action_name("win.link")
            source.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        group.add(source)

        gear = Adw.PreferencesGroup(title="Equipo", description="Elige una pieza para ver sus detalles.")
        page.add(gear)
        order = {slot: index for index, slot in enumerate(SLOT_ORDER)}
        for slot in sorted(equipped, key=lambda s: (order.get(s, len(order)), s)):
            item = equipped[slot]
            row = text_row(item.name, " · ".join(filter(None, (slot, item.base))), activatable=True)
            if slot in exact:
                row.add_suffix(Gtk.Label(label="Copiado del juego", css_classes=["dimmed", "caption"]))
            elif slot.startswith("Weapon 1"):
                row.add_suffix(Gtk.Label(label="Falta el DPS", css_classes=["warning", "caption"]))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _, item=item, slot=slot: self._show_item(item, slot))
            gear.add(row)
        if not equipped:
            gear.set_description("La build no tiene ninguna pieza equipada.")
        return page

    def _activate(self, character):
        self._database(lambda db: equipment.activate(db, character))
        # Fuera de la señal: recargar sustituye el propio selector.
        GLib.idle_add(self._reload_once)

    def _reload_once(self):
        self.reload()
        return GLib.SOURCE_REMOVE

    def _show_item(self, item, slot):
        self._dialog(slot, item_view(item), width=480, height=560)

    def _dialog(self, title, content, width=520, height=460):
        content.set_margin_top(6)
        content.set_valign(Gtk.Align.START)
        for side in ("bottom", "start", "end"):
            getattr(content, f"set_margin_{side}")(18)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=content, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        dialog = Adw.Dialog(title=title, child=view, content_width=width, content_height=height)
        dialog.present(self)
        return dialog

    def _confirm_remove(self):
        active = next((c for c in self._shown[0] if c[4]), None)
        if not active:
            return
        dialog = Adw.AlertDialog(heading=f"¿Quitar a {active[1]}?", body=(
            "Se borran de esta aplicación el personaje y su equipo guardado. "
            "No cambia nada en el juego ni en Path of Building."))
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("remove", "Quitar")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)

        def answered(_, response):
            if response != "remove":
                return

            def remove(db):
                equipment.delete_character(db, active[0])
                if others := equipment.list_characters(db):
                    equipment.activate(db, others[0][0])

            self._database(remove)
            self.reload()
            self.toast(f"{active[1]} se ha quitado")

        dialog.connect("response", answered)
        dialog.present(self)

    # Enlazar e importar

    def _choose_build(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        dialog = self._dialog("Enlazar build", box)
        builds = sync.list_builds()
        group = Adw.PreferencesGroup(title="Builds guardadas", description=(
            "El personaje tendrá el nombre de la build." if builds else
            "No hay ninguna. En Path of Building, importa tu personaje y guarda la build con su nombre."))
        for path in builds:
            folder = path.parent.name
            row = text_row(path.stem, "" if folder == "Builds" else folder, activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _, path=path: self._link(path, dialog))
            group.add(row)
        box.append(group)
        other = Gtk.Button(label="Elegir otro archivo", halign=Gtk.Align.CENTER, css_classes=["pill"])
        other.connect("clicked", lambda _: self._choose_file(dialog))
        box.append(other)

    def _choose_file(self, dialog):
        xml = Gtk.FileFilter(name="Builds de Path of Building")
        xml.add_pattern("*.xml")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(xml)

        def chosen(chooser, result):
            try:
                file = chooser.open_finish(result)
            except GLib.Error:
                return  # cancelado
            if file.get_path():
                self._link(Path(file.get_path()), dialog)

        Gtk.FileDialog(title="Elegir build", filters=filters).open(self, None, chosen)

    def _link(self, path, dialog):
        try:
            build = self._database(lambda db: sync.link(db, path.stem, path.resolve()))
        except PobError as error:
            self.toast(str(error))
            return
        self._added(path.stem, build, dialog)

    def _added(self, name, build, dialog):
        dialog.close()
        self._stack.set_visible_child_name("character")
        self.reload()
        self.toast(f"{name}: {len(build.equipment)} piezas importadas")

    def _import_code(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dialog = self._dialog("Importar código", box)
        parsed = []
        name = Adw.EntryRow(title="Nombre del personaje")
        status = Gtk.Label(xalign=0, wrap=True, css_classes=["dimmed"])
        button = Gtk.Button(label="Importar", sensitive=False, halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])

        def update(*_):
            button.set_sensitive(bool(parsed and name.get_text().strip()))

        def pasted(text):
            parsed.clear()
            status.set_label("")
            if text.strip():
                try:
                    build = parse_build(text)
                    parsed.append(build)
                    status.set_label(f"{build.ascendancy or build.class_name}, nivel {build.level}, {len(build.equipment)} piezas")
                except PobError as error:
                    status.set_label(str(error))
            update()

        def save(_):
            title = name.get_text().strip()

            def store(db):
                character = equipment.import_build(db, title, parsed[0])
                sync.unlink(db, character)

            self._database(store)
            self._added(title, parsed[0], dialog)

        name.connect("changed", update)
        button.connect("clicked", save)
        entry = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        entry.append(name)
        for widget in (entry, paste_box("Pega aquí el código con Ctrl+V", pasted)[0], status, button):
            box.append(widget)

    # Inspeccionar

    def _build_inspect_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=24, margin_bottom=24,
                      margin_start=18, margin_end=18)
        paste, self._paste_view = paste_box("Copia un objeto en el juego con Ctrl+C y pégalo aquí con Ctrl+V", self._inspect)
        self._result = Adw.Bin()
        box.append(paste)
        box.append(self._result)
        return Gtk.ScrolledWindow(child=Adw.Clamp(child=box, maximum_size=560), hscrollbar_policy=Gtk.PolicyType.NEVER)

    def _inspect(self, text):
        if not text.strip():
            return
        item = parse_item(text)
        if not item:
            self._result.set_child(Gtk.Label(
                label="Ese texto no es un objeto copiado del juego en inglés.", wrap=True, css_classes=["dimmed"]))
            return

        def load(db):
            active = equipment.active_character(db)
            warning = sync.refresh(db, active) if active else ""
            return equipment.load_equipment(db, active) if active else {}, warning, active

        equipped, warning, active = self._database(load)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(item_view(item, equipped, warning))
        slots = equipment.possible_slots(item.item_class) if active else ()
        if slots:
            buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            for slot in slots:
                button = Gtk.Button(label=f"Guardar en {slot}")
                button.connect("clicked", lambda _, slot=slot: self.toast(self.get_application().equip(item, text, slot)))
                buttons.append(button)
            box.append(buttons)
        self._result.set_child(box)
        # Deja el cuadro listo para pegar el siguiente objeto.
        GLib.idle_add(lambda: self._paste_view.get_buffer().set_text("") and False)

    # Overlay

    @staticmethod
    def _build_overlay_page():
        page = Adw.PreferencesPage()
        use = Adw.PreferencesGroup(title="En el juego", description="Pon el cursor sobre un objeto y pulsa Ctrl+C. Después:")
        use.add(text_row("Mod+X", "Muestra el objeto y lo compara con tu equipo. Se oculta a los 15 segundos."))
        use.add(text_row("Mod+Mayús+X", "Lo guarda como pieza equipada, con su DPS exacto."))
        page.add(use)
        command = ROOT / "pathcompanion"
        setup = Adw.PreferencesGroup(title="Configurar los atajos en niri", description=(
            "Copia estas líneas dentro de «binds» en tu configuración de niri. Mantén «repeat=false»: "
            "garantiza una sola lectura del portapapeles por pulsación."))
        lines = "\n".join(f'{keys} repeat=false {{ spawn "{command}" "{order}"; }}'
                          for keys, order in (("Mod+X", "inspect"), ("Mod+Shift+X", "equip")))
        setup.add(Gtk.Label(label=lines, selectable=True, wrap=True, xalign=0, css_classes=["monospace", "card", "snippet"]))
        page.add(setup)
        privacy = Adw.PreferencesGroup(title="Tu cuenta")
        privacy.add(text_row("Sin contacto con el juego", "No pulsa teclas ni accede a su proceso, memoria, archivos o pantalla."))
        privacy.add(text_row("Sin conexión a internet", "Tus datos se quedan en este ordenador. Nunca se pide tu contraseña."))
        page.add(privacy)
        return page

    def _about(self):
        Adw.AboutDialog(application_name="PathCompanion", application_icon="io.github.pathcompanion",
                        comments="Compara objetos de Path of Exile 2 con el equipo de tu personaje.\n\n" + DISCLAIMER).present(self)
