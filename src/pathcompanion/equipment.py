"""Equipo del personaje activo y comparación con un objeto inspeccionado."""
from hashlib import sha1

from pathcompanion.item import parse_item
from pathcompanion.pob import Build, Skill, parse_pob_item

ONE_HAND = {"Claws", "Daggers", "Flails", "One Hand Axes", "One Hand Maces", "One Hand Swords", "Sceptres", "Spears", "Wands"}
TWO_HAND = {"Bows", "Crossbows", "Quarterstaves", "Staves", "Talismans", "Two Hand Axes", "Two Hand Maces", "Two Hand Swords"}
OFF_HAND = {"Bucklers", "Foci", "Quivers", "Shields"}
SINGLE = {"Amulets": "Amulet", "Belts": "Belt", "Body Armours": "Body Armour", "Boots": "Boots",
          "Gloves": "Gloves", "Helmets": "Helmet"}
WEAPON_SLOTS = ("Weapon 1", "Weapon 2")
RING_SLOTS = ("Ring 1", "Ring 2")


def possible_slots(item_class):
    if item_class in SINGLE:
        return (SINGLE[item_class],)
    if item_class == "Rings":
        return RING_SLOTS
    if item_class in ONE_HAND:
        return WEAPON_SLOTS
    if item_class in OFF_HAND:
        return ("Weapon 2",)
    return ("Weapon 1",) if item_class in TWO_HAND else ()


def _is_off_hand(item):
    return item.item_class in OFF_HAND or "Quiver" in item.base or any(item.defences.values())


def slots_to_compare(item, equipped):
    slots = [s for s in possible_slots(item.item_class) if s in equipped]
    if item.item_class in ONE_HAND and "Weapon 2" in slots and _is_off_hand(equipped["Weapon 2"]):
        slots.remove("Weapon 2")
    return slots


def slot_to_replace(item, equipped):
    """Hueco inequívoco para el objeto, o None si debe elegirlo el usuario."""
    options = possible_slots(item.item_class)
    if len(options) < 2:
        return options[0] if options else None
    same = [s for s in options if s in equipped and (equipped[s].name, equipped[s].base) == (item.name, item.base)]
    if len(same) == 1:
        return same[0]
    if item.item_class in ONE_HAND and len(slots_to_compare(item, equipped)) < 2:
        return "Weapon 1"
    free = [s for s in options if s not in equipped]
    return free[0] if free else None


def compare(item, current):
    """{métrica: diferencia}; el valor es None si no se conoce el del equipado."""
    new, old = metrics(item), metrics(current)
    result = {}
    for name, value in new.items():
        if name == "DPS" and (value is None or old[name] is None):
            if value is not None:
                result[name] = None
        elif value or old[name]:
            result[name] = value - old[name]
    return result


def metrics(item):
    return {"DPS": item.dps[2] if item.dps else None, "Life": 0, "Elemental Res.": 0, "Chaos Res.": 0,
            **item.totals, **item.defences}


