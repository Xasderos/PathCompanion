-- Puntos de pasivas de misiones que el usuario dice tener. Sin fila: se suponen todos los que corresponden al nivel.
CREATE TABLE plan_option (
  character_id INTEGER PRIMARY KEY REFERENCES character(id) ON DELETE CASCADE,
  quest_points INTEGER NOT NULL CHECK (quest_points BETWEEN 0 AND 24)
) STRICT;
