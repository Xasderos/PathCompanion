"""Ventana principal. Nunca lee el portapapeles: el usuario pega con Ctrl+V."""
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from pathcompanion import equipment, sync
from pathcompanion.builds import BuildError, default_folder, valid_folder
from pathcompanion.buildsview import BuildsPage, folder_dialog
from pathcompanion.item import parse_item
from pathcompanion.itemview import item_view, price_view, save_buttons, trade_button
from pathcompanion.plan import make_plan, phase_build
from pathcompanion.planview import PlanDialog
from pathcompanion.pob import PobError, parse_build
from pathcompanion.settings import LIMITS, load_folder, load_settings, load_text, save_folder, save_setting, save_text
from pathcompanion.shortcuts import ACTIONS, MODIFIERS, ShortcutError, Shortcuts
from pathcompanion.trade import can_search, prepare

SLOT_ORDER = ["Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Ring 3", "Belt"]
ACTION_HELP = {
    "inspect": "Tras copiar un objeto con Ctrl+C en el juego, lo compara con tu equipo, muestra sus tiers y prepara la búsqueda en trade.",
    "equip": "Tras copiar un objeto con Ctrl+C en el juego, lo guarda en tu equipo.",
    "open": "Muestra esta ventana.",
    "hide": "Quita el panel sin esperar ni usar el ratón.",
}
DISCLAIMER = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."


def text_row(title, subtitle="", **properties):
    # Los textos vienen de archivos y del juego: nunca se interpretan como formato.
    row = Adw.ActionRow(use_markup=False, **properties)
    row.set_title(title)
    row.set_subtitle(subtitle)
    return row


