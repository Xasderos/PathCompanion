"""Adapta el filtro de objetos de NeverSink a la build objetivo: sus piezas delante, en verde, entre las reglas del filtro. Condiciones en docs/COMPLIANCE.md.

El juego se queda con la primera regla que coincide. Lo que falta va delante de todo; lo que ya se tiene o solo sirve mientras tanto, detrás de lo que
NeverSink destaca por su valor, para no rebajar esos avisos. Lo demás lo decide su filtro según el nivel elegido, y no se le quita ni cambia nada.
"""
import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from pathcompanion.anoints import all_anoints
from pathcompanion.builds import BuildError, plain_text, trash
from pathcompanion.db import DEFAULT_PATH, ROOT
from pathcompanion.market import plain_name
from pathcompanion.passives import MAX_LEVEL, find_gear, gear_level
from pathcompanion.progress import keys
from pathcompanion.upgrades import base_ladder, find_base

LEVELS = ["Soft", "Regular", "Semi-strict", "Strict", "Very strict", "Uber strict", "Uber plus strict"]
FILE = "PathCompanion.filter"  # siempre el mismo, para que siga elegido en el juego
BUNDLED = ROOT / "assets" / "filters"
DOWNLOADED = DEFAULT_PATH.parent / "filters"  # los que trae filterupdate.py
MAX_SIZE = 3_000_000
_MARK = "# PathCompanion item filter "
_ARMOUR = {"Body Armours", "Boots", "Gloves", "Helmets"}
_SMALL = {"Charms", "Life Flasks", "Mana Flasks"}  # no hay raros
# Desde qué nivel de objeto se destacan, en cada nivel del filtro, las bases raras y las blancas y mágicas; None: decide NeverSink.
_RARE = [0, 0, 0, 0, 65, 75, 80]
_PLAIN = [0, 0, 65, 75, None, None, None]
_SPAN = 5  # niveles de zona de cada tramo de la progresión
_LAST_SPAN = 75  # el último no acaba: las zonas no pasan de 82 u 83, pero el personaje sí
_CHEAP = 3  # hasta qué nivel se destaca también lo que solo sirve mientras tanto

# NeverSink no usa la estrella verde ni este fondo en ningún nivel: así no se confunde con sus avisos. Otros verdes sí, en misiones y poco más.
_STRONG = """\tSetFontSize 45
\tSetTextColor 5 25 0 255
\tSetBorderColor 255 255 255 255
\tSetBackgroundColor 120 255 60 255
\tPlayAlertSound {sound} 300
\tPlayEffect Green
\tMinimapIcon 0 Green Star
"""
# Sin color de texto: el del juego dice si es raro, mágico o único.
_SOFT = """\tSetFontSize 42
\tSetBorderColor 120 255 60 255
\tSetBackgroundColor 10 45 5 255
\tPlayAlertSound 2 300
\tPlayEffect Green Temp
\tMinimapIcon 1 Green Star
"""
_QUIET = "\tSetFontSize 38\n\tSetBorderColor 120 255 60 255\n\tSetBackgroundColor 10 45 5 255\n"
_HINT = "\tSetBorderColor 120 255 60 255\n\tContinue\n"


@dataclass
class Wishes:
    """Nombres de lo que la build pide. «have»: ya se tiene, aunque otro mejor sirva; «spare»: solo sirve mientras tanto."""
    uniques: dict[str, str] = field(default_factory=dict)  # base -> "need", "have" o "spare"
    gear: dict[tuple[str, str], str] = field(default_factory=dict)  # (clase, base) -> lo mismo
    small: dict[str, str] = field(default_factory=dict)  # runas, gemas de linaje, emociones y esencias
    kinds: set[tuple] = field(default_factory=set)  # (clase, si su base pide Strength, Dexterity e Intelligence)
    ladder: dict = field(default_factory=dict)  # (primer nivel de zona, último) -> bases que convienen al nivel que se suele tener en ellas

    def add(self, group, name, state):
        """Si se pide dos veces, vale lo que más falta hace."""
        order = "need", "have", "spare"
        if name not in group or order.index(state) < order.index(group[name]):
            group[name] = state


@dataclass(frozen=True)
class Source:
    """Un filtro de NeverSink ya leído."""
    text: str
    version: str


def _number(version):
    found = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)([a-z]?)", version)
    return (*map(int, found.groups()[:3]), found[4]) if found else ()


