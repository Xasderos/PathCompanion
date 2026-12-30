"""Única salida a internet de la aplicación. Servicio y condiciones en docs/COMPLIANCE.md."""
import json
import re

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup

NINJA = "https://poe.ninja/poe2/api/economy/"
PICTURES = "https://assets.poe.ninja/poe2/items/"
ART = "https://repoe-fork.github.io/poe2/"
FILTERS = "https://raw.githubusercontent.com/NeverSinkDev/NeverSink-Filter-for-PoE2/main/"
MAX_BYTES, MAX_PICTURE = 8_000_000, 500_000
_PICTURE = re.compile(r"[a-z0-9_-]+(/[a-z0-9_-]+)*\.webp")
_FILTER = re.compile(r"NeverSink's filter 2 - [0-6]-[A-Z-]+\.filter")
_ART = re.compile(r"Art(/([A-Za-z0-9_-]|%20)+)+\.webp")


def picture_path(url):
    """Lo que sigue a PICTURES en la dirección de una imagen, o "" si no está allí (las de otros sitios no se piden)."""
    path = url.removeprefix(PICTURES) if isinstance(url, str) and url.startswith(PICTURES) else ""
    return path if len(path) <= 200 and _PICTURE.fullmatch(path) else ""


class Client:
    def __init__(self):
        self._session = Soup.Session(timeout=20)

    def request(self, url, done, contact=""):
        """Llama a done(estado HTTP, JSON o None, segundos de Retry-After). Estado 0: sin conexión."""
        if not url.startswith(NINJA):
            raise ValueError("Address not allowed")

        def received(status, data, wait):
            try:
                parsed = json.loads(data) if len(data) <= MAX_BYTES else None
            except ValueError:
                parsed = None
            done(status, parsed, wait)

        self._send(url, received, contact)

    def picture(self, path, done, contact=""):
        """Llama a done(estado HTTP, contenido, segundos de Retry-After). Las rutas que empiezan por «Art/» son de repoe-fork; las demás, de poe.ninja."""
        if _ART.fullmatch(path):
            url, contact = ART + path, ""  # el contacto es solo para poe.ninja
        elif _PICTURE.fullmatch(path):
            url = PICTURES + path
        else:
            raise ValueError("Address not allowed")
        self._send(url, lambda status, data, wait: done(status, data if len(data) <= MAX_PICTURE else b"", wait), contact)

    def filter(self, name, done):
        """Llama a done(estado HTTP, contenido, segundos de Retry-After) con un filtro del repositorio de NeverSink."""
        if not _FILTER.fullmatch(name):
            raise ValueError("Address not allowed")
        self._send(FILTERS + GLib.uri_escape_string(name, None, False), lambda status, data, wait: done(status, data if len(data) <= MAX_BYTES else b"", wait), "")

    def _send(self, url, done, contact):
        message = Soup.Message.new("GET", url)
        message.add_flags(Soup.MessageFlags.NO_REDIRECT)
        agent = "PathCompanion/0.1 (personal desktop app" + (f"; contact: {contact})" if contact else ")")
        message.get_request_headers().replace("User-Agent", agent)

        def finished(session, result):
            try:
                data = session.send_and_read_finish(result).get_data() or b""
            except GLib.Error:
                done(0, b"", 0)
                return
            wait = message.get_response_headers().get_one("Retry-After") or ""
            done(int(message.get_status()), data, int(wait) if wait.isdecimal() else 0)

        self._session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, None, finished)
