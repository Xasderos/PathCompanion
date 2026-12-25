"""Vista de un objeto, común al panel y a la ventana: datos, comparación, modificadores y búsqueda en trade."""
from gi.repository import Gtk, Pango

from pathcompanion import equipment
from pathcompanion.affixes import find_ladder, find_pool, values
from pathcompanion.item import plain_line
from pathcompanion.market import Quote
from pathcompanion.trade import STATUSES, build_link, build_query, open_link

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


def describe_modifier(modifier, ladder):
    """Tipo, rango del tier, tirada y rareza, en una línea."""
    parts = [describe_kind(modifier)]
    ranges = [f"{number(low)}–{number(high)}" for line in modifier.lines for _, low, high in values(line) if low != high]
    if ranges:
        parts.append(f"rango {' y '.join(ranges)}")
    if modifier.roll is not None:
        parts.append(f"tirada al {modifier.roll}%")
    if ladder and ladder.chance:
        parts.append(f"sale 1 de cada {max(1, round(1 / ladder.chance))}")
    return " · ".join(filter(None, parts))


def tier_badge(modifier, ladder):
    if modifier.tier is None:
        return None
    badge = Gtk.Label(label=f"T{modifier.tier} de {ladder.total}" if ladder else f"T{modifier.tier}",
                      valign=Gtk.Align.START, css_classes=["tier", *(["top"] if modifier.tier == 1 else [])])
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
    def named(value):
        tier = found.tier_at(value)
        return number(value) + (f" (T{tier})" if tier else "")

    if found.minimum is None and found.maximum is None:
        text = "Cualquier valor"
    elif found.maximum is None:
        text = f"Desde {named(found.minimum)}"
    else:
        text = f"De {number(found.minimum)} a {number(found.maximum)}"
    average = " to " in found.text and len(values(found.text)) > 1
    return text + (", de media" if average else "")


def range_control(found):
    """Botón con el rango que se busca; al pulsarlo aparecen las barras para cambiarlo."""
    caption = Gtk.Label(label=range_text(found))
    content = Gtk.Box(spacing=6)
    content.append(caption)
    content.append(Gtk.Image(icon_name="pan-down-symbolic"))
    button = Gtk.ToggleButton(child=content, halign=Gtk.Align.START, css_classes=["range"], tooltip_text="Ajustar el rango que se busca")
    bars = Gtk.Grid(column_spacing=8, visible=False)
    scales, shown = [], []

    def show_values():
        low, high = scales
        shown[0].set_label(number(low.get_value()))
        shown[1].set_label("sin límite" if high.get_value() >= found.high - 1e-9 else number(high.get_value()))

    def changed(scale):
        low, high = scales
        # Las dos barras no se cruzan: la que se mueve empuja a la otra.
        if low.get_value() > high.get_value():
            (high if scale is low else low).set_value(scale.get_value())
        found.minimum = round(low.get_value(), 2)
        found.maximum = round(high.get_value(), 2) if high.get_value() < found.high - 1e-9 else None
        caption.set_label(range_text(found))
        show_values()

    digits = {1: 0, 0.5: 1}.get(found.step, 2)
    for line, (title, value) in enumerate((("Mínimo", found.minimum), ("Máximo", found.maximum if found.maximum is not None else found.high))):
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, found.low, found.high, found.step)
        scale.set_digits(digits)
        scale.set_value(value if value is not None else found.low)
        scale.set_hexpand(True)
        scale.set_size_request(200, -1)
        scale.set_draw_value(False)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [f"{title}: {found.text}"])
        for low, _ in found.steps if not line else ():
            scale.add_mark(low, Gtk.PositionType.BOTTOM, None)  # donde empieza cada tier
        scales.append(scale)
        shown.append(Gtk.Label(xalign=1, width_chars=9, css_classes=["dim", "number"]))
        bars.attach(Gtk.Label(label=title, xalign=0, css_classes=["dim"]), 0, line, 1, 1)
        bars.attach(scale, 1, line, 1, 1)
        bars.attach(shown[-1], 2, line, 1, 1)
    show_values()
    for scale in scales:
        scale.connect("value-changed", changed)
    button.connect("toggled", lambda b: bars.set_visible(b.get_active()))
    box = column(2)
    box.append(button)
    box.append(bars)
    return box


