"""Lee y edita los atajos de PathCompanion en la configuración de niri.

Se lee toda la configuración para mostrar los atajos y detectar conflictos,
pero solo se escribe en un archivo propio, incluido desde config.kdl.
"""
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from pathcompanion.db import IS_WORKTREE, ROOT

LAUNCHER = ROOT / "pathcompanion"
OWN_FILE = "cfg/pathcompanion.kdl"
INCLUDE = f'include optional=true "./{OWN_FILE}"'
ACTIONS = {
    "inspect": "Inspect item",
    "equip": "Save as equipped",
    "plan": "Show or hide the plan",
    "open": "Open PathCompanion",
    "hide": "Hide the panels",
}
MODIFIERS = ("Mod", "Super", "Ctrl", "Alt", "Shift")
_ALIASES = {"win": "super", "control": "ctrl", "mod5": "iso_level3_shift"}
_RESERVED = {"Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Alt+C"}
_COMBO = re.compile(r"(?:(?:Mod|Super|Ctrl|Alt|Shift)\+)*[A-Za-z0-9_]+")


class ShortcutError(ValueError):
    pass


@dataclass
class Node:
    name: str
    args: list[str] = field(default_factory=list)
    props: dict[str, str] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)


@dataclass
class Bind:
    combo: str
    file: Path
    description: str
    action: str | None  # orden de PathCompanion, o None si es ajeno
    repeats: bool


# Lectura de KDL (lo que usa niri)

_TOKEN = re.compile(r"""
    (?P<skip>[ \t\ufeff]+ | //[^\n]* | \\[ \t]*(?://[^\n]*)?\n)
  | (?P<end>[\n\r;])
  | (?P<comment>/\*)
  | (?P<dash>/-)
  | (?P<brace>[{}])
  | r(?P<hashes>\#*)"(?P<raw>.*?)"(?P=hashes)
  | "(?P<text>(?:[^"\\]|\\.)*)"
  | (?P<equals>=)
  | (?P<word>[^\s;{}="\\]+)
""", re.VERBOSE | re.DOTALL)


def _tokens(text):
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise ShortcutError("The niri configuration contains something that cannot be parsed.")
        position = match.end()
        kind = match.lastgroup
        if kind == "comment":
            depth = 1
            while depth:
                mark = re.compile(r"/\*|\*/").search(text, position)
                if not mark:
                    raise ShortcutError("The niri configuration has an unclosed comment.")
                depth += 1 if mark[0] == "/*" else -1
                position = mark.end()
        elif kind == "text":
            yield "value", re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), match["text"])
        elif kind in ("raw", "hashes"):
            yield "value", match["raw"]
        elif kind != "skip":
            yield kind, match[0]


def parse_kdl(text):
    tokens = list(_tokens(text))
    nodes, index = _nodes(tokens, 0)
    if index != len(tokens):
        raise ShortcutError("The niri configuration has unbalanced braces.")
    return nodes


def _nodes(tokens, index):
    result = []
    while index < len(tokens):
        kind, value = tokens[index]
        if (kind, value) == ("brace", "}"):
            break
        if kind == "end":
            index += 1
            continue
        ignored = kind == "dash"
        if ignored:
            index += 1
        node, index = _node(tokens, index)
        if not ignored:
            result.append(node)
    return result, index


def _node(tokens, index):
    if index >= len(tokens) or tokens[index][0] not in ("word", "value"):
        raise ShortcutError("The niri configuration contains something that cannot be parsed.")
    node = Node(tokens[index][1])
    index += 1
    ignored = False
    while index < len(tokens):
        kind, value = tokens[index]
        if kind == "end" or (kind, value) == ("brace", "}"):
            break
        index += 1
        if kind == "dash":
            ignored = True
            continue
        if kind == "brace":
            children, index = _nodes(tokens, index)
            if index >= len(tokens):
                raise ShortcutError("The niri configuration has unbalanced braces.")
            index += 1
            if not ignored:
                node.children = children
        elif index + 1 < len(tokens) and tokens[index][0] == "equals":
            if not ignored:
                node.props[value] = tokens[index + 1][1]
            index += 2
        elif not ignored:
            node.args.append(value)
        ignored = False
    return node, index


# Configuración

def config_path():
    if custom := os.environ.get("NIRI_CONFIG"):
        return Path(custom)
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "niri" / "config.kdl"


