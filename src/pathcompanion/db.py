"""Abre la base de datos local y le aplica las migraciones de db/migrations."""
import hashlib
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "db" / "migrations"
DEFAULT_PATH = ROOT / "data" / "pathcompanion.db"
# En un worktree de git, «.git» es un archivo: es una copia de desarrollo, no la app instalada del usuario.
IS_WORKTREE = (ROOT / ".git").is_file()
_checked = {}  # base de datos -> (el archivo, las migraciones) que ya se han comprobado: se abre varias veces en cada consulta


def open_database(path=DEFAULT_PATH, migrations=MIGRATIONS):
    on_disk = str(path) != ":memory:"
    if on_disk:
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        if on_disk:
            os.chmod(path, 0o600)
        db.execute("PRAGMA foreign_keys = ON")
        state = _state(path, Path(migrations)) if on_disk else None
        if not on_disk or _checked.get(str(path)) != state:
            _migrate(db, Path(migrations))
            if on_disk:
                _checked[str(path)] = state
        return db
    except BaseException:
        db.close()
        raise


def _state(path, directory):
    """Cambia si se sustituye la base de datos o si se toca alguna migración."""
    file = os.stat(path)
    with os.scandir(directory) as entries:
        found = sorted((e.name, e.stat().st_mtime_ns, e.stat().st_size) for e in entries if e.name.endswith(".sql"))
    return file.st_dev, file.st_ino, str(directory), found


def _migrate(db, directory):
    # Una sola transacción: o se aplican todas las pendientes o ninguna.
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS schema_migration (
            name TEXT PRIMARY KEY, sha256 TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        ) STRICT""")
        for file in sorted(directory.glob("*.sql")):
            sql = file.read_text("utf-8")
            digest = hashlib.sha256(sql.encode()).hexdigest()
            row = db.execute("SELECT sha256 FROM schema_migration WHERE name = ?", (file.name,)).fetchone()
            if row:
                if row[0] != digest:
                    raise RuntimeError(f"Migration {file.name} changed after it was applied; create a new one.")
                continue
            for statement in _statements(sql):
                db.execute(statement)
            db.execute("INSERT INTO schema_migration (name, sha256) VALUES (?, ?)", (file.name, digest))
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _statements(sql):
    # executescript() haría COMMIT antes de empezar y rompería la transacción.
    pending = ""
    for char in sql:
        pending += char
        if char == ";" and sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        yield pending
