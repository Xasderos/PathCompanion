"""Ajustes de la aplicación. Los que no se han cambiado usan su valor por defecto."""
DEFAULTS = {
    "system_theme": 0,   # colores del sistema en lugar de los propios
    "animations": 1,     # transiciones y animaciones de la interfaz
    "horizontal": 0,     # 0 izquierda, 1 centro, 2 derecha
    "vertical": 1,       # 0 arriba, 1 centro, 2 abajo
    "margin": 24,        # píxeles hasta el borde
    "auto_hide": 1,
    "hide_after": 15,    # segundos
    "free_mouse": 3,     # segundos en los que el ratón puede ir al panel aunque el juego lo retenga; 0 para no hacerlo
    "toggle": 1,         # repetir el atajo cierra el panel: 0 no, 1 siempre, 2 solo si no se ha copiado otro objeto
    "copy_inspects": 0,  # inspeccionar con el propio Ctrl+C del juego, sin otro atajo
    "watch_build": 1,    # poner al día el personaje y el plan en cuanto se guarda la build enlazada en Path of Building
    "online": 1,         # consultar precios al inspeccionar
    "pictures": 1,       # imágenes reales del juego, de repoe-fork y poe.ninja
    "min_from_value": 0, # buscar desde el valor del objeto en vez de desde el mínimo de su tier
    "unique_from_value": 1, # lo mismo para los únicos: el mínimo de su rango lo cumplen todas las copias
    "min_percent": 100,  # con lo anterior, o sin rangos en el texto: parte del valor que se pide
    "mark_best": 4,      # cuántos afijos se marcan de entrada, empezando por los mejores
    "check_others": 0,   # marcar de entrada implícitos, runas y encantamientos
    "trade_status": 1,   # 0 compra inmediata, 1 también en persona, 2 todos
    "phase_points": 10,  # pasivas nuevas por fase del plan
    "resist_goal": 75,   # resistencias elementales que el plan intenta alcanzar antes que nada, poco a poco hasta el nivel 65; 75 es la máxima que se tenga, aunque sea otra, y 0, no mirarlas
    "lineage_level": 65, # nivel desde el que el plan propone las gemas de linaje, que no se graban
    "third_socket": 30,  # nivel desde el que el plan cuenta con tres huecos de asistencia en cada gema
    "fourth_socket": 70, # con cuatro, solo en las gemas que más daño hacen
    "fifth_socket": 85,  # y con cinco; las demás se completan después
    "main_gems": 3,      # cuántas gemas reciben antes el cuarto y el quinto hueco
    "gem_level": 20,     # hasta qué nivel cuenta el plan con subir las gemas de habilidad, para los atributos que exigen
    "judge": 1,          # al inspeccionar, ofrecer la comparación con el plan hacia la build objetivo
    "kept_items": 1,     # ofrecer guardar los objetos inspeccionados que encajan en el plan, y contar con ellos en él
    "compare_first": 0,  # lo que se ve de entrada: 0 nada, 1 la comparación con el plan, 2 con lo equipado, 3 la guía de fabricación
    "plan_horizontal": 0, # posición del panel del plan, como la del otro
    "plan_vertical": 0,
    "plan_follow": 1,    # el .build del plan enseña la fase por la que se va y se pone al día con ella
    "plan_only_next": 1, # y de su árbol, solo lo siguiente que asignar o devolver, no lo que ya se tiene
    "filter_level": 1,   # nivel del filtro de NeverSink en el que se basa el de la build, de 0 (Soft) a 6 (Uber plus strict)
    "filter_follow": 1,  # y ponerlo al día cuando cambian la build o lo que falta de ella
    "filter_updates": 1, # buscar una vez al día la última versión del filtro de NeverSink, si se ha creado el de la build
    "plan_advance": 1,   # al completar una fase, el panel del plan pasa a la siguiente que se pueda hacer
    "plan_ahead": 5,     # de cuántos niveles por venir enseña el plan en qué gastar los puntos, vaya por la fase que vaya; 0 para ninguno
    "stand_ins": 1,      # proponer piezas más fáciles mientras no se consiguen las de la build
    "keep_stats": 1,     # pedir a cada pieza nueva lo que da la que sustituye: resistencias, daño y atributos
    "hard_uniques": 2,   # cuántos tiers de únicos, desde el más raro (0), deja el plan para el final
    "unique_options": 5, # cuántos únicos más fáciles recomienda mientras no se consigue el de la build; 0 para ninguno
    "early_tree": 1,     # adelantar en el plan los cambios del árbol que ahorren buscar atributos fuera, también cambiar el de las pasivas que ya tiene
    "plan_runes": 1,     # incluir en el plan las runas, con unas baratas mientras tanto
    "plan_anoints": 1,   # incluir en el plan la unción del amuleto, con unas baratas mientras tanto
    "gear_match": 90,    # qué parte (%) de cada modificador que pide la build basta para dar por conseguida una pieza rara
    "crafting": 1,       # explicar cómo fabricar las piezas raras del plan, además de buscarlas en trade, y guiar paso a paso al inspeccionar un objeto
    "craft_budget": 3,   # presupuesto de la guía para cada pieza: posición en craftguide.BUDGETS
    "craft_relaxed": 1,  # en la guía, conformarse con tiers peores a niveles bajos
    "craft_by_base": 1,  # y gastar más del presupuesto cuanto más rara sea la base
    "craft_corrupt": 1,  # y decir, al acabar, si compensa corromperlo
    "import_goal": 1,    # al importar una build de Path of Building, marcarla como objetivo
    "import_stages": 1,  # juntar sus etapas para subir de nivel en el mismo archivo
    "import_notes": 1,   # e incluir las notas del autor
    "import_replace": 1, # si ya estaba importada, sustituirla para conservar su estrella y los pasos marcados
    "import_plan": 0,    # y guardar también el plan hacia ella como .build
    "craft_by_price": 0, # elegir la receta más barata según poe.ninja en vez de la que usa materiales más fáciles de conseguir
}
LIMITS = {"toggle": (0, 2), "compare_first": (0, 3), "craft_budget": (0, 8), "horizontal": (0, 2), "vertical": (0, 2), "plan_horizontal": (0, 2), "plan_vertical": (0, 2), "margin": (0, 400), "hide_after": (3, 300), "free_mouse": (0, 10), "min_percent": (50, 100),
          "mark_best": (0, 6), "trade_status": (0, 2), "filter_level": (0, 6), "phase_points": (3, 40), "plan_ahead": (0, 20), "resist_goal": (0, 75), "lineage_level": (1, 100), "gear_match": (50, 100),
          "hard_uniques": (0, 3), "unique_options": (0, 5),
          "third_socket": (1, 100), "fourth_socket": (1, 100), "fifth_socket": (1, 100), "main_gems": (1, 5), "gem_level": (1, 20)}


