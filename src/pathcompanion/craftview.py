"""La guía para fabricar el objeto copiado, común al panel y a la ventana: qué hacer ahora, qué hacer según salga y cuándo parar."""
from gi.repository import Adw, GLib, Gtk

from pathcompanion.craftguide import BUDGETS, amount
from pathcompanion.itemview import column, label, material_icons, row
from pathcompanion.release import released, swap

_MARKS = {"better": "▲", "mixed": "◆", "worse": "■"}
_GOALS = {"hit": ("✓", "better"), "worse": ("✗", "worse"), "missing": ("○", ""), "never": ("–", "dim")}


def _line(left, right, style="", width=28):
    line = row(label(left, *filter(None, [style]), width=width), label(right, "dim", width=22))
    end = line.get_last_child()
    end.set_wrap(True)
    end.set_xalign(1)
    end.set_justify(Gtk.Justification.RIGHT)
    return line


def _chance(text, chance, style):
    return row(label(text, *filter(None, [style]), width=30), label(chance, "dim"))


def _button(text, tooltip, pressed):
    button = Gtk.Button(label=text, tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=["flat"])
    button.connect("clicked", lambda _: pressed())
    return button


def guide_view(crafting, item, resized=lambda: None):
    """Caja con la guía. «crafting» es el Crafting de la app, que recuerda la pieza de una copia a otra."""
    from_plan = []  # las piezas del plan a las que puede servir
    session = crafting.open(item)
    box, place, turn = column(4, "verdict"), Adw.Bin(), [0]
    box.append(place)

    def wait():
        swap(place, label("Working out the best way to craft it…", "dim"))
        GLib.timeout_add(60, load)

    def load():
        if not released(box):
            found = crafting.aims(item)
            if not found or isinstance(found, str):
                swap(place, label(found or "Your plan does not need to craft this kind of item.", "dim"))
                resized()
            else:
                from_plan[:] = found
                ask()
        return GLib.SOURCE_REMOVE

    def ask():
        turn[0] += 1
        number, aim = turn[0], crafting.aim(session, item, from_plan)

        def arrived(guide, spent, source):
            swap(place, _content(guide, aim, spent, source))
            resized()

        crafting.guide(session, item, aim, arrived, lambda: number == turn[0] and not released(box))  # si no, ya se ha pedido otra

    def budget(step):
        crafting.move_budget(step)
        ask()

    def another():
        session.aim = from_plan[([a.key for a in from_plan].index(session.aim) + 1) % len(from_plan)].key
        ask()

    def reset():
        session.used.clear()
        ask()

    def _content(guide, aim, spent, source):
        content = column(3)
        content.append(label(f"{_MARKS[guide.kind]} {guide.headline}", "headline", guide.kind))
        line = Gtk.Box(spacing=4)
        purpose = label(f"For {aim.title}", "dim", width=34)
        purpose.set_hexpand(True)
        line.append(purpose)
        if len(from_plan) > 1:
            line.append(_button("Another piece", "Craft it for another piece of your plan", another))
        content.append(line)
        for note in guide.notes:
            content.append(label(note, "dim"))

        line, limit = Gtk.Box(spacing=4), crafting.budget()
        used = label(f"Budget: {f'{limit:,} ex' if limit else 'no limit'} · spent {amount(spent) if spent else 'nothing yet'}", width=34)
        used.set_hexpand(True)
        used.set_tooltip_text("\n".join(f"{count} × {name}" for name, count in session.history())
                              or "What you spend is worked out from the changes each time you copy the item")
        line.append(used)
        for text, step, tooltip in (("−", -1, "Spend less"), ("+", 1, "Spend more")):
            button = _button(text, tooltip, lambda step=step: budget(step))
            button.set_sensitive(0 <= BUDGETS.index(limit) + step < len(BUDGETS))
            line.append(button)
        if session.used:
            line.append(_button("Reset", "Count the spending from zero", reset))
        content.append(line)

        if guide.step:
            title, materials, cost = guide.step
            content.append(label("Do now", "section"))
            content.append(row(label(title, "affix", width=34), label(amount(cost), "dim")))
            if icons := material_icons(materials):
                icons.set_halign(Gtk.Align.START)
                content.append(icons)
        if guide.outcomes:
            content.append(label("Then copy it again. Depending on what you get", "section"))
        for text, chance, then, style in guide.outcomes:
            content.append(_chance(text, chance, style))
            content.append(label(f"→ {then}", "dim"))
        # El primero ya está arriba, salvo si hay que empezar otra base.
        ahead = guide.path[1:] if guide.outcomes else guide.path
        if ahead:
            content.append(label("If it goes well, next", "section"))
        for number, (title, detail, _) in enumerate(ahead, 1):
            content.append(label(f"{number}. {title}", width=44))
            content.append(label(detail, "dim", width=44))
        if guide.gamble:
            advice, style, rows = guide.gamble
            content.append(label("Corrupting it", "section"))
            content.append(label(f"{_MARKS[style]} {advice}. Do it last, after runes and quality: nothing can be changed afterwards.", style))
            for text, chance, look in rows:
                content.append(_chance(text, chance, look))
        if guide.goals:
            content.append(label("What your build wants on it", "section"))
        for text, status, detail in guide.goals:
            mark, style = _GOALS[status]
            content.append(_line(f"{mark} {text}", detail, style))
        content.append(label(f"Costs: {source}" if source.startswith("poe.ninja") else
                             f"{f'{source} ' if source else ''}Costs are guesses from how rare each material is, in Exalted Orbs (ex).", "dim"))
        return content

    wait()
    return box
