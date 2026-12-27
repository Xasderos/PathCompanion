"""Página del personaje: retrato, inventario, resistencias, árbol y gemas."""
from pathlib import Path

from gi.repository import Adw, Gtk

from pathcompanion.art import class_icon, portrait, slot_icon
from pathcompanion.goalmodel import GoalTree, worn_base
from pathcompanion.goalview import adaptive, gem_card, gem_grid
from pathcompanion.inventory import Inventory, Tile
from pathcompanion.itemview import column, item_view, label
from pathcompanion.passives import load_tree
from pathcompanion.pictures import art_name
from pathcompanion.sync import pob_installed
from pathcompanion.treeview import TreeCanvas
from pathcompanion.upgrades import character_resistances

RESISTANCE_CAP = 75


def character_tree(me):
    """El árbol del personaje con la forma de una build, para dibujarlo."""
    tree = load_tree()
    entries = [{"id": tree.nodes[n].id, "weapon_set": s} for n, s in me.passives.items() if n in tree.nodes and tree.nodes[n].id]
    return GoalTree({"ascendancy": me.ascendancy, "passives": entries}, me.class_name, me.choices)


class CharacterView(Gtk.Box):
    """«state» es (personajes, aviso de sincronización, Build del personaje, huecos con copia exacta, misiones).

    «activate» cambia de personaje y «open_item» recibe el objeto y el hueco pulsados.
    """

    def __init__(self, characters, active, warning, me, exact, quests, activate, open_item):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._me, self._exact, self._open_item = me, exact, open_item
        stack = Adw.ViewStack(enable_transitions=True, transition_duration=220, vexpand=True)
        self.append(self._banner(characters, active, warning, activate, stack))
        stack.add_titled_with_icon(self._equipment(quests), "gear", "Equipment", "pc-body")
        tree = character_tree(me)
        if tree.taken:
            view = Gtk.Overlay(child=TreeCanvas(tree))
            hint = label("Drag to move, scroll to zoom. To change passives, customise a build under “Builds”.", "dim", "map-panel", width=50)
            hint.set_halign(Gtk.Align.START)
            hint.set_valign(Gtk.Align.END)
            view.add_overlay(hint)
            stack.add_titled_with_icon(view, "passives", "Passives", "pc-tree")
        if me.skills:
            grid = gem_grid()
            for skill in me.skills:
                entry = {"id": skill.gem, "level": skill.level, "support_skills": [{"id": gem} for gem in skill.supports]}
                grid.append(Gtk.FlowBoxChild(focusable=False, child=gem_card(entry)))
            stack.add_titled_with_icon(Gtk.ScrolledWindow(child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER), "gems", "Gems", "pc-gem-int")
        self.append(stack)

    def _banner(self, characters, active, warning, activate, stack):
        me = self._me
        box = Gtk.Box(spacing=18, css_classes=["banner"])
        if path := portrait(me.class_name, me.ascendancy):
            picture = Gtk.Picture.new_for_filename(path)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            frame = Adw.Clamp(maximum_size=112, child=picture, width_request=112, height_request=112, overflow=Gtk.Overflow.HIDDEN,
                              valign=Gtk.Align.CENTER, css_classes=["portrait"])
            box.append(frame)
        texts = column(4)
        texts.set_hexpand(True)
        texts.set_valign(Gtk.Align.CENTER)
        names = Gtk.DropDown(model=Gtk.StringList.new([c[1] for c in characters]), selected=characters.index(active), halign=Gtk.Align.START,
                             css_classes=["character-name", "flat"], tooltip_text="Active character")
        names.connect("notify::selected", lambda row, _: activate(characters[row.get_selected()][0]))
        texts.append(names)
        texts.append(label(f"Level {me.level} {me.ascendancy or me.class_name or 'Unknown class'}", "base", "mixed"))
        path = active[5]
        if warning:
            texts.append(label(warning, "worse"))
        elif path:
            source = label("Synced with Path of Building", "dim")
            source.set_tooltip_text(path.replace(str(Path.home()), "~", 1))
            texts.append(source)
        else:
            texts.append(Gtk.Button(label="Link the saved build to stay up to date", action_name="win.link", halign=Gtk.Align.START))
        if path and pob_installed():
            texts.append(Gtk.Button(label="Update in Path of Building", action_name="win.update", halign=Gtk.Align.START,
                                    tooltip_text="Opens Path of Building. Import your character there and save the build."))
        box.append(texts)
        switcher = Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE, valign=Gtk.Align.END)
        narrow = Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.NARROW, valign=Gtk.Align.END, visible=False)
        box.append(switcher)
        box.append(narrow)
        return adaptive(box, 760, (switcher, "visible", False), (narrow, "visible", True))

    # Equipo

    def _equipment(self, quests):
        tiles = {}
        for slot, item in self._me.equipment.items():
            base = worn_base(slot, item)
            note = "DPS?" if slot.startswith("Weapon 1") and slot not in self._exact and not item.dps else ""
            tiles[slot] = Tile(item.name, item.rarity.lower(), class_icon("Jewels", item.base or item.name) if slot.startswith("Jewel") else class_icon(*base, item.rarity == "Unique") if base else slot_icon(slot), note,
                               art=art_name(item.name if item.rarity == "Unique" else "", item.base, base[1] if base and base[1] in item.name else ""))
        inventory = Inventory(self._pressed, self._tip)
        inventory.show_tiles(tiles)
        left = column(0, "stash")
        left.append(inventory)
        box = Adw.WrapBox(child_spacing=20, line_spacing=20, align=0.5, margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        box.append(left)
        box.append(self._stats(quests))
        return Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def _pressed(self, slot):
        if item := self._me.equipment.get(slot):
            self._open_item(item, slot)

    def _tip(self, slot):
        item = self._me.equipment.get(slot)
        return item_view(item) if item else None

    def _stats(self, quests):
        box = column(16)
        found = character_resistances(self._me, quests)
        panel = column(8, "stat-panel")
        panel.append(label("Resistances", "name", "mixed"))
        for name, value in found.values.items():
            row = Gtk.Box(spacing=12)
            row.append(Gtk.Label(label=name, xalign=0, width_chars=10, css_classes=["base"]))
            bar = Gtk.ProgressBar(fraction=min(1, max(0, value / RESISTANCE_CAP)), hexpand=True, valign=Gtk.Align.CENTER, css_classes=["resist", name.lower()])
            bar.update_property([Gtk.AccessibleProperty.LABEL], [f"{name} resistance"])
            row.append(bar)
            row.append(Gtk.Label(label=f"{value:.0f}%", xalign=1, width_chars=5, css_classes=["number", *(["worse"] if value < 0 else [])]))
            panel.append(row)
        panel.append(label("Estimated from gear, jewels, passives and quests, with the campaign penalty.", "dim", width=36))
        box.append(panel)
        totals = {}
        for slot, item in self._me.equipment.items():
            if slot.endswith(("Swap", "Set 3")):
                continue
            for name, value in {"Life": item.totals.get("Life", 0), **item.defences}.items():
                totals[name] = totals.get(name, 0) + value
        if rows := [(name, value) for name, value in totals.items() if value]:
            panel = column(6, "stat-panel")
            panel.append(label("From your gear", "name", "mixed"))
            for name, value in rows:
                row = Gtk.Box(spacing=12)
                row.append(Gtk.Label(label=name, xalign=0, hexpand=True))
                row.append(Gtk.Label(label=f"{value:,.0f}", css_classes=["number"]))
                panel.append(row)
            box.append(panel)
        if any(tile not in self._exact for tile in self._me.equipment if tile.startswith("Weapon 1")):
            box.append(label("Path of Building does not export weapon DPS. Copy your weapon in game and save it as equipped to compare it.", "dim", width=38))
        box.set_size_request(320, -1)
        return box
