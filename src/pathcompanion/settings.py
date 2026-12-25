"""Ajustes de la aplicación. Los que no se han cambiado usan su valor por defecto."""
DEFAULTS = {"auto_hide": 1, "hide_after": 15}
HIDE_AFTER_RANGE = (3, 300)  # segundos


def load_settings(db):
    saved = dict(db.execute("SELECT key, value FROM setting"))
    return {key: saved.get(key, default) for key, default in DEFAULTS.items()}


def save_setting(db, key, value):
    if key not in DEFAULTS:
        raise KeyError(key)
    if key == "hide_after":
        low, high = HIDE_AFTER_RANGE
        value = min(high, max(low, value))
    db.execute("INSERT INTO setting VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, int(value)))
