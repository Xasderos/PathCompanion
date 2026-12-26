"""La única lectura del portapapeles, una por pulsación de tecla: ver docs/COMPLIANCE.md."""
import subprocess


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
