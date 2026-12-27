"""Editor visual de la build objetivo: inventario, árbol de pasivas y gemas. Trabaja sobre una copia: el archivo solo cambia al guardar."""
from gi.repository import Adw, GLib, Gtk, Pango

from pathcompanion.art import class_icon, gem_icon, slot_icon
from pathcompanion.builds import field_text, parse, snapshot
from pathcompanion.craft import craft
from pathcompanion.gemtext import gem_text
from pathcompanion.gemview import describe, gem_tip
from pathcompanion.gems import MAX_SOCKETS, compatible, is_meta, misfits, read_metas, write_metas
from pathcompanion.goalmodel import (
    GoalGear, GoalTree, add_skill, add_support, ladder_text, remove_entry, replace_gem, slot_bases, slot_uniques)
from pathcompanion.inventory import Inventory, Tile
from pathcompanion.itemview import column, label
from pathcompanion.passives import all_gems, find_gear, gear_level
from pathcompanion.pictures import art_name, paint
from pathcompanion.plan import gem_name
from pathcompanion.release import release, swap
from pathcompanion.treeview import TreeCanvas, ascendancy_name
from pathcompanion.upgrades import without_mark

ATTRIBUTES = ("Str", "Dex", "Int")
SIDE_TITLES = {"prefix": "Prefixes", "suffix": "Suffixes"}


def icon_button(icon, tooltip, action, *classes):
    button = Gtk.Button(icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=["flat", *classes])
    button.connect("clicked", lambda _: action())
    return button


def text_button(text, action, *classes, icon="", tooltip=None):
    button = Gtk.Button(tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=list(classes))
    if icon:
        box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        box.append(Gtk.Image(icon_name=icon, pixel_size=20))
        box.append(Gtk.Label(label=text))
        button.set_child(box)
    else:
        button.set_label(text)
    button.connect("clicked", lambda _: action())
    return button


def clear(box):
    while child := box.get_first_child():
        box.remove(child)


def adaptive(child, width, *changes, height=1):
    """Contenedor que, por debajo de ese ancho, aplica los cambios (objeto, propiedad, valor)."""
    box = Adw.BreakpointBin(child=child, width_request=360, height_request=height)
    point = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"max-width: {width}px"))
    for change in changes:
        point.add_setter(*change)
    box.add_breakpoint(point)
    return box


def gear_facts(name):
    """Lo que exige una base o un único."""
    found = find_gear(name)
    if not found:
        return ""
    needs = [f"{amount} {attribute}" for amount, attribute in zip(found.needs, ATTRIBUTES) if amount]
    return " · ".join(filter(None, (f"Level {found.level}" if found.level else "", *needs)))


def piece_tip(piece):
    """Lo que se ve al pasar por encima de una pieza de la build."""
    rarity = "unique" if piece.unique else "rare"
    box = column(0, "panel", "item-tip")
    head = column(0, "item-header", f"rarity-{rarity}")
    for text, style in ((piece.name, "name"), (piece.base if piece.base != piece.name else "", "base")):
        if text:
            line = label(text, style, f"rarity-{rarity}")
            line.set_xalign(0.5)
            head.append(line)
    box.append(head)
    body = column(3, "body")
    for text in piece.lines:
        body.append(label(text, "affix"))
    if facts := gear_facts(piece.base):
        body.append(label(facts, "dim"))
    box.append(body)
    return box


