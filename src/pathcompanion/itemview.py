"""Vista de un objeto, común al panel y a la ventana: datos, comparación, modificadores y búsqueda en trade."""
import re

from gi.repository import Adw, GLib, Gtk, Pango

from pathcompanion import equipment
from pathcompanion.affixes import find_ladder, find_pool, is_explicit, values
from pathcompanion.damage import differences, metrics
from pathcompanion.item import plain_line
from pathcompanion.market import Quote
from pathcompanion.pictures import paint
from pathcompanion.rangebar import RangeBar
from pathcompanion.release import released, swap
from pathcompanion.trade import STATUSES, Filter, build_link, build_query, open_link, sample

KINDS = {"implicit": "Implicit", "rune": "Rune", "enchant": "Enchantment"}
FLAGS = {"Corrupted": "Corrupted", "Mirrored": "Mirrored", "Unidentified": "Unidentified",
         "Fractured Item": "Fractured", "Sanctified": "Sanctified"}


def label(text, *classes, width=46):
    widget = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=width, css_classes=list(classes))
    widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return widget


def row(left, right):
    box = Gtk.Box(spacing=16)
    left.set_hexpand(True)
    box.append(left)
    right.set_valign(Gtk.Align.START)
    right.set_wrap(False)
    box.append(right)
    return box


def column(spacing=6, *classes):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, css_classes=list(classes))


def number(value):
    return f"{round(value, 2):g}"


def describe_kind(modifier):
    if "Prefix" in modifier.kind:
        text = "Prefix"
    elif "Suffix" in modifier.kind:
        text = "Suffix"
    elif "Unique" in modifier.kind:
        text = "Unique"
    elif "Implicit" in modifier.kind:
        text = "Implicit"
    else:
        text = KINDS.get(modifier.kind, modifier.kind)
    states = [word for word in ("Fractured", "Crafted", "Desecrated") if word in modifier.kind]
    return " ".join((*states, text.lower() if states else text))


def roll_ranges(lines):
    return " and ".join(f"{number(low)}–{number(high)}" for line in lines for _, low, high in values(line) if low != high)


def describe_roll(modifier):
    ranges = roll_ranges(modifier.lines)
    return f"Range {ranges}, rolled at {modifier.roll}%." if ranges and modifier.roll is not None else ""


def tier_quality(tier, total):
    """Estilo del tier: el mejor, bueno (en la mitad alta) o ninguno."""
    return "top" if tier == 1 else "good" if total and tier <= (total + 1) / 2 else None


def tier_badge(modifier, ladder):
    if modifier.tier is None:
        return None
    quality = tier_quality(modifier.tier, ladder and ladder.total)
    badge = Gtk.Label(label=f"T{modifier.tier} of {ladder.total}" if ladder else f"T{modifier.tier}",
                      css_classes=["tier", *filter(None, [quality])])
    help_text = "T1 is the best tier."
    if ladder:
        help_text += f" This one appears from item level {ladder.tiers[ladder.index].level}."
    if ladder and ladder.chance:
        kind = "prefix" if "Prefix" in modifier.kind else "suffix"
        help_text += (f"\nA new {kind} on this base rolls this tier or better 1 in {max(1, round(1 / ladder.chance))} times."
                      "\nEstimated from Krakenbul's weights, published by PoE2DB. Rare does not always mean useful.")
    badge.set_tooltip_text(help_text)
    return badge


def range_text(found):
    if found.minimum is None and found.maximum is None:
        return "any"
    if found.maximum is None:
        tier = found.tier_at(found.minimum)
        text = f"from {number(found.minimum)}" + (f" · T{tier}" if tier else "")
    elif found.minimum is None:
        text = f"up to {number(found.maximum)}"
    else:
        text = f"{number(found.minimum)} to {number(found.maximum)}"
    return ("average " if is_average(found) else "") + text


def is_average(found):
    return " to " in found.text and len(values(found.text)) > 1


