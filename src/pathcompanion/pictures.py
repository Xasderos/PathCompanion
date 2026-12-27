"""Imágenes reales del juego: equipo y gemas, de repoe-fork; divisas y materiales, de poe.ninja. Condiciones en docs/COMPLIANCE.md, «Imágenes del juego».

Se guardan en data/pictures, nunca en el repositorio. Mientras no hay imagen, o si se desactivan, se ve el dibujo propio.
"""
import os

from gi.repository import Gdk, GLib

from pathcompanion.db import DEFAULT_PATH
from pathcompanion.market import PAUSE_SECONDS, exchange_kind, plain_name
from pathcompanion.passives import load_rows
from pathcompanion.settings import load_settings, load_text

FOLDER = DEFAULT_PATH.parent / "pictures"
_LIST_PAUSE = 1000  # milisegundos entre dos listas recién pedidas
_KEPT = 200  # imágenes en memoria; las demás se vuelven a leer del disco
_loaded = {}


def art_name(*names):
    """El primero de esos nombres (único, base o identificador de gema) del que hay imagen en assets/pictures.tsv, o ""."""
    names = [name.rsplit("/", 1)[-1] for name in names if name]
    return next((name for name in names if name in _art()), "")


def _art():
    if "art" not in _loaded:
        _loaded["art"] = {name: f"{path}.webp" for name, path in load_rows("pictures.tsv")}
    return _loaded["art"]


class Pictures:
    """Las busca de una en una, y solo las de controles que están a la vista."""

    def __init__(self, open_db, market, client, folder=FOLDER, later=GLib.timeout_add):
        self._open_db, self._market, self._client, self._folder, self._later = open_db, market, client, folder, later
        self._textures = {}  # nombre -> textura, o None si no hay
        self._waiting = {}   # nombre -> controles que la esperan
        self._paths = {}     # nombre -> ruta que ya se conoce
        self._busy, self._paused = False, 0
        self.reload()

    def reload(self):
        """Vuelve a leer los ajustes."""
        db = self._open_db()
        try:
            settings = load_settings(db)
            self._enabled, self._online, self._contact = bool(settings["pictures"]), bool(settings["online"]), load_text(db, "contact")
        finally:
            db.close()

    def paint(self, image, name, path=""):
        """Pone la imagen en ese Gtk.Image cuando la haya. Hasta entonces conserva el icono que tenga."""
        image.wanted = name  # las filas de una lista se reutilizan: al llegar puede que ya muestre otra cosa
        if not self._enabled or not name:
            return
        if name in self._textures:
            self._put(image, name)
            return
        if path := path or _art().get(name):
            self._paths[name] = path
        if image.get_mapped():
            self._ask(image, name)
            return

        def mapped(_):
            image.disconnect(handler)
            if image.wanted == name:
                self.paint(image, name)

        handler = image.connect("map", mapped)

    def _put(self, image, name):
        if image.wanted == name and self._textures[name]:
            image.set_from_paintable(self._textures[name])

    def _ask(self, image, name):
        self._waiting.setdefault(name, []).append(image)
        if not self._busy:
            self._busy = True
            self._later(1, self._next)

    def _next(self):
        if not self._waiting:
            self._busy = False
            return GLib.SOURCE_REMOVE
        name = next(iter(self._waiting))
        if all(image.wanted != name for image in self._waiting[name]):  # al desplazar una lista, ya no se ve
            self._forget(name)
            return GLib.SOURCE_REMOVE
        if name in self._paths:
            self._load(name, self._paths[name])
        else:
            self._market.pictures(exchange_kind(name), self._online and not self._resting(), lambda paths, fresh: self._listed(name, paths, fresh))
        return GLib.SOURCE_REMOVE

    def _resting(self):
        return GLib.get_monotonic_time() < self._paused

    def _listed(self, name, paths, fresh):
        if paths is None:  # sin lista: se intentará otra vez más adelante
            self._forget(name)
        elif path := paths.get(plain_name(name)):
            self._paths[name] = path
            self._later(_LIST_PAUSE if fresh else 1, self._next)
        else:
            self._done(name, None, _LIST_PAUSE if fresh else 1)

    def _load(self, name, path):
        file = self._folder / path.replace("/", "_")
        if texture := _read(file):
            self._done(name, texture)
            return
        if not self._online or self._resting():
            self._forget(name)
            return

        def received(status, data, wait):
            if status == 200 and _is_webp(data):
                self._save(file, data)
                self._done(name, _decode(data))
            elif status in (200, 404):
                self._done(name, None)
            else:
                self._paused = GLib.get_monotonic_time() + max(wait, PAUSE_SECONDS) * 1_000_000
                self._forget(name)

        self._client.picture(path, received, self._contact)

    def _save(self, file, data):
        try:
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            partial = file.with_suffix(".tmp")
            partial.write_bytes(data)
            os.replace(partial, file)
        except OSError:
            pass  # se ve igual; se volverá a descargar en la próxima sesión

    def _done(self, name, texture, wait=1):
        self._textures[name] = texture
        if len(self._textures) > _KEPT:
            del self._textures[next(iter(self._textures))]
        for image in self._waiting.pop(name, ()):
            if image.wanted == name and texture:
                image.set_from_paintable(texture)
        self._later(wait, self._next)

    def _forget(self, name):
        self._waiting.pop(name, None)
        self._later(1, self._next)


def _is_webp(data):
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _decode(data):
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
    except GLib.Error:
        return None


def _read(file):
    try:
        return _decode(file.read_bytes())
    except OSError:
        return None


_source = None


def use(source):
    """Las de la aplicación en marcha. Sin ellas, paint() no hace nada."""
    global _source
    _source = source


def paint(image, name, path=""):
    """Pone la imagen real en un Gtk.Image, si la hay, y lo devuelve."""
    if _source:
        _source.paint(image, name, path)
    return image
