-- Lo que hace falta para saber si el personaje puede llevar su equipo y usar sus gemas.
ALTER TABLE character_passive ADD COLUMN attribute TEXT NOT NULL DEFAULT ''; -- el elegido en las pasivas que dan uno a elegir
ALTER TABLE character_gem ADD COLUMN level INTEGER NOT NULL DEFAULT 0;       -- 0: no se conoce

-- Los personajes enlazados se vuelven a leer para completar esos datos.
UPDATE build_link SET mtime_ns = 0;
