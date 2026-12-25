ALTER TABLE character ADD COLUMN ascendancy TEXT;
ALTER TABLE character ADD COLUMN active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1));
CREATE UNIQUE INDEX one_active_character ON character(game_id) WHERE active = 1;

INSERT INTO data_source VALUES
  ('pob', 'Código de Path of Building importado por el usuario', 'https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2');

CREATE TABLE equipped_item (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  slot         TEXT NOT NULL,
  format       TEXT NOT NULL CHECK (format IN ('pob', 'game')),
  raw_text     TEXT NOT NULL,
  updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (character_id, slot)
) STRICT, WITHOUT ROWID;
