"""Vista de un objeto, común al panel y a la ventana: datos, comparación, modificadores y búsqueda en trade."""
import re

from gi.repository import Adw, GLib, Gtk, Pango

from pathcompanion import equipment
from pathcompanion.affixes import find_ladder, find_pool, is_explicit, values
from pathcompanion.item import plain_line
from pathcompanion.market import Quote
from pathcompanion.rangebar import RangeBar
from pathcompanion.trade import STATUSES, Filter, build_link, build_query, open_link

KINDS = {"implicit": "Implícito", "rune": "Runa", "enchant": "Encantamiento"}
FLAGS = {"Corrupted": "Corrupto", "Mirrored": "Reflejado", "Unidentified": "Sin identificar",
         "Fractured Item": "Fracturado", "Sanctified": "Santificado"}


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
    return f"{round(value, 2):g}".replace(".", ",")


def describe_kind(modifier):
    if "Prefix" in modifier.kind:
        text = "Prefijo"
    elif "Suffix" in modifier.kind:
        text = "Sufijo"
    elif "Unique" in modifier.kind:
        text = "Único"
    elif "Implicit" in modifier.kind:
        text = "Implícito"
    else:
        text = KINDS.get(modifier.kind, modifier.kind)
    for word, translated in (("Fractured", "fracturado"), ("Crafted", "artesanal"), ("Desecrated", "profanado")):
        if word in modifier.kind:
            text += f" {translated}"
    return text


def roll_ranges(lines):
    return " y ".join(f"{number(low)}–{number(high)}" for line in lines for _, low, high in values(line) if low != high)


def describe_roll(modifier):
    ranges = roll_ranges(modifier.lines)
    return f"Rango {ranges}, tirada al {modifier.roll}%." if ranges and modifier.roll is not None else ""


def tier_quality(tier, total):
    """Estilo del tier: el mejor, bueno (en la mitad alta) o ninguno."""
    return "top" if tier == 1 else "good" if total and tier <= (total + 1) / 2 else None


def tier_badge(modifier, ladder):
    if modifier.tier is None:
        return None
    quality = tier_quality(modifier.tier, ladder and ladder.total)
    badge = Gtk.Label(label=f"T{modifier.tier} de {ladder.total}" if ladder else f"T{modifier.tier}",
                      css_classes=["tier", *filter(None, [quality])])
    help_text = "T1 es el mejor tier."
    if ladder:
        help_text += f" Este aparece desde el nivel de objeto {ladder.tiers[ladder.index].level}."
    if ladder and ladder.chance:
        kind = "prefijo" if "Prefix" in modifier.kind else "sufijo"
        help_text += (f"\nUn {kind} nuevo en esta base sale con este tier o uno mejor 1 de cada {max(1, round(1 / ladder.chance))} veces."
                      "\nEstimación con los pesos de Krakenbul, publicados por PoE2DB. Difícil no siempre significa útil.")
    badge.set_tooltip_text(help_text)
    return badge


def range_text(found):
    if found.minimum is None and found.maximum is None:
        return "cualquiera"
    if found.maximum is None:
        tier = found.tier_at(found.minimum)
        text = f"desde {number(found.minimum)}" + (f" · T{tier}" if tier else "")
    elif found.minimum is None:
        text = f"hasta {number(found.maximum)}"
    else:
        text = f"{number(found.minimum)} a {number(found.maximum)}"
    return ("media " if is_average(found) else "") + text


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


def modifier_row(modifier, ladder, entry, show_kind, captions, sides):
    """Con entry, se marca para buscarlo y su barra ajusta el rango. Los dos últimos alinean las columnas entre filas."""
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
            f"▼ Este objeto: {number(found.value)}" + (" de media" if is_average(found) else "") + f". {describe_roll(modifier)}",
            "Las marcas de abajo son los tiers." if found.steps else "",
            "Arrastra los extremos para elegir qué valores buscar."])))
        refreshers.append(refresh)
        refresh()
        texts.append(bar_row(bar, caption, captions))

    filters = entry.filters if entry else []
    if filters:  # uno por línea del modificador
        for found, source in zip(filters, modifier.lines):
            text_line(found.text)
            if not found.ids:
                texts.append(label("Sin filtro en trade", "dim"))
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


def trade_button(market, item, entries, settings):
    """Botón que abre la búsqueda en el navegador, y debajo el motivo si no se puede."""
    box = column(4)
    problem = label("", "worse")
    problem.set_visible(False)

    def failed(text):
        problem.set_label(text)
        problem.set_visible(True)

    def clicked(_):
        problem.set_visible(False)
        query = build_query(item, entries, STATUSES[settings["trade_status"]])
        market.trade_league(lambda league: open_link(build_link(query, league), None, failed), failed)

    button = Gtk.Button(label="Buscar en trade", css_classes=["suggested-action"],
                        tooltip_text="Abre la web oficial en tu navegador con lo que has marcado")
    button.connect("clicked", clicked)
    box.append(button)
    box.append(problem)
    return box


def price_view(market, item, resized=lambda: None):
    """Caja que se rellena cuando llega el precio, o None si este objeto no se consulta."""
    box = column(4)
    box.append(row(label("Precio"), label("Buscando…", "dim")))

    def arrived(result):
        while child := box.get_first_child():
            box.remove(child)
        if isinstance(result, Quote):
            box.append(row(label("Precio"), label(result.price, "price")))
            box.append(label(" · ".join(result.details), "dim"))
        else:
            box.append(label(result, "dim"))
        resized()

    return box if market.price(item, arrived) else None


