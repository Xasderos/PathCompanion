"""Ajustes de la aplicación. Los que no se han cambiado usan su valor por defecto."""
DEFAULTS = {
    "system_theme": 1,   # colores del sistema; si no, los propios de la aplicación
    "horizontal": 0,     # 0 izquierda, 1 centro, 2 derecha
    "vertical": 1,       # 0 arriba, 1 centro, 2 abajo
    "margin": 24,        # píxeles hasta el borde
    "auto_hide": 1,
    "hide_after": 15,    # segundos
    "toggle": 1,         # repetir el atajo con el mismo objeto cierra el panel
    "online": 1,         # consultar precios al inspeccionar
    "min_percent": 100,  # mínimo de los filtros, respecto al valor del objeto
    "check_others": 0,   # marcar de entrada implícitos, runas y encantamientos
    "adapt": 1,          # relajar la búsqueda si hay pocos parecidos
    "min_results": 3,    # parecidos con los que la búsqueda deja de relajarse
    "remember": 1,       # guardar los objetos inspeccionados que llevan nota de precio
    "remember_days": 14,
}
LIMITS = {"horizontal": (0, 2), "vertical": (0, 2), "margin": (0, 400), "hide_after": (3, 300), "min_percent": (50, 100),
          "min_results": (1, 10), "remember_days": (1, 90)}


def load_settings(db):
    saved = dict(db.execute("SELECT key, value FROM setting"))
    return {key: saved.get(key, default) for key, default in DEFAULTS.items()}


def save_setting(db, key, value):
    if key not in DEFAULTS:
        raise KeyError(key)
    low, high = LIMITS.get(key, (0, 1))
    value = min(high, max(low, int(value)))
    db.execute("INSERT INTO setting VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


# Textos: liga de los precios ("" es la actual) y contacto opcional que se envía a los servicios de precios.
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
