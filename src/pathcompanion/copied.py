"""Lo ejecuta wl-paste en cada copia, si el usuario lo activa: solo lee lo copiado con el juego en primer plano. Ver docs/COMPLIANCE.md.

Es un programa aparte, sin nada más de la app, para que lo copiado en otros programas no llegue a ella. Recibe la hora a la que empezó la escucha.
"""
import json
import os
import subprocess
import sys
import time

GAMES = {"steam_app_2694490"}  # PoE2 en Steam
SETTLE = 1  # segundos: al empezar, wl-paste avisa de lo que ya estaba copiado, que no viene de ninguna pulsación
MAX_SIZE = 20_000


def game_is_focused():
    """Se lo pregunta al compositor, que sabe qué ventana está activa: no toca el juego."""
    try:
        found = subprocess.run(["niri", "msg", "--json", "focused-window"], stdin=subprocess.DEVNULL, capture_output=True, timeout=1, check=True)
        window = json.loads(found.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return False
    return isinstance(window, dict) and window.get("app_id") in GAMES


def main():
    if os.environ.get("CLIPBOARD_STATE") != "data" or time.monotonic() - float(sys.argv[1]) < SETTLE or not game_is_focused():
        return
    text = sys.stdin.buffer.read(MAX_SIZE + 1)  # la única lectura de esta copia
    if text and len(text) <= MAX_SIZE:
        sys.stdout.buffer.write(text.replace(b"\0", b"") + b"\0")


if __name__ == "__main__":
    main()
