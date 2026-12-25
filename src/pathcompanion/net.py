"""Única salida a internet de la aplicación. Servicio y condiciones en docs/COMPLIANCE.md."""
import json

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup

NINJA = "https://poe.ninja/poe2/api/economy/"
MAX_BYTES = 8_000_000


class Client:
    def __init__(self):
        self._session = Soup.Session(timeout=20)

    def request(self, url, done, contact=""):
        """Llama a done(estado HTTP, JSON o None, segundos de Retry-After). Estado 0: sin conexión."""
        if not url.startswith(NINJA):
            raise ValueError("Dirección no autorizada")
        message = Soup.Message.new("GET", url)
        message.add_flags(Soup.MessageFlags.NO_REDIRECT)
        agent = "PathCompanion/0.1 (personal desktop app" + (f"; contact: {contact})" if contact else ")")
        message.get_request_headers().replace("User-Agent", agent)

        def finished(session, result):
            try:
                data = session.send_and_read_finish(result).get_data() or b""
            except GLib.Error:
                done(0, None, 0)
                return
            try:
                parsed = json.loads(data) if len(data) <= MAX_BYTES else None
            except ValueError:
                parsed = None
            wait = message.get_response_headers().get_one("Retry-After") or ""
            done(int(message.get_status()), parsed, int(wait) if wait.isdecimal() else 0)

        self._session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, None, finished)