def affix_label(text):
    """Texto de un modificador con los números destacados."""
    widget = label("", "affix", width=40)
    # El texto viene del juego: se escapa entero y solo se añade el formato propio.
    parts = re.split(r"([+-]?\d+(?:\.\d+)?%?)", text)
    widget.set_markup("".join(f"<b>{p}</b>" if i % 2 else GLib.markup_escape_text(p) for i, p in enumerate(parts)))
    return widget


def bar_row(bar, caption, align):
    align.add_widget(caption)
    box = Gtk.Box(spacing=8)
    box.append(bar)
    box.append(caption)
    return box


def roll_bar(modifier, align):
    """Barra fija con la posición de la tirada en su rango, o None si no tiene rango."""
    if modifier.roll is None:
        return None
    bar = RangeBar(Filter("", value=modifier.roll, low=0, high=100))
    bar.set_tooltip_text(describe_roll(modifier))
    return bar_row(bar, Gtk.Label(label=roll_ranges(modifier.lines), xalign=1, css_classes=["dim", "number"]), align)


def modifier_row(modifier, ladder, entry, show_kind, captions, sides, mark="This item"):
    """Con entry, se marca para buscarlo y su barra ajusta el rango. «captions» y «sides» alinean las columnas entre filas; «mark» es de quién es el valor señalado."""
    line = Gtk.Box(spacing=8, css_classes=["modifier"])
    texts = column(0)
    texts.set_hexpand(True)
    check = None
    refreshers = []
    if entry:
        check = Gtk.CheckButton(active=entry.active, sensitive=entry.searchable, valign=Gtk.Align.START)
        check.update_property([Gtk.AccessibleProperty.LABEL], ["\n".join(modifier.lines) or modifier.name])
        line.append(check)

    def text_line(text):
        widget = affix_label(text)
        if entry and entry.searchable:  # todo el texto marca, no solo la casilla
            click = Gtk.GestureClick()
            click.connect("released", lambda *_: check.set_active(not check.get_active()))
            widget.add_controller(click)
        texts.append(widget)

    def filter_bar(found, line):
        caption = Gtk.Label(xalign=1, css_classes=["dim", "number"])

        def refresh():
            caption.set_label(range_text(found) if entry.active else roll_ranges([line]))
            bar.queue_draw()

        def changed():
            check.set_active(True)  # ajustar un modificador es querer buscarlo
            refresh()

        bar = RangeBar(found, lambda: entry.active, changed)
        bar.set_tooltip_text("\n".join(filter(None, [
            f"▼ {mark}: {number(found.value)}" + (" on average" if is_average(found) else "") + f". {describe_roll(modifier)}",
            "The marks below are the tiers." if found.steps else "",
            "Drag the ends to choose which values to search for."])))
        refreshers.append(refresh)
        refresh()
        texts.append(bar_row(bar, caption, captions))

    filters = entry.filters if entry else []
    if filters:  # uno por línea del modificador
        for found, source in zip(filters, modifier.lines):
            text_line(found.text)
            if not found.ids:
                texts.append(label("No trade filter", "dim"))
            elif found.adjustable:
                filter_bar(found, source)
    else:
        for text in map(plain_line, modifier.lines or [modifier.name]):
            text_line(text)
    if not any(f.adjustable for f in filters) and (fixed := roll_bar(modifier, captions)):
        texts.append(fixed)
    if check:
        def toggled(_):
            entry.active = check.get_active()
            for refresh in refreshers:
                refresh()

        check.connect("toggled", toggled)
    line.append(texts)

    side = column(2)
    side.set_valign(Gtk.Align.START)
    sides.add_widget(side)
    if badge := tier_badge(modifier, ladder):
        badge.set_halign(Gtk.Align.END)
        side.append(badge)
    if show_kind and (kind := describe_kind(modifier)):
        side.append(Gtk.Label(label=kind.replace(" ", "\n"), xalign=1, justify=Gtk.Justification.RIGHT, css_classes=["dim"]))
    line.append(side)
    return line


