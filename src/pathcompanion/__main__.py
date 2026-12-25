import sys

USAGE = """Uso: pathcompanion [orden]
  open                       abre la ventana principal (por defecto)
  inspect                    muestra el objeto copiado y lo compara con tu equipo
  price                      abre el objeto copiado para preparar una búsqueda de precio
  equip [hueco]              guarda el objeto copiado como equipado (p. ej. "Ring 2")
  link <nombre> [archivo]    enlaza una build guardada en Path of Building y la mantiene al día
  import <nombre>            importa una sola vez desde un código de Path of Building copiado
  hide                       oculta el panel
  quit                       cierra la aplicación
  migrate                    crea o actualiza la base de datos"""
ARGUMENTS = {"open": (0, 0), "inspect": (0, 0), "price": (0, 0), "equip": (0, 1), "import": (1, 1), "link": (1, 2), "hide": (0, 0), "quit": (0, 0), "migrate": (0, 0)}


def main():
    command, *rest = sys.argv[1:] or ["open"]
    low, high = ARGUMENTS.get(command, (1, 0))
    if not low <= len(rest) <= high:
        print(USAGE, file=sys.stderr)
        return 2
    if command == "migrate":
        return migrate()
    if command == "import":
        return import_character(*rest)
    if command == "link":
        return link_character(*rest)
    try:
        from pathcompanion.overlay import Companion
    except (OSError, ImportError, ValueError) as error:
        print(f"Falta un componente del sistema: {error}\nInstálalo con: sudo pacman -S gtk4-layer-shell", file=sys.stderr)
        return 1
    return Companion().run([sys.argv[0], command, *rest])


def migrate():
    from pathcompanion.db import DEFAULT_PATH, open_database
    open_database().close()
    print(f"Base de datos lista: {DEFAULT_PATH}")
    return 0


def import_character(name):
    from pathcompanion.clipboard import read_once
    from pathcompanion.db import open_database
    from pathcompanion.equipment import import_build
    from pathcompanion.pob import PobError, parse_build
    from pathcompanion.sync import unlink
    try:
        build = parse_build(read_once())
    except PobError as error:
        print(error, file=sys.stderr)
        return 1
    db = open_database()
    try:
        character = import_build(db, name, build)
        unlink(db, character)  # una importación manual manda sobre un enlace anterior
    finally:
        db.close()
    report(name, build)
    return 0


def link_character(name, file=None):
    from pathlib import Path
    from pathcompanion.db import open_database
    from pathcompanion.pob import PobError
    from pathcompanion.sync import find_build, link
    try:
        path = Path(file).expanduser().resolve() if file else find_build(name)
        db = open_database()
        try:
            build = link(db, name, path)
        finally:
            db.close()
    except PobError as error:
        print(error, file=sys.stderr)
        return 1
    report(name, build)
    print(f"Enlazado con {path}")
    return 0


def report(name, build):
    print(f"{name}: {build.ascendancy or build.class_name}, nivel {build.level}, {len(build.equipment)} piezas.")
    for slot, raw in build.equipment.items():
        lines = raw.splitlines()
        print(f"  {slot}: {lines[1].strip() if len(lines) > 1 else '?'}")


sys.exit(main())
