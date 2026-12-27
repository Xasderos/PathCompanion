-- Pasos del plan, o partes de ellos, que el usuario deja para más adelante.
CREATE TABLE plan_postponed (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL, -- nombre del archivo .build
  step         TEXT NOT NULL,
  PRIMARY KEY (character_id, build, step)
) STRICT, WITHOUT ROWID;