def base_choice(search):
    """Botones para buscar cualquier base de la clase del objeto o solo la suya, o None si no hay elección."""
    if not search.base:
        return None
    box, group = Gtk.Box(spacing=8), Gtk.Box(css_classes=["linked"])
    box.append(Gtk.Label(label="Base", css_classes=["dim"]))
    whole = Gtk.ToggleButton(label=f"Any ({search.item.item_class})", active=not search.exact_base)
    exact = Gtk.ToggleButton(label=search.base, group=whole, active=search.exact_base)
    exact.connect("toggled", lambda button: setattr(search, "exact_base", button.get_active()))
    group.append(whole)
    group.append(exact)
    box.append(group)
    return box


def sample_search(market, item, settings, state, resized=lambda: None):
    """Botón de un paso del plan que despliega lo que se va a buscar, para ajustarlo antes de abrir el navegador.

    «state» es un diccionario que conserva lo ajustado aunque se vuelva a dibujar el paso.
    """
    if state.get("item") != item:
        state.update(item=item, search=sample(item, settings), open=False)
    search = state["search"]
    box, options = column(6), column(6)
    if item.rarity == "Unique":
        options.append(label(f"Unique: {item.name}", "rarity-unique"))
    elif choice := base_choice(search):
        options.append(choice)
    if search.entries:
        options.append(label("The name is enough. Tick a modifier to ask for a better roll." if item.rarity == "Unique" else
                             "Tick what to search for and drag the bar. ▼ is what the plan asks for; the bar goes up to the best tier on this base.", "dim"))
    aligned = [Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in range(2)]
    for entry in search.entries:
        options.append(modifier_row(entry.modifier, entry.ladder, entry, False, *aligned, "In the plan"))
    options.append(trade_button(market, search, settings, "Open in browser"))
    options.set_visible(state["open"])
    button = Gtk.ToggleButton(label="Search on trade", active=state["open"], halign=Gtk.Align.START,
                              tooltip_text="Choose the base, modifiers and ranges before opening the official site")

    def toggled(_):
        state["open"] = button.get_active()
        options.set_visible(state["open"])
        resized()

    button.connect("toggled", toggled)
    box.append(button)
    box.append(options)
    return box


def trade_button(market, search, settings, text="Search on trade"):
    """Botón que abre la búsqueda en el navegador, y debajo el motivo si no se puede."""
    box = column(4)
    problem = label("", "worse")
    problem.set_visible(False)

    def failed(text):
        problem.set_label(text)
        problem.set_visible(True)

    def clicked(_):
        problem.set_visible(False)
        query = build_query(search.item, search.entries, STATUSES[settings["trade_status"]], search.base if search.exact_base else "")
        market.trade_league(lambda league: open_link(build_link(query, league), None, failed), failed)

    button = Gtk.Button(label=text, css_classes=["suggested-action"],
                        tooltip_text="Opens the official site in your browser with what you ticked")
    button.connect("clicked", clicked)
    box.append(button)
    box.append(problem)
    return box


def price_view(market, item, resized=lambda: None):
    """Caja que se rellena cuando llega el precio, o None si este objeto no se consulta."""
    box = column(4)
    box.append(row(label("Price"), label("Searching…", "dim")))

    def arrived(result):
        if released(box):
            return
        while child := box.get_first_child():
            box.remove(child)
        if isinstance(result, Quote):
            line, texts = Gtk.Box(spacing=12), column(4)
            texts.set_hexpand(True)
            texts.append(row(label("Price"), label(result.price, "price")))
            texts.append(label(" · ".join(result.details), "dim", width=38))
            line.append(paint(Gtk.Image(icon_name="pc-orb", pixel_size=48), item.name, result.picture))
            line.append(texts)
            box.append(line)
        else:
            box.append(label(result, "dim"))
        resized()

    return box if market.price(item, arrived) else None