def _read(path):
    """El filtro de NeverSink de ese archivo, o None si no lo es."""
    try:
        return None if path.is_symlink() or path.stat().st_size > MAX_SIZE else parse(path.read_bytes())
    except OSError:
        return None


def parse(raw):
    """El filtro de NeverSink con ese contenido, o None si no lo parece: no es de fiar, porque acaba en el juego."""
    try:
        text = raw.decode("utf-8-sig").replace("\r\n", "\n") if len(raw) <= MAX_SIZE else ""
    except UnicodeDecodeError:
        return None
    if any(c < " " and c not in "\n\t" for c in text) or len(re.findall(r"^(?:Show|Hide)\b", text, re.MULTILINE)) < 100:
        return None  # a medias o de otra cosa
    if re.search(r"^\s*(?:Import|CustomAlertSound\w*)\b", text, re.MULTILINE):
        return None  # los normales no cargan otros archivos
    version = re.search(r"^# VERSION:\s*(\S+)", text[:4000], re.MULTILINE)
    return Source(text, version[1]) if version and _number(version[1]) and "# AUTHOR:   NeverSink" in text[:4000] else None


def file_name(level):
    return f"NeverSink's filter 2 - {level}-{LEVELS[level].upper().replace(' ', '-')}.filter"


def source(level, folder=None, downloaded=DOWNLOADED):
    """El más reciente de ese nivel: el descargado, el que trae la app o el que tenga el usuario en su carpeta."""
    found = [s for s in (_read(place / file_name(level)) for place in (downloaded, BUNDLED, folder) if place) if s]
    if not found:
        raise BuildError("The NeverSink filter that comes with the app is missing.")
    return max(found, key=lambda s: _number(s.version))


def wishes(plan, checks=frozenset()):
    """Lo que pide la build del plan. «checks»: lo marcado como hecho."""
    found = Wishes()
    steps = [step for phase in plan.phases for step in phase.steps]
    done = {step.key for step in steps if checks.issuperset(keys(step))}
    ticked = {step.slot for step in steps if step.key.startswith("gear:") and step.key in done}

    def piece(unique, rows, state):
        if unique:
            if (known := find_gear(unique)) and known.base:
                found.add(found.uniques, known.base, state)
        elif base := next(filter(None, map(find_base, rows)), None):
            found.add(found.gear, base, state)

    for slot, target in plan.targets.items():
        state = "have" if target.owned or slot in ticked else "need"
        if target.unique:
            piece(target.unique, (), state)
        elif target.base:
            found.add(found.gear, tuple(target.base), state)
    for step in steps:
        state = "have" if step.key in done else "need"
        if step.key.startswith("gear:") and step.entry:  # también las de las etapas para subir de nivel
            rows = [line.strip() for line in plain_text(step.entry).splitlines() if line.strip()]
            piece(str(step.entry.get("unique_name") or "").strip(), rows[:3], state)
        if state == "have":
            continue
        for name in step.options:
            piece(name, (), "spare")
        for part in keys(step):
            kind, _, rest = part.partition(":")
            if part in checks:
                continue
            if kind in ("rune", "rune-now"):
                name = re.sub(r"^\d+× ", "", rest.split(":", 2)[2] if kind == "rune" else rest.partition(":")[2])
                found.add(found.small, name, "need" if kind == "rune" else "spare")
            elif kind == "lineage":
                found.add(found.small, rest.partition(":")[2], "need")
            elif kind in ("anoint", "anoint-now"):
                for node in re.findall(r"\d+", rest.partition(":")[2] if kind == "anoint" else rest):
                    for name in all_anoints()[int(node)].emotions if int(node) in all_anoints() else ():
                        found.add(found.small, name, "need" if kind == "anoint" else "spare")
        for name in (n for names in step.craft.materials for n in names) if step.craft else ():
            if "Essence" in name:  # los orbes ya los enseña NeverSink según lo que valen
                found.add(found.small, name, "need")
        if step.key.startswith("stand-in:") and step.search and step.first <= plan.level and (base := find_base(step.search.base)):
            found.add(found.gear, base, "need")
    for slot, target in plan.targets.items():
        known = find_gear(target.unique) if target.unique else None
        final = find_base(known.base) if known and known.base else target.base
        if final and not target.owned and slot not in ticked:
            _climb(found.ladder, *final, plan.level)
    for item_class, base in found.gear:
        known = find_gear(base)
        found.kinds.add((item_class, tuple(map(bool, known.needs)) if known and known.needs and item_class in _ARMOUR else ()))
    return found


