-- La opción elegida en las pasivas que ofrecen varias, como los tatuajes del cuarto acto (ver assets/choices.tsv).
ALTER TABLE character_passive ADD COLUMN choice INTEGER NOT NULL DEFAULT 0; -- 0: ninguna o no se conoce

-- Los personajes enlazados se vuelven a leer para completar ese dato.
UPDATE build_link SET mtime_ns = 0;
