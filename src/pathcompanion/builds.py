"""Gestiona los archivos .build del planificador de PoE2, solo en su carpeta BuildPlanner o en la que elija el usuario.

Es la única carpeta relacionada con el juego que toca la app: ver «Archivos .build» en docs/COMPLIANCE.md.
Los campos desconocidos se conservan, porque GGG marca el formato como experimental.
"""
import hashlib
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
SAME_PASSIVES = 0.7  # parte de las pasivas de dos builds que tiene que coincidir para tomarlas por la misma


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
        raise BuildError("The file is too large.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject)
    except (ValueError, RecursionError):
        raise BuildError("Not a valid .build file.") from None
    if not isinstance(data, dict):
        raise BuildError("Not a valid .build file.")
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
        raise BuildError(f"Not a valid .build file: “{kind}” does not have the expected format.")


def check(data):
    """Comprueba lo imprescindible: el nombre y el identificador de cada elemento."""
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise BuildError("The build has no name.")
    lists = [(kind, data.get(kind, [])) for kind in ("passives", "skills", "inventory_slots")]
    lists += [("support_skills", skill.get("support_skills", [])) for skill in data.get("skills", [])]
    for kind, entries in lists:
        key = FIELDS[kind][0]
        if not all(isinstance(e.get(key), str) and e[key].strip() for e in entries):
            raise BuildError({"passives": "There is a passive without an identifier.", "skills": "There is a skill without an identifier.",
                              "support_skills": "There is a support gem without an identifier.",
                              "inventory_slots": "There is an item without a slot."}[kind])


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
            raise BuildError("enter a level or a range, such as 1-30")
        value = levels if len(levels) == 2 else levels[0]
    elif key in ("weapon_set", "slot_x", "slot_y") and value:
        if not re.fullmatch(r"\d{1,3}", value, re.ASCII) or key == "weapon_set" and int(value) > 2:
            raise BuildError("escribe 0, 1 o 2" if key == "weapon_set" else "enter a number")
        value = int(value)
    elif key == "additional_text" and not _balanced(value):
        raise BuildError("the braces { } are not balanced")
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
    return name or "No identifier"


def plain_text(entry):
    """Notas de un elemento sin el formato del juego."""
    return _MARKUP.sub("", field_text(entry, "additional_text")).strip()


def entry_summary(entry):
    levels = field_text(entry, "level_interval")
    text = plain_text(entry).partition("\n")[0]
    supports = len(entry.get("support_skills", []))
    return " · ".join(filter(None, (field_text(entry, "unique_name"), levels and f"Level {levels}",
                                    supports and f"{supports} {'support' if supports == 1 else 'supports'}", text[:100])))


def file_stem(name):
    """Nombre de archivo válido también para Windows, porque el juego se ejecuta con Proton."""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "-", name).strip(" .")
    while len(stem.encode("utf-8", "replace")) > 180:
        stem = stem[:-1].rstrip(" .")
    if not stem:
        raise BuildError("Enter a name that works as a file name.")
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
        raise BuildError(f"Choose the folder named “{FOLDER_NAME}”.")
    try:
        folder.mkdir(exist_ok=True)  # sin crear las superiores: si faltan, el juego no está ahí
    except FileNotFoundError:
        raise BuildError("BuildPlanner cannot be created because its parent folder is missing. "
                         "If you have just installed the game, open it once.") from None
    except OSError:
        raise BuildError("The BuildPlanner folder cannot be created.") from None
    return folder


