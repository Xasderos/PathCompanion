"""La lectura del portapapeles, una por pulsación de tecla: ver docs/COMPLIANCE.md."""
import os
import subprocess
import sys
import time
from pathlib import Path

from gi.repository import GLib

_READER = str(Path(__file__).with_name("copied.py"))


def read_once():
    """Una lectura puntual. Llamar solo como respuesta a una pulsación manual."""
    try:
        result = subprocess.run(["wl-paste", "--no-newline", "--type", "text"],
                                capture_output=True, timeout=1, check=True)
    except (subprocess.SubprocessError, OSError):
        return ""
    return result.stdout.decode("utf-8", "replace")


class KeyPressGate:
    """Descarta la autorrepetición de una tecla mantenida: una pulsación, una lectura."""

    QUIET_SECONDS = 0.7

    def __init__(self):
        self._last = None

    def accept(self, now):
        accepted = self._last is None or now - self._last >= self.QUIET_SECONDS
        self._last = now  # también si se descarta: la tecla sigue pulsada
        return accepted


class CopyWatcher:
    """Llama a «copied» con el texto de cada Ctrl+C hecho en el juego. Sin temporizadores: avisa el compositor, y lee y filtra copied.py."""

    def __init__(self, copied):
        self._copied = copied
        self._process = None
        self._source = 0
        self._pending = b""

    def start(self):
        """Devuelve si se ha podido poner en marcha."""
        if self._process:
            return True
        try:
            # setpriv: que wl-paste no se quede en marcha si la app termina de golpe.
            self._process = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", "wl-paste", "--type", "text", "--watch",
                                              sys.executable, "-I", _READER, str(time.monotonic())], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        except OSError:
            return False
        self._source = GLib.io_add_watch(self._process.stdout.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, self._ready)
        return True

    def stop(self):
        if not self._process:
            return
        if self._source:
            GLib.source_remove(self._source)
        self._process.terminate()
        self._process.wait()
        self._process.stdout.close()
        self._process, self._source, self._pending = None, 0, b""

    def _ready(self, descriptor, _condition):
        data = os.read(descriptor, 65536)
        if not data:  # wl-paste ha terminado
            self._source = 0
            self.stop()
            return GLib.SOURCE_REMOVE
        *texts, self._pending = (self._pending + data).split(b"\0")
        for text in texts:
            self._copied(text.decode("utf-8", "replace"))
        return GLib.SOURCE_CONTINUE
