-- Último texto visto en PoB: permite saber si la pieza cambió allí
-- y conservar mientras tanto la copia exacta hecha en el juego.
ALTER TABLE equipped_item ADD COLUMN pob_text TEXT;
UPDATE equipped_item SET pob_text = raw_text WHERE format = 'pob';

CREATE TABLE build_link (
  character_id INTEGER PRIMARY KEY REFERENCES character(id) ON DELETE CASCADE,
  path         TEXT NOT NULL,
  mtime_ns     INTEGER NOT NULL,
  size         INTEGER NOT NULL
) STRICT;
