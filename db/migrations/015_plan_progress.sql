-- Qué llevaba el personaje al marcar cada paso: si después cambia y el paso sigue pendiente, la app pregunta.
ALTER TABLE plan_check ADD COLUMN stamp TEXT NOT NULL DEFAULT '';

-- Lo que quedaba por hacer la última vez que el usuario dio por visto lo conseguido. «level:N» es el nivel que tenía.
CREATE TABLE plan_seen (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL, -- nombre del archivo .build
  step         TEXT NOT NULL,
  PRIMARY KEY (character_id, build, step)
) STRICT, WITHOUT ROWID;
