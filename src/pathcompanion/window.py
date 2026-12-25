"""Ventana principal. Nunca lee el portapapeles: el usuario pega con Ctrl+V."""
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from pathcompanion import equipment, sync
from pathcompanion.item import parse_item
from pathcompanion.keyring import load_key, save_key
from pathcompanion.overlay import describe_kind, item_view, modifier_detail, price_view, search_controls
from pathcompanion.pob import PobError, parse_build
from pathcompanion.price import ranked
from pathcompanion.settings import LIMITS, load_settings, load_text, save_setting, save_text
from pathcompanion.shortcuts import ACTIONS, MODIFIERS, ShortcutError, Shortcuts

SLOT_ORDER = ["Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Ring 3", "Belt"]
ACTION_HELP = {
    "inspect": "Tras copiar un objeto con Ctrl+C en el juego, lo compara con tu equipo y prepara la búsqueda de precio.",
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
        super().__init__(application=app, title="PathCompanion", default_width=760, default_height=720)
        self._open_db = open_db
        self._shown = None
        self._pasted = None

        self._stack = Adw.ViewStack()
        self._character_page = Adw.Bin()
        self._stack.add_titled_with_icon(self._character_page, "character", "Personaje", "avatar-default-symbolic")
        self._stack.add_titled_with_icon(self._build_inspect_page(), "inspect", "Inspeccionar", "system-search-symbolic")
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
        self.reload()
        self._reload_shortcuts()
        # Al volver a la ventana se recogen los cambios hechos en Path of Building o en niri.
        self.connect("notify::is-active", lambda *_: self.is_active() and (self.reload(), self._reload_shortcuts()))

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

    def show_item(self, text, chosen):
        """Continúa aquí con el objeto del panel y los modificadores marcados en él."""
        self._stack.set_visible_child_name("inspect")
        self._inspect(text, chosen)

    def _inspect(self, text, chosen=None):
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
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        modifiers = ranked(item)
        checks, filters = search_controls(modifiers, settings, chosen)
        box.append(item_view(item, equipped, warning, modifiers=False,
                             price=price_view(self.get_application().market, item, text, settings, modifiers, checks)))
        if item.modifiers and item.rarity != "Currency":
            box.append(self._search_view(modifiers, checks, filters))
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

    @staticmethod
    def _search_view(modifiers, checks, filters):
        filters.set_selectable(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        hint = "Primero los de mejor tier y, a igual tier, mejor tirada. Desmarca los que no quieras tener en cuenta."
        if not any(m.tier is not None or m.roll is not None for m in modifiers):
            hint = "Este texto no incluye tiers ni rangos, así que se mantiene el orden del juego. Prueba a copiarlo con Ctrl+Alt+C."
        group = Adw.PreferencesGroup(title="Modificadores", description=hint)
        for check, modifier in zip(checks, modifiers):
            row = text_row("\n".join(modifier.lines) or modifier.name, describe_kind(modifier), activatable_widget=check)
            row.add_prefix(check)
            row.add_suffix(Gtk.Label(label=modifier_detail(modifier), css_classes=["number"]))
            group.add(row)
        search = Adw.PreferencesGroup(title="Para buscar en la web de trade", description=(
            "Por si quieres comprobarlo a mano en la web oficial."))
        search.add(filters)
        box.append(group)
        box.append(search)
        return box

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
                       "El panel y la ventana siguen los colores del escritorio. Si no, usan los oscuros de PathCompanion.")
        theme.connect("notify::active", lambda *_: self.get_application().reload_theme())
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
            ("Precios", "Los únicos y las divisas se consultan en poe.ninja. Los raros, en StashSage, que recibe el texto del objeto.",
             self._price_rows(switch)),
            ("Búsqueda por modificadores", "El precio se calcula con los objetos que comparten los modificadores marcados.", (
                switch("adapt", "Adaptar la búsqueda",
                       "Si hay pocos parecidos, baja el valor mínimo y descarta los modificadores menos importantes, hasta la mitad."),
                number("min_results", "Parecidos suficientes", "Con estos resultados, la búsqueda deja de adaptarse."),
                number("min_percent", "Valor mínimo (%)",
                       "Por debajo de 100, también cuentan objetos algo peores que el tuyo. Se aplica también a los filtros para trade.", 5),
                switch("check_others", "Marcar implícitos, runas y encantamientos",
                       "Si no, empiezan desmarcados."))),
            ("Precios vistos", "Los objetos raros y mágicos que inspecciones con nota de precio sirven para valorar otros. Se quedan en este equipo.", (
                switch("remember", "Recordar los precios que inspecciono"),
                number("remember_days", "Días que se conservan"),
                self._forget_row())),
        ):
            group = Adw.PreferencesGroup(title=title, description=description)
            for row in rows:
                group.add(row)
            page.add(group)
        return page

    def _forget_row(self):
        def forget(_):
            count = self.get_application().market.forget_seen()
            self.toast(f"Precios borrados: {count}")

        button = Gtk.Button(label="Borrar", valign=Gtk.Align.CENTER)
        button.connect("clicked", forget)
        row = Adw.ActionRow(title="Borrar los precios vistos")
        row.add_suffix(button)
        return row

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

        key = Adw.PasswordEntryRow(title="Clave de StashSage", show_apply_button=True)
        load_key(lambda current: current and key.set_title("Clave de StashSage (guardada)"))

        def save(row):
            text = row.get_text().strip()

            def saved_key(ok):
                if not ok:
                    self.toast("No se ha podido usar el llavero del sistema.")
                    return
                market.key_changed()
                row.set_text("")
                row.set_title("Clave de StashSage" + (" (guardada)" if text else ""))
                self.toast("Clave guardada en el llavero del sistema" if text else "Clave borrada")

            save_key(text, saved_key)

        key.connect("apply", save)
        contact = Adw.EntryRow(title="Contacto para esos servicios (opcional)", show_apply_button=True,
                               text=self._database(lambda db: load_text(db, "contact")))
        contact.connect("apply", lambda row: self._database(lambda db: save_text(db, "contact", row.get_text())))
        online = switch("online", "Consultar precios al inspeccionar", "Si lo desactivas, la aplicación no se conecta a internet.")
        online.connect("notify::active", lambda row, _: row.get_active() and market.leagues(loaded))
        if online.get_active():
            market.leagues(loaded)
        return online, league, key, contact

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
        privacy.add(text_row("Sin contacto con el juego", "No pulsa teclas ni accede a su proceso, memoria, archivos o pantalla."))
        privacy.add(text_row("Tus datos se quedan aquí", "Solo se conecta a poe.ninja y StashSage para los precios. Nunca se pide tu contraseña."))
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