def comparison_view(item, equipped, judge, checks, save, first=0, resized=lambda: None, keep=None, weapons=None, guide=None):
    """Los botones para comparar el objeto y lo que se elija ver, o None si no es equipo.

    «equipped» es None si no hay personaje, y «judge» (ver verdict_view), si no se compara con el plan. «checks» dice por hueco qué
    impediría llevar todo el equipo (ver verdict.wear_checks); puede tardar. «save» guarda el objeto
    en un hueco. «first» es lo que se ve de entrada: 0 nada, 1 la comparación con el plan, 2 la del equipo, 3 la guía de fabricación.
    «keep» permite guardarlo para el plan (ver verdict_view). «weapons» devuelve [damage.Placement], para lo que va en las manos.
    «guide» crea la guía de fabricación (craftview.guide_view), o es None si no se ofrece.
    """
    slots = equipment.possible_slots(item.item_class)
    if not slots:
        return None
    box, area = column(6), Adw.Bin()
    buttons = Gtk.Box(css_classes=["linked"], homogeneous=True)
    plan = Gtk.ToggleButton(label="Compare with plan", tooltip_text="Says whether it is worth wearing at some point of your plan, even for a while")
    gear = Gtk.ToggleButton(label="Compare with equipped", tooltip_text="Shows the difference with what you wear, and lets you equip it")
    if judge:
        buttons.append(plan)
    buttons.append(gear)
    arms = Gtk.ToggleButton(label="Compare weapons", tooltip_text="Shows the damage of each skill with the item in either hand of every weapon set")
    craft = Gtk.ToggleButton(label="Craft it", tooltip_text="Shows how to turn this item into one your build wants, step by step. Copy it again after each step.")
    choices = [plan, gear, arms, craft]
    if weapons and equipped is not None and slots[0].startswith("Weapon"):
        buttons.append(arms)
    box.append(buttons)
    if guide:
        box.append(craft)
    box.append(area)

    def draw():
        if gear.get_active():
            content = _gear_view(item, slots, equipped, checks, save, lambda: gear.set_active(False), resized)
        elif arms.get_active():
            content = weapons_view(weapons, resized)
        elif craft.get_active():
            content = guide(resized)
        else:
            content = column(6)
            if plan.get_active():
                content.append(verdict_view(judge, resized, keep))
            if table := stats_box(item, {}):
                content.append(table)
        swap(area, content)
        area.set_visible(content.get_first_child() is not None)
        resized()

    def toggled(button):
        others = [b for b in choices if b is not button and b.get_active()]
        if button.get_active() and others:
            others[0].set_active(False)  # solo una a la vez; este cambio ya vuelve a dibujar
        else:
            draw()

    if first == 1 and judge:
        plan.set_active(True)
    elif first == 2:
        gear.set_active(True)
    elif first == 3 and guide:
        craft.set_active(True)
    for button in choices:
        button.connect("toggled", toggled)
    draw()
    return box


def _gear_view(item, slots, equipped, checks, save, cancel, resized):
    """El objeto frente a lo equipado, y los botones para equiparlo, uno por hueco, o dejarlo."""
    box = column(6)
    if equipped is None:
        box.append(label("Add your character in the PathCompanion window first.", "dim"))
        return box
    if table := stats_box(item, equipped):
        box.append(table)
    if empty := [slot for slot in slots if slot not in equipped]:
        box.append(label(f"Nothing equipped in {' or '.join(empty)}.", "dim"))
    box.append(_checks_view(checks, resized))
    line = Gtk.Box(spacing=8)
    if len(slots) > 1:
        line.append(Gtk.Label(label="Equip in", css_classes=["dim"]))
    group = Gtk.Box(css_classes=["linked"], hexpand=True)
    for slot in slots:
        button = Gtk.Button(label=slot if len(slots) > 1 else "Equip",
                            tooltip_text=f"Saves this item as your gear in {slot}. Nothing changes in the game.")
        button.connect("clicked", lambda _, slot=slot: save(slot))
        group.append(button)
    line.append(group)
    button = Gtk.Button(label="Cancel", tooltip_text="Keeps your gear as it is")
    button.connect("clicked", lambda _: cancel())
    line.append(button)
    box.append(line)
    return box


def _placement_change(placement):
    """Cuánto cambia el daño de media en ese hueco, con flecha y color."""
    percent = placement.percent
    if percent is None:
        return label("new skills" if any(s.after for s in placement.skills) else "no damage", "dim")
    whole = round(percent)
    return label(f"{'▲' if whole > 0 else '▼'} {whole:+d}%" if whole else "same", "number", "better" if whole > 0 else "worse" if whole < 0 else "dim")