def load_settings(db):
    saved = dict(db.execute("SELECT key, value FROM setting"))
    return {key: saved.get(key, default) for key, default in DEFAULTS.items()}


def save_setting(db, key, value):
    if key not in DEFAULTS:
        raise KeyError(key)
    low, high = LIMITS.get(key, (0, 1))
    value = min(high, max(low, int(value)))
    db.execute("INSERT INTO setting VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


# Textos: liga de los precios ("" es la actual) y contacto opcional que se envía a poe.ninja.
TEXTS = {"league", "contact"}


def load_text(db, key):
    row = db.execute("SELECT value FROM text_setting WHERE key = ?", (key,)).fetchone()
    return row[0] if row else ""


def save_text(db, key, value):
    if key not in TEXTS:
        raise KeyError(key)
    # Solo ASCII visible: el contacto viaja en una cabecera HTTP.
    value = "".join(c for c in value.strip() if " " <= c <= "~" and c not in "()")[:100]
    db.execute("INSERT INTO text_setting VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


# Carpeta de los archivos .build. Aparte de TEXTS, cuya limpieza estropearía una ruta con acentos o larga.
def load_folder(db):
    row = db.execute("SELECT value FROM text_setting WHERE key = 'build_folder'").fetchone()
    return row[0] if row else ""


def save_folder(db, path):
    db.execute("INSERT INTO text_setting VALUES ('build_folder', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (path,))
