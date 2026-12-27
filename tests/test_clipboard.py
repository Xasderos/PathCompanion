import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from pathcompanion import clipboard

READER = Path(clipboard.__file__).with_name("copied.py")


class CopiedTest(unittest.TestCase):
    """El programa que decide si se lee una copia, con un niri de mentira."""

    def copy(self, window='{"app_id": "steam_app_2694490"}', state="data", age=60, text=b"Item Class: Rings\n"):
        """(lo que recibe la app, lo que ha quedado sin leer)"""
        with tempfile.TemporaryDirectory() as folder:
            niri = Path(folder, "niri")
            niri.write_text(f"#!/bin/sh\nprintf '%s' '{window}'\n")
            niri.chmod(0o755)
            content = Path(folder, "content")
            content.write_bytes(text)
            with content.open("rb") as source:
                found = subprocess.run([sys.executable, "-I", str(READER), str(time.monotonic() - age)], stdin=source, capture_output=True, check=True,
                                       env=os.environ | {"PATH": f"{folder}:{os.environ['PATH']}", "CLIPBOARD_STATE": state})
                return found.stdout, len(text) - os.lseek(source.fileno(), 0, os.SEEK_CUR)

    def test_reads_once_with_the_game_focused(self):
        self.assertEqual(self.copy(), (b"Item Class: Rings\n\0", 0))

    def test_never_reads_otherwise(self):
        for options in ({"window": '{"app_id": "zen", "title": "Path of Exile 2"}'}, {"window": "null"}, {"window": "error"}, {"state": "sensitive"},
                        {"state": "nil"}, {"age": 0}):
            with self.subTest(options):
                self.assertEqual(self.copy(**options), (b"", 18))

    def test_discards_what_is_too_long(self):
        self.assertEqual(self.copy(text=b"x" * 30_000)[0], b"")


class WatcherTest(unittest.TestCase):
    def test_splits_what_arrives(self):
        found = []
        watcher = clipboard.CopyWatcher(found.append)
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        for piece in (b"uno\0do", b"s\0"):
            os.write(writer, piece)
            watcher._ready(reader, None)
        self.assertEqual(found, ["uno", "dos"])
