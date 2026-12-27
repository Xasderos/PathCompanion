-- Objetos inspeccionados que el usuario quiere tener en cuenta en los planes del personaje. El hueco y el momento los decide el plan.
CREATE TABLE kept_item (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  raw_text     TEXT NOT NULL, -- lo copiado del juego
  kept_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (character_id, raw_text)
) STRICT;
