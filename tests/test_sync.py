import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gi.repository import GLib

from pathcompanion import equipment, sync
from pathcompanion.db import open_database
from pathcompanion.pob import PobError, read_build_file
from test_equipment import XML


class SyncTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        builds = self.root / "Path of Building (PoE2)" / "Builds"  # estructura real bajo userdata/
        (builds / "liga").mkdir(parents=True)
        self.file = builds / "liga" / "Prueba.xml"
        self.file.write_text(XML)
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)

    def test_open_pob_only_starts_the_program(self):
        with mock.patch("pathcompanion.sync.subprocess.Popen") as popen:
            sync.open_pob()
        self.assertEqual(popen.call_args.args, (["rusty-path-of-building", "poe2"],))
        with mock.patch("pathcompanion.sync.subprocess.Popen", side_effect=FileNotFoundError), self.assertRaises(PobError):
            sync.open_pob()

    def test_linked_version_changes_with_the_file(self):
        sync.link(self.db, "Prueba", self.file)
        character = equipment.active_character(self.db)
        before = sync.linked_version(self.db, character)
        sync.refresh(self.db, character)
        self.assertEqual(sync.linked_version(self.db, character), before)
        self.file.write_text(XML + "\n")
        sync.refresh(self.db, character)
        self.assertNotEqual(sync.linked_version(self.db, character), before)

    def weapon(self):
        return equipment.load_equipment(self.db, equipment.active_character(self.db))["Weapon 1"].name

    def test_follows_changes_and_survives_bad_files(self):
        sync.link(self.db, "Prueba", sync.find_build("prueba", self.root))
        character = equipment.active_character(self.db)
        self.assertEqual(sync.refresh(self.db, character), "")
        self.file.write_text(XML.replace("Old Song", "Newer Song"))
        self.assertEqual(sync.refresh(self.db, character), "")
        self.assertEqual(self.weapon(), "Newer Song")
        self.file.write_text(XML[:300])
        self.assertTrue(sync.refresh(self.db, character))
        self.assertEqual(self.weapon(), "Newer Song")
        self.file.write_text(XML.replace("Old Song", "Last Song"))
        self.assertEqual(sync.refresh(self.db, character), "")
        self.assertEqual(self.weapon(), "Last Song")
        self.file.unlink()
        self.assertTrue(sync.refresh(self.db, character))

    def test_notices_when_the_linked_build_is_saved(self):
        saved, context = [], GLib.MainContext.default()

        def wait(milliseconds, enough=lambda: False):
            over = []
            timer = GLib.timeout_add(milliseconds, lambda: over.append(1) or GLib.SOURCE_REMOVE)
            while not over and not enough():
                context.iteration(True)
            if not over:
                GLib.source_remove(timer)

        watcher = sync.BuildWatcher(lambda: saved.append(1))
        watcher.SETTLE = 60
        self.addCleanup(watcher.stop)
        watcher.watch(str(self.file))
        self.file.with_name("Otra.xml").write_text(XML)
        self.file.read_text()
        wait(200)
        self.assertEqual(saved, [])  # ni los demás archivos ni las lecturas
        for text in (XML[:300], XML):
            self.file.write_text(text)
        wait(5000, lambda: saved)
        wait(200)
        self.assertEqual(saved, [1])  # un guardado, un aviso
        other = self.file.with_suffix(".tmp")
        other.write_text(XML)
        os.replace(other, self.file)  # guardar sustituyendo el archivo
        wait(5000, lambda: len(saved) > 1)
        wait(200)
        self.assertEqual(saved, [1, 1])
        watcher.watch(None)
        self.file.write_text(XML)
        wait(200)
        self.assertEqual(saved, [1, 1])

    def test_never_opens_pob_settings(self):
        settings = self.root / "Settings.xml"
        settings.write_text(XML)
        with self.assertRaises(PobError):
            read_build_file(settings)
        with self.assertRaises(PobError):
            sync.find_build("Settings", self.root)

    def test_character_management(self):
        sync.link(self.db, "Uno", self.file)
        sync.link(self.db, "Dos", self.file)
        rows = equipment.list_characters(self.db)
        self.assertEqual([(r[1], r[2], r[4]) for r in rows], [("Dos", "Deadeye", 1), ("Uno", "Deadeye", 0)])
        equipment.activate(self.db, rows[1][0])
        self.assertEqual(equipment.active_character(self.db), rows[1][0])
        equipment.delete_character(self.db, rows[1][0])
        self.assertIsNone(equipment.active_character(self.db))
        self.assertEqual(self.db.execute("SELECT count(*) FROM build_link").fetchone()[0], 1)
