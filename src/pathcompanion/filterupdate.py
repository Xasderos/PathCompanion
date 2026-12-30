"""Trae la última versión del filtro de NeverSink para el de la build. Condiciones en docs/COMPLIANCE.md, «Filtro de objetos».

Sin temporizadores: se comprueba al usar la app, como mucho una vez al día, y solo el nivel elegido.
"""
import os
import time

from pathcompanion.lootfilter import BUNDLED, DOWNLOADED, file_name, parse
from pathcompanion.settings import load_settings

DAY = 86400
PAUSE_SECONDS = 3600  # tras un error, antes de volver a intentarlo


class FilterUpdates:
    def __init__(self, open_db, client, created, updated, folder=DOWNLOADED, now=time.time):
        """created() dice si el usuario tiene el filtro de su build; updated(versión) se llama cuando llega uno distinto."""
        self._open_db, self._client, self._created, self._updated = open_db, client, created, updated
        self._folder, self._now = folder, now
        self._busy, self._paused = False, 0

    def check(self):
        now = self._now()
        if self._busy or now < self._paused:
            return
        db = self._open_db()
        try:
            settings = load_settings(db)
        finally:
            db.close()
        if not settings["online"] or not settings["filter_updates"]:
            return
        name = file_name(settings["filter_level"])
        path = self._folder / name
        # La fecha del archivo es la de la última comprobación.
        if path.exists() and 0 <= now - path.stat().st_mtime < DAY or not self._created():
            return
        self._busy = True
        self._client.filter(name, lambda status, data, wait: self._received(path, status, data, wait))

    def _received(self, path, status, data, wait):
        self._busy = False
        found = parse(data) if status == 200 else None
        try:
            if not found:
                raise ValueError(status)
            old = path if path.exists() else BUNDLED / path.name
            same = old.exists() and old.read_bytes() == data
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            partial = path.with_suffix(".tmp")
            partial.write_bytes(data)
            os.utime(partial, (self._now(),) * 2)
            os.replace(partial, path)
        except (OSError, ValueError):
            self._paused = self._now() + max(wait, PAUSE_SECONDS)
            return
        if not same:
            self._updated(found.version)
