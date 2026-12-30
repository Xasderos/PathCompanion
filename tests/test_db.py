import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pathcompanion.db import MIGRATIONS, _migrate, open_database


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.path = self.dir / "x.db"

    def test_migrates_once_and_protects_file(self):
        db = open_database(self.path)
        db.execute("INSERT INTO character (game_id, name) VALUES ('poe2', 'Prueba')")
        db.close()
        db = open_database(self.path)
        self.assertEqual(db.execute("SELECT count(*) FROM character").fetchone()[0], 1)
        db.close()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_checks_the_migrations_again_only_if_something_changes(self):
        open_database(self.path).close()
        with patch("pathcompanion.db._migrate", wraps=_migrate) as migrate:
            open_database(self.path).close()
            migrate.assert_not_called()
            self.path.rename(self.dir / "old.db")
            db = open_database(self.path)  # otra base de datos en el mismo sitio
            self.addCleanup(db.close)
            migrate.assert_called_once()
        self.assertEqual(db.execute("SELECT count(*) FROM character").fetchone()[0], 0)

    def test_migration_numbers_are_unique_and_consecutive(self):
        # Dos sesiones pueden crear a la vez la misma migración: la segunda en integrarse renumera la suya.
        numbers = [int(file.name.split("_")[0]) for file in sorted(MIGRATIONS.glob("*.sql"))]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))

    def test_saves_a_copy_before_changing_what_there_is(self):
        folder, copies = self.dir / "migrations", self.dir / "backups"
        folder.mkdir()
        (folder / "001.sql").write_text("CREATE TABLE a (id INTEGER);")
        db = open_database(self.path, folder)
        db.execute("INSERT INTO a VALUES (7)")
        db.close()
        self.assertFalse(copies.exists())  # al crearla no hay nada que guardar
        (folder / "002.sql").write_text("DROP TABLE a;")
        open_database(self.path, folder).close()
        copy = copies / "x-before-002.db"
        saved = sqlite3.connect(copy)
        self.addCleanup(saved.close)
        self.assertEqual(saved.execute("SELECT id FROM a").fetchall(), [(7,)])
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        (copies / "mine.db").touch()
        for number in range(3, 7):
            (folder / f"{number:03}.sql").write_text(f"CREATE TABLE t{number} (id INTEGER);")
            open_database(self.path, folder).close()
        self.assertEqual(sorted(f.name for f in copies.iterdir()), ["mine.db", "x-before-004.db", "x-before-005.db", "x-before-006.db"])

    def test_without_a_copy_nothing_changes(self):
        folder = self.dir / "migrations"
        folder.mkdir()
        (folder / "001.sql").write_text("CREATE TABLE a (id INTEGER);")
        open_database(self.path, folder).close()
        (self.dir / "backups").touch()  # no se puede crear la carpeta
        (folder / "002.sql").write_text("DROP TABLE a;")
        with self.assertRaises(OSError):
            open_database(self.path, folder)
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM a").fetchone()[0], 0)

    def test_rejects_mixed_games_and_unknown_sources(self):
        db = open_database(":memory:")
        self.addCleanup(db.close)
        db.execute("INSERT INTO league (id, game_id, name) VALUES (1, 'poe1', 'Standard')")
        for sql in ("INSERT INTO character (game_id, league_id, name) VALUES ('poe2', 1, 'A')",
                    "INSERT INTO league (game_id, name, source_id) VALUES ('poe2', 'B', 'scraping')"):
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(sql)

    def test_detects_changes_and_rolls_back(self):
        first, second = self.dir / "001.sql", self.dir / "002.sql"
        first.write_text("CREATE TABLE a (id INTEGER);")
        open_database(self.path, self.dir).close()
        second.write_text("CREATE TABLE b (id INTEGER); ERROR;")
        with self.assertRaises(sqlite3.OperationalError):
            open_database(self.path, self.dir)
        second.write_text("CREATE TABLE b (id INTEGER);")
        open_database(self.path, self.dir).close()
        first.write_text("CREATE TABLE a (id TEXT);")
        with self.assertRaisesRegex(RuntimeError, "changed after"):
            open_database(self.path, self.dir)