class Picker(Adw.Dialog):
    """Lista con buscador. «options» es [(valor, icono, título, detalle, grupo)]; «chosen» recibe el valor.

    Los valores de «doubtful» no se ofrecen hasta que se activa el interruptor «doubt». «tip(valor)» da lo que se ve al pasar por encima.
    """

    def __init__(self, title, options, chosen, doubtful=(), doubt="", tip=None):
        super().__init__(title=title, content_width=480, content_height=620, css_classes=["picker"])
        self._options, self._chosen, self._tip = options, chosen, tip
        self._names = [f"{title} {detail}".casefold() for _, _, title, detail, _ in options]
        self._model = Gtk.StringList()
        search = Gtk.SearchEntry(placeholder_text="Search by name or effect", hexpand=True)
        self._search = search
        bar = Gtk.Box(spacing=8, margin_start=12, margin_end=12, margin_bottom=10)
        bar.append(search)
        self._groups = list(dict.fromkeys(option[4] for option in options))
        self._group = None
        if len(self._groups) > 1:
            self._group = Gtk.DropDown(model=Gtk.StringList.new(["All", *self._groups]))
            self._group.connect("notify::selected", lambda *_: self._filter())
            bar.append(self._group)
        self._doubtful, self._all = set(doubtful), None
        if self._doubtful:
            self._all = Gtk.CheckButton(label=doubt, margin_start=12, margin_end=12, margin_bottom=8, active=len(self._doubtful) == len(options))
            self._all.connect("toggled", lambda _: self._filter())
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup)
        factory.connect("bind", self._bind)
        view = Gtk.ListView(model=Gtk.NoSelection(model=self._model), factory=factory, single_click_activate=True, css_classes=["picker-list"])
        view.connect("activate", lambda _, position: self._pick(position))
        self._stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._stack.add_named(Gtk.ScrolledWindow(child=view, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        self._stack.add_named(Adw.StatusPage(icon_name="pc-inspect", title="Nothing matches", description="Try fewer words."), "none")
        page = Adw.ToolbarView(content=self._stack)
        page.add_top_bar(Adw.HeaderBar())
        page.add_top_bar(bar)
        if self._all:
            page.add_top_bar(self._all)
        self.set_child(page)
        search.connect("search-changed", lambda _: self._filter())
        search.connect("activate", lambda _: self._model.get_n_items() and self._pick(0))
        self.set_focus(search)
        self._filter()

    def _filter(self):
        words = self._search.get_text().casefold().split()
        group = self._groups[self._group.get_selected() - 1] if self._group and self._group.get_selected() else None
        hidden = self._doubtful if self._all and not self._all.get_active() else ()
        found = [str(i) for i, name in enumerate(self._names) if all(w in name for w in words) and (group is None or self._options[i][4] == group)
                 and self._options[i][0] not in hidden]
        self._model.splice(0, self._model.get_n_items(), found)
        self._stack.set_visible_child_name("list" if found else "none")

    def _setup(self, _, item):
        box = Gtk.Box(spacing=12)
        if self._tip:
            def asked(_, x, y, keyboard, tooltip):
                content = self._tip(self._options[int(item.get_item().get_string())][0]) if item.get_item() else None
                tooltip.set_custom(content)
                return content is not None

            box.set_has_tooltip(True)
            box.connect("query-tooltip", asked)
        box.append(Gtk.Image(pixel_size=32))
        texts = column(1)
        texts.append(Gtk.Label(xalign=0, wrap=True, css_classes=["base"]))
        texts.append(Gtk.Label(xalign=0, wrap=True, lines=3, ellipsize=Pango.EllipsizeMode.END, css_classes=["dim"]))
        box.append(texts)
        item.set_child(box)

    def _bind(self, _, item):
        value, icon, title, detail, _ = self._options[int(item.get_item().get_string())]
        image = item.get_child().get_first_child()
        image.set_from_icon_name(icon)
        paint(image, art_name(*value if isinstance(value, tuple) else (str(value),)))
        name = image.get_next_sibling().get_first_child()
        name.set_label(title)
        name.get_next_sibling().set_label(detail)
        name.get_next_sibling().set_visible(bool(detail))

    def _pick(self, position):
        value = self._options[int(self._model.get_string(position))][0]
        self.close()
        self._chosen(value)


def gem_options(kinds, by_kind=False):
    """Gemas de esos tipos (Gem.kind), agrupadas por color o por si son habilidades o de asistencia."""
    colors = {"str": "Red", "dex": "Green", "int": "Blue", "any": "Other"}
    found = []
    for gem in all_gems():
        if gem.id and gem.kind in kinds:
            icon = gem_icon(gem.id)
            detail = "Lineage" if gem.kind == "l" else f"Tier {gem.tier}" if gem.kind == "s" and gem.tier else ""
            text = gem_text(gem.id)
            detail = " · ".join(filter(None, (detail, text and text.description)))
            group = ("Supports" if gem.kind in ("s", "l") else "Skills") if by_kind else colors[icon.split("-")[2]]
            found.append((gem.id, icon, gem.name, detail, group))
    return sorted(found, key=lambda o: o[2])


def gem_card(skill, change=None, choose=None, remove=None):
    """Una habilidad con sus gemas de asistencia engarzadas. Con las funciones se puede cambiar; sin ellas, solo se muestra.

    «skill» es {"id", "support_skills"} y, si se sabe, "level", el de la gema. «choose(entrada o None)» elige una asistencia nueva o cambia la que recibe.
    """
    card = column(8, "gem-card")
    top = Gtk.Box(spacing=12)
    icon = paint(Gtk.Image(icon_name=gem_icon(skill["id"]), pixel_size=52, css_classes=["gem"]), art_name(skill["id"]))
    if change:
        button = Gtk.Button(child=icon, css_classes=["gem-button", "flat"])
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Change {gem_name(skill['id'])}"])
        button.connect("clicked", lambda _: change())
        top.append(button)
    else:
        top.append(icon)
    texts = column(1)
    texts.set_hexpand(True)
    texts.set_valign(Gtk.Align.CENTER)
    texts.append(label(gem_name(skill["id"]), "name", width=22))
    describe(top, skill["id"], skill.get("level", 0), "Click the icon to change this skill." if change else "")
    if levels := field_text(skill, "level_interval"):
        texts.append(label(f"Level {levels}" if "-" in levels else f"From level {levels}", "dim"))
    top.append(texts)
    if remove:
        top.append(icon_button("user-trash-symbolic", f"Remove {gem_name(skill['id'])}", remove))
    card.append(top)
    supports = Gtk.Box(spacing=6, homogeneous=True)
    entries = skill.get("support_skills", [])
    useless = misfits(skill)
    for entry in entries:
        name = gem_name(entry["id"])
        bad = f"{name} does not seem to work with {gem_name(skill['id'])}." if entry["id"] in useless else ""
        box = column(3)
        box.append(paint(Gtk.Image(icon_name=gem_icon(entry["id"]), pixel_size=34, css_classes=["gem"]), art_name(entry["id"])))
        box.append(Gtk.Label(label=name, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END, justify=Gtk.Justification.CENTER, max_width_chars=9,
                             width_chars=8, css_classes=["slot-name", *(["worse"] if bad else [])]))
        if choose:
            button = Gtk.Button(child=box, css_classes=["gem-button", "flat"])
            describe(button, entry["id"], note="Click to change or remove it.", problem=bad)
            button.connect("clicked", lambda _, entry=entry: choose(entry))
            supports.append(button)
        else:
            describe(box, entry["id"], problem=bad)
            supports.append(box)
    for number in range(len(entries), MAX_SOCKETS if choose or not entries else len(entries)):
        if choose and number == len(entries):
            empty = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add a support gem", valign=Gtk.Align.START, halign=Gtk.Align.CENTER, css_classes=["gem-hole"])
            empty.connect("clicked", lambda _: choose(None))
        else:
            empty = Gtk.Box(valign=Gtk.Align.START, halign=Gtk.Align.CENTER, css_classes=["gem-hole"])
        supports.append(empty)
    card.append(supports)
    return card


def gem_grid():
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12, min_children_per_line=1, max_children_per_line=3,
                       valign=Gtk.Align.START, homogeneous=True, margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)


class GoalEditor(Adw.Dialog):
    """«save(build)» y «copy(datos)» devuelven el motivo si no se puede; «plan()» abre el plan ya guardado; «worn» es el equipo del personaje."""

    def __init__(self, build, save, copy, plan, worn):
        super().__init__(title=build.data["name"], content_width=1140, content_height=820, css_classes=["goal-editor"])
        self._build, self._save_build, self._copy, self._plan, self._worn = build, save, copy, plan, worn
        self._original = self._last = snapshot(build.data)
        self._history = []  # estados anteriores, para deshacer
        self._topic = None  # mover un mismo control cuenta como un solo cambio
        self._slot = "Weapon 1"
        self._stack = Adw.ViewStack(enable_transitions=True, transition_duration=220)
        self._gear_page, self._tree_page, self._gems_page = Adw.Bin(), Adw.Bin(), Adw.Bin()
        for page, name, title, icon in ((self._gear_page, "gear", "Gear", "pc-body"), (self._tree_page, "passives", "Passives", "pc-tree"),
                                        (self._gems_page, "gems", "Gems", "pc-gem-int")):
            self._stack.add_titled_with_icon(page, name, title, icon)
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        self._undo_button = icon_button("edit-undo-symbolic", "Undo the last change", self._undo)
        header.pack_start(self._undo_button)
        self._toasts = Adw.ToastOverlay(child=self._stack)
        view = Adw.ToolbarView(content=self._toasts)
        view.add_top_bar(header)
        view.add_bottom_bar(self._footer())
        self.set_child(view)
        shortcuts = Gtk.ShortcutController()
        shortcuts.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Control>z"), Gtk.CallbackAction.new(lambda *_: self._undo() or True)))
        self.add_controller(shortcuts)
        self.connect("close-attempt", lambda _: self._confirm_close())
        self._load()

    def _footer(self):
        bar = Gtk.Box(spacing=10, margin_top=10, margin_bottom=10, margin_start=16, margin_end=16)
        self._status = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["dim"])
        bar.append(self._status)
        self._copy_button = text_button("Save as a copy", self._save_copy, tooltip="Keeps the original build and creates another with your changes")
        self._save_button = text_button("Save", self._save)
        self._plan_button = text_button("Save and plan", lambda: self._save(True), "suggested-action")
        for button in (self._copy_button, self._save_button, self._plan_button):
            bar.append(button)
        return adaptive(bar, 620, (self._status, "visible", False), height=60)

    # Estado

    def _load(self):
        """Vuelve a construir las tres páginas a partir de los datos."""
        data = self._build.data
        self._gear, self._tree = GoalGear(data), GoalTree(data)
        self._third = self._has_third()
        self._gear_page.set_child(self._make_gear())
        self._tree_page.set_child(self._make_tree())
        self._show_gems()
        self._leave_third()
        self._refresh_state()

    def _has_third(self):
        return self._tree.third or any("Set 3" in slot for slot in self._gear.pieces)

    def _update_third(self):
        """Ofrece el tercer conjunto de armas, o deja de hacerlo, si el último cambio lo da o lo quita."""
        if (third := self._has_third()) != self._third:
            self._third = third
            self._set_buttons[3].set_visible(third)
            self._leave_third()
            self._draw_inventory()

    def _leave_third(self):
        """Sin tercer conjunto, no puede seguir elegido."""
        if self._third:
            return
        if self._set_buttons[3].get_active():
            self._set_buttons[0].set_active(True)
        if "Set 3" in self._slot:
            self._slot = "Weapon 1"
            self._draw_inventory()
            self._show_piece(False)

    def _changed(self, topic=None):
        now = snapshot(self._build.data)
        if now != self._last:
            if topic is None or topic != self._topic:
                self._history.append(self._last)
            self._last = now
        self._topic = topic
        self._update_third()
        self._refresh_state()

    def _refresh_state(self):
        dirty = self._last != self._original
        self._save_button.set_sensitive(dirty)
        self._copy_button.set_sensitive(dirty)
        self._plan_button.set_label("Save and plan" if dirty else "Plan")
        self._undo_button.set_sensitive(bool(self._history))
        self.set_can_close(not dirty)
        used, total, sets, ascended, most = self._tree.points()
        problems = [self._gear.clash, used > total and f"{used - total} passives over the limit at level 100", ascended > most and "Too many ascendancy points",
                    any(count > limit for count, limit in sets.values()) and "Too many weapon set passives",
                    (count := sum(len(misfits(s)) for s in (*self._build.data.get("skills", []), *read_metas(self._build.data))))
                    and f"{count} {'gem does' if count == 1 else 'gems do'} not seem to work where {'it is' if count == 1 else 'they are'}"]
        problems = " · ".join(filter(None, problems))
        self._status.set_label(problems or f"{len(self._gear.pieces)} items · {used} of {total} passives · {len(self._build.data.get('skills', []))} skills"
                               + (" · unsaved changes" if dirty else ""))
        self._status.set_css_classes(["worse"] if problems else ["dim"])

    def _undo(self):
        if not self._history:
            return
        self._last, self._topic = self._history.pop(), None
        data = parse(self._last.encode())
        self._build.data.clear()
        self._build.data.update(data)
        self._load()

    def toast(self, text):
        toast = Adw.Toast(use_markup=False)
        toast.set_title(text)
        self._toasts.dismiss_all()
        self._toasts.add_toast(toast)

    def _save(self, plan=False):
        if self._last != self._original and (problem := self._save_build(self._build)):
            self.toast(problem)
            return
        self.force_close()
        if plan:
            self._plan()

    def _save_copy(self):
        name = self._build.data["name"]
        if problem := self._copy(self._build.data | {"name": f"{name} (custom)"}):
            self.toast(problem)
        else:
            self.force_close()

    def _confirm_close(self):
        dialog = Adw.AlertDialog(heading="Discard changes?", body="The build will stay as it was.", close_response="cancel")
        dialog.add_response("cancel", "Keep editing")
        dialog.add_response("discard", "Discard")
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, response: response == "discard" and self.force_close())
        dialog.present(self)

    # Equipo

    def _make_gear(self):
        self._inventory = Inventory(self._open_slot, self._tip, "Add")
        self._piece = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT, transition_duration=200, hexpand=True, vhomogeneous=False)
        left = Gtk.ScrolledWindow(child=self._inventory, hscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["stash"])
        right = Gtk.ScrolledWindow(child=self._piece, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        box = Gtk.Box()
        box.append(left)
        box.append(right)
        self._draw_inventory()
        self._show_piece()
        # En una ventana estrecha, la pieza va debajo del inventario.
        page = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._gear_box, self._gear_scroll = box, page
        return adaptive(page, 1040, (box, "orientation", Gtk.Orientation.VERTICAL), (left, "vscrollbar-policy", Gtk.PolicyType.NEVER),
                        (right, "vscrollbar-policy", Gtk.PolicyType.NEVER), height=300)

    def _draw_inventory(self):
        tiles = {}
        for slot, piece in self._gear.pieces.items():
            rarity = "unique" if piece.unique else "rare"
            tiles[slot] = Tile(piece.name, rarity, class_icon(piece.item_class, piece.base, bool(piece.unique)) if piece.item_class else slot_icon(piece.slot),
                               f"+{self._gear.earlier[slot]}" if self._gear.earlier.get(slot) else "", bool(self._stray(piece)), art_name(piece.unique, piece.base))
        self._inventory.show_tiles(tiles, self._slot, self._third)

    @staticmethod
    def _stray(piece):
        """Líneas que parecen afijos, pero no salen en esa base."""
        return [] if piece.unique or not piece.base else [
            o for o in piece.others if without_mark(o) == o and (o.startswith(("+", "-")) or "% " in o or o.startswith("Adds "))]

    def _tip(self, slot):
        piece = self._gear.pieces.get(slot)
        return piece_tip(piece) if piece else None

    def _open_slot(self, slot):
        self._slot = slot
        self._draw_inventory()
        self._show_piece()
        if self._gear_box.get_orientation() == Gtk.Orientation.VERTICAL:
            GLib.timeout_add(280, self._reveal_piece)  # cuando acabe la transición y se sepa su altura

    def _reveal_piece(self):
        """Con la pieza debajo del inventario, se desplaza hasta ella."""
        scroll = self._gear_scroll.get_vadjustment()
        end = min(self._piece.compute_bounds(self._gear_box)[1].get_y(), scroll.get_upper() - scroll.get_page_size())
        self._motion = Adw.TimedAnimation.new(self._gear_scroll, scroll.get_value(), end, 320, Adw.PropertyAnimationTarget.new(scroll, "value"))
        self._motion.play()
        return GLib.SOURCE_REMOVE

    def _show_piece(self, animate=True):
        old = self._piece.get_visible_child()
        piece = self._gear.pieces.get(self._slot)
        new = self._piece_view(piece) if piece else self._empty_view()
        self._piece.add_child(new)
        self._piece.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT if animate else Gtk.StackTransitionType.NONE)
        self._piece.set_visible_child(new)
        if old:  # al terminar la transición ya no hace falta
            GLib.timeout_add(260, self._forget, old)

    def _forget(self, view):
        if view.get_parent() == self._piece:
            self._piece.remove(view)
            release(view)
        return GLib.SOURCE_REMOVE

    def _empty_view(self):
        slot = self._slot
        box = column(10)
        box.set_halign(Gtk.Align.CENTER)
        box.append(text_button("Choose a base", lambda: self._pick_base(slot), "pill", "suggested-action"))
        box.append(text_button("Choose a unique", lambda: self._pick_unique(slot), "pill"))
        if slot in self._worn:
            box.append(text_button("Use what you wear", lambda: self._copy_worn(slot), "pill"))
        return Adw.StatusPage(icon_name=self._icon(slot), title=slot, description="The build has nothing here.", child=box)

    @staticmethod
    def _icon(slot):
        options = slot_bases(slot)
        return class_icon(options[0][0]) if options else "pc-orb"

    def _piece_view(self, piece):
        box = column(12, "piece")
        head = Gtk.Box(spacing=14, css_classes=["piece-head", f"tile-{'unique' if piece.unique else 'rare'}"])
        head.append(paint(Gtk.Image(icon_name=class_icon(piece.item_class, piece.base, bool(piece.unique)) if piece.item_class else slot_icon(piece.slot), pixel_size=64),
                          art_name(piece.unique, piece.base)))
        texts = column(1)
        texts.set_hexpand(True)
        texts.set_valign(Gtk.Align.CENTER)
        texts.append(label(piece.name, "name", "rarity-unique" if piece.unique else "rarity-rare", width=30))
        texts.append(label(" · ".join(filter(None, (piece.base if piece.base != piece.name else "", gear_facts(piece.unique or piece.base) or gear_facts(piece.base)))), "dim", width=40))
        head.append(texts)
        head.append(icon_button("user-trash-symbolic", f"Remove what the build has in {piece.slot}", lambda: self._remove_piece(piece.slot)))
        box.append(head)
        actions = Gtk.Box(spacing=8)
        actions.append(text_button("Change base", lambda: self._pick_base(piece.slot)))
        actions.append(text_button("Choose a unique", lambda: self._pick_unique(piece.slot)))
        if piece.slot in self._worn:
            actions.append(text_button("Use what you wear", lambda: self._copy_worn(piece.slot), tooltip="Replaces this piece with the one your character has equipped"))
        box.append(actions)
        if earlier := self._gear.earlier.get(piece.slot):
            box.append(label(f"The build also has {earlier} earlier {'piece' if earlier == 1 else 'pieces'} here for levelling. They stay as they are.", "dim"))
        if piece.unique:
            lines = column(4, "affix-group")
            for text in piece.lines:
                lines.append(label(text, "affix", width=60))
            box.append(lines)
            return box
        if not piece.base:
            box.append(label("The build does not say which base it is. Choose one to adjust its modifiers.", "dim"))
        effort = label("", "dim", width=60)

        def rate():
            recipe = craft(piece.item_class, piece.base, [line for a in piece.affixes for line in a.lines]) if piece.affixes else None
            effort.set_label(f"To craft it — {recipe.summary}" if recipe else "")

        for side, title in SIDE_TITLES.items():
            if piece.base:
                box.append(self._affix_group(piece, side, title, rate))
        if piece.others:
            box.append(self._others_group(piece))
        rate()
        box.append(effort)
        return box

    def _affix_group(self, piece, side, title, rate):
        group = column(4, "affix-group")
        head = Gtk.Box(spacing=8)
        mine = piece.side(side)
        name = Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=["base", "mixed"])
        head.append(name)
        head.append(Gtk.Label(label="◆" * len(mine) + "◇" * (piece.limit - len(mine)), css_classes=["dots"]))
        choices = piece.choices(side)
        add = text_button("Add", lambda: self._pick_affix(piece, side, choices), icon="")
        add.set_sensitive(bool(choices))
        head.append(add)
        group.append(head)
        for affix in mine:
            group.append(self._affix_row(piece, affix, rate))
        if not mine:
            group.append(label("None yet", "dim"))
        return group

    def _affix_row(self, piece, affix, rate):
        row = column(0, "affix-row")
        top = Gtk.Box(spacing=8)
        text = label("", "affix", width=44)
        text.set_hexpand(True)
        badge = Gtk.Label(valign=Gtk.Align.CENTER)
        top.append(text)
        top.append(badge)

        def remove():
            piece.affixes.remove(affix)
            self._piece_changed(piece)

        def show():
            text.set_label(affix.text)
            badge.set_label(f"T{affix.tier} of {len(affix.tiers)}")
            badge.set_css_classes(["tier", *(["top"] if affix.tier == 1 else ["good"] if affix.tier <= (len(affix.tiers) + 1) / 2 else [])])
            badge.set_tooltip_text(f"T1 is the best tier. This one appears from item level {affix.level}.")

        top.append(icon_button("window-close-symbolic", f"Remove {affix.text}", remove))
        row.append(top)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, len(affix.tiers), 0.05)
        scale.set_draw_value(False)
        scale.set_value(affix.position)
        for number in range(1, len(affix.tiers)):
            scale.add_mark(number, Gtk.PositionType.BOTTOM, None)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [f"Tier and value of {affix.text}"])

        def moved(control):
            affix.move(control.get_value())
            show()
            piece.store()
            self._changed(affix)
            rate()

        scale.connect("value-changed", moved)
        show()
        row.append(scale)
        return row

    def _others_group(self, piece):
        group = column(4, "affix-group")
        stray = self._stray(piece)
        group.append(label("Other lines", "base", "mixed"))
        if stray:
            group.append(label(f"Red lines cannot be random modifiers of {piece.base}, or there is no room for them. They may be implicits, essences or desecrated modifiers.", "dim", width=60))
        for text in piece.others:
            row = Gtk.Box(spacing=8)
            line = label(text, "worse" if text in stray else "affix", width=52)
            line.set_hexpand(True)
            row.append(line)

            def remove(text=text):
                piece.others.remove(text)
                self._piece_changed(piece)

            row.append(icon_button("window-close-symbolic", f"Remove {text}", remove))
            group.append(row)
        return group

    def _piece_changed(self, piece):
        piece.store()
        self._changed()
        self._draw_inventory()
        self._show_piece(False)

    def _ensure(self, slot):
        return self._gear.pieces.get(slot) or self._gear.create(slot)

    def _remove_piece(self, slot):
        self._gear.remove(slot)
        self._changed()
        self._draw_inventory()
        self._show_piece()

    def _copy_worn(self, slot):
        if piece := self._gear.pieces.get(slot):
            self._gear.copy(piece, self._worn[slot])
        else:
            piece = self._gear.create(slot, self._worn[slot])
        self._piece_changed(piece)

    def _pick_base(self, slot):
        options = [((c, b), class_icon(c, b), b, gear_facts(b), c) for c, b in slot_bases(slot)]

        def chosen(place):
            piece = self._ensure(slot)
            piece.set_base(*place)
            self._piece_changed(piece)

        self._pick("Choose a base", options, chosen)

    def _pick_unique(self, slot):
        options = []
        for name, item_class, base in slot_uniques(slot):
            detail = " · ".join(filter(None, (base, gear_level(name) and f"Level {gear_level(name)}")))
            options.append(((name, item_class, base), class_icon(item_class, base or name, True), name, f"{detail}\n{' · '.join(find_gear(name).modifiers[:4])}", item_class))

        def chosen(unique):
            piece = self._ensure(slot)
            piece.set_unique(*unique)
            self._piece_changed(piece)

        self._pick("Choose a unique", options, chosen)

    def _pick_affix(self, piece, side, choices):
        options = [(number, class_icon(piece.item_class, piece.base, bool(piece.unique)), ladder_text(tiers, -1), f"{len(tiers)} {'tier' if len(tiers) == 1 else 'tiers'}, the best from item level {tiers[-1].level}", "")
                   for number, tiers in enumerate(choices)]

        def chosen(number):
            piece.add(side, choices[number])
            self._piece_changed(piece)

        self._pick(f"Add a {side}", sorted(options, key=lambda o: o[2].lstrip("+(0123456789-)% ")), chosen)

    def _pick(self, title, options, chosen, tip=None):
        if options:
            Picker(title, options, chosen, tip=tip).present(self)
        else:
            self.toast("There is no data for this slot.")

    # Pasivas

    def _make_tree(self):
        self._canvas = TreeCanvas(self._tree, self._tree_changed)
        tree = self._tree.tree
        self._names = sorted(tree.ascendancies, key=lambda i: (tree.ascendancies[i][1], i))
        labels = [f"{ascendancy_name(tree, i)} ({tree.ascendancies[i][1]})" for i in self._names]
        ascendancy = Gtk.DropDown(model=Gtk.StringList.new([*labels, *([] if self._tree.ascendancy else ["No ascendancy"])]), enable_search=True,
                                  expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"), tooltip_text="Class and ascendancy")
        ascendancy.set_selected(self._names.index(self._tree.ascendancy) if self._tree.ascendancy else len(labels))
        ascendancy.connect("notify::selected", self._ascend)
        search = Gtk.SearchEntry(placeholder_text="Find passives", width_chars=22)
        found = Gtk.Label(css_classes=["dim"])

        def searched(entry):
            text = entry.get_text().strip()
            count = self._canvas.search(text)
            found.set_label(f"{count} found" if text else "")

        search.connect("search-changed", searched)
        top = Gtk.Box(spacing=8, halign=Gtk.Align.START, valign=Gtk.Align.START, css_classes=["map-panel"])
        for widget in (ascendancy, search, found):
            top.append(widget)
        self._points = column(3, "map-panel")
        self._points.set_halign(Gtk.Align.END)
        self._points.set_valign(Gtk.Align.START)
        zoom = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, css_classes=["map-panel"])
        for icon, tooltip, action in (("zoom-out-symbolic", "Zoom out", lambda: self._canvas.zoom_by(0.6)), ("zoom-in-symbolic", "Zoom in", lambda: self._canvas.zoom_by(1.7)),
                                      ("zoom-fit-best-symbolic", "Show the whole build", lambda: self._canvas.show_nodes(self._tree.taken))):
            zoom.append(icon_button(icon, tooltip, action))
        view = Gtk.Overlay(child=self._canvas)
        for widget in (top, self._points, zoom, self._set_picker()):
            view.add_overlay(widget)
        self._show_points()
        return adaptive(view, 760, (search, "visible", False), (found, "visible", False), height=300)

    def _set_picker(self):
        box = Gtk.Box(spacing=8, halign=Gtk.Align.START, valign=Gtk.Align.END, css_classes=["map-panel"])
        box.append(Gtk.Label(label="New passives", css_classes=["dim"]))
        group = Gtk.Box(css_classes=["linked"])
        first, self._set_buttons = None, []
        for number, text in enumerate(("Shared", "Set I", "Set II", "Set III")):
            button = Gtk.ToggleButton(label=text, active=number == 0, group=first, css_classes=[f"set-{number}"])
            first = first or button
            button.connect("toggled", lambda b, number=number: b.get_active() and setattr(self._canvas, "weapon_set", number))
            group.append(button)
            self._set_buttons.append(button)
        box.append(group)
        self._set_buttons[3].set_visible(self._third)
        return box

    def _ascend(self, dropdown, _):
        if dropdown.get_selected() < len(self._names):
            self._tree.set_ascendancy(self._names[dropdown.get_selected()])
            self._canvas.refresh()
            self._canvas.show_nodes(self._tree.taken or self._tree.roots())
            self._show_points()
            self._changed()

    def _tree_changed(self, added, removed):
        self._show_points()
        self._changed()
        if len(removed) > 1:
            self.toast(f"{len(removed)} passives removed. Undo with Ctrl+Z.")

    def _show_points(self):
        clear(self._points)
        used, total, sets, ascended, most = self._tree.points()
        rows = [("Passives", used, total), ("Ascendancy", ascended, most)]
        rows += [(f"Weapon set {'I' * n}", *amounts) for n, amounts in sets.items() if amounts[0]]
        for name, amount, limit in rows:
            row = Gtk.Box(spacing=16)
            row.append(Gtk.Label(label=name, xalign=0, hexpand=True, css_classes=["dim"]))
            row.append(Gtk.Label(label=f"{amount} / {limit}", css_classes=["number", *(["worse"] if amount > limit else [])]))
            self._points.append(row)
        if loose := self._tree.loose():
            self._points.append(label(f"{len(loose)} not connected to the start", "worse", width=24))

            def drop():
                self._tree.drop(loose)
                self._canvas.refresh()
                self._tree_changed(set(), set())

            self._points.append(text_button("Remove them", drop, tooltip="If you leave them, the plan finds a way to connect them"))

    # Gemas

    def _show_gems(self):
        data = self._build.data
        skills, metas = gem_grid(), gem_grid()
        for skill in data.get("skills", []):
            skills.append(self._gem_card(skill, self._gems_changed, lambda skill=skill: self._gems_changed(remove_entry(data, "skills", skill))))
        self._metas = read_metas(data)
        for meta in self._metas:
            metas.append(self._gem_card(meta, self._metas_changed, lambda meta=meta: self._remove_meta(meta)))
        for grid, text, icon, action in ((skills, "Add a skill", "pc-gem-any", lambda: self._pick_gem("Choose a skill", ("",), lambda gem: self._gems_changed(add_skill(data, gem)))),
                                         (metas, "Add a meta gem", "pc-gem-int", lambda: self._pick_gem("Choose a meta gem", ("m",), self._add_meta))):
            add = text_button(text, action, "add-card", icon=icon)
            add.set_valign(Gtk.Align.FILL)
            grid.append(Gtk.FlowBoxChild(focusable=False, child=add))
        page = column(0)
        page.append(skills)
        intro = column(2)
        intro.set_margin_start(20)
        intro.set_margin_end(20)
        intro.append(label("Meta gems", "name", "mixed"))
        intro.append(label("The game's planner cannot store meta gems, so they are kept as a note in the description of the build. The plan does take them into account.", "dim", width=110))
        page.append(intro)
        page.append(metas)
        old = self._gems_page.get_child()
        place = old.get_vadjustment().get_value() if old else 0
        scroll = Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER)
        swap(self._gems_page, scroll)
        if place:
            GLib.idle_add(lambda: scroll.get_vadjustment().set_value(place) and False)

    def _gem_card(self, skill, changed, remove):
        title, kinds = ("Choose a meta gem", ("m",)) if is_meta(skill["id"]) else ("Choose a skill", ("",))
        card = gem_card(skill, lambda: self._pick_gem(title, kinds, lambda gem: changed(replace_gem(skill, gem))), lambda entry: self._support(skill, entry, changed), remove)
        return Gtk.FlowBoxChild(focusable=False, child=card)

    def _gems_changed(self, _=None):
        self._changed()
        self._show_gems()

    def _metas_changed(self, _=None):
        write_metas(self._build.data, self._metas)
        self._gems_changed()

    def _add_meta(self, gem):
        self._metas.append({"id": gem})
        self._metas_changed()

    def _remove_meta(self, meta):
        self._metas = [m for m in self._metas if m is not meta]
        self._metas_changed()

    def _pick_gem(self, title, kinds, chosen):
        self._pick(title, gem_options(kinds), chosen, gem_tip)

    def _pick_inner(self, skill, entry, chosen):
        """Elige lo que va engarzado: primero, solo lo que funciona con la habilidad y con lo demás que lleva."""
        others = [e["id"] for e in skill.get("support_skills", []) if e is not entry]
        meta = is_meta(skill["id"])
        options = [o for o in gem_options(("", "s", "l") if meta else ("s", "l"), meta) if o[0] not in others]
        doubtful = {o[0] for o in options if not compatible(skill["id"], o[0], others)}
        name = gem_name(skill["id"])
        options = [(gem, icon, title, " · ".join(filter(None, (gem in doubtful and f"Does not seem to work with {name}", detail))), group)
                   for gem, icon, title, detail, group in options]
        Picker("Choose a gem to put inside" if meta else "Choose a support gem", options, chosen, doubtful, f"Show also what does not work with {name}", gem_tip).present(self)

    def _support(self, skill, entry, changed):
        if entry is None:
            self._pick_inner(skill, None, lambda gem: changed(add_support(skill, gem)))
            return
        dialog = Adw.AlertDialog(heading=gem_name(entry["id"]), body=field_text(entry, "additional_text") or "Change it for another gem or leave it empty.",
                                 close_response="cancel")
        for response, text in (("cancel", "Cancel"), ("remove", "Remove"), ("change", "Change")):
            dialog.add_response(response, text)
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("change", Adw.ResponseAppearance.SUGGESTED)

        def answered(_, response):
            if response == "remove":
                changed(remove_entry(skill, "support_skills", entry))
            elif response == "change":
                self._pick_inner(skill, entry, lambda gem: changed(replace_gem(entry, gem)))

        dialog.connect("response", answered)
        dialog.present(self)
