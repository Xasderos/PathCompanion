CREATE TABLE text_setting (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

-- Última respuesta resumida de poe.ninja por liga y tipo, para no repetir descargas.
CREATE TABLE price_cache (
  key        TEXT PRIMARY KEY,
  fetched_at INTEGER NOT NULL,
  data       TEXT NOT NULL
) STRICT;