class Shortcuts:
    """Estado de los atajos en el momento de crearlo."""

    def __init__(self, config=None):
        self.config = Path(config or config_path())
        self.own_file = self.config.parent / OWN_FILE
        self.binds = []
        self.mod = "super"
        self.included = False
        self._load(self.config, set(), True)

    def _load(self, path, seen, required):
        real = path.resolve()
        if real in seen:
            return
        seen.add(real)
        if real == self.own_file.resolve():
            self.included = True
        try:
            nodes = parse_kdl(path.read_text("utf-8"))
        except (OSError, UnicodeDecodeError):
            if required:
                raise ShortcutError(f"Cannot read {path}") from None
            return
        for node in nodes:
            if node.name == "include" and node.args:
                child = path.parent / Path(node.args[-1]).expanduser()
                self._load(child, seen, node.props.get("optional") != "true")
            elif node.name == "input":
                self.mod = next((c.args[0].lower() for c in node.children if c.name == "mod-key" and c.args), self.mod)
            elif node.name == "binds":
                self.binds += [self._bind(child, path) for child in node.children]

    @staticmethod
    def _bind(node, path):
        action = node.children[0] if node.children else Node("")
        words = action.args
        if action.name == "spawn-sh" and words:
            words = words[0].split()
        order = None
        if action.name in ("spawn", "spawn-sh") and words and Path(words[0]).name == LAUNCHER.name:
            order = words[1] if len(words) > 1 else "open"
        title = node.props.get("hotkey-overlay-title")
        description = title if title and title != "null" else " ".join([action.name, *action.args])
        return Bind(node.name, path, description, order if order in ACTIONS else None, node.props.get("repeat") != "false")

    def normalize(self, combo):
        *modifiers, key = combo.lower().split("+")
        names = {_ALIASES.get(m, m) for m in modifiers}
        if "mod" in names:
            names = names - {"mod"} | {_ALIASES.get(self.mod, self.mod)}
        return frozenset(names), key

    def for_action(self, action):
        return [b for b in self.binds if b.action == action]

    def is_own(self, bind):
        return bind.file.resolve() == self.own_file.resolve()

    def problem(self, combo, action):
        """Motivo por el que no se puede usar la combinación, o ""."""
        if not _COMBO.fullmatch(combo):
            return "That key cannot be used."
        modifiers, key = self.normalize(combo)
        if not modifiers - {"shift"} and not re.fullmatch(r"f\d{1,2}", key):
            return "Add Super, Ctrl or Alt, or use a function key."
        if (modifiers, key) in map(self.normalize, _RESERVED):
            return f"{combo} is needed for copy and paste."
        for bind in self.binds:
            if self.normalize(bind.combo) == (modifiers, key) and not (bind.action == action and self.is_own(bind)):
                owner = ACTIONS[bind.action] if bind.action else bind.description
                return f"{combo} is already used for: {owner}"
        return ""

    def save(self, changes, check=None):
        """Aplica {orden: combinación o None} en el archivo propio y valida el resultado."""
        if IS_WORKTREE and self.config == config_path():
            raise ShortcutError("This is a development copy: change the shortcuts from the installed app.")
        own = {b.action: b.combo for b in self.binds if b.action and self.is_own(b)} | changes
        combos = [c for c in own.values() if c]
        if len({self.normalize(c) for c in combos}) != len(combos):
            raise ShortcutError("Two actions cannot share a shortcut.")
        for action, combo in changes.items():
            if combo and (problem := self.problem(combo, action)):
                raise ShortcutError(problem)

        before = {path: path.read_bytes() if path.exists() else None for path in (self.own_file, self.config)}
        try:
            self.own_file.parent.mkdir(exist_ok=True)
            _write(self.own_file, _render(own))
            if not self.included:
                backup = self.config.with_name("config.kdl.antes-de-pathcompanion")
                if not backup.exists():
                    shutil.copy2(self.config, backup)
                text = before[self.config].decode("utf-8")
                _write(self.config, f"{text.rstrip()}\n\n// PathCompanion shortcuts\n{INCLUDE}\n")
            if error := (check or _validate)():
                raise ShortcutError(error)
        except (OSError, ShortcutError) as error:
            for path, content in before.items():
                if content is None:
                    path.unlink(missing_ok=True)
                elif path.read_bytes() != content:
                    _write(path, content.decode("utf-8"))
            if isinstance(error, ShortcutError):
                raise
            raise ShortcutError(f"Could not save: {error}") from None
        self.__init__(self.config)


def _render(own):
    command = str(LAUNCHER).replace("\\", "\\\\").replace('"', '\\"')
    # repeat=false es obligatorio: una lectura del portapapeles por pulsación.
    lines = [f'    {own[a]} repeat=false hotkey-overlay-title="PathCompanion: {title}" {{ spawn "{command}" "{a}"; }}'
             for a, title in ACTIONS.items() if own.get(a)]
    return "\n".join(["// File managed by PathCompanion: edit the shortcuts from the app.", "binds {", *lines, "}", ""])


def _write(path, text):
    # A través de enlaces simbólicos, para respetar configuraciones enlazadas.
    path = path.resolve()
    temporary = path.with_name(path.name + ".tmp-pathcompanion")
    try:
        temporary.write_text(text, "utf-8")
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _validate():
    try:
        result = subprocess.run(["niri", "validate"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return "Could not check the configuration with niri. Nothing was changed."
    return "" if result.returncode == 0 else "niri does not accept the resulting configuration. Nothing was changed."