def weapons_view(load, resized=lambda: None):
    """El objeto en cada mano de cada conjunto de armas: se elige uno y se ve el DPS de las armas y el daño por habilidad.

    «load» devuelve [damage.Placement] y puede tardar: se llama con el panel ya a la vista.
    """
    box = column(6, "verdict")
    box.append(label("Checking your weapons…", "dim"))

    def fill():
        if released(box):
            return GLib.SOURCE_REMOVE
        found = load()
        box.remove(box.get_first_child())
        if found:
            _show_placements(box, found, resized)
        else:
            box.append(label("There is nothing to compare: import your character again.", "dim"))
        resized()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(60, fill)
    return box


def _show_placements(box, found, resized):
    area, by_hand = Adw.Bin(), Gtk.CheckButton(label="Show each hand")
    # De entrada, donde más daño se hace con él, no donde más mejora: un conjunto flojo mejora con cualquier cosa.
    state = {"shown": max(found, key=lambda p: sum(s.after or 0 for s in p.skills if s.wanted) or sum(s.after or 0 for s in p.skills) / 1000)}
    box.append(label("Where to wear it", "section"))
    group = None
    for placement in found:
        hand = "off hand" if placement.slot.startswith("Weapon 2") else "main hand"
        name = placement.current.name or placement.current.base if placement.current else "an empty slot"
        button = Gtk.CheckButton(label=f"Set {placement.weapon_set}, {hand}: versus {name}", active=placement is state["shown"])
        button.get_last_child().set_ellipsize(Pango.EllipsizeMode.END)
        button.set_tooltip_text(name)
        button.set_hexpand(True)
        if group:
            button.set_group(group)
        group = group or button

        def chosen(button, placement=placement):
            if button.get_active():
                state["shown"] = placement
                draw()

        button.connect("toggled", chosen)
        line = Gtk.Box(spacing=8)
        line.append(button)
        line.append(_placement_change(placement))
        box.append(line)

    def draw():
        placement = state["shown"]
        by_hand.set_visible(any(skill.hands for skill in placement.skills))
        swap(area, _placement_view(placement, by_hand.get_active()))
        resized()

    by_hand.connect("toggled", lambda _: draw())
    box.append(by_hand)
    box.append(area)
    draw()


def _damage_text(before, after):
    return " → ".join("cannot use" if value is None else f"{value:,.0f}" for value in (before, after))


def _placement_view(placement, by_hand):
    """Las armas y las habilidades con el objeto en uno de los huecos."""
    box = column(2)

    def add(text, detail, *classes):
        line = row(label(text, width=26), label(detail, "number", *classes, width=24))
        line.get_last_child().set_xalign(1)
        box.append(line)

    def kind(before, after):
        return [] if (before or 0) == (after or 0) else ["better" if (after or 0) > (before or 0) else "worse"]

    if placement.removed:
        box.append(label(f"You would have to take off {placement.removed.name or placement.removed.base}", "worse"))
    if placement.weapons:
        box.append(label("Weapon DPS", "section"))
    for hand, name, before, after in placement.weapons:
        text = " → ".join("none" if value is None else f"{value:,.0f}" for value in (before, after))
        add(f"{hand}: {name or 'empty'}", text, *kind(before, after))
    if not placement.skills:
        box.append(label("No damage skill of yours works with these weapons.", "dim"))
        return box
    title = label("Estimated damage by skill", "section")
    title.set_tooltip_text("Per second, only to compare: it uses your gear, jewels and passives, and does not count support gems, "
                           "conditional effects, accuracy, penetration or damage over time. With two weapons, attacks alternate between them.")
    box.append(title)
    for skill in placement.skills:
        about = "not yours yet" if skill.planned else "" if skill.wanted or not any(s.wanted for s in placement.skills) else "not in your build"
        change = f"  {100 * (skill.after / skill.before - 1):+.0f}%" if skill.before and skill.after is not None else ""
        add(f"{skill.name}{f' ({about})' if about else ''}", _damage_text(skill.before, skill.after) + change, *kind(skill.before, skill.after))
        for hand, before, after in skill.hands if by_hand else ():
            add(f"    {hand}", _damage_text(before, after), "dim")
        if skill.elsewhere:
            box.append(label(f"    Weapon set {skill.elsewhere[0]} does more: {skill.elsewhere[1]:,.0f}", "dim"))
    return box


