"""Gestiona los archivos .build del planificador de PoE2, solo en su carpeta BuildPlanner o en la que elija el usuario.

Es la única carpeta relacionada con el juego que toca la app: ver «Archivos .build» en docs/COMPLIANCE.md.
Los campos desconocidos se conservan, porque GGG marca el formato como experimental.
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gio, GLib

FOLDER_NAME = "BuildPlanner"
# El verificador solo admite estas dos rutas, y solo aquí. La segunda es la que documenta GGG para Proton.
STEAM = Path.home() / ".local/share/Steam"
STEAM_LIBRARIES = "steamapps/libraryfolders.vdf"
GAME_FOLDER = "steamapps/compatdata/2694490/pfx/drive_c/users/steamuser/Documents/My Games/Path of Exile 2/BuildPlanner"
GAME_ID = "2694490"
MAX_FILE = 5_000_000
GENERAL = ("name", "author", "ascendancy", "link", "description")
FIELDS = {
    "passives": ("id", "level_interval", "weapon_set", "additional_text"),
    "skills": ("id", "level_interval", "additional_text"),
    "support_skills": ("id", "level_interval", "additional_text"),
    "inventory_slots": ("inventory_id", "unique_name", "level_interval", "slot_x", "slot_y", "additional_text"),
}
_MARKUP = re.compile(r"<[^<>{}]+>\{|[{}]")
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)  # nombres que Windows no admite


class BuildError(ValueError):
    pass


@dataclass
class Build:
    path: Path
    stamp: tuple
    data: dict | None  # None si no se puede interpretar
    problem: str = ""


def parse(raw):
    if len(raw) > MAX_FILE:
        raise BuildError("El archivo es demasiado grande.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject)
    except (ValueError, RecursionError):
        raise BuildError("No es un archivo .build válido.") from None
    if not isinstance(data, dict):
        raise BuildError("No es un archivo .build válido.")
    for kind in ("passives", "skills", "inventory_slots"):
        _expand(data, kind)
    for skill in data.get("skills", []):
        _expand(skill, "support_skills")
    check(data)
    return data


def _reject(_constant):
    raise ValueError


def _expand(owner, kind):
    """El formato admite «"x"» como abreviatura de «{"id": "x"}»; en memoria se usa siempre la forma larga."""
    if owner.get(kind) is None:
        owner.pop(kind, None)  # opcional: null equivale a no ponerlo
        return
    entries = owner[kind]
    if isinstance(entries, list) and kind != "inventory_slots":
        entries = owner[kind] = [{"id": e} if isinstance(e, str) else e for e in entries]
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise BuildError(f"No es un archivo .build válido: «{kind}» no tiene el formato esperado.")


def check(data):
    """Comprueba lo imprescindible: el nombre y el identificador de cada elemento."""
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise BuildError("La build no tiene nombre.")
    lists = [(kind, data.get(kind, [])) for kind in ("passives", "skills", "inventory_slots")]
    lists += [("support_skills", skill.get("support_skills", [])) for skill in data.get("skills", [])]
    for kind, entries in lists:
        key = FIELDS[kind][0]
        if not all(isinstance(e.get(key), str) and e[key].strip() for e in entries):
            raise BuildError({"passives": "Hay una pasiva sin identificador.", "skills": "Hay una habilidad sin identificador.",
                              "support_skills": "Hay una gema de asistencia sin identificador.",
                              "inventory_slots": "Hay una pieza de equipo sin hueco."}[kind])


def field_text(owner, key):
    value = owner.get(key)
    if value is None:
        return ""
    if key == "level_interval" and isinstance(value, list):
        return "-".join(map(str, value))
    return str(value)


def set_field(owner, key, text):
    """Guarda lo escrito por el usuario. Vacío quita el campo, salvo los obligatorios, que comprueba check()."""
    value = text if key in ("additional_text", "description") else text.strip()
    if key == "level_interval" and value:
        found = re.fullmatch(r"(\d{1,3})(?:\s*-\s*(\d{1,3}))?", value, re.ASCII)
        levels = [int(n) for n in found.groups() if n] if found else []
        if not levels or levels != sorted(levels) or levels[-1] > 100:
            raise BuildError("escribe un nivel o un rango, como 1-30")
        value = levels if len(levels) == 2 else levels[0]
    elif key in ("weapon_set", "slot_x", "slot_y") and value:
        if not re.fullmatch(r"\d{1,3}", value, re.ASCII) or key == "weapon_set" and int(value) > 2:
            raise BuildError("escribe 0, 1 o 2" if key == "weapon_set" else "escribe un número")
        value = int(value)
    elif key == "additional_text" and not _balanced(value):
        raise BuildError("las llaves { } no están emparejadas")
    if value == "" and key not in ("name", "id", "inventory_id"):
        owner.pop(key, None)
    else:
        owner[key] = value


def _balanced(text):
    depth = 0
    for char in text:
        depth += (char == "{") - (char == "}")
        if depth < 0:
            return False
    return depth == 0


def entry_title(entry):
    """Nombre legible a partir del identificador, que es lo único que trae el archivo."""
    name = str(entry.get("id") or entry.get("inventory_id") or "").rsplit("/", 1)[-1]
    if name.startswith(("SkillGem", "SupportGem")):
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name.removeprefix("SkillGem").removeprefix("SupportGem"))
    return name or "Sin identificador"


def plain_text(entry):
    """Notas de un elemento sin el formato del juego."""
    return _MARKUP.sub("", field_text(entry, "additional_text")).strip()


def entry_summary(entry):
    levels = field_text(entry, "level_interval")
    text = plain_text(entry).partition("\n")[0]
    supports = len(entry.get("support_skills", []))
    return " · ".join(filter(None, (field_text(entry, "unique_name"), levels and f"Nivel {levels}",
                                    supports and f"{supports} de asistencia", text[:100])))


def file_stem(name):
    """Nombre de archivo válido también para Windows, porque el juego se ejecuta con Proton."""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "-", name).strip(" .")
    while len(stem.encode("utf-8", "replace")) > 180:
        stem = stem[:-1].rstrip(" .")
    if not stem:
        raise BuildError("Escribe un nombre que sirva para el archivo.")
    return f"{stem}_" if _RESERVED.fullmatch(stem) else stem


def default_folder(steam=STEAM):
    """Carpeta BuildPlanner de la biblioteca de Steam donde está PoE2, o "" si no se encuentra. No abre nada del juego."""
    try:
        text = (steam / STEAM_LIBRARIES).read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    library = ""
    for key, value in re.findall(r'"([^"\n]*)"[ \t]+"([^"\n]*)"', text):
        if key == "path":
            library = value
        elif key == GAME_ID and library:
            return str(Path(library) / GAME_FOLDER)
    return ""


def valid_folder(path):
    """Solo se acepta la carpeta que documenta GGG, para no tocar nunca otra por error. La crea si falta."""
    folder = Path(path).expanduser().resolve()
    if folder.name.casefold() != FOLDER_NAME.casefold():
        raise BuildError(f"Elige la carpeta llamada «{FOLDER_NAME}».")
    try:
        folder.mkdir(exist_ok=True)  # sin crear las superiores: si faltan, el juego no está ahí
    except FileNotFoundError:
        raise BuildError("No se puede crear BuildPlanner porque falta la carpeta que la contiene. "
                         "Si acabas de instalar el juego, ábrelo una vez.") from None
    except OSError:
        raise BuildError("No se puede crear la carpeta BuildPlanner.") from None
    return folder


def _trash(path):
    try:
        Gio.File.new_for_path(str(path)).trash(None)
    except GLib.Error:
        raise BuildError("No se ha podido mover a la papelera. No se ha borrado nada.") from None


class Library:
    def __init__(self, folder, trash=_trash):
        self.folder = valid_folder(folder)
        self._trash = trash

    def builds(self):
        found = []
        for path in self._files():
            try:
                found.append(self.load(path))
            except BuildError as error:
                found.append(Build(path, (), None, str(error)))
        return sorted(found, key=lambda b: (b.data["name"] if b.data else b.path.stem).casefold())

    def load(self, path):
        self._own(path)
        stamp = _stamp(path)  # antes de leer: un cambio posterior se detecta al guardar
        return Build(path, stamp, parse(_read(path)))

    def add(self, source):
        source = Path(source)
        if source.suffix.lower() != ".build":
            raise BuildError("Elige un archivo .build.")
        if source.resolve().parent == self.folder:
            raise BuildError("Ese archivo ya está en la carpeta.")
        raw = _read(source)
        parse(raw)
        stem = file_stem(source.stem)
        return self._create(self._free(lambda n: stem if n == 1 else f"{stem} ({n})"), raw)

    def create(self, name):
        data = {"name": name.strip(), "passives": [], "skills": [], "inventory_slots": []}
        check(data)
        return self._create(self._target(data["name"]), _dump(data))

    def add_data(self, data):
        """Crea un archivo con ese contenido, sin sustituir ninguno."""
        check(data)
        stem = file_stem(data["name"])
        return self._create(self._free(lambda n: stem if n == 1 else f"{stem} ({n})"), _dump(data))

    def duplicate(self, path):
        data = self.load(path).data
        base = data["name"]

        def copy_name(n):
            return f"{base} (copia)" if n == 1 else f"{base} (copia {n})"

        names = {b.data["name"].casefold() for b in self.builds() if b.data}
        number = next(n for n in range(1, 10_000) if copy_name(n).casefold() not in names
                      and not self._taken(file_stem(copy_name(n))))
        data["name"] = copy_name(number)
        return self._create(self.folder / f"{file_stem(data['name'])}.build", _dump(data))

    def rename(self, path, name):
        build = self.load(path)
        build.data["name"] = name.strip()
        return self.save(build)

    def save(self, build):
        """Guarda los cambios. Si cambió el nombre de la build, el archivo también lo toma."""
        check(build.data)
        raw = _dump(build.data)
        current = self.load(build.path)
        if current.stamp != build.stamp:
            raise BuildError("El archivo ha cambiado fuera de la aplicación. Vuelve a abrirlo para no perder esos cambios.")
        target = build.path
        if current.data["name"] != build.data["name"]:
            target = self._target(build.data["name"], build.path)
        temporary = self._temporary(raw)
        try:
            if target != build.path:
                os.rename(build.path, target)
            os.replace(temporary, target)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise BuildError("No se ha podido guardar la build.") from None
        return target

    def delete(self, path):
        self._own(path)
        self._trash(path)

    def _files(self):
        try:
            return [f for f in self.folder.iterdir()
                    if f.suffix.lower() == ".build" and f.is_file() and not f.is_symlink()]
        except OSError:
            raise BuildError("No se puede leer la carpeta.") from None

    def _own(self, path):
        if path.parent != self.folder or path.suffix.lower() != ".build" or path.is_symlink():
            raise BuildError("Ese archivo no es una build de la carpeta elegida.")

    def _taken(self, stem, ignore=None):
        # Windows no distingue mayúsculas en los nombres de archivo.
        try:
            return any(f.stem.casefold() == stem.casefold() for f in self.folder.iterdir()
                       if f != ignore and f.suffix.lower() == ".build")
        except OSError:
            raise BuildError("No se puede leer la carpeta.") from None

    def _target(self, name, current=None):
        stem = file_stem(name)
        if self._taken(stem, current):
            raise BuildError("Ya hay un archivo con ese nombre.")
        return self.folder / f"{stem}.build"

    def _free(self, stem):
        return self.folder / f"{next(s for s in map(stem, range(1, 10_000)) if not self._taken(s))}.build"

    def _create(self, target, raw):
        temporary = self._temporary(raw)
        try:
            os.replace(temporary, target)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise BuildError("No se ha podido guardar la build.") from None
        return target

    def _temporary(self, raw):
        # El juego vigila los .build: se escribe con otra extensión para que nunca lea uno a medias.
        path = self.folder / ".pathcompanion.tmp"
        try:
            path.write_bytes(raw)
        except OSError:
            path.unlink(missing_ok=True)
            raise BuildError("No se ha podido escribir en la carpeta.") from None
        return path


def snapshot(data):
    """Texto para saber si una build en edición ha cambiado."""
    return json.dumps(data, sort_keys=True)


def _dump(data):
    try:
        return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        raise BuildError("La build contiene caracteres no válidos.") from None


def _read(path):
    try:
        with open(path, "rb") as source:
            return source.read(MAX_FILE + 1)
    except OSError:
        raise BuildError(f"No se puede leer {path.name}.") from None


def _stamp(path):
    try:
        info = path.stat()
    except OSError:
        raise BuildError(f"No se encuentra {path.name}.") from None
    return info.st_mtime_ns, info.st_size
