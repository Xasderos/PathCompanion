-- Nunca se guardan aquí credenciales, tokens ni cookies.
CREATE TABLE game (
  id   TEXT PRIMARY KEY CHECK (id IN ('poe1', 'poe2')),
  name TEXT NOT NULL
) STRICT;

INSERT INTO game VALUES ('poe1', 'Path of Exile'), ('poe2', 'Path of Exile 2');

-- Procedencia de los datos: solo entrada manual o fuentes oficiales documentadas.
CREATE TABLE data_source (
  id       TEXT PRIMARY KEY,
  name     TEXT NOT NULL,
  docs_url TEXT
) STRICT;

INSERT INTO data_source VALUES
  ('manual', 'Introducido por el usuario', NULL),
  ('ggg_api', 'API oficial de GGG', 'https://www.pathofexile.com/developer/docs/reference'),
  ('ggg_export', 'Exportaciones oficiales de GGG', 'https://www.pathofexile.com/developer/docs/data');

CREATE TABLE league (
  id        INTEGER PRIMARY KEY,
  game_id   TEXT NOT NULL REFERENCES game(id),
  name      TEXT NOT NULL,
  starts_at TEXT,
  ends_at   TEXT,
  source_id TEXT NOT NULL DEFAULT 'manual' REFERENCES data_source(id),
  UNIQUE (game_id, name),
  UNIQUE (id, game_id)
) STRICT;

CREATE TABLE character (
  id         INTEGER PRIMARY KEY,
  game_id    TEXT NOT NULL REFERENCES game(id),
  league_id  INTEGER,
  name       TEXT NOT NULL,
  class      TEXT,
  level      INTEGER NOT NULL DEFAULT 1 CHECK (level BETWEEN 1 AND 100),
  notes      TEXT NOT NULL DEFAULT '',
  source_id  TEXT NOT NULL DEFAULT 'manual' REFERENCES data_source(id),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (game_id, name),
  -- La liga debe ser del mismo juego que el personaje.
  FOREIGN KEY (league_id, game_id) REFERENCES league(id, game_id)
) STRICT;

CREATE TABLE goal (
  id           INTEGER PRIMARY KEY,
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  title        TEXT NOT NULL,
  notes        TEXT NOT NULL DEFAULT '',
  position     INTEGER NOT NULL DEFAULT 0,
  completed_at TEXT
) STRICT;
CREATE INDEX goal_by_character ON goal(character_id, position);

-- Histórico horario del Currency Exchange, con los campos que documenta GGG.
-- Vacío hasta que se habilite la API oficial.
CREATE TABLE exchange_market (
  id        INTEGER PRIMARY KEY,
  league_id INTEGER NOT NULL REFERENCES league(id),
  hour      INTEGER NOT NULL CHECK (hour % 3600 = 0),
  market_id TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES data_source(id),
  UNIQUE (league_id, market_id, hour)
) STRICT;

CREATE TABLE exchange_market_side (
  exchange_market_id INTEGER NOT NULL REFERENCES exchange_market(id) ON DELETE CASCADE,
  currency_id        TEXT NOT NULL,
  volume_traded      INTEGER,
  lowest_stock       INTEGER,
  highest_stock      INTEGER,
  lowest_ratio       INTEGER,
  highest_ratio      INTEGER,
  PRIMARY KEY (exchange_market_id, currency_id)
) STRICT, WITHOUT ROWID;
