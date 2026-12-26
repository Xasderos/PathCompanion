-- Pasivas y gemas del personaje, tal como las exporta Path of Building.
CREATE TABLE character_passive (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  node         INTEGER NOT NULL,
  weapon_set   INTEGER NOT NULL DEFAULT 0, -- 0: activa con cualquier conjunto de armas
  PRIMARY KEY (character_id, node)
) STRICT, WITHOUT ROWID;

CREATE TABLE character_gem (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  skill        INTEGER NOT NULL,
  position     INTEGER NOT NULL, -- 0: la habilidad; las demás, sus gemas de asistencia
  gem          TEXT NOT NULL,
  PRIMARY KEY (character_id, skill, position)
) STRICT, WITHOUT ROWID;

-- Pasos del plan que el usuario marca como hechos.
CREATE TABLE plan_check (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL, -- nombre del archivo .build
  step         TEXT NOT NULL,
  PRIMARY KEY (character_id, build, step)
) STRICT, WITHOUT ROWID;

-- Los personajes enlazados se vuelven a leer para completar sus pasivas y gemas.
UPDATE build_link SET mtime_ns = 0;