def _checks_view(load, resized):
    """Si se podría seguir llevando todo el equipo, antes de decidir."""
    box = column(2)
    box.append(label("Checking your attributes…", "dim"))

    def fill():
        if released(box):  # ya se ha cerrado: no hay que calcular nada
            return GLib.SOURCE_REMOVE
        found = load()
        box.remove(box.get_first_child())
        for slot, lines in found.items():
            for text, detail, kind in lines:
                line = label(f"{slot}: {text}" if len(found) > 1 else text, kind)
                box.append(line)
                box.append(label(detail, "dim"))
        if found and not any(found.values()):
            box.append(label("You can wear it with the rest of your gear.", "dim"))
        resized()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(60, fill)
    return box


def material_icons(names, size=28):
    """Las imágenes de lo que se usa en un paso de una receta, o None si no usa nada."""
    if not names:
        return None
    box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    for name in names:
        box.append(paint(Gtk.Image(icon_name="pc-orb", pixel_size=size, tooltip_text=name), name))
    return box


def change_label(name, change):
    """Diferencia con lo equipado: flecha, signo y color."""
    if change is None:
        return Gtk.Label(label="no data", xalign=1, css_classes=["dim"])
    change = round(change)
    if not change:
        return Gtk.Label(label="same", xalign=1, css_classes=["dim"])
    unit = "%" if name.endswith("Res.") else ""
    return Gtk.Label(label=f"{'▲' if change > 0 else '▼'} {change:+d}{unit}", xalign=1,
                     css_classes=["number", "better" if change > 0 else "worse"])


def stats_table(item, equipped):
    """Una fila por dato y una columna por pieza equipada con la que se compara, o None si no hay datos."""
    slots = equipment.slots_to_compare(item, equipped)
    changes = {slot: differences(item, equipped[slot]) for slot in slots}
    names = [name for name, value in metrics(item).items() if value or any(name in c for c in changes.values())]
    if not names:
        return None
    grid = Gtk.Grid(column_spacing=20, row_spacing=2, css_classes=["stats"])
    if slots:
        grid.attach(Gtk.Label(label="This", xalign=1, valign=Gtk.Align.START, css_classes=["dim"]), 1, 0, 1, 1)
    for position, slot in enumerate(slots, 2):
        current = equipped[slot]
        title = Gtk.Label(label=f"{'≈ ' if current.approximate else ''}Versus {slot}\n{current.name}", xalign=1, justify=Gtk.Justification.RIGHT,
                          ellipsize=Pango.EllipsizeMode.END, max_width_chars=22, css_classes=["dim"], tooltip_text=f"{current.name} ({slot})")
        grid.attach(title, position, 0, 1, 1)
    for line, name in enumerate(names, 1):
        value = metrics(item)[name] or 0
        grid.attach(Gtk.Label(label=name, xalign=0, hexpand=True), 0, line, 1, 1)
        unit = "%" if name.endswith("Res.") else ""
        grid.attach(Gtk.Label(label=f"{value:.0f}{unit}", xalign=1, css_classes=["number"]), 1, line, 1, 1)
        for position, slot in enumerate(slots, 2):
            if name in changes[slot]:
                grid.attach(change_label(name, changes[slot][name]), position, line, 1, 1)
    return grid


def affix_dots(title, free, total):
    """Un punto por hueco de afijo: lleno si está ocupado, vacío si está libre."""
    used = max(0, total - free)
    text = f"{title}: {used} of {total}, {free} open"
    box = Gtk.Box(spacing=5, tooltip_text=text)
    box.append(Gtk.Label(label=title, css_classes=["dim"]))
    dots = Gtk.Label(label="●" * used + "○" * free, css_classes=["dots"])
    dots.update_property([Gtk.AccessibleProperty.LABEL], [text])
    box.append(dots)
    return box


