# Pendiente

Lo que se ha dejado para más adelante y por qué. Resumen en `CLAUDE.md`.

- Tercer conjunto de armas en el `.build` del plan, y metagemas como tales: esperar a que GGG los admita en el formato. Mientras, `gems.py` guarda las metagemas como texto en la descripción y el plan las lee de ahí.
- Límites al importar de Path of Building (`pobgoal.py`), que el usuario quiere resolver cuando haya soporte. Al tocar los `.build`, o si GGG publica otra versión del formato, vuelve a leer su documentación oficial y compara:
  - Dependen de GGG: joyas (hoy, líneas «Jewel: …» en la descripción, sin su hueco del árbol), metagemas (`read_metas` las recupera de la descripción) y nivel y calidad de las gemas (no hay campo; Path of Building los exporta como texto). Al admitirse, cambia también `plan.py`, el editor y los límites de `docs/GUIA.md`, y sigue leyendo las builds ya guardadas con el apaño.
  - Las etapas de una guía ya se unen con `level_interval` (`_merge`), pero las metagemas y joyas de las anteriores solo son texto («Levels 1-30: …») que el plan no lee.
- Daño y defensas en los pasos del plan (salvo las resistencias elementales, que sí pidió; al valorar un objeto, también pidió comparar por habilidad): el usuario lo retomará más adelante. No añadirlo sin que lo pida.
- Leer el log del juego (`Client.txt`) para saber el nivel y avanzar el plan: investigado el 2026-12-30, **sin aprobar**.
  - Fuente: sección de políticas de los [Developer Docs](https://www.pathofexile.com/developer/docs), «You may only read this information as long as the user is aware of what you are doing with that data». Vista en un buscador, no en la página: hay que comprobarla allí antes de nada, con lo que diga de los logs y del límite de una lectura por pulsación, que en lo visto solo nombra pantalla y portapapeles.
  - No se ha encontrado una respuesta de GGG que nombre `Client.txt` ni un baneo por leerlo. Soporte no garantiza ninguna herramienta.
  - Formato, según otras herramientas: `… [INFO Client N] : Nombre (Clase) is now level 66`. También salen así los compañeros de grupo, y un chat puede imitarlo: habría que exigir el prefijo exacto y el nombre del personaje. Desde la 1.0 no están las líneas «You have entered».
  - Condiciones si se aprueba: desactivado por defecto y explicado; solo abrirlo para leer, desde el final; quedarse solo con el nivel del personaje propio, sin guardar ni mostrar nada del chat; ninguna acción en el juego. Está en la carpeta de instalación, así que habría que ampliar el verificador con esa única ruta. Al desarrollar, usar archivos inventados.
