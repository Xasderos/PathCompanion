-- Build que cada personaje tiene como objetivo: la que muestra el panel del plan y con la que se valoran los objetos.
CREATE TABLE plan_goal (
  character_id INTEGER PRIMARY KEY REFERENCES character(id) ON DELETE CASCADE,
  build        TEXT NOT NULL -- nombre del archivo .build
) STRICT;
