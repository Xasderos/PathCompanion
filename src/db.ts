import { DatabaseSync } from "node:sqlite";
import { createHash } from "node:crypto";
import { chmodSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";

const root = join(import.meta.dirname, "..");
const migrationsDir = join(root, "db", "migrations");
export const defaultPath = join(root, "data", "pathcompanion.db");

export function openDatabase(path: string = defaultPath, migrations: string = migrationsDir): DatabaseSync {
  const onDisk = path !== ":memory:";
  if (onDisk) mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const db = new DatabaseSync(path);
  try {
    if (onDisk) chmodSync(path, 0o600);
    db.exec("PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;");
    migrate(db, migrations);
    return db;
  } catch (error) {
    db.close();
    throw error;
  }
}

function migrate(db: DatabaseSync, dir: string): void {
  // Una sola transacción: o se aplican todas las pendientes o ninguna.
  db.exec("BEGIN IMMEDIATE");
  try {
    db.exec(`CREATE TABLE IF NOT EXISTS schema_migration (
      name TEXT PRIMARY KEY, sha256 TEXT NOT NULL,
      applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    ) STRICT`);
    const find = db.prepare("SELECT sha256 FROM schema_migration WHERE name = ?");
    const record = db.prepare("INSERT INTO schema_migration (name, sha256) VALUES (?, ?)");
    for (const name of readdirSync(dir).filter((f) => f.endsWith(".sql")).sort()) {
      const sql = readFileSync(join(dir, name), "utf8");
      const sha256 = createHash("sha256").update(sql).digest("hex");
      const applied = find.get(name);
      if (applied) {
        if (applied.sha256 !== sha256) throw new Error(`La migración ${name} cambió después de aplicarse; crea una nueva.`);
        continue;
      }
      db.exec(sql);
      record.run(name, sha256);
    }
    db.exec("COMMIT");
  } catch (error) {
    if (db.isTransaction) db.exec("ROLLBACK");
    throw error;
  }
}

if (import.meta.main) {
  openDatabase().close();
  console.log(`Base de datos lista: ${defaultPath}`);
}
