"""Única salida a internet de la aplicación. Servicios y condiciones en docs/COMPLIANCE.md."""
import json

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup

NINJA = "https://poe.ninja/poe2/api/economy/"
STASHSAGE = "https://stashsage-serve.fly.dev/"
MAX_BYTES = 8_000_000


class Client:
    def __init__(self):
        self._session = Soup.Session(timeout=20)

    def request(self, url, done, contact="", headers=None, body=None):
        """Llama a done(estado HTTP, JSON o None, segundos de Retry-After). Estado 0: sin conexión."""
        if not url.startswith((NINJA, STASHSAGE)):
            raise ValueError("Dirección no autorizada")
        message = Soup.Message.new("GET" if body is None else "POST", url)
        message.add_flags(Soup.MessageFlags.NO_REDIRECT)
        agent = "PathCompanion/0.1 (personal desktop app" + (f"; contact: {contact})" if contact else ")")
        for name, value in {"User-Agent": agent, **(headers or {})}.items():
            message.get_request_headers().replace(name, value)
        if body is not None:
            message.set_request_body_from_bytes("application/json", GLib.Bytes.new(json.dumps(body).encode()))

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