def facts_line(item):
    """Nivel, estados y huecos de afijo, o None."""
    box = Adw.WrapBox(child_spacing=12, line_spacing=4)
    if item.level:
        box.append(Gtk.Label(label=f"Item level {item.level}", css_classes=["dim"]))
    for flag in item.flags:
        box.append(Gtk.Label(label=FLAGS[flag], css_classes=["flag", *(["bad"] if flag == "Corrupted" else [])]))
    if item.open_affixes:
        for title, free in zip(("Prefixes", "Suffixes"), item.open_affixes):
            box.append(affix_dots(title, free, item.affix_limit))
    return box if box.get_first_child() else None


def header(item):
    rarity = f"rarity-{item.rarity.lower()}" if item.rarity in ("Normal", "Magic", "Rare", "Unique") else "rarity-currency"
    box = column(0, "item-header", rarity)
    for text, style in ((item.name, "name"), (item.base, "base")):
        if text:
            line = label(text, style, rarity)
            line.set_xalign(0.5)
            line.set_justify(Gtk.Justification.CENTER)
            box.append(line)
    return box


def verdict_view(load, resized=lambda: None, keep=None):
    """Caja que dice si compensa llevar el objeto en algún momento del plan. «load» devuelve [Verdict] y puede tardar: se llama con el panel ya a la vista.

    [] si el plan no trata esa clase de objeto; un texto, si no se ha podido calcular.
    «keep» es (la función que devuelve (kept.Fit, si ya está guardado), la que lo guarda o lo quita), o None si no se ofrece.
    """
    box = column(2, "verdict")
    box.append(label("Checking your plan…", "dim"))

    def fill():
        if released(box):
            return GLib.SOURCE_REMOVE
        found = load()
        while child := box.get_first_child():
            box.remove(child)
        if isinstance(found, str):
            box.append(label(found, "dim"))
        elif found:
            _show_verdicts(box, found)
            if keep and (view := _keep_view(*keep, found)):
                box.append(view)
        else:
            box.append(label("Your plan does not cover this kind of item.", "dim"))
        resized()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(60, fill)
    return box


def _keep_view(load, store, verdicts):
    """Dónde encajaría en el plan y el botón para guardarlo en él, o None si no aporta nada."""
    fit, kept = load()
    if not (fit.useful or kept or any(v.useful for v in verdicts)):
        return None
    box = column(4)
    box.append(label("In your plan", "section"))
    if not fit.useful and not kept:  # frente a lo que lleva sí mejora
        box.append(label("With the items you already kept, it adds nothing.", "dim"))
        return box
    box.append(label(fit.text if fit.placed else f"The plan will not count on it for now. {fit.text}.", *([] if fit.placed else ["mixed"])))
    button = Gtk.ToggleButton(active=kept, halign=Gtk.Align.START)

    def draw():
        button.set_label("Kept for your plan" if button.get_active() else "Keep for your plan")
        button.set_tooltip_text("Press to take it out of your plan" if button.get_active() else
                                "Your plan will count on this item. Nothing changes in the game.")

    def toggled(_):
        draw()
        store(button.get_active())

    draw()
    button.connect("toggled", toggled)
    box.append(button)
    return box


