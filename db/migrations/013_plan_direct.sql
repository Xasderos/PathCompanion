-- Planes que van directos al árbol final, sin pasar por los de las etapas de la build. Se elige en cada plan, no en los ajustes.
CREATE TABLE plan_direct (
  character_id INTEGER NOT NULL REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL, -- nombre del archivo .build
  PRIMARY KEY (character_id, build)
) STRICT;