def save_buttons(slots, save):
    """Botones que guardan el objeto como equipado, uno por hueco, o None si no va en ninguno."""
    if not slots:
        return None
    box = Gtk.Box(spacing=8, valign=Gtk.Align.START)
    if len(slots) > 1:
        box.append(Gtk.Label(label="Guardar en", css_classes=["dim"]))
    group = Gtk.Box(css_classes=["linked"])
    for slot in slots:
        button = Gtk.Button(label=slot if len(slots) > 1 else f"Guardar en {slot}",
                            tooltip_text=f"Guarda este objeto como tu equipo en {slot}. No cambia nada en el juego.")
        button.connect("clicked", lambda _, slot=slot: save(slot))
        group.append(button)
    box.append(group)
    return box


def change_label(name, change):
    """Diferencia con lo equipado: flecha, signo y color."""
    if change is None:
        return Gtk.Label(label="sin dato", xalign=1, css_classes=["dim"])
    change = round(change)
    if not change:
        return Gtk.Label(label="igual", xalign=1, css_classes=["dim"])
    unit = "%" if name.startswith("Res.") else ""
    return Gtk.Label(label=f"{'▲' if change > 0 else '▼'} {change:+d}{unit}", xalign=1,
                     css_classes=["number", "better" if change > 0 else "worse"])


def stats_table(item, equipped):
    """Una fila por dato y una columna por pieza equipada con la que se compara, o None si no hay datos."""
    slots = equipment.slots_to_compare(item, equipped)
    changes = {slot: equipment.compare(item, equipped[slot]) for slot in slots}
    names = [name for name, value in equipment.metrics(item).items() if value or any(name in c for c in changes.values())]
    if not names:
        return None
    grid = Gtk.Grid(column_spacing=20, row_spacing=2, css_classes=["stats"])
    if slots:
        grid.attach(Gtk.Label(label="Este", xalign=1, valign=Gtk.Align.START, css_classes=["dim"]), 1, 0, 1, 1)
    for position, slot in enumerate(slots, 2):
        current = equipped[slot]
        title = Gtk.Label(label=f"{'≈ ' if current.approximate else ''}Frente a {slot}\n{current.name}", xalign=1, justify=Gtk.Justification.RIGHT,
                          ellipsize=Pango.EllipsizeMode.END, max_width_chars=22, css_classes=["dim"], tooltip_text=f"{current.name} ({slot})")
        grid.attach(title, position, 0, 1, 1)
    for line, name in enumerate(names, 1):
        value = equipment.metrics(item)[name] or 0
        grid.attach(Gtk.Label(label=name, xalign=0, hexpand=True), 0, line, 1, 1)
        unit = "%" if name.startswith("Res.") else ""
        grid.attach(Gtk.Label(label=f"{value:.0f}{unit}", xalign=1, css_classes=["number"]), 1, line, 1, 1)
        for position, slot in enumerate(slots, 2):
            if name in changes[slot]:
                grid.attach(change_label(name, changes[slot][name]), position, line, 1, 1)
    return grid


def affix_dots(title, free, total):
    """Un punto por hueco de afijo: lleno si está ocupado, vacío si está libre."""
    used = max(0, total - free)
    text = f"{title}: {used} de {total}, {free} {'libre' if free == 1 else 'libres'}"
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
        box.append(Gtk.Label(label=f"Nivel de objeto {item.level}", css_classes=["dim"]))
    for flag in item.flags:
        box.append(Gtk.Label(label=FLAGS[flag], css_classes=["flag", *(["bad"] if flag == "Corrupted" else [])]))
    if item.open_affixes:
        for title, free in zip(("Prefijos", "Sufijos"), item.open_affixes):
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


def item_view(item, equipped=None, warning="", entries=None, price=None, trade=None, actions=None):
    """entries son los modificadores preparados para buscar; sin ellos, solo se muestran."""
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

    if table := stats_table(item, equipped or {}):
        box.append(table)
        if item.dps and item.dps[0] and item.dps[1]:
            box.append(label(f"DPS: {item.dps[0]:.0f} físico, {item.dps[1]:.0f} elemental o caos", "dim"))
        if any(equipped[slot].approximate for slot in equipment.slots_to_compare(item, equipped or {})):
            box.append(label("≈ Valores aproximados. Actualiza esa pieza copiándola en el juego.", "dim"))

    if item.modifiers and item.rarity != "Currency":
        box.append(Gtk.Separator())
        aligned = [Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in range(2)]

        def show_kind(modifier):  # en un único, casi todos lo son
            return item.rarity != "Unique" or not is_explicit(modifier)

        if entries is None:
            pool = find_pool(item)
            for modifier in item.modifiers:
                box.append(modifier_row(modifier, find_ladder(modifier, pool, item.level), None, show_kind(modifier), *aligned))
        else:
            if not any(m.tier is not None or m.roll is not None for m in item.modifiers):
                box.append(label("Este texto no incluye tiers ni rangos. Prueba a copiarlo con Ctrl+Alt+C.", "dim"))
            else:
                box.append(label("Marca qué buscar y arrastra la barra. ▼ es este objeto.", "dim"))
            for entry in entries:
                box.append(modifier_row(entry.modifier, entry.ladder, entry, show_kind(entry.modifier), *aligned))
    if trade or actions:
        footer = Gtk.Box(spacing=8, margin_top=4)
        if trade:
            trade.set_hexpand(True)
            footer.append(trade)
        if actions:
            footer.append(actions)
        box.append(footer)
    return panel


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    body = column(0, "body")
    body.append(label(text))
    box.append(body)
    return box