def _trash(path):
    try:
        Gio.File.new_for_path(str(path)).trash(None)
    except GLib.Error:
        raise BuildError("Could not move it to the bin. Nothing was deleted.") from None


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
            raise BuildError("Choose a .build file.")
        if source.resolve().parent == self.folder:
            raise BuildError("That file is already in the folder.")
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

    def named(self, name):
        """La build que ya usa el archivo que le tocaría a ese nombre, o None."""
        stem = file_stem(name).casefold()
        path = next((f for f in self._files() if f.stem.casefold() == stem), None)
        try:
            return path and self.load(path)
        except BuildError:
            return None  # dañada: no se ofrece sustituirla

    def replace_data(self, data):
        """Como «add_data», pero ocupa el archivo que ya tenga ese nombre, que va a la papelera."""
        check(data)
        old = self.named(data["name"])
        if not old:
            return self.add_data(data)
        temporary = self._temporary(_dump(data))
        try:
            self._trash(old.path)
            os.replace(temporary, old.path)
        except OSError:
            raise BuildError("The build could not be saved. The previous one is in the bin.") from None
        finally:
            temporary.unlink(missing_ok=True)
        return old.path

    def digest(self, path):
        """Huella del contenido, para saber si alguien lo ha cambiado."""
        self._own(path)
        return hashlib.sha256(_read(path)).hexdigest()

    def rewrite(self, path, data, digest):
        """Pone otro contenido en un archivo que creó la app, si sigue como lo dejó. Devuelve la huella nueva, o "" si ya no es el mismo."""
        check(data)
        raw = _dump(data)
        if self.digest(path) != digest:
            return ""
        new = hashlib.sha256(raw).hexdigest()
        if new != digest:  # sin cambios no se escribe: el juego vigila la carpeta
            self._create(path, raw)
        return new

    def duplicate(self, path):
        data = self.load(path).data
        base = data["name"]

        def copy_name(n):
            return f"{base} (copy)" if n == 1 else f"{base} (copy {n})"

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
            raise BuildError("The file has changed outside the app. Open it again so those changes are not lost.")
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
            raise BuildError("The build could not be saved.") from None
        return target

    def delete(self, path):
        self._own(path)
        self._trash(path)

    def _files(self):
        try:
            return [f for f in self.folder.iterdir()
                    if f.suffix.lower() == ".build" and f.is_file() and not f.is_symlink()]
        except OSError:
            raise BuildError("The folder cannot be read.") from None

    def _own(self, path):
        if path.parent != self.folder or path.suffix.lower() != ".build" or path.is_symlink():
            raise BuildError("That file is not a build in the chosen folder.")

    def _taken(self, stem, ignore=None):
        # Windows no distingue mayúsculas en los nombres de archivo.
        try:
            return any(f.stem.casefold() == stem.casefold() for f in self.folder.iterdir()
                       if f != ignore and f.suffix.lower() == ".build")
        except OSError:
            raise BuildError("The folder cannot be read.") from None

    def _target(self, name, current=None):
        stem = file_stem(name)
        if self._taken(stem, current):
            raise BuildError("There is already a file with that name.")
        return self.folder / f"{stem}.build"

    def _free(self, stem):
        return self.folder / f"{next(s for s in map(stem, range(1, 10_000)) if not self._taken(s))}.build"

    def _create(self, target, raw):
        temporary = self._temporary(raw)
        try:
            os.replace(temporary, target)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise BuildError("The build could not be saved.") from None
        return target

    def _temporary(self, raw):
        # El juego vigila los .build: se escribe con otra extensión para que nunca lea uno a medias.
        path = self.folder / ".pathcompanion.tmp"
        try:
            path.write_bytes(raw)
        except OSError:
            path.unlink(missing_ok=True)
            raise BuildError("Could not write to the folder.") from None
        return path


def same_build(one, other):
    """Si parecen versiones de la misma build, y no dos con el mismo nombre: misma ascendencia y casi las mismas pasivas."""
    first, second = ({p["id"] for p in data.get("passives", [])} for data in (one, other))
    return one.get("ascendancy") == other.get("ascendancy") and len(first & second) >= SAME_PASSIVES * len(first | second)


def snapshot(data):
    """Texto para saber si una build en edición ha cambiado."""
    return json.dumps(data, sort_keys=True)


def _dump(data):
    try:
        return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        raise BuildError("The build contains invalid characters.") from None


def _read(path):
    try:
        with open(path, "rb") as source:
            return source.read(MAX_FILE + 1)
    except OSError:
        raise BuildError(f"Cannot read {path.name}.") from None


def _stamp(path):
    try:
        info = path.stat()
    except OSError:
        raise BuildError(f"Cannot find {path.name}.") from None
    return info.st_mtime_ns, info.st_size