def _show_verdicts(box, found):
    first, *others = found
    marks = {"better": "▲", "worse": "▼", "mixed": "◆", "same": "="}

    def headline(verdict, *classes):
        # Con consejo manda este: algo mejor que no se puede llevar nunca no es una mejora.
        kind = {"now": "better", "later": "mixed", "maybe": "mixed", "never": "worse"}.get(verdict.when, verdict.kind)
        return label(f"{marks[kind]} {verdict.advice or verdict.title}", kind, *classes)

    def add(text, detail, kind, *classes):
        line = row(label(text, *filter(None, [kind]), width=30), label(detail, *classes, width=24))
        line.get_last_child().set_wrap(True)
        line.get_last_child().set_xalign(1)
        line.get_last_child().set_justify(Gtk.Justification.RIGHT)
        box.append(line)

    box.append(headline(first, "headline"))
    for text, detail, kind in first.moments:
        add(text, detail, kind, "dim")
    if first.advice:
        box.append(label(first.title, first.kind))
    if first.current or first.level:
        box.append(label(f"{first.slot}, versus {first.current or 'an empty slot'}{f', at level {first.level}' if first.level else ''}", "dim"))
    if first.lines:
        box.append(label("Build overall", "section"))
    for text, detail, kind in first.lines:
        add(text, detail, kind, "dim")
    if first.skills:
        title = label("Estimated damage by skill", "section")
        title.set_tooltip_text("Compares this item with yours using your gear, jewels and passives. It does not count support gems, "
                               "conditional effects, accuracy, penetration or damage over time.")
        box.append(title)
    for text, value, kind in first.skills:
        add(text, value, "", "number", *filter(None, [kind]))
    if others:
        box.append(label("Other slots", "section"))
    for verdict in others:
        line = headline(verdict)
        line.set_label(f"{verdict.slot}: {line.get_label()}")
        rows = [(verdict.title, "", ""), *verdict.moments, *verdict.lines, *verdict.skills] if verdict.advice else [*verdict.lines, *verdict.skills]
        line.set_tooltip_text("\n".join(" · ".join(filter(None, (text, detail))) for text, detail, _ in rows) or None)
        box.append(line)


def stats_box(item, equipped):
    """La tabla de datos con sus aclaraciones, o None si no hay datos."""
    table = stats_table(item, equipped)
    if not table:
        return None
    box = column(6)
    box.append(table)
    if item.dps and item.dps[0] and item.dps[1]:
        box.append(label(f"DPS: {item.dps[0]:.0f} physical, {item.dps[1]:.0f} elemental or chaos", "dim"))
    if item.dps and any(not equipped[slot].dps and metrics(equipped[slot])["DPS"] for slot in equipment.slots_to_compare(item, equipped)):
        box.append(label("The DPS of what you wear is calculated from its base and modifiers.", "dim"))
    if any(equipped[slot].approximate for slot in equipment.slots_to_compare(item, equipped)):
        box.append(label("≈ Approximate values. Update that piece by copying it in game.", "dim"))
    return box


def item_view(item, warning="", search=None, price=None, trade=None, comparison=None):
    """search es la búsqueda que se puede ajustar; sin ella, los modificadores solo se muestran. Con comparison (comparison_view), los datos van en ella."""
    panel = column(0, "panel")
    panel.append(header(item))
    box = column(6, "body")
    panel.append(box)
    if facts := facts_line(item):
        box.append(facts)
    if warning:
        box.append(label(warning, "worse"))
    if price:
        box.append(price)
    if stats := comparison or stats_box(item, {}):
        box.append(stats)

    if item.modifiers and item.rarity != "Currency":
        box.append(Gtk.Separator())
        aligned = [Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in range(2)]

        def show_kind(modifier):  # en un único, casi todos lo son
            return item.rarity != "Unique" or not is_explicit(modifier)

        if search is None:
            pool = find_pool(item)
            for modifier in item.modifiers:
                box.append(modifier_row(modifier, find_ladder(modifier, pool, item.level), None, show_kind(modifier), *aligned))
        else:
            if not any(m.tier is not None or m.roll is not None for m in item.modifiers):
                box.append(label("This text has no tiers or ranges. Try copying it with Ctrl+Alt+C.", "dim"))
            else:
                box.append(label("Tick what to search for and drag the bar. ▼ is this item.", "dim"))
            for entry in search.entries:
                box.append(modifier_row(entry.modifier, entry.ladder, entry, show_kind(entry.modifier), *aligned))
    if trade:
        if choice := base_choice(search):
            box.append(choice)
        trade.set_margin_top(4)
        box.append(trade)
    return panel


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    body = column(0, "body")
    body.append(label(text))
    box.append(body)
    return box
