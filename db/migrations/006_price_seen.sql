-- Objetos con nota de precio que el usuario ha inspeccionado, para comparar otros con ellos.
CREATE TABLE price_seen (
  text       TEXT PRIMARY KEY, -- texto del juego sin la nota
  league     TEXT NOT NULL,
  item_class TEXT NOT NULL,
  amount     REAL NOT NULL CHECK (amount > 0),
  currency   TEXT NOT NULL CHECK (currency IN ('exalted', 'divine', 'chaos')),
  seen_at    INTEGER NOT NULL
) STRICT;
