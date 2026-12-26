# Pendiente

Lo que se ha dejado para más adelante y por qué. Resumen en `CLAUDE.md`.

- Tercer conjunto de armas en el `.build` del plan, y metagemas como tales: esperar a que GGG los admita en el formato. Mientras, `gems.py` guarda las metagemas como texto en la descripción y el plan las lee de ahí.
- Límites al importar de Path of Building (`pobgoal.py`), que el usuario quiere resolver cuando haya soporte. Al tocar los `.build`, o si GGG publica otra versión del formato, vuelve a leer su documentación oficial y compara:
  - Dependen de GGG: joyas (hoy, líneas «Jewel: …» en la descripción, sin su hueco del árbol), metagemas (`read_metas` las recupera de la descripción) y nivel y calidad de las gemas (no hay campo; Path of Building los exporta como texto). Al admitirse, cambia también `plan.py`, el editor y los límites de `docs/GUIA.md`, y sigue leyendo las builds ya guardadas con el apaño.
  - No dependen de GGG, solo faltan por hacer: unir las etapas de una guía en un archivo (el formato ya tiene `level_interval`) y traer las notas. No añadirlo sin que lo pida.
- Daño y defensas en los pasos del plan (salvo las resistencias elementales, que sí pidió; al valorar un objeto, también pidió comparar por habilidad): el usuario lo retomará más adelante. No añadirlo sin que lo pida.