def _climb(ladder, item_class, final, level):
    """Añade las bases del mismo tipo por las que se pasa hasta la definitiva, cada una en las zonas de su nivel: así el filtro avanza con el
    personaje aunque no se ponga al día. En cada tramo, la mejor que se puede llevar al empezarlo y las que se alcanzan en él."""
    steps = base_ladder(item_class, final, gear_level(final))
    for low in range(1, _LAST_SPAN + 1, _SPAN):
        high = low + _SPAN - 1 if low < _LAST_SPAN else MAX_LEVEL
        if low > gear_level(final) or high < level - _SPAN:
            continue
        before = [base for needed, base in steps if needed <= low]
        if names := {*before[-1:], *(base for needed, base in steps if low < needed <= high)} - {final}:
            ladder.setdefault((low, high), set()).update(names)


def _names(names):
    return " ".join(f'"{name}"' for name in sorted(names))


def _block(comment, conditions, style):
    return f"Show # PathCompanion: {comment}\n" + "".join(f"\t{line}\n" for line in conditions) + style + "\n"


# Apartados del filtro de NeverSink delante de los que van las reglas suaves: sus avisos de piezas y de únicos valiosos quedan antes.
_GEAR, _UNIQUES = "# [[0900]] ", "#   [2805] "


def rules(found, level, text):
    """{apartado delante del que van, o "" al principio: los bloques de la build}. «text»: el filtro de NeverSink, para no nombrar nada que el juego pueda no conocer."""
    known = {plain_name(name): name for line in re.findall(r"^\s*BaseType ==? (.*)$", text, re.MULTILINE) for name in re.findall(r'"([^"]+)"', line)}
    classes = {name for line in re.findall(r"^\s*Class ==? (.*)$", text, re.MULTILINE) for name in re.findall(r'"([^"]+)"', line)}
    states = ("need", "have") if level > _CHEAP else ("need", "have", "spare")
    blocks = {"": [], _GEAR: [], _UNIQUES: []}

    def pick(group, state):
        return {name for name, its in group.items() if its == state}

    for state in states:
        strong = state == "need"
        about = {"need": "still missing", "have": "already covered, a better one may help", "spare": "useful meanwhile"}[state]
        if names := pick(found.uniques, state):
            blocks["" if strong else _UNIQUES].append(_block(f"uniques of the build, {about}", ["Rarity Unique", f"BaseType == {_names(names)}"], _STRONG.format(sound=6) if strong else _SOFT))
        # Un nombre que el juego no conozca haría que rechazara el filtro entero.
        if names := {known[plain_name(n)] for n in pick(found.small, state) if plain_name(n) in known}:
            blocks[""].append(_block(f"runes, gems and materials, {about}", [f"BaseType == {_names(names)}"], _STRONG.format(sound=2) if strong else _SOFT))
        gear = pick(found.gear, state)
        if names := {base for item_class, base in gear if item_class in _SMALL}:
            blocks[_GEAR].append(_block(f"flasks and charms, {about}", ["Rarity Normal Magic", f"BaseType == {_names(names)}"], _SOFT if strong else _QUIET))
        if names := {base for item_class, base in gear if item_class not in _SMALL}:
            for rarity, least, style in (("Rare", _RARE[level], _STRONG.format(sound=3) if strong else _SOFT), ("Normal Magic", _PLAIN[level], _QUIET)):
                if least is not None:
                    limit = [f"ItemLevel >= {least}"] if least else []
                    first = strong and rarity == "Rare"
                    blocks["" if first else _GEAR].append(_block(f"{rarity.lower()} bases of the build, {about}", [f"Rarity {rarity}", *limit, f"BaseType == {_names(names)}"], style))
    covered = {base for _, base in found.gear}
    for (low, high), names in sorted(found.ladder.items()):
        if names := names - covered:
            for rarity, least, style in (("Rare", _RARE[level], _SOFT), ("Normal Magic", _PLAIN[level], _QUIET)):
                if least is not None and least <= high:
                    limit = [f"AreaLevel >= {low}", *([f"AreaLevel <= {high}"] if high < MAX_LEVEL else []), *([f"ItemLevel >= {least}"] if least else [])]
                    blocks[_GEAR].append(_block(f"{rarity.lower()} bases on the way to the build's, for your level in these areas", [f"Rarity {rarity}", *limit, f"BaseType == {_names(names)}"], style))
    # Las piezas del mismo tipo solo llevan el borde verde: si se ven, y cómo, lo sigue diciendo NeverSink.
    plain = {item_class for item_class, needs in found.kinds if not needs and item_class not in _SMALL} & classes
    if plain:
        blocks[""].append(_block("same kind as the build's gear", ["Rarity Rare", f"Class == {_names(plain)}"], _HINT))
    for item_class, needs in sorted(found.kinds):
        if needs and item_class in classes:
            defences = [f"{name} > 0" if asked else f"{name} 0" for name, asked in zip(("BaseArmour", "BaseEvasion", "BaseEnergyShield"), needs)]
            blocks[""].append(_block("same kind as the build's gear", ["Rarity Rare", f'Class == "{item_class}"', *defences], _HINT))
    return {place: "".join(some) for place, some in blocks.items()}


