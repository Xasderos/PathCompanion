"""Clave de StashSage en el llavero del sistema."""
import gi

gi.require_version("Secret", "1")
from gi.repository import GLib, Secret

_SCHEMA = Secret.Schema.new("io.github.pathcompanion", Secret.SchemaFlags.NONE, {"service": Secret.SchemaAttributeType.STRING})
_ATTRIBUTES = {"service": "stashsage"}


def load_key(done):
    """Llama a done(clave), o done("") si no hay ninguna o no se puede leer."""
    def finished(_source, result):
        try:
            key = Secret.password_lookup_finish(result)
        except GLib.Error:
            key = ""
        done(key or "")

    Secret.password_lookup(_SCHEMA, _ATTRIBUTES, None, finished)


def save_key(key, done):
    """Guarda la clave, o la borra si está vacía. Llama a done(si ha ido bien)."""
    def finished(_source, result):
        try:
            finish(result)
        except GLib.Error:
            done(False)
        else:
            done(True)

    if key:
        finish = Secret.password_store_finish
        Secret.password_store(_SCHEMA, _ATTRIBUTES, Secret.COLLECTION_DEFAULT, "PathCompanion: StashSage", key, None, finished)
    else:
        finish = Secret.password_clear_finish
        Secret.password_clear(_SCHEMA, _ATTRIBUTES, None, finished)
