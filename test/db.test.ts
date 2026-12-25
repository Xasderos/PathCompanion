import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { openDatabase } from "../src/db.ts";

function tempDir(t: { after(fn: () => void): void }): string {
  const dir = mkdtempSync(join(tmpdir(), "pathcompanion-"));
  t.after(() => rmSync(dir, { recursive: true }));
  return dir;
}

test("migra una sola vez, conserva datos y protege el archivo", (t) => {
  const path = join(tempDir(t), "x.db");
  let db = openDatabase(path);
  db.exec("INSERT INTO character (game_id, name) VALUES ('poe2', 'Prueba')");
  db.close();
  db = openDatabase(path);
  assert.equal(db.prepare("SELECT count(*) n FROM character").get()!.n, 1);
  db.close();
  assert.equal(statSync(path).mode & 0o777, 0o600);
});

test("impide mezclar juegos y procedencias desconocidas", () => {
  const db = openDatabase(":memory:");
  db.exec("INSERT INTO league (id, game_id, name) VALUES (1, 'poe1', 'Standard')");
  assert.throws(() => db.exec("INSERT INTO character (game_id, league_id, name) VALUES ('poe2', 1, 'A')"), /FOREIGN KEY/);
  assert.throws(() => db.exec("INSERT INTO league (game_id, name, source_id) VALUES ('poe2', 'B', 'scraping')"), /FOREIGN KEY/);
  db.close();
});

test("detecta migraciones modificadas y revierte las fallidas", (t) => {
  const dir = tempDir(t);
  const path = join(dir, "x.db");
  writeFileSync(join(dir, "001.sql"), "CREATE TABLE a (id INTEGER);");
  openDatabase(path, dir).close();
  writeFileSync(join(dir, "002.sql"), "CREATE TABLE b (id INTEGER); ERROR;");
  assert.throws(() => openDatabase(path, dir));
  writeFileSync(join(dir, "002.sql"), "CREATE TABLE b (id INTEGER);");
  openDatabase(path, dir).close();
  writeFileSync(join(dir, "001.sql"), "CREATE TABLE a (id TEXT);");
  assert.throws(() => openDatabase(path, dir), /cambió después de aplicarse/);
});