def _placed(text, place, blocks):
    """El filtro con esos bloques delante de un apartado. Si una versión nueva no lo tiene, van delante de todo."""
    at = text.rfind(f"\n{place}") + 1  # la primera vez que sale es en el índice
    at = text.rfind("\n#", 0, at - 1) + 1 if at else 0  # la raya que lleva encima
    return text[:at] + blocks + text[at:]


def make(name, found, level, base):
    """El contenido del archivo. La primera línea lleva la huella del resto, para saber si alguien lo ha cambiado."""
    title = "".join(c if " " <= c <= "~" else "?" for c in " ".join(name.split()))[:80]
    text = base.text
    first, *others = rules(found, level, text).items()
    for place, blocks in others:
        text = _placed(text, place, blocks)
    bar = "#" + "=" * 100 + "\n"
    body = (f"# Build: {title}\n# Made by PathCompanion from NeverSink's filter {base.version}, {LEVELS[level]}. Changes made here by hand are not kept.\n"
            "# The rules marked PathCompanion are its own. All the others are NeverSink's, unchanged: Copyright (c) 2026 NeverSink, MIT License,\n"
            "# from NeverSinkDev/NeverSink-Filter-for-PoE2 on GitHub.\n"
            "# This product isn't affiliated with or endorsed by Grinding Gear Games in any way.\n\n"
            f"{bar}# Items of your build, in green\n{bar}\n{first[1]}{bar}# NeverSink's filter\n{bar}\n{text}")
    return f"{_MARK}{_digest(body)}\n{body}"


def _digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


class FilterFile:
    """El único archivo que escribe la app en la carpeta de filtros del juego, la que contiene BuildPlanner. De los demás solo lee los de NeverSink."""

    def __init__(self, builds_folder, throw_away=trash):
        self.folder = Path(builds_folder).parent
        self.path = self.folder / FILE
        self._trash = throw_away

    def state(self):
        """"" si no existe, "own" si está como lo dejó la app y "changed" si no."""
        if not self.path.exists() and not self.path.is_symlink():
            return ""
        return "own" if self._read() else "changed"

    def _read(self):
        """Su contenido, si está como lo dejó la app, o ""."""
        try:
            if self.path.is_symlink() or self.path.stat().st_size > MAX_SIZE:
                return ""
            text = self.path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return ""
        first, _, body = text.partition("\n")
        return text if first == _MARK + _digest(body) else ""

    def write(self, text, replace=False):
        """Devuelve si ha cambiado. Con «replace», uno cambiado por otros va antes a la papelera; sin él, no se toca."""
        old = self._read()
        if old == text:
            return False
        if not self.folder.is_dir():
            raise BuildError("The folder for item filters is missing. If you have just installed the game, open it once.")
        if not old and self.state():
            if not replace:
                raise BuildError(f"{FILE} was changed outside the app.")
            self._trash(self.path)
        partial = self.folder / ".pathcompanion.tmp"
        try:
            partial.unlink(missing_ok=True)
            with open(partial, "xb") as file:
                file.write(text.encode())
            os.replace(partial, self.path)
        except OSError:
            partial.unlink(missing_ok=True)
            raise BuildError("The item filter could not be saved.") from None
        return True

    def remove(self):
        if self.state():
            self._trash(self.path)