def combo_from_key(display, keyval, keycode, state, group):
    """Combinación en el formato de niri, o None si solo se han pulsado modificadores."""
    if (Gdk.keyval_name(keyval) or "").startswith(("Shift", "Control", "Alt", "Super", "Meta", "Hyper", "ISO_", "Caps", "Num_")):
        return None
    # niri espera la tecla sin el efecto de Mayús: «1», no «exclam».
    found, plain, *_ = display.translate_key(keycode, Gdk.ModifierType(0), group)
    name = Gdk.keyval_name(plain if found else keyval) or ""
    masks = {"Mod": Gdk.ModifierType.SUPER_MASK, "Ctrl": Gdk.ModifierType.CONTROL_MASK,
             "Alt": Gdk.ModifierType.ALT_MASK, "Shift": Gdk.ModifierType.SHIFT_MASK}
    return "+".join([m for m in MODIFIERS if m in masks and state & masks[m]] + [name.upper() if len(name) == 1 else name])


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
        super().__init__(application=app, title="PathCompanion", default_width=880, default_height=720)
        self._open_db = open_db
        self._shown = None
        self._pasted = None
        self._plan = None  # ventana del plan abierta

        self._stack = Adw.ViewStack()
        self._character_page = Adw.Bin()
        self._stack.add_titled_with_icon(self._character_page, "character", "Personaje", "avatar-default-symbolic")
        self._stack.add_titled_with_icon(self._build_inspect_page(), "inspect", "Inspeccionar", "system-search-symbolic")
        self._builds_page = BuildsPage(self, self._build_folder, self.choose_build_folder, self._show_plan)
        self._stack.add_titled_with_icon(self._builds_page, "builds", "Builds", "view-list-symbolic")
        self._shortcuts_page = Adw.Bin()
        self._stack.add_titled_with_icon(self._shortcuts_page, "shortcuts", "Atajos", "preferences-desktop-keyboard-shortcuts-symbolic")
        self._stack.add_titled_with_icon(self._build_settings_page(), "settings", "Ajustes", "preferences-system-symbolic")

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
        self._reload_all()
        # Al volver a la ventana se recogen los cambios hechos en Path of Building, en las builds o en niri.
        self.connect("notify::is-active", lambda *_: self.is_active() and self._reload_all())

    def _reload_all(self):
        self.reload()
        self._builds_page.reload()
        self._reload_shortcuts()
        if self._plan:
            self._plan.reload()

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

    def show_item(self, text, entries):
        """Continúa aquí con el objeto del panel y lo que se haya marcado y ajustado en él."""
        self._stack.set_visible_child_name("inspect")
        self._inspect(text, entries)

    def _inspect(self, text, entries=None):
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
            return equipment.load_equipment(db, active) if active else {}, warning, active, load_settings(db)

        equipped, warning, active, settings = self._database(load)
        app = self.get_application()
        entries = prepare(item, settings) if entries is None else entries
        buttons = save_buttons(equipment.possible_slots(item.item_class) if active else (),
                               lambda slot: self.toast(app.equip(item, text, slot)))
        trade = trade_button(app.market, item, entries, settings) if can_search(item, entries) else None
        self._result.set_child(item_view(item, equipped, warning, entries, price_view(app.market, item), trade, buttons))
        # Deja el cuadro listo para pegar el siguiente objeto.
        GLib.idle_add(lambda: self._paste_view.get_buffer().set_text("") and False)

    # Plan

    def _show_plan(self, path):
        character = self._database(equipment.active_character)
        if not character:
            self.toast("Añade antes tu personaje en «Personaje»: el plan parte de su estado actual.")
            return
        state = {}

        def load():
            """Rehace el plan solo si han cambiado el personaje, la build o los ajustes."""
            try:
                data = self._builds_page.load(path)
            except BuildError as error:
                if not state:
                    raise
                self._plan.toast(str(error))
                return state["shown"]

            def read(db):
                sync.refresh(db, character)
                return *equipment.load_character(db, character), load_settings(db)["phase_points"], equipment.load_quest_points(db, character), equipment.load_checks(
                    db, character, path.name)

            name, build, size, quests, checks = self._database(read)
            source = (name, build, size, quests, data)
            if state.get("source") != source:
                plan = make_plan(build, data, size, quests)
                # Una marca de un paso que ya no está en el plan no debe valer si vuelve a aparecer.
                pending = {step.key for phase in plan.phases for step in phase.steps}
                for step in checks - pending:
                    self._database(lambda db, step=step: equipment.save_check(db, character, path.name, step, False))
                state.update(source=source, data=data, plan=plan, shown=(name, plan, checks & pending))
            return state["shown"]

        def check(step, done):
            self._database(lambda db: equipment.save_check(db, character, path.name, step, done))

        def export(number):
            return self._builds_page.add_data(phase_build(state["plan"], number, state["data"]))

        def save(quests, size):
            def store(db):
                equipment.save_quest_points(db, character, quests)
                save_setting(db, "phase_points", size)

            self._database(store)
            self._phase_row.set_value(size)  # la misma opción está en «Ajustes»

        def closed(_):
            self._plan = None

        options = self._database(lambda db: (equipment.load_quest_points(db, character), load_settings(db)["phase_points"], LIMITS["phase_points"]))

        try:
            self._plan = PlanDialog(self._builds_page.load(path)["name"], load, check, export, options, save)
        except BuildError as error:
            self.toast(str(error))
            return
        self._plan.connect("closed", closed)
        self._plan.present(self)

    # Carpeta de builds

    def _build_folder(self):
        return self._database(load_folder) or default_folder()

    def choose_build_folder(self):
        folder_dialog(self, self._set_build_folder)

    def _set_build_folder(self, path):
        try:
            folder = str(valid_folder(path)) if path.strip() else ""
        except BuildError as error:
            self.toast(str(error))
            return
        # La predeterminada no se guarda, para seguir encontrándola si el juego cambia de biblioteca.
        default = default_folder()
        chosen = "" if default and folder == str(Path(default).resolve()) else folder
        self._database(lambda db: save_folder(db, chosen))
        self._folder_row.set_text(self._build_folder())
        self._builds_page.reload()

    def _build_folder_row(self):
        self._folder_row = Adw.EntryRow(title="Carpeta BuildPlanner", show_apply_button=True, text=self._build_folder())
        self._folder_row.connect("apply", lambda row: self._set_build_folder(row.get_text()))
        browse = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"], tooltip_text="Elegir carpeta")
        browse.connect("clicked", lambda _: self.choose_build_folder())
        self._folder_row.add_suffix(browse)
        return self._folder_row

    # Ajustes

    def _build_settings_page(self):
        settings = self._database(load_settings)

        def save(key, value):
            self._database(lambda db: save_setting(db, key, value))

        def switch(key, title, subtitle=""):
            row = Adw.SwitchRow(title=title, subtitle=subtitle, active=bool(settings[key]))
            row.connect("notify::active", lambda row, _: save(key, row.get_active()))
            return row

        def number(key, title, subtitle="", step=1):
            row = Adw.SpinRow.new_with_range(*LIMITS[key], step)
            row.set_title(title)
            row.set_subtitle(subtitle)
            row.set_value(settings[key])
            row.connect("notify::value", lambda row, _: save(key, row.get_value()))
            return row

        def choice(key, title, options):
            row = Adw.ComboRow(title=title, model=Gtk.StringList.new(options), selected=settings[key])
            row.connect("notify::selected", lambda row, _: save(key, row.get_selected()))
            return row

        theme = switch("system_theme", "Usar el tema del sistema",
                       "El panel y la ventana siguen los colores del escritorio. Si no, usan los propios, inspirados en Path of Exile.")
        theme.connect("notify::active", lambda *_: self.get_application().reload_theme())
        self._phase_row = number("phase_points", "Pasivas por fase del plan", "Con menos, el plan tiene más fases y cada una es más corta.")
        page = Adw.PreferencesPage()
        for title, description, rows in (
            ("Apariencia", "", (theme,)),
            ("Posición del panel", "Los cambios se aplican la próxima vez que inspecciones un objeto.", (
                choice("horizontal", "Horizontal", ["Izquierda", "Centro", "Derecha"]),
                choice("vertical", "Vertical", ["Arriba", "Centro", "Abajo"]),
                number("margin", "Distancia al borde", "En píxeles. No se aplica en el centro.", 4))),
            ("Cierre del panel", "", (
                switch("auto_hide", "Ocultar automáticamente",
                       "Si lo desactivas, el panel se queda hasta que lo cierres. Los avisos se ocultan siempre."),
                number("hide_after", "Segundos hasta ocultarse",
                       "También se aplica a los avisos. La cuenta se detiene con el ratón encima del panel."),
                switch("toggle", "Cerrar con el mismo atajo",
                       "Repetir el atajo de inspeccionar sin copiar otro objeto cierra el panel."))),
            ("Builds", "Carpeta de la que el juego lee los archivos .build. Déjala vacía para usar la predeterminada. Si no existe, se crea.",
             (self._build_folder_row(), self._phase_row)),
            ("Precios", "Las divisas y similares se consultan en poe.ninja. No se envía el objeto.", self._price_rows(switch)),
            ("Búsqueda en trade", "El botón «Buscar en trade» abre la web oficial en tu navegador. La aplicación no se conecta a ella.", (
                number("mark_best", "Modificadores marcados de entrada", "Empieza por los mejores. Con muchos a la vez apenas hay resultados."),
                switch("check_others", "Marcar implícitos, runas y encantamientos", "Si no, empiezan desmarcados."),
                switch("min_from_value", "Buscar desde el valor del objeto",
                       "Si no, cada modificador se busca desde el mínimo de su tier. En ambos casos puedes ajustarlo con la barra."),
                switch("unique_from_value", "Buscar los únicos desde tu tirada",
                       "Si no, desde el mínimo de su rango, que cumplen todas las copias."),
                number("min_percent", "Parte del valor que se pide (%)",
                       "Solo al buscar desde el valor del objeto, o si el texto copiado no incluye los rangos.", 5),
                choice("trade_status", "Vendedores", ["Compra inmediata", "Compra inmediata o en persona", "Todos"]))),
        ):
            group = Adw.PreferencesGroup(title=title, description=description)
            for row in rows:
                group.add(row)
            page.add(group)
        return page

    def _price_rows(self, switch):
        market = self.get_application().market
        saved = self._database(lambda db: load_text(db, "league"))
        names = ["", *([saved] if saved else [])]
        league = Adw.ComboRow(title="Liga", model=Gtk.StringList.new([name or "La actual" for name in names]), selected=len(names) - 1)

        def loaded(found, _age):
            for name in found or []:
                if name not in names:
                    names.append(name)
                    league.get_model().append(name)

        league.connect("notify::selected", lambda row, _: self._database(
            lambda db: save_text(db, "league", names[row.get_selected()])))

        contact = Adw.EntryRow(title="Contacto para poe.ninja (opcional)", show_apply_button=True,
                               text=self._database(lambda db: load_text(db, "contact")))
        contact.connect("apply", lambda row: self._database(lambda db: save_text(db, "contact", row.get_text())))
        online = switch("online", "Consultar precios al inspeccionar", "Si lo desactivas, la aplicación no se conecta a internet.")
        online.connect("notify::active", lambda row, _: row.get_active() and market.leagues(loaded))
        if online.get_active():
            market.leagues(loaded)
        return online, league, contact

    # Atajos

    def _reload_shortcuts(self):
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Atajos de teclado")
        page.add(group)
        try:
            shortcuts = Shortcuts()
        except ShortcutError as error:
            group.set_description(str(error))
        else:
            mod = "Super (la de Windows)" if shortcuts.mod == "super" else shortcuts.mod.capitalize()
            group.set_description(f"Funcionan en cualquier ventana. «Mod» es la tecla {mod}.")
            for action, title in ACTIONS.items():
                group.add(self._shortcut_row(shortcuts, action, title))
        privacy = Adw.PreferencesGroup(title="Tu cuenta")
        privacy.add(text_row("Sin contacto con el juego", "No pulsa teclas ni accede a su proceso, memoria, instalación o pantalla. "
                             "De sus carpetas, solo gestiona los .build de BuildPlanner."))
        privacy.add(text_row("Tus datos se quedan aquí", "Solo se conecta a poe.ninja para los precios. Nunca se pide tu contraseña."))
        page.add(privacy)
        self._shortcuts_page.set_child(page)

    def _shortcut_row(self, shortcuts, action, title):
        binds = shortcuts.for_action(action)
        foreign = [b for b in binds if not shortcuts.is_own(b)]
        help_text = ACTION_HELP[action]
        if foreign:
            help_text += f" Definido en {foreign[0].file.name}: cámbialo en ese archivo."
        if action in ("inspect", "equip") and any(b.repeats for b in binds):
            help_text += " Le falta repeat=false, necesario para leer el portapapeles una sola vez por pulsación."
        row = text_row(title, help_text)
        for bind in binds:
            row.add_suffix(Gtk.Label(label=bind.combo, css_classes=["keycap"], valign=Gtk.Align.CENTER))
        if not binds:
            row.add_suffix(Gtk.Label(label="Sin atajo", css_classes=["dimmed"]))
        if foreign:
            return row
        change = Gtk.Button(label="Cambiar" if binds else "Asignar", valign=Gtk.Align.CENTER)
        change.connect("clicked", lambda _: self._capture_shortcut(action, title))
        row.add_suffix(change)
        if binds:
            clear = Gtk.Button(icon_name="edit-clear-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                               tooltip_text=f"Quitar el atajo de {title}")
            clear.connect("clicked", lambda _: self._save_shortcut(action, None))
            row.add_suffix(clear)
        return row

    def _capture_shortcut(self, action, title):
        status = Gtk.Label(label="Pulsa la combinación nueva, o Esc para cancelar.", wrap=True,
                           justify=Gtk.Justification.CENTER, width_chars=30, max_width_chars=36)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=24)
        box.append(status)
        dialog = self._dialog(title, box, width=400, height=190)
        dialog.set_focusable(True)
        dialog.grab_focus()
        # Solo mientras el diálogo está abierto: deja ver también las teclas que niri tiene asignadas.
        surface = self.get_surface()
        surface.inhibit_system_shortcuts(None)
        dialog.connect("closed", lambda _: surface.restore_system_shortcuts())

        def pressed(controller, keyval, keycode, state):
            event = controller.get_current_event()
            combo = combo_from_key(self.get_display(), keyval, keycode, state, event.get_layout() if event else 0)
            if combo == "Escape":
                dialog.close()
            elif combo and (problem := self._save_shortcut(action, combo)):
                status.set_label(f"{problem}\nPrueba con otra, o pulsa Esc para cancelar.")
            elif combo:
                dialog.close()
            return True

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", pressed)
        dialog.add_controller(keys)

    def _save_shortcut(self, action, combo):
        """Guarda el cambio. Devuelve el motivo si no se puede."""
        try:
            # Se relee la configuración para no trabajar con datos antiguos.
            Shortcuts().save({action: combo})
        except ShortcutError as error:
            if not combo:
                self.toast(str(error))
            return str(error)
        self._reload_shortcuts()
        self.toast(f"{ACTIONS[action]}: {combo or 'sin atajo'}")
        return ""

    def _about(self):
        Adw.AboutDialog(application_name="PathCompanion", application_icon="io.github.pathcompanion",
                        comments="Compara objetos de Path of Exile 2 con el equipo de tu personaje.\n\n" + DISCLAIMER).present(self)
