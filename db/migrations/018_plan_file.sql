-- El .build en el que se guardó cada plan, para ponerlo al día según la fase. Solo se toca si sigue como lo dejó la app.
CREATE TABLE plan_file (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL, -- nombre del archivo .build de la build
  file         TEXT NOT NULL, -- nombre del archivo .build del plan
  digest       TEXT NOT NULL, -- huella de lo último que escribió la app
  PRIMARY KEY (character_id, build)
) STRICT, WITHOUT ROWID;
