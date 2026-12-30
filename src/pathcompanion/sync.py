"""Mantiene un personaje al día con su archivo de build de Path of Building.

Se comprueba cuando el usuario consulta o equipa un objeto, o vuelve a la ventana, y, con el
ajuste «watch_build», en cuanto Path of Building guarda ese archivo. También abre Path of Building cuando el usuario
lo pide, sin darle ninguna otra orden: ver docs/COMPLIANCE.md.
"""
import shutil
import subprocess
from pathlib import Path

from gi.repository import Gio, GLib

from pathcompanion.equipment import import_build
from pathcompanion.pob import PobError, read_build_file

POB_DATA = Path.home() / ".local/share/RustyPathOfBuilding2/userdata"


def list_builds(root=POB_DATA):
    """Archivos de build guardados, solo dentro de las carpetas Builds de PoB. No los abre."""
    return sorted((f for d in root.glob("*/Builds") if d.is_dir() for f in d.rglob("*.xml")),
                  key=lambda f: f.stem.casefold())


def find_build(name, root=POB_DATA):
    found = [f for f in list_builds(root) if f.stem.casefold() == name.casefold()]
    if len(found) == 1:
        return found[0].resolve()
    if found:
        raise PobError("There are several builds with that name. Specify the file:\n" + "\n".join(map(str, found)))
    raise PobError(f"No build is saved as “{name}” in Path of Building. "
                   "Save it under that name or specify the file.")


def link(db, name, path):
    stamp = _stamp(path)
    build = read_build_file(path)
    character = import_build(db, name, build)
    db.execute("INSERT OR REPLACE INTO build_link VALUES (?, ?, ?, ?)", (character, str(path), *stamp))
    return build


def unlink(db, character):
    db.execute("DELETE FROM build_link WHERE character_id = ?", (character,))


def refresh(db, character):
    """Reimporta si el archivo cambió. Devuelve un aviso, o "" si todo va bien."""
    row = db.execute("""SELECT c.name, l.path, l.mtime_ns, l.size FROM build_link l
                        JOIN character c ON c.id = l.character_id WHERE c.id = ?""", (character,)).fetchone()
    if not row:
        return ""
    name, path, *known = row
    try:
        if _stamp(Path(path)) != tuple(known):
            link(db, name, Path(path))
    except PobError:
        # PoB puede estar escribiendo el archivo: se reintenta en la próxima consulta.
        return "The Path of Building build could not be read. Using the last saved gear."
    return ""


def linked_version(db, character):
    """Qué versión del archivo enlazado se importó por última vez, o None si no hay enlace."""
    return db.execute("SELECT path, mtime_ns, size FROM build_link WHERE character_id = ?", (character,)).fetchone()


class BuildWatcher:
    """Llama a «saved» cuando cambia el archivo de la build enlazada. Avisa el sistema: sin consultas repetidas y sin abrir el archivo."""

    SETTLE = 500  # milisegundos sin más cambios, porque al guardar llegan varios avisos y el archivo puede estar a medias

    def __init__(self, saved):
        self._saved = saved
        self._path = self._monitor = None
        self._timer = 0

    def watch(self, path):
        """Vigila solo ese archivo, o ninguno si es None. No hace nada si ya era ese."""
        if path == self._path:
            return
        self.stop()
        if path:
            try:
                self._monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            except GLib.Error:
                return  # se seguirá comprobando con cada consulta
            self._monitor.connect("changed", self._changed)
            self._path = path

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
        if self._monitor:
            self._monitor.cancel()
        self._path, self._monitor, self._timer = None, None, 0

    def _changed(self, *_):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(self.SETTLE, self._settled)

    def _settled(self):
        self._timer = 0
        self._saved()
        return GLib.SOURCE_REMOVE


def pob_installed():
    return shutil.which("rusty-path-of-building") is not None


def open_pob():
    """Abre Path of Building como desde el menú de aplicaciones. Importar y guardar allí lo hace el usuario."""
    try:
        return subprocess.Popen(["rusty-path-of-building", "poe2"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        raise PobError("Path of Building could not be opened.") from None


def _stamp(path):
    # Se toma antes de leer: si el archivo cambia durante la lectura, se volverá a importar.
    try:
        info = path.stat()
    except OSError:
        raise PobError(f"Cannot find {path}") from None
    return info.st_mtime_ns, info.st_size
