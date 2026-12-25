import sys

USAGE = """Uso: pathcompanion <orden>
  inspect                    muestra el objeto copiado y lo compara con tu equipo
  equip [hueco]              guarda el objeto copiado como equipado (p. ej. "Ring 2")
  import <nombre> [archivo]  importa tu personaje desde un código de Path of Building copiado, o desde un archivo
  hide                       oculta el panel
  quit                       cierra la aplicación
  migrate                    crea o actualiza la base de datos"""
ARGUMENTS = {"inspect": (0, 0), "equip": (0, 1), "import": (1, 2), "hide": (0, 0), "quit": (0, 0), "migrate": (0, 0)}


def main():
    command, *rest = sys.argv[1:] or [""]
    low, high = ARGUMENTS.get(command, (1, 0))
    if not low <= len(rest) <= high:
        print(USAGE, file=sys.stderr)
        return 2
    if command == "migrate":
        return migrate()
    if command == "import":
        return import_character(*rest)
    try:
        from pathcompanion.overlay import Companion
    except (OSError, ImportError, ValueError) as error:
        print(f"Falta un componente del sistema: {error}\nInstálalo con: sudo pacman -S gtk4-layer-shell", file=sys.stderr)
        return 1
    return Companion().run(sys.argv)


def migrate():
    from pathcompanion.db import DEFAULT_PATH, open_database
    open_database().close()
    print(f"Base de datos lista: {DEFAULT_PATH}")
    return 0


def import_character(name, file=None):
    from pathcompanion.clipboard import read_once
    from pathcompanion.db import open_database
    from pathcompanion.equipment import import_build
    from pathcompanion.pob import MAX_XML, PobError, parse_build
    try:
        if file:
            with open(file, encoding="utf-8") as source:
                text = source.read(MAX_XML + 1)
        else:
            text = read_once()
        build = parse_build(text)
    except (OSError, UnicodeDecodeError) as error:
        print(f"No se puede leer el archivo: {error}", file=sys.stderr)
        return 1
    except PobError as error:
        print(error, file=sys.stderr)
        return 1
    db = open_database()
    try:
        import_build(db, name, build)
    finally:
        db.close()
    print(f"{name}: {build.ascendancy or build.class_name}, nivel {build.level}, {len(build.equipment)} piezas importadas.")
    for slot, raw in build.equipment.items():
        print(f"  {slot}: {raw.splitlines()[1].strip() if len(raw.splitlines()) > 1 else '?'}")
    return 0


sys.exit(main())
