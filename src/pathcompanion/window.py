"""Ventana principal. Nunca lee el portapapeles: el usuario pega con Ctrl+V."""
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from pathcompanion import autostart, equipment, sync
from pathcompanion.builds import BuildError, default_folder, valid_folder
from pathcompanion.buildsview import BuildsPage, folder_dialog
from pathcompanion.characterview import CharacterView
from pathcompanion.craftguide import BUDGETS
from pathcompanion.db import IS_WORKTREE
from pathcompanion.goal import price_recipe
from pathcompanion.goalview import GoalEditor
from pathcompanion.importview import ImportDialog, paste_box
from pathcompanion.item import parse_item
from pathcompanion.itemview import comparison_view, item_view, price_view, sample_search, trade_button
from pathcompanion.planview import PlanDialog
from pathcompanion.lootfilter import FILE, LEVELS
from pathcompanion.pob import PobError, parse_build
from pathcompanion.release import release_dialogs, swap
from pathcompanion.settings import LIMITS, load_folder, load_settings, load_text, save_folder, save_setting, save_text
from pathcompanion.shortcuts import ACTIONS, MODIFIERS, ShortcutError, Shortcuts
from pathcompanion.trade import Search, can_search, prepare

ACTION_HELP = {
    "inspect": "After you copy an item in game with Ctrl+C, shows its tiers, compares it with your plan or gear and prepares the trade search. Press it again to close it.",
    "equip": "After you copy an item in game with Ctrl+C, saves it as equipped.",
    "plan": "Shows the steps towards your goal build over the game. Press it again to hide them. Choose the goal under “Builds”.",
    "open": "Shows this window.",
    "hide": "Dismisses the item panel or, if there is none, the plan.",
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


# Pestañas, en su orden: nombre interno, texto e icono. También forman el menú del icono de la barra.
TABS = {"character": ("Character", "pc-character"), "inspect": ("Inspect", "pc-inspect"), "builds": ("Builds", "pc-tome"),
        "shortcuts": ("Shortcuts", "pc-keys"), "settings": ("Settings", "pc-cog")}


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, open_db):
        super().__init__(application=app, title="PathCompanion", default_width=1180, default_height=880)
        self._open_db = open_db
        self._shown = None
        self._pasted = None
        self._plan = None  # ventana del plan abierta

        self._stack = Adw.ViewStack(enable_transitions=True, transition_duration=220)
        self._character_page = Adw.Bin()
        self._add_tab(self._character_page, "character")
        self._add_tab(self._build_inspect_page(), "inspect")
        self._builds_page = BuildsPage(self, self._build_folder, self.choose_build_folder, self._show_plan, self._customise,
                                       app.plans.goal, self._set_goal, self._build_renamed, self._import_goal, app.plans.group, self._filter_group)
        self._add_tab(self._builds_page, "builds")
        self._shortcuts_page = Adw.Bin()
        self._add_tab(self._shortcuts_page, "shortcuts")
        self._add_tab(self._build_settings_page(), "settings")

        for name, handler in (("link", self._choose_build), ("update", self._open_pob), ("import", self._import_code),
                              ("remove", self._confirm_remove), ("about", self._about)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, handler=handler: handler())
            self.add_action(action)

        switcher = Adw.ViewSwitcher(stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header = Adw.HeaderBar(title_widget=switcher)
        # En una ventana estrecha, el nombre de cada pestaña va debajo de su icono.
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 900px"))
        narrow.add_setter(switcher, "policy", Adw.ViewSwitcherPolicy.NARROW)
        self.add_breakpoint(narrow)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=self._menu(), primary=True,
                                       tooltip_text="Main menu"))
        self._toasts = Adw.ToastOverlay(child=self._stack)
        view = Adw.ToolbarView(content=self._toasts)
        view.add_top_bar(header)
        self.set_content(view)
        self._dialogs = release_dialogs(self)
        self._pob = None  # el Path of Building que ha abierto esta ventana
        self._updating = None  # (personaje, versión de su build) al abrirlo, para avisar cuando cambie
        self._reload_all()
        # Al volver a la ventana se recogen los cambios hechos en Path of Building, en las builds o en niri.
        self.connect("notify::is-active", lambda *_: self.is_active() and self._reload_all())

    def _add_tab(self, page, name):
        self._stack.add_titled_with_icon(page, name, *TABS[name])

    def show_tab(self, name):
        self._stack.set_visible_child_name(name)

    def reopen(self):
        """La deja como recién creada antes de volver a enseñarla. Lo demás se pone al día al activarse."""
        self._stack.set_visible_child_name("character")
        self._load_leagues()

    def _reload_all(self):
        self.reload()
        self._builds_page.reload()
        self._reload_shortcuts()
        if self._plan:
            self._plan.reload()
        self.get_application().filter_updates.check()

    @staticmethod
    def _menu():
        menu = Gio.Menu()
        characters = Gio.Menu()
        characters.append("Link Path of Building build", "win.link")
        characters.append("Import Path of Building code", "win.import")
        characters.append("Remove character", "win.remove")
        menu.append_section(None, characters)
        general = Gio.Menu()
        general.append("About PathCompanion", "win.about")
        general.append("Quit", "app.quit")
        menu.append_section(None, general)
        return menu

    def _database(self, work):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def toast(self, text, seconds=4):
        toast = Adw.Toast(use_markup=False, timeout=seconds)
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
                    equipment.exact_slots(db, active) if active else set(),
                    equipment.load_character(db, active)[1] if active else None,
                    equipment.load_quest_points(db, active) if active else None)

        state = self._database(load)
        self.get_application().watch_build()  # el personaje activo o su enlace pueden ser otros
        self._confirm_update(state[1])
        if state == self._shown:
            return
        self._shown = state
        characters, *rest = state
        self.lookup_action("remove").set_enabled(any(c[4] for c in characters))
        swap(self._character_page, self._character_view(characters, *rest) if characters else self._welcome())

    def _open_pob(self):
        if self._pob and self._pob.poll() is None:
            self.toast("Path of Building is already open.")
            return
        try:
            self._pob = sync.open_pob()
        except PobError as error:
            self.toast(str(error))
            return

        def version(db):
            active = equipment.active_character(db)
            return active, sync.linked_version(db, active)

        self._updating = self._database(version)
        self.toast("In Path of Building, import passives and items, save the build and come back here.", 15)

    def _confirm_update(self, warning):
        if not self._updating or warning:
            return
        character, before = self._updating
        if self._database(lambda db: sync.linked_version(db, character)) != before:
            self._updating = None
            self.toast("Character updated from Path of Building.")

    def _welcome(self):
        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        buttons.append(Gtk.Button(label="Link saved build", action_name="win.link", css_classes=["pill", "suggested-action"]))
        buttons.append(Gtk.Button(label="Import a code", action_name="win.import", css_classes=["pill"]))
        return Adw.StatusPage(icon_name="pc-character", title="Add your character", child=buttons,
                              description="Import your character in Path of Building, save the build and link it here.")

    def _character_view(self, characters, warning, _equipped, exact, me, quests):
        active = next((c for c in characters if c[4]), None)
        if active:
            return CharacterView(characters, active, warning, me, exact, quests, self._activate, self._show_item)
        group = Adw.PreferencesGroup(title="Choose your character")
        for character in characters:
            row = text_row(character[1], f"Level {character[3]} {character[2]}", activatable=True)
            row.connect("activated", lambda _, character=character: self._activate(character[0]))
            group.add(row)
        page = Adw.PreferencesPage()
        page.add(group)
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
        dialog = Adw.AlertDialog(heading=f"Remove {active[1]}?", body=(
            "This deletes the character and its saved gear from this app. "
            "Nothing changes in the game or in Path of Building."))
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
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
            self.toast(f"{active[1]} removed")

        dialog.connect("response", answered)
        dialog.present(self)

    # Enlazar e importar

    def _choose_build(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        dialog = self._dialog("Link build", box)
        builds = sync.list_builds()
        group = Adw.PreferencesGroup(title="Saved builds", description=(
            "The character takes the name of the build." if builds else
            "There are none. In Path of Building, import your character and save the build under its name."))
        for path in builds:
            folder = path.parent.name
            row = text_row(path.stem, "" if folder == "Builds" else folder, activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _, path=path: self._link(path, dialog))
            group.add(row)
        box.append(group)
        other = Gtk.Button(label="Choose another file", halign=Gtk.Align.CENTER, css_classes=["pill"])
        other.connect("clicked", lambda _: self._choose_file(dialog))
        box.append(other)

    def _choose_file(self, dialog):
        xml = Gtk.FileFilter(name="Path of Building builds")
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

        Gtk.FileDialog(title="Choose build", filters=filters).open(self, None, chosen)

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
        self.toast(f"{name}: {len(build.equipment)} items imported")

    def _import_code(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dialog = self._dialog("Import code", box)
        parsed = []
        name = Adw.EntryRow(title="Character name")
        status = Gtk.Label(xalign=0, wrap=True, css_classes=["dimmed"])
        button = Gtk.Button(label="Import", sensitive=False, halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])

        def update(*_):
            button.set_sensitive(bool(parsed and name.get_text().strip()))

        def pasted(text):
            parsed.clear()
            status.set_label("")
            if text.strip():
                try:
                    build = parse_build(text)
                    parsed.append(build)
                    status.set_label(f"{build.ascendancy or build.class_name}, level {build.level}, {len(build.equipment)} items")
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
        for widget in (entry, paste_box("Paste the code here with Ctrl+V", pasted)[0], status, button):
            box.append(widget)

    # Inspeccionar

    def _build_inspect_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=24, margin_bottom=24,
                      margin_start=18, margin_end=18)
        paste, self._paste_view = paste_box("Copy an item in game with Ctrl+C and paste it here with Ctrl+V", self._inspect)
        self._result = Adw.Bin()
        box.append(paste)
        box.append(self._result)
        return Gtk.ScrolledWindow(child=Adw.Clamp(child=box, maximum_size=560), hscrollbar_policy=Gtk.PolicyType.NEVER)

    def show_item(self, text, search):
        """Continúa aquí con el objeto del panel y lo que se haya marcado y ajustado en él."""
        self._stack.set_visible_child_name("inspect")
        self._inspect(text, search)

    def _inspect(self, text, search=None):
        if not text.strip():
            return
        item = parse_item(text)
        if not item:
            swap(self._result, Gtk.Label(
                label="That text is not an item copied from the English game client.", wrap=True, css_classes=["dimmed"]))
            return

        def load(db):
            active = equipment.active_character(db)
            warning = sync.refresh(db, active) if active else ""
            return equipment.load_equipment(db, active) if active else None, warning, load_settings(db)

        equipped, warning, settings = self._database(load)
        app = self.get_application()
        search = search or Search(item, prepare(item, settings))
        first = 3 if app.resumes(item, settings) else settings["compare_first"]

        def save(slot):
            self.toast(app.equip(item, text, slot))
            self._inspect(text, search)  # ya se compara con el equipo nuevo

        trade = trade_button(app.market, search, settings) if can_search(item, search.entries) else None
        swap(self._result, item_view(item, warning, search, price_view(app.market, item), trade, comparison_view(
            item, equipped, (lambda: app.judge(item)) if settings["judge"] else None, lambda: app.plans.wear_checks(item), save, first,
            keep=app.keeper(item, text) if settings["kept_items"] else None, weapons=lambda: app.plans.weapon_placements(item),
            guide=app.guide(item, settings))))
        # Deja el cuadro listo para pegar el siguiente objeto.
        GLib.idle_add(lambda: self._paste_view.get_buffer().set_text("") and False)

    # Editor de la build objetivo

    def _customise(self, build):
        def worn(db):
            active = equipment.active_character(db)
            return equipment.load_equipment(db, active) if active else {}

        page = self._builds_page
        GoalEditor(build, page.save, page.add_copy, lambda: self._show_plan(build.path), self._database(worn)).present(self)

    # Importar una build de Path of Building como objetivo

    def _import_goal(self):
        character, settings = self._database(lambda db: (equipment.active_character(db), load_settings(db)))
        ImportDialog(self._create_goal, self._builds_page.named, bool(character), settings).present(self)

    def _create_goal(self, data, as_goal, with_plan, replace):
        """Crea la build y, si se pide, la marca como objetivo y guarda su plan. Devuelve el motivo si no se ha creado nada."""
        page, plans = self._builds_page, self.get_application().plans
        try:
            path = page.create(data, replace)
        except BuildError as error:
            return str(error)
        done, problem = [path.name], self._set_goal(path.name) if as_goal else ""
        if with_plan:
            try:
                done.append(plans.save_file(path.name, replace=replace)[0].name)
            except BuildError as error:
                problem = problem or f"The plan could not be saved: {error}"
        page.reload()
        if self._database(equipment.active_character):
            self._show_plan(path)
        (self._plan or self).toast(" · ".join(filter(None, (f"{' and '.join(done)} {'updated' if replace else 'created'}", problem))))
        return ""

    # Filtro de objetos

    def _filter_group(self, goal):
        """Los controles del filtro para la build objetivo, o solo su estado si «goal» es None."""
        plans = self.get_application().plans
        exists, version = plans.filter_state()
        level = self._database(load_settings)["filter_level"]
        if goal is None:
            return exists, version, level
        group = Adw.PreferencesGroup(title="Item filter", description=(
            "NeverSink's filter, with what your goal build still needs highlighted in green. Everything else looks and hides as in the original."))
        strictness = Adw.ComboRow(title="Strictness", subtitle="How much NeverSink hides. The stricter, the fewer items.", model=Gtk.StringList.new(LEVELS), selected=level)
        strictness.connect("notify::selected", lambda row, _: self._set_filter_level(row.get_selected()))
        group.add(strictness)
        status = {"": "Not created yet.", "own": f"Saved as {FILE}. Choose it in the game under Options, Item Filter, and reload it there after each change.",
                  "changed": f"{FILE} was changed outside the app, so it is not updated. Replacing it moves that one to the bin."}[exists]
        row = text_row("Filter for your goal build" if goal else "Press the star of a build first", f"{status} Based on version {version}." if version else status)
        row.set_subtitle_lines(4)
        if exists:
            remove = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Delete the filter", valign=Gtk.Align.CENTER, css_classes=["flat"])
            remove.connect("clicked", lambda _: self._change_filter(plans.remove_filter, f"{FILE} moved to the bin"))
            row.add_suffix(remove)
        save = Gtk.Button(label={"": "Create", "own": "Update", "changed": "Replace"}[exists], valign=Gtk.Align.CENTER, sensitive=bool(goal))
        save.connect("clicked", lambda _: self._change_filter(plans.save_filter, f"{FILE} saved. Reload it in the game's options"))
        row.add_suffix(save)
        group.add(row)
        return group

    def _change_filter(self, work, done):
        try:
            work()
        except BuildError as error:
            self.toast(str(error))
            return
        self.toast(done)
        self.get_application().filter_updates.check()
        GLib.idle_add(self._reload_builds)  # fuera de la señal: sustituye el propio botón

    def filter_updated(self, text):
        self.toast(text, 8)
        self._reload_builds()

    def _reload_builds(self):
        self._builds_page.reload()
        return GLib.SOURCE_REMOVE

    def _set_filter_level(self, level):
        self._database(lambda db: save_setting(db, "filter_level", level))
        plans = self.get_application().plans
        if plans.filter_state()[0] == "own":
            self._change_filter(plans.save_filter, f"{FILE} is now {LEVELS[level].lower()}. Reload it in the game's options")
        else:
            GLib.idle_add(self._reload_builds)

    # Plan

    def _show_plan(self, path):
        if self._plan:
            return
        character = self._database(equipment.active_character)
        if not character:
            self.toast("Add your character under “Character” first: the plan starts from its current state.")
            return
        app, name = self.get_application(), Path(path).name
        shown = []

        def load():
            try:
                shown[:] = [app.plans.load(name, character)]
            except BuildError as error:
                if not shown:
                    raise
                self._plan.toast(str(error))
            return shown[0]

        def follow():
            if problem := app.plans.follow(name, character):
                (self._plan or self).toast(problem)

        def check(keys, done):
            app.plans.check(name, keys, done, character)
            follow()
            app.refresh_plan()

        def postpone(keys, postponed):
            app.plans.postpone(name, keys, postponed, character)
            follow()
            app.refresh_plan()

        def dismiss():
            app.plans.dismiss(name, character)
            app.refresh_plan()

        def drop(fit):
            app.plans.keep(fit.item, fit.raw, False, character)
            follow()
            app.refresh_plan()

        def export():
            try:
                path, existed = app.plans.save_file(name, character)
            except BuildError as error:
                return str(error)
            self._builds_page.reload()
            follows = ". It will follow the phase you are in" if shown[0].settings["plan_follow"] else ""
            return f"{path.name} {'updated' if existed else 'created'}{follows}"

        def trade(item, state):
            return sample_search(app.market, item, self._database(load_settings), state)

        def save(quests, size, direct):
            def store(db):
                equipment.save_quest_points(db, character, quests)
                save_setting(db, "phase_points", size)
                equipment.save_direct(db, character, name, direct)

            self._database(store)
            self._phase_row.set_value(size)  # la misma opción está en «Ajustes»
            follow()
            app.refresh_plan()

        def closed(_):
            self._plan = None

        options = self._database(lambda db: (equipment.load_quest_points(db, character), load_settings(db)["phase_points"], LIMITS["phase_points"],
                                             equipment.load_direct(db, character, name)))

        try:
            load()
            self._plan = PlanDialog(shown[0].data["name"], load, check, postpone, dismiss, export, trade,
                                    lambda recipe, done: price_recipe(app.market, recipe, done), options, save, drop)
        except BuildError as error:
            self.toast(str(error))
            return
        follow()  # con lo que haya cambiado en Path of Building desde la última vez
        if old := app.plans.unlinked(name, character):
            self._plan.toast(f"{old} is from an earlier version and does not follow your phase. Press “Save .build” to update it")
        self._plan.connect("closed", closed)
        self._plan.present(self)

    # Build objetivo

    def show_goal(self):
        """Abre el plan de la build objetivo."""
        self._stack.set_visible_child_name("builds")
        if goal := self.get_application().plans.goal():
            self._show_plan(goal)

    def reload_plan(self):
        if self._plan:
            self._plan.reload()

    def _set_goal(self, name):
        def store(db):
            character = equipment.active_character(db)
            if not character:
                return "Add your character under “Character” first."
            equipment.save_goal(db, character, name)
            return ""

        problem = self._database(store)
        self.get_application().refresh_plan()
        return problem or self.get_application().plans.follow_filter()

    def _build_renamed(self, old, new):
        self._database(lambda db: equipment.rename_build(db, old, new))
        self.get_application().refresh_plan()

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
        self._folder_row = Adw.EntryRow(title="BuildPlanner folder", show_apply_button=True, text=self._build_folder())
        self._folder_row.connect("apply", lambda row: self._set_build_folder(row.get_text()))
        browse = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"], tooltip_text="Choose folder")
        browse.connect("clicked", lambda _: self.choose_build_folder())
        self._folder_row.add_suffix(browse)
        return self._folder_row

    # Ajustes

    def _build_settings_page(self):
        settings = self._database(load_settings)

        def save(key, value):
            self._database(lambda db: save_setting(db, key, value))
            if key in ("pictures", "online") and (shown := self.get_application().pictures):
                shown.reload()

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

        theme = switch("system_theme", "Use system theme",
                       "The panel and window follow your desktop colours. Otherwise they use their own, inspired by Path of Exile.")
        animations = switch("animations", "Animations", "Transitions between pages and effects on buttons and panels.")
        for row in (theme, animations):
            row.connect("notify::active", lambda *_: self.get_application().reload_theme())
        self._phase_row = number("phase_points", "Passives per plan phase", "Fewer passives means more, shorter phases.")
        copies = switch("copy_inspects", "Inspect with Ctrl+C alone",
                        "Shows the panel as soon as you copy an item in Path of Exile 2, without a second shortcut. While it is on, the app is told when "
                        "the clipboard changes and reads it once per copy, only with the game window focused. What you copy elsewhere is not read. "
                        "Needs niri and the game on Steam. GGG allows one clipboard read per key press, but does not mention this method.")

        def watch(*_):
            if not self.get_application().watch_copies():
                self.toast("The clipboard cannot be watched: wl-clipboard or util-linux is missing.")

        copies.connect("notify::active", watch)
        follow = switch("watch_build", "Follow the linked build",
                        "When you save it in Path of Building, your character, the plan and its .build are updated at once. Otherwise, when you next inspect an item or "
                        "return to this window. Only that file is watched. You still import and save there yourself.")
        follow.connect("notify::active", lambda *_: self.get_application().watch_build())
        login = Adw.SwitchRow(title="Start when you log in", subtitle="In the background, so that the shortcuts and Ctrl+C work without opening the app first.",
                              active=autostart.enabled(), sensitive=not IS_WORKTREE)
        login.connect("notify::active", self._start_at_login)
        page = Adw.PreferencesPage()
        for title, description, rows in (
            ("Appearance", "", (theme, animations)),
            ("Startup", "", (login,)),
            ("Your character", "", (follow,)),
            ("Inspecting items", "", (copies,)),
            ("Panel position", "Changes apply the next time you inspect an item.", (
                choice("horizontal", "Horizontal", ["Left", "Centre", "Right"]),
                choice("vertical", "Vertical", ["Top", "Centre", "Bottom"]),
                number("margin", "Distance from the edge", "In pixels. Does not apply when centred.", 4))),
            ("Mouse", "For the item and plan panels.", (
                number("free_mouse", "Seconds to reach the panel",
                       "The game can keep the mouse from entering a panel. When one opens, the mouse is freed until you enter it, click or this time passes. "
                       "Meanwhile the game does not receive the mouse. 0 turns it off."),)),
            ("Closing the panel", "", (
                switch("auto_hide", "Hide automatically",
                       "When off, the panel stays until you close it. Messages always hide."),
                number("hide_after", "Seconds until hidden",
                       "Also applies to messages. The countdown pauses while the mouse is over the panel."),
                choice("toggle", "Repeat the shortcut or copy to close", ["Off", "Always", "Unless you copied another item"]))),
            ("Comparing items", "What you see when you inspect an item. The buttons on it switch between them.", (
                choice("compare_first", "Compare at once", ["Nothing", "With the plan", "With your gear", "How to craft it"]),
                switch("judge", "Compare with the plan", "Adds a button that says whether the item is worth wearing at some point of your plan, even for a while."),
                switch("kept_items", "Keep items for the plan", "When the item helps your goal build, offers to keep it. The plan then says when to equip it."))),
            ("Builds", "Folder the game reads .build files from. Leave empty to use the default. It is created if missing.",
             (self._build_folder_row(),)),
            ("Import from Path of Building", "What is ticked by default when you import a build under “Builds”.", (
                switch("import_goal", "Set as your goal", "The plan panel and the item verdicts will use it."),
                switch("import_stages", "Add the levelling stages", "Joins the earlier versions of the build in the same file, each with its levels."),
                switch("import_notes", "Include the author's notes", "They go in the description of the build."),
                switch("import_replace", "Replace the version you already have", "When you import the same build again. Keeps its star and the steps you ticked."),
                switch("import_plan", "Save the plan as .build too", "Adds a file for the game's Build Planner, shown as part of the build. The app does not need it."))),
            ("Plan panel", "Shows the steps towards your goal build over the game. Set its shortcut under “Shortcuts”.", (
                choice("plan_horizontal", "Horizontal", ["Left", "Centre", "Right"]),
                choice("plan_vertical", "Vertical", ["Top", "Centre", "Bottom"]),
                switch("plan_advance", "Move on when a phase is done", "When you tick its last step, the panel shows the next phase you can work on."))),
            ("Plan", "How the steps towards a build are ordered. Applies when you open a plan.", (
                self._phase_row,
                number("plan_ahead", "Levels to plan ahead", "What to spend each of your next levels on, whatever phase you are in. 0 hides it."),
                number("resist_goal", "Elemental resistance goal (%)",
                       "The plan fixes these before anything else. 75 means your maximum, higher or lower if your gear or passives change it. "
                       "Until level 65 it asks for less and rises slowly. 0 leaves them out.", 5),
                switch("stand_ins", "Suggest stand-in gear", "Easier rare items with similar stats, until you get the ones in the build."),
                switch("keep_stats", "Do not lose what you have",
                       "When the plan asks you to replace a piece, its search and recipe also ask for the resistances, damage and attributes the old one gives, as long as they fit."),
                choice("hard_uniques", "Uniques to leave for last", ["None", "Tier 0", "Tiers 0 and 1", "Tiers 0 to 2"]),
                number("unique_options", "Easier uniques to suggest", "Similar ones of lower rarity, until you get the one in the build. 0 hides them."),
                switch("plan_follow", "Saved plan follows your phase",
                       "The .build of the plan shows the phase you are in and is updated as you tick steps or equip items. Otherwise it shows every phase at once and each save is a new file."),
                switch("plan_only_next", "Light up only what to do next",
                       "In that .build, the tree shows the next passives to take and to refund, instead of also lighting the ones you already have."),
                switch("filter_follow", "Item filter follows the plan",
                       "The filter you create under “Builds” is updated as you get what your build needs. Reload it in the game to see the changes."),
                switch("filter_updates", "Keep NeverSink's filter up to date",
                       "Once you have created your item filter, looks for a new version on GitHub at most once a day while you use the app."),
                switch("early_tree", "Change the tree first when it pays off",
                       "When your passives can give the attributes your gear and gems need, now or later, those changes come before looking for them on gear."),
                switch("plan_runes", "Include runes", "Cheap ones for the gear you wear now, and the ones in the build at the end."),
                switch("plan_anoints", "Include anoints", "When to anoint your amulet and with what. If the one in the build is rare, two cheap ones until then."),
                number("gear_match", "Match to count gear as done (%)",
                       "A rare item completes its step when it has this much of every modifier the build asks for.", 5),
                switch("crafting", "Explain how to craft gear",
                       "Adds the crafting steps and their odds to the rare items in the plan, and a step-by-step guide when you inspect an item."),
                choice("craft_budget", "Crafting budget per item", [f"{value:,} Exalted Orbs" if value else "No limit" for value in BUDGETS]),
                switch("craft_relaxed", "Settle for less at low levels", "The crafting guide accepts lower tiers while you level, because you will replace the item soon."),
                switch("craft_by_base", "Spend more on rarer bases", "The crafting guide uses your whole budget on rare bases and only part of it on common ones. Market prices do not count."),
                switch("craft_corrupt", "Say when to corrupt", "When an item is finished, the crafting guide says whether a Vaal Orb is worth the risk."),
                switch("craft_by_price", "Choose recipes by price",
                       "Uses poe.ninja to find the cheapest recipe and its cost. Otherwise recipes use the materials that are easiest to find yourself."),
                number("lineage_level", "Level for lineage support gems",
                       "They cannot be engraved from uncut gems. The plan leaves them for last, from this level on."),
                number("third_socket", "Level for three support sockets", "From this level the plan counts on three support gems in every skill."),
                number("fourth_socket", "Level for four support sockets", "Only in your main damage gems. The rest get theirs at the end."),
                number("fifth_socket", "Level for five support sockets", "Also for your main damage gems first."),
                number("main_gems", "Main damage gems", "How many get their fourth and fifth sockets before the rest."),
                number("gem_level", "Skill gem level to plan for",
                       "The plan checks the attributes your gems need as they level up with you, up to this gem level."))),
            ("Prices", "Currency, similar items and crafting materials are looked up on poe.ninja. The item itself is not sent.", self._price_rows(switch)),
            ("Trade search", "“Search on trade” opens the official site in your browser. The app does not connect to it.", (
                number("mark_best", "Modifiers ticked by default", "Starts with the best ones. Too many at once gives few results."),
                switch("check_others", "Tick implicits, runes and enchantments", "Otherwise they start unticked."),
                switch("min_from_value", "Search from the item's value",
                       "Otherwise each modifier is searched from the bottom of its tier. You can adjust either with the bar."),
                switch("unique_from_value", "Search uniques from your roll",
                       "Otherwise from the bottom of the range, which every copy meets."),
                number("min_percent", "Share of the value required (%)",
                       "Only when searching from the item's value, or when the copied text has no ranges.", 5),
                choice("trade_status", "Sellers", ["Instant buyout", "Instant buyout or in person", "Any"]))),
        ):
            group = Adw.PreferencesGroup(title=title, description=description)
            for row in rows:
                group.add(row)
            page.add(group)
        return page

    def _start_at_login(self, row, _):
        if row.get_active() == autostart.enabled():
            return
        try:
            autostart.set_enabled(row.get_active())
        except OSError:
            self.toast("The startup entry could not be changed.")
            row.set_active(autostart.enabled())

    def _price_rows(self, switch):
        market = self.get_application().market
        saved = self._database(lambda db: load_text(db, "league"))
        names = ["", *([saved] if saved else [])]
        league = Adw.ComboRow(title="League", model=Gtk.StringList.new([name or "Current" for name in names]), selected=len(names) - 1)

        def loaded(found, _age):
            for name in found or []:
                if name not in names:
                    names.append(name)
                    league.get_model().append(name)

        league.connect("notify::selected", lambda row, _: self._database(
            lambda db: save_text(db, "league", names[row.get_selected()])))

        contact = Adw.EntryRow(title="Contact for poe.ninja (optional)", show_apply_button=True,
                               text=self._database(lambda db: load_text(db, "contact")))
        contact.connect("apply", lambda row: self._database(lambda db: save_text(db, "contact", row.get_text())))
        online = switch("online", "Look up prices when inspecting", "When off, the app does not connect to the internet, not even for pictures.")

        def load():
            if online.get_active():
                market.leagues(loaded)

        self._load_leagues = load
        online.connect("notify::active", lambda *_: load())
        load()
        pictures = switch("pictures", "Show game pictures",
                          "Gear, gems, currency and crafting materials. Downloaded from repoe-fork and poe.ninja when first shown, and kept on this computer.")
        return online, pictures, league, contact

    # Atajos

    def _reload_shortcuts(self):
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Keyboard shortcuts")
        page.add(group)
        try:
            shortcuts = Shortcuts()
        except ShortcutError as error:
            group.set_description(str(error))
        else:
            mod = "Super (the Windows key)" if shortcuts.mod == "super" else shortcuts.mod.capitalize()
            group.set_description(f"They work in any window. “Mod” is the {mod} key.")
            for action, title in ACTIONS.items():
                group.add(self._shortcut_row(shortcuts, action, title))
        privacy = Adw.PreferencesGroup(title="Your account")
        privacy.add(text_row("No contact with the game", "It never presses keys or accesses the game's process, memory, installation or screen. "
                             "Of its folders, it only manages the .build files in BuildPlanner."))
        privacy.add(text_row("Your data stays here", "It only connects to poe.ninja, for prices and pictures, and to repoe-fork, for pictures. It never asks for your password."))
        page.add(privacy)
        swap(self._shortcuts_page, page)

    def _shortcut_row(self, shortcuts, action, title):
        binds = shortcuts.for_action(action)
        foreign = [b for b in binds if not shortcuts.is_own(b)]
        help_text = ACTION_HELP[action]
        if foreign:
            help_text += f" Defined in {foreign[0].file.name}: change it in that file."
        if action in ("inspect", "equip") and any(b.repeats for b in binds):
            help_text += " It lacks repeat=false, needed to read the clipboard only once per key press."
        row = text_row(title, help_text)
        for bind in binds:
            row.add_suffix(Gtk.Label(label=bind.combo, css_classes=["keycap"], valign=Gtk.Align.CENTER))
        if not binds:
            row.add_suffix(Gtk.Label(label="No shortcut", css_classes=["dimmed"]))
        if foreign:
            return row
        change = Gtk.Button(label="Change" if binds else "Assign", valign=Gtk.Align.CENTER)
        change.connect("clicked", lambda _: self._capture_shortcut(action, title))
        row.add_suffix(change)
        if binds:
            clear = Gtk.Button(icon_name="edit-clear-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                               tooltip_text=f"Remove the shortcut for {title}")
            clear.connect("clicked", lambda _: self._save_shortcut(action, None))
            row.add_suffix(clear)
        return row

    def _capture_shortcut(self, action, title):
        status = Gtk.Label(label="Press the new combination, or Esc to cancel.", wrap=True,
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
                status.set_label(f"{problem}\nTry another one, or press Esc to cancel.")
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
        self.toast(f"{ACTIONS[action]}: {combo or 'no shortcut'}")
        return ""

    def _about(self):
        Adw.AboutDialog(application_name="PathCompanion", application_icon="io.github.pathcompanion",
                        comments="Compares Path of Exile 2 items with your character's gear.\n\n" + DISCLAIMER).present(self)
