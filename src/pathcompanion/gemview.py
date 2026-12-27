"""La descripción de una gema al pasar el ratón por encima, común a la ventana y al panel del plan."""
from pathcompanion.gemtext import LEVEL, gem_named, gem_text
from pathcompanion.itemview import column, label
from pathcompanion.passives import find_gem

MAX_EFFECTS = 24  # una descripción más alta que la pantalla no se podría leer


def gem_tip(gem_id, level=0, note="", problem=""):
    """Etiquetas, descripción y efectos de una gema, o None si no se conoce. «problem» se destaca."""
    gem, text = find_gem(gem_id), gem_text(gem_id, level)
    if not gem or not text:
        return None
    box = column(0, "panel", "item-tip")
    head = column(0, "item-header")
    kind = {"s": "Support gem", "l": "Lineage support gem", "m": "Meta gem"}.get(gem.kind, "Skill gem")
    for line, style in ((gem.name, "name"), (f"{kind}, tier {gem.tier}" if gem.kind == "s" and gem.tier else kind, "base"), (text.tags, "dim")):
        if line:
            title = label(line, style, width=46)
            title.set_xalign(0.5)
            head.append(title)
    box.append(head)
    body = column(4, "body")
    if problem:
        body.append(label(problem, "worse", width=52))
    if text.description:
        body.append(label(text.description, width=52))
    for effect in text.effects[:MAX_EFFECTS]:
        body.append(label(effect[1:], "base", "mixed", width=52) if effect.startswith("#") else label(effect, "affix", width=52))
    if hidden := len(text.effects) - MAX_EFFECTS:
        if hidden > 0:
            body.append(label(f"And {hidden} more effects", "dim"))
    if gem.kind not in ("s", "l") and text.scales:
        body.append(label(f"At gem level {level}" if level else f"Values at gem level {LEVEL}", "dim"))
    if note:
        body.append(label(note, "dim", width=52))
    box.append(body)
    return box


def describe(widget, gem_id, level=0, note="", problem=""):
    """Enseña lo que hace la gema al pasar por encima del control o al enfocarlo; si no se conoce, solo su nota."""
    def asked(_, x, y, keyboard, tooltip):
        content = gem_tip(gem_id, level, note, problem)
        if content:
            tooltip.set_custom(content)
        else:
            tooltip.set_text(" ".join(filter(None, (problem, note))) or (gem.name if (gem := find_gem(gem_id)) else gem_id))
        return True

    widget.set_has_tooltip(True)
    widget.connect("query-tooltip", asked)


def describe_step(widget, step, text):
    """Lo mismo para una línea de un paso del plan, si trata de una gema."""
    if step.key.startswith(("skill:", "lineage:", "unused:", "sockets:")) and (gem_id := gem_named(text)):
        describe(widget, gem_id)