def import_build(db, name, build):
    """Crea o actualiza el personaje y lo activa. Devuelve su id.

    Las piezas que no han cambiado en PoB conservan la copia exacta del juego.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE character SET active = 0 WHERE game_id = 'poe2'")
        character = db.execute(
            """INSERT INTO character (game_id, name, class, ascendancy, level, source_id, active)
               VALUES ('poe2', ?, ?, ?, ?, 'pob', 1)
               ON CONFLICT (game_id, name) DO UPDATE SET class = excluded.class, ascendancy = excluded.ascendancy,
                 level = excluded.level, source_id = 'pob', active = 1,
                 updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               RETURNING id""", (name, build.class_name, build.ascendancy, build.level)).fetchone()[0]
        known = dict(db.execute("SELECT slot, pob_text FROM equipped_item WHERE character_id = ?", (character,)))
        for slot in known.keys() | build.equipment.keys():
            raw = build.equipment.get(slot)
            if slot in known and known[slot] == raw:
                continue
            db.execute("DELETE FROM equipped_item WHERE character_id = ? AND slot = ?", (character, slot))
            if raw:
                db.execute("""INSERT INTO equipped_item (character_id, slot, format, raw_text, pob_text)
                              VALUES (?, ?, 'pob', ?, ?)""", (character, slot, raw, raw))
        db.execute("DELETE FROM character_passive WHERE character_id = ?", (character,))
        db.executemany("INSERT INTO character_passive VALUES (?, ?, ?, ?, ?)", [
            (character, node, weapon_set, build.attributes.get(node, ""), build.choices.get(node, 0)) for node, weapon_set in build.passives.items()])
        db.execute("DELETE FROM character_gem WHERE character_id = ?", (character,))
        db.executemany("INSERT INTO character_gem VALUES (?, ?, ?, ?, ?)", [
            (character, number, position, gem, 0 if position else skill.level) for number, skill in enumerate(build.skills)
            for position, gem in enumerate((skill.gem, *skill.supports))])
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    return character


def active_character(db):
    row = db.execute("SELECT id FROM character WHERE game_id = 'poe2' AND active = 1").fetchone()
    return row[0] if row else None


def load_character(db, character):
    """(nombre, Build) con lo que se sabe del personaje. El equipo ya está interpretado."""
    name, class_name, ascendancy, level = db.execute(
        "SELECT name, coalesce(class, ''), coalesce(ascendancy, ''), level FROM character WHERE id = ?", (character,)).fetchone()
    passives, attributes, choices = {}, {}, {}
    for node, weapon_set, attribute, choice in db.execute("SELECT node, weapon_set, attribute, choice FROM character_passive WHERE character_id = ?", (character,)):
        passives[node] = weapon_set
        if attribute:
            attributes[node] = attribute
        if choice:
            choices[node] = choice
    skills = {}
    for number, gem, gem_level in db.execute("SELECT skill, gem, level FROM character_gem WHERE character_id = ? ORDER BY skill, position", (character,)):
        if number in skills:
            skills[number].supports.append(gem)
        else:
            skills[number] = Skill(gem, level=gem_level)
    # Path of Building añade las gemas otra vez en cada importación si no se le pide borrar las anteriores: vale la última copia.
    # Contarlas todas multiplicaba los atributos que exigen las gemas de asistencia.
    latest = {skill.gem: number for number, skill in skills.items()}
    skills = [skill for number, skill in skills.items() if latest[skill.gem] == number]
    return name, Build(class_name, ascendancy, level, load_equipment(db, character), passives, skills, attributes, choices=choices)


def load_checks(db, character, build):
    """{paso o parte de un paso: huella de lo que llevaba el personaje al marcarlo, o "" si no se sabe}"""
    return dict(db.execute("SELECT step, stamp FROM plan_check WHERE character_id = ? AND build = ?", (character, build)))


def save_checks(db, character, build, steps, stamps=None):
    """Marca como hechos esos pasos o, sin «stamps» ({paso: huella}), les quita la marca."""
    if stamps is None:
        db.executemany("DELETE FROM plan_check WHERE character_id = ? AND build = ? AND step = ?", [(character, build, s) for s in steps])
    else:
        db.executemany("""INSERT INTO plan_check (character_id, build, step, stamp) VALUES (?, ?, ?, ?)
                          ON CONFLICT (character_id, build, step) DO UPDATE SET stamp = excluded.stamp""",
                       [(character, build, s, stamps.get(s, "")) for s in steps])


def load_postponed(db, character, build):
    """Los pasos o partes que el usuario ha dejado para más adelante."""
    return {step for step, in db.execute("SELECT step FROM plan_postponed WHERE character_id = ? AND build = ?", (character, build))}


def save_postponed(db, character, build, steps, postponed=True):
    order = "INSERT OR IGNORE INTO plan_postponed VALUES (?, ?, ?)" if postponed else "DELETE FROM plan_postponed WHERE character_id = ? AND build = ? AND step = ?"
    db.executemany(order, [(character, build, s) for s in steps])


def load_stamps(db, character):
    """{"tree", "attributes", "gems" o hueco: huella de lo que se sabe del personaje}, para saber si ha cambiado desde que se marcó un paso."""
    found = {slot: raw for slot, raw in db.execute("SELECT slot, raw_text FROM equipped_item WHERE character_id = ?", (character,))}
    found["tree"] = repr(db.execute("SELECT node, weapon_set FROM character_passive WHERE character_id = ? ORDER BY node", (character,)).fetchall())
    found["attributes"] = repr(db.execute("SELECT node, attribute FROM character_passive WHERE character_id = ? ORDER BY node", (character,)).fetchall())
    found["options"] = repr(db.execute("SELECT node, choice FROM character_passive WHERE character_id = ? AND choice != 0 ORDER BY node", (character,)).fetchall())
    found["gems"] = repr(db.execute("SELECT skill, position, gem FROM character_gem WHERE character_id = ? ORDER BY skill, position", (character,)).fetchall())
    return {area: sha1(text.encode()).hexdigest()[:12] for area, text in found.items()}


def load_seen(db, character, build):
    """Lo que quedaba por hacer la última vez que el usuario dio por visto lo conseguido."""
    return {step for step, in db.execute("SELECT step FROM plan_seen WHERE character_id = ? AND build = ?", (character, build))}


def save_seen(db, character, build, added, removed=()):
    db.executemany("DELETE FROM plan_seen WHERE character_id = ? AND build = ? AND step = ?", [(character, build, s) for s in removed])
    db.executemany("INSERT OR IGNORE INTO plan_seen VALUES (?, ?, ?)", [(character, build, s) for s in added])


def load_quest_points(db, character):
    """Puntos de misiones indicados por el usuario, o None para suponer todas hechas."""
    row = db.execute("SELECT quest_points FROM plan_option WHERE character_id = ?", (character,)).fetchone()
    return row[0] if row else None


def save_quest_points(db, character, points):
    db.execute("DELETE FROM plan_option WHERE character_id = ?", (character,))
    if points is not None:
        db.execute("INSERT INTO plan_option VALUES (?, ?)", (character, points))


def load_goal(db, character):
    """Archivo de la build que el personaje tiene como objetivo, o ""."""
    row = db.execute("SELECT build FROM plan_goal WHERE character_id = ?", (character,)).fetchone()
    return row[0] if row else ""


def save_goal(db, character, build):
    db.execute("DELETE FROM plan_goal WHERE character_id = ?", (character,))
    if build:
        db.execute("INSERT INTO plan_goal VALUES (?, ?)", (character, build))


def rename_build(db, old, new):
    """Conserva el objetivo, los pasos marcados y pospuestos y las opciones del plan cuando la app cambia el nombre del archivo."""
    if old != new:
        db.execute("UPDATE plan_goal SET build = ? WHERE build = ?", (new, old))
        db.execute("UPDATE OR REPLACE plan_direct SET build = ? WHERE build = ?", (new, old))
        db.execute("UPDATE OR REPLACE plan_check SET build = ? WHERE build = ?", (new, old))
        db.execute("UPDATE OR REPLACE plan_postponed SET build = ? WHERE build = ?", (new, old))
        db.execute("UPDATE OR REPLACE plan_file SET build = ? WHERE build = ?", (new, old))
        db.execute("DELETE FROM plan_seen WHERE build = ?", (new,))
        db.execute("UPDATE plan_seen SET build = ? WHERE build = ?", (new, old))


def load_plan_file(db, character, build):
    """(archivo en el que se guardó el plan de esa build, huella de lo que escribió la app o "" si lo ha cambiado otro), o None."""
    return db.execute("SELECT file, digest FROM plan_file WHERE character_id = ? AND build = ?", (character, build)).fetchone()


def load_plan_files(db):
    """{archivo de un plan: (archivo de su build, si se pone al día)}, de todos los personajes."""
    return {file: (build, bool(digest)) for build, file, digest in db.execute("SELECT build, file, digest FROM plan_file")}


def is_plan_file(db, file):
    """Si algún plan, de cualquier personaje, tiene ya ese archivo."""
    return bool(db.execute("SELECT 1 FROM plan_file WHERE file = ?", (file,)).fetchone())


def save_plan_file(db, character, build, file, digest):
    """Sin «file», el plan deja de tener archivo."""
    if file:
        db.execute("INSERT OR REPLACE INTO plan_file VALUES (?, ?, ?, ?)", (character, build, file, digest))
    else:
        db.execute("DELETE FROM plan_file WHERE character_id = ? AND build = ?", (character, build))


def load_direct(db, character, build):
    """Si el plan de esa build va directo a su árbol final, sin pasar por los de sus etapas."""
    return bool(db.execute("SELECT 1 FROM plan_direct WHERE character_id = ? AND build = ?", (character, build)).fetchone())


def save_direct(db, character, build, direct):
    db.execute("INSERT OR IGNORE INTO plan_direct VALUES (?, ?)" if direct else
               "DELETE FROM plan_direct WHERE character_id = ? AND build = ?", (character, build))


def list_characters(db):
    """[(id, nombre, clase, nivel, activo, archivo enlazado o None)]"""
    return db.execute("""SELECT c.id, c.name, coalesce(nullif(c.ascendancy, ''), c.class, ''), c.level, c.active, l.path
                         FROM character c LEFT JOIN build_link l ON l.character_id = c.id
                         WHERE c.game_id = 'poe2' ORDER BY c.name COLLATE NOCASE""").fetchall()


def activate(db, character):
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE character SET active = 0 WHERE game_id = 'poe2'")
        db.execute("UPDATE character SET active = 1 WHERE id = ?", (character,))
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def delete_character(db, character):
    db.execute("DELETE FROM character WHERE id = ?", (character,))


def load_equipment(db, character):
    parsers = {"pob": parse_pob_item, "game": parse_item}
    rows = db.execute("SELECT slot, format, raw_text FROM equipped_item WHERE character_id = ?", (character,))
    items = {slot: parsers[form](raw) for slot, form, raw in rows}
    return {slot: item for slot, item in items.items() if item}


def load_kept(db, character):
    """{texto: Item} de los objetos inspeccionados que se guardan para el plan, del más antiguo al más nuevo."""
    rows = db.execute("SELECT raw_text FROM kept_item WHERE character_id = ? ORDER BY kept_at, rowid", (character,))
    return {raw: item for raw, in rows if (item := parse_item(raw))}


def keep_item(db, character, raw, kept):
    db.execute("INSERT OR IGNORE INTO kept_item (character_id, raw_text) VALUES (?, ?)" if kept else
               "DELETE FROM kept_item WHERE character_id = ? AND raw_text = ?", (character, raw))


def exact_slots(db, character):
    """Huecos cuya pieza viene copiada del juego."""
    return {slot for slot, in db.execute(
        "SELECT slot FROM equipped_item WHERE character_id = ? AND format = 'game'", (character,))}


def equip(db, character, slot, raw):
    db.execute("""INSERT INTO equipped_item (character_id, slot, format, raw_text) VALUES (?, ?, 'game', ?)
                  ON CONFLICT (character_id, slot) DO UPDATE SET format = 'game', raw_text = excluded.raw_text,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')""", (character, slot, raw))
