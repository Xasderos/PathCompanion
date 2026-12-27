"""Red de seguridad contra descuidos, no una prueba de cumplimiento: ver docs/COMPLIANCE.md."""
import ast
import re
import sys
from pathlib import Path

ALLOWED_MODULES = {"cairo", "dataclasses", "gi", "hashlib", "os", "pathcompanion", "pathlib", "re", "shutil", "sqlite3", "sys", "time"}
ALLOWED_GI = {"Adw", "Gdk", "Gio", "GLib", "Gtk", "Gtk4LayerShell", "Pango"}
# Permisos extra, archivo por archivo.
EXTRA_MODULES = {"clipboard.py": {"subprocess"}, "copied.py": {"json", "subprocess"}, "shortcuts.py": {"subprocess"}, "sync.py": {"subprocess"}, "overlay.py": {"ctypes"}, "pob.py": {"base64", "xml", "zlib"},
                 "market.py": {"json"}, "net.py": {"json"}, "affixes.py": {"functools", "json"}, "builds.py": {"json"},
                 "trade.py": {"base64", "functools", "json", "zlib"}}
EXTRA_GI = {"net.py": {"Soup"}}
# net.py: únicos servicios a los que se conecta la app. trade.py: página que abre el navegador del usuario, nunca la app.
# Ver «Precios», «Imágenes del juego» y «Enlace a la web de trade» en docs/COMPLIANCE.md.
ALLOWED_URLS = {"net.py": {"https://poe.ninja/poe2/api/economy/", "https://assets.poe.ninja/poe2/items/", "https://repoe-fork.github.io/poe2/"}, "trade.py": {"https://pathofexile2.com/trade/search/poe2/"}}
# builds.py: lista de bibliotecas de Steam y carpeta BuildPlanner, como textos completos. Ver «Archivos .build».
ALLOWED_PATHS = {"builds.py": (
    "steamapps/libraryfolders.vdf",
    "steamapps/compatdata/2694490/pfx/drive_c/users/steamuser/Documents/My Games/Path of Exile 2/BuildPlanner")}
# Órdenes completas que puede ejecutar cada archivo; None es un valor que no es un texto fijo.
# La escucha de copias, aprobada por el usuario el 2026-12-27, solo puede estar en clipboard.py. Ver «Inspeccionar con Ctrl+C».
ALLOWED_PROGRAMS = {
    # Abrir Path of Building, sin más argumentos: aprobado por el usuario el 2026-12-27. Ver «Importar el personaje desde Path of Building».
    "sync.py": [("Popen", ["rusty-path-of-building", "poe2"])],
    "shortcuts.py": [("run", ["niri", "validate"])],
    "copied.py": [("run", ["niri", "msg", "--json", "focused-window"])],
    "clipboard.py": [("run", ["wl-paste", "--no-newline", "--type", "text"]),
                     ("Popen", ["setpriv", "--pdeathsig", "TERM", "wl-paste", "--type", "text", "--watch", None, "-I", None, None])]}
OPENS_BROWSER = re.compile(r"uri_?launcher|show_uri|launch_default|open_uri", re.IGNORECASE)
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__"}
FORBIDDEN_OS = re.compile(r"system|popen|exec\w*|spawn\w*|posix_spawn\w*|fork\w*|kill\w*")

FORBIDDEN_TEXT = [
    (r"poesessid", "cookies de sesión"),
    (r"/api/trade|/character-window/", "endpoint interno de GGG"),
    (r"/proc/|ptrace|process_vm_|ld_preload", "acceso a procesos o memoria"),
    (r"uinput|evdev|xdotool|ydotool|\bwtype\b|pynput|pyautogui", "entrada sintética o captura de teclado"),
    (r"client\.txt|\.ggpk|steamapps", "archivos del juego"),
    (r"\bsocket(client|service|listener|connection|address)?\b|new_for_uri|dbus_proxy", "acceso a red o a otros programas"),
    (r"get_clipboard|read_text_async|--watch", "lectura del portapapeles fuera de read_once"),
    (r"screencopy|\bgrim\b|screenshot", "captura de pantalla"),
    (r"gio\.subprocess|glib\.spawn", "ejecución de programas"),
]


def check_source(source, filename):
    text = source
    for path in ALLOWED_PATHS.get(filename, ()):
        text = text.replace(f'"{path}"', '""')
    if filename == "clipboard.py":
        text = text.replace('"--watch"', '""', 1)
    problems = [why for pattern, why in FORBIDDEN_TEXT if re.search(pattern, text, re.IGNORECASE)]
    if filename != "trade.py" and OPENS_BROWSER.search(source):
        problems.append("abrir el navegador fuera de trade.py")
    if not filename.endswith(".py"):
        return problems
    allowed = ALLOWED_MODULES | EXTRA_MODULES.get(filename, set())
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
            problems += [f"import no autorizado: {n}" for n in names if n.startswith("gi.")]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or "pathcompanion"]
            if node.module == "gi.repository":
                gi_names = ALLOWED_GI | EXTRA_GI.get(filename, set())
                problems += [f"gi no autorizado: {a.name}" for a in node.names if a.name not in gi_names]
            elif node.module == "os":
                problems.append("usa «import os», no «from os import»")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"\w://", node.value):
            if node.value not in ALLOWED_URLS.get(filename, set()):
                problems.append(f"dirección no autorizada: {node.value}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_CALLS:
            problems.append(f"carga dinámica de código: {node.id}")
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "os" and FORBIDDEN_OS.fullmatch(node.attr):
                problems.append(f"ejecución de programas: os.{node.attr}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            problems += _check_call(node, filename)
        problems += [f"módulo no autorizado: {n}" for n in names if n.split(".")[0] not in allowed]
    return problems


def _check_call(node, filename):
    owner = node.func.value
    if not isinstance(owner, ast.Name):
        return []
    argument = node.args[0] if node.args else None
    if owner.id == "subprocess":
        words = [e.value if isinstance(e, ast.Constant) else None for e in argument.elts] if isinstance(argument, ast.List) else []
        if (node.func.attr, words) not in ALLOWED_PROGRAMS.get(filename, ()):
            return ["ejecución de un programa no autorizado: ver ALLOWED_PROGRAMS"]
    if owner.id == "ctypes" and getattr(argument, "value", None) != "libgtk4-layer-shell.so.0":
        return ["ctypes solo puede cargar gtk4-layer-shell"]
    return []


def main():
    root = Path(__file__).resolve().parents[1]
    files = [root / "pathcompanion"]
    files += [f for d in ("src", "db") for f in (root / d).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    problems = [f"{f.relative_to(root)}: {p}" for f in files for p in check_source(f.read_text("utf-8"), f.name)]
    if problems:
        print("Cumplimiento: BLOQUEADO", *(f"- {p}" for p in problems), sep="\n", file=sys.stderr)
        return 1
    print("Cumplimiento: sin patrones prohibidos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
