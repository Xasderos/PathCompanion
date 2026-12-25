import sys

COMMANDS = {
    "inspect": "muestra el objeto copiado con Ctrl+C",
    "hide": "oculta el panel",
    "quit": "cierra la aplicación",
    "migrate": "crea o actualiza la base de datos",
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print("Uso: pathcompanion <orden>\n" + "\n".join(f"  {k:8} {v}" for k, v in COMMANDS.items()), file=sys.stderr)
        return 2
    if sys.argv[1] == "migrate":
        from pathcompanion.db import DEFAULT_PATH, open_database
        open_database().close()
        print(f"Base de datos lista: {DEFAULT_PATH}")
        return 0
    try:
        from pathcompanion.overlay import Companion
    except (OSError, ImportError, ValueError) as error:
        print(f"Falta un componente del sistema: {error}\nInstálalo con: sudo pacman -S gtk4-layer-shell", file=sys.stderr)
        return 1
    return Companion().run(sys.argv)


sys.exit(main())
