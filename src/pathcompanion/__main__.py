"""Órdenes de la terminal."""
import sys

USAGE = """Usage: pathcompanion [command]
  open                       opens the main window (default)
  start                      starts in the background, without opening the window
  inspect                    shows the copied item, compares it with your gear and prepares the trade search
  plan                       shows or hides the panel with the steps towards your goal build
  equip [slot]               saves the copied item as equipped (e.g. "Ring 2")
  link <name> [file]         links a build saved in Path of Building and keeps it up to date
  import <name>              imports once from a copied Path of Building code
  hide                       hides the panels
  quit                       closes the app
  migrate                    creates or updates the database"""
ARGUMENTS = {"open": (0, 0), "start": (0, 0), "inspect": (0, 0), "plan": (0, 0), "equip": (0, 1), "import": (1, 1), "link": (1, 2), "hide": (0, 0), "quit": (0, 0), "migrate": (0, 0)}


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
        print(f"A system component is missing: {error}\nInstall it with: sudo pacman -S gtk4-layer-shell", file=sys.stderr)
        return 1
    return Companion().run([sys.argv[0], command, *rest])


def migrate():
    from pathcompanion.db import DEFAULT_PATH, open_database
    open_database().close()
    print(f"Database ready: {DEFAULT_PATH}")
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
    print(f"Linked to {path}")
    return 0


def report(name, build):
    print(f"{name}: {build.ascendancy or build.class_name}, level {build.level}, {len(build.equipment)} items.")
    for slot, raw in build.equipment.items():
        lines = raw.splitlines()
        print(f"  {slot}: {lines[1].strip() if len(lines) > 1 else '?'}")


sys.exit(main())
