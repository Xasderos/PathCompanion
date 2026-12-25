"""Mantiene un personaje al día con su archivo de build de Path of Building.

Solo se comprueba cuando el usuario consulta o equipa un objeto, o vuelve a la ventana;
no hay vigilancia en segundo plano.
"""
from pathlib import Path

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
        raise PobError("Hay varias builds con ese nombre. Indica el archivo:\n" + "\n".join(map(str, found)))
    raise PobError(f"No hay ninguna build guardada como «{name}» en Path of Building. "
                   "Guárdala con ese nombre o indica el archivo.")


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
        return "No se ha podido leer la build de Path of Building. Se usa el último equipo guardado."
    return ""


def _stamp(path):
    # Se toma antes de leer: si el archivo cambia durante la lectura, se volverá a importar.
    try:
        info = path.stat()
    except OSError:
        raise PobError(f"No se encuentra {path}") from None
    return info.st_mtime_ns, info.st_size
