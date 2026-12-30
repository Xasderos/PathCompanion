"""Arranca la app con la sesión, en segundo plano, si el usuario lo activa: un archivo en la carpeta «autostart» del escritorio."""
import os
from pathlib import Path

from gi.repository import GLib

from pathcompanion.db import ROOT

FILE = Path(GLib.get_user_config_dir()) / "autostart" / "io.github.pathcompanion.desktop"


def enabled(file=FILE):
    """Manda el archivo y no un ajuste: el usuario también puede quitarlo desde su escritorio."""
    return file.is_file()


def _quoted(path):
    """El programa como lo pide la especificación de Exec."""
    text = "".join("\\" + c if c in '"`$\\' else c for c in str(path)).replace("%", "%%")
    # Las barras se escapan otra vez, como en todo valor de texto de un .desktop.
    return '"' + text.replace("\\", "\\\\") + '"'


def set_enabled(wanted, file=FILE, root=ROOT):
    """Crea o quita el archivo. Lanza OSError si no se puede."""
    if not wanted:
        file.unlink(missing_ok=True)
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_suffix(".tmp")
    partial.write_text("[Desktop Entry]\nType=Application\nName=PathCompanion\nComment=Keeps PathCompanion ready in the background\n"
                       f"Exec={_quoted(root / 'pathcompanion')} start\nIcon=io.github.pathcompanion\n", "utf-8")
    os.replace(partial, file)