def modifier_row(modifier, ladder, entry=None):
    """Con entry, incluye la casilla para buscarlo y el control de su rango."""
    texts = column(2)
    texts.set_hexpand(True)
    texts.append(label("\n".join(map(plain_line, modifier.lines)) or modifier.name, "affix"))
    if detail := describe_modifier(modifier, ladder):
        texts.append(label(detail, "dim"))
    line = Gtk.Box(spacing=10)
    if entry:
        check = Gtk.CheckButton(active=entry.active, sensitive=entry.searchable, valign=Gtk.Align.START)
        check.update_property([Gtk.AccessibleProperty.LABEL], ["\n".join(modifier.lines) or modifier.name])
        line.append(check)
        ranges = column(2)
        ranges.set_visible(entry.active)
        for found in entry.filters:
            if not found.ids:
                texts.append(label("La web de trade no tiene un filtro para " + ("esto." if len(entry.filters) == 1 else f"«{found.text}»."), "dim"))
            elif found.adjustable:
                ranges.append(range_control(found))
        texts.append(ranges)

        def toggled(_):
            entry.active = check.get_active()
            ranges.set_visible(entry.active)

        check.connect("toggled", toggled)
    line.append(texts)
    if badge := tier_badge(modifier, ladder):
        line.append(badge)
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
            for detail in result.details:
                box.append(label(detail, "dim"))
        else:
            box.append(label(result, "dim"))
        resized()

    return box if market.price(item, arrived) else None


def comparison_rows(item, equipped):
    for slot in equipment.slots_to_compare(item, equipped):
        current = equipped[slot]
        yield Gtk.Separator()
        yield label(f"Frente a {current.name} ({slot})", "dim")
        for name, change in equipment.compare(item, current).items():
            if change is None:
                yield row(label(name), label("sin dato", "dim"))
                continue
            change = round(change)
            tone = ["better"] if change > 0 else ["worse"] if change < 0 else []
            unit = "%" if name.startswith("Res.") else ""
            yield row(label(name), label(f"{change:+d}{unit}" if change else "igual", "number", *tone))
        if current.approximate:
            yield label("Valores aproximados. Actualiza esa pieza copiándola en el juego.", "dim")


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
    facts = [f"Nivel de objeto {item.level}" if item.level else "", *(FLAGS[f] for f in item.flags)]
    if text := " · ".join(filter(None, facts)):
        box.append(label(text, "dim"))
    if warning:
        box.append(label(warning, "worse"))
    if price:
        box.append(price)
        box.append(Gtk.Separator())

    if item.dps:
        physical, other, total = item.dps
        box.append(row(label("DPS"), label(f"{total:.0f}", "number")))
        if physical and other:
            box.append(label(f"{physical:.0f} físico, {other:.0f} elemental o caos", "dim"))
    for name, value in item.totals.items():
        unit = "" if name == "Vida" else "%"
        box.append(row(label(f"{name} total"), label(f"{value:+g}{unit}", "number")))
    if item.open_affixes:
        prefixes, suffixes = item.open_affixes
        box.append(row(label("Huecos libres"), label(f"Prefijos {prefixes}, sufijos {suffixes}", "number")))

    for widget in comparison_rows(item, equipped or {}):
        box.append(widget)

    if item.modifiers and item.rarity != "Currency":
        box.append(Gtk.Separator())
        if entries is None:
            pool = find_pool(item)
            for modifier in item.modifiers:
                box.append(modifier_row(modifier, find_ladder(modifier, pool, item.level)))
        else:
            if not any(m.tier is not None or m.roll is not None for m in item.modifiers):
                box.append(label("Este texto no incluye tiers ni rangos. Prueba a copiarlo con Ctrl+Alt+C.", "dim"))
            else:
                hint = "Marca lo que quieras buscar y pulsa su rango para ajustarlo."
                box.append(label(hint if item.rarity == "Unique" else f"T1 es el mejor tier. {hint}", "dim"))
            for entry in entries:
                box.append(modifier_row(entry.modifier, entry.ladder, entry))
    if trade:
        trade.set_margin_top(6)
        box.append(trade)
    if actions:
        box.append(actions)
    return panel


def message_view(text):
    box = Gtk.Box(css_classes=["panel"])
    body = column(0, "body")
    body.append(label(text))
    box.append(body)
    return box
