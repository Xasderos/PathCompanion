# Reglas de diseño por módulo

Lo que el usuario ha decidido sobre cada módulo. `./scripts/outline <módulo>` enseña las reglas que lo nombran: cada una va en una sola línea que empieza por «- » y cita sus módulos entre comillas invertidas y con `.py`.
Lo que vale para todo el proyecto está en `CLAUDE.md`.

## Reparto

- `goal.py`, `itemview.py` y `gemview.py` son comunes a la ventana y a los paneles (`window.py`, `overlay.py`, `planpanel.py`, `planview.py`, `goalview.py`): no dupliques su lógica.
- `goalmodel.py`, `plan.py`, `kept.py`, `upgrades.py`, `progress.py`, `sources.py`, `runes.py`, `anoints.py`, `links.py`, `granted.py`, `craft.py`, `verdict.py` y `moment.py` solo calculan, sin interfaz ni archivos.
- La build enlazada se sigue en directo (`sync.py`, `overlay.py`, `window.py`, ajuste `watch_build`), aprobado por el usuario: solo ese archivo y con avisos del sistema, sin temporizadores periódicos. `Companion.build_saved` deja hecho el plan, que tarda medio segundo, antes de que el usuario vuelva al juego.
- El arranque con la sesión (`autostart.py`, `window.py`) lo dice la existencia del archivo, no un ajuste guardado.
- `db.py` copia la base de datos en `data/backups/` antes de aplicar una migración y conserva las tres últimas. Sin copia no se migra.
- `shortcuts.py`: los atajos los ejecuta niri. Lee toda su configuración, pero solo escribe `cfg/pathcompanion.kdl` (y su `include`).

## Plan y consejos

- Prioridad máxima del plan (`plan.py`, `upgrades.py`, `attributes.py`, `equipment.py`, `verdict.py`, `moment.py`): en cada estado el personaje tiene que poder llevar su equipo (atributos y empuñadura), también con las piezas por venir (`Outfit.coming`) y al inspeccionar o equipar un objeto. Todo cambio que propongan `plan.py` o `upgrades.py` se comprueba con `Outfit.harm`.
- El plan cuenta con lo que exigen las gemas de la build y sus asistencias a cada nivel (`plan.py`, `attributes.py`), pedido por el usuario: elige las pasivas de atributo libres y avisa de lo que falte (`_gem_attribute_steps`). El árbol de la build no se cambia por ellas; sí el orden y el atributo de las pasivas que ya tiene.
- Se avanza en varias direcciones a la vez (`plan.py`, `progress.py`, `passives.py`, `planview.py`, `planpanel.py`, ajuste `plan_ahead`), pedido por el usuario: las fases son prioridades, no una cola. Cada pasiva lleva el nivel que da su punto (`Move.since`, `Step.when`), «Do now» reparte entre árbol, gemas y equipo, y lo de los próximos niveles (`Overview.ahead`) y los puntos libres (`Focus.open`) se enseñan aunque la fase actual no esté acabada.
- Reasignar pasivas se reparte en cambios pequeños, de notable en notable, y cada uno es un solo paso con lo que se devuelve y lo que se asigna (`plan.py`, `_tree_phase`), y no espera a las demás fases, pedido por el usuario: solo si impide llevar lo que lleva puesto (`Step.safe`).
- El `.build` del plan solo enciende lo siguiente que asignar o devolver (`plan.py`, `_next_passives`; `progress.next_tree`; ajuste `plan_only_next`), pedido por el usuario: el planificador no distingue lo que ya se tiene.
- Claridad ante todo, pedido por el usuario (`plan.py`, `orders`, `_now_text`; `planview.py`; `planpanel.py`): cada paso y cada nota empiezan por la orden completa (qué devolver, asignar, quitar o añadir), nunca por la numeración del plan; la descripción del `.build` dice primero qué tramo representa, y el panel se abre en lo que toca hacer.
- Todo lo que el plan recomiende y gaste oro lo dice con su precio aproximado (`plan.py`, `Step.costs`, `gold_text`; `planview.py`), pedido por el usuario. Lo opcional, como rehacer gemas (`Step.reshape`), no se suma al total. GGG no publica el precio de rehacerlas: se usa el de devolver una pasiva, que es lo que adelantó; si aparece uno fiable, cámbialo en `_reshaping`.
- Las notas y la descripción del `.build` dicen a qué conjunto de armas va cada pasiva (`plan.py`, `_sets_text`, `_set_orders`, `_next_passives`), pedido por el usuario, solo si el árbol los usa. Cambiarla de conjunto es devolverla y volver a cogerla (`Step.moved`).
- Path of Building repite las gemas en cada importación si no se borran las anteriores: `equipment.load_character` deja la última copia de cada habilidad, o se multiplican los atributos que piden las asistencias.
- El plan compara si conviene cambiar antes el árbol (`plan.py`, `make_plan`, ajuste `early_tree`), pedido por el usuario, sobre todo por los atributos presentes y futuros: `helpful_state` adelanta fases y `useful_swaps` cambia el atributo de pasivas que se conservan, sin quitar nunca lo que haga falta en otro momento.
- El `.build` del plan (`plan.py`, `plan_build`) tiene que ser específico, pedido por el usuario: cada elemento dice su fase, su paso, cuándo y qué hacer; lo que no se puede dibujar va en la descripción.
- El `.build` del plan se adapta a la fase por la que va el personaje (`plan.py`, `progress.py`, `goal.py`, ajuste `plan_follow`), pedido por el usuario: `progress.focus` dice qué enseñar y `Plans.follow` reescribe el mismo archivo. Llámalo solo tras una pulsación del usuario o cuando guarda en Path of Building su build enlazada, nunca al volver a la ventana.
- En «Builds» (`buildsview.py`, `goal.py`, `grouped`) los planes guardados salen dentro de la fila de su build, nunca como otra build, pedido por el usuario. Un archivo sin dueño conocido no se esconde.
- `craft.py` propone la receta de materiales más fáciles de conseguir, porque el usuario la quiere como opción SSF y trade como alternativa; la más barata, solo si recibe precios.
- «Compare with plan» (`moment.py`, `verdict.py`) responde a si el objeto se puede llevar en algún momento del plan y si compensa, aunque sea por un tiempo: lo quiere así el usuario.
- El plan (`plan.py`, `upgrades.py`, `sources.py`, `runes.py`, `anoints.py`) deja lo más difícil para el final (únicos de tier 0 y 1, gemas de linaje, runas «Perfect», unciones de tier 0), propone mientras tanto varias opciones más fáciles y dice dónde se consigue cada cosa: lo quiere así el usuario.
- Lo que se marca del plan son claves de `progress.keys` (`progress.py`, `plan.py`, `planview.py`; cada pasiva, gema o runa por separado), para que valgan aunque el plan se reparta de otra forma: no cambies su formato sin convertir las guardadas.
- Los pasos del plan y sus partes se pueden posponer (`progress.py`, `goal.py`, `planview.py`, `planpanel.py`), pedido por el usuario: con ellos se pospone, sin guardarlo, todo lo que dependa de ellos o deje al personaje sin poder llevar su equipo ni sus gemas, incluidas las piezas provisionales (`Outfit.without`, en `attributes.py`, con `passing` y `gem_steps`, que prepara `plan.py`), y los pasos de atributos que solo servían para ellos (`_idle`, con `Outfit.margins_without`).
- Huecos de asistencia (`links.py`, `plan.py`), con los niveles que dio el usuario: tres por gema desde el 30; cuatro desde el 70 y cinco desde el 85, solo en las 3 que más daño hacen; el resto, al final.
- Las habilidades que da un objeto o la ascendencia (`granted.py`, `links.py`) abren los huecos de asistencia con su nivel, y los vacíos de una exportación de PoB (`pob.py`) se dan por no tenidos.
- PoB no exporta el DPS de las armas, y sus objetos vienen sin aplicar el catalizador: lo aplica `parse_pob_item`. `equip` (`equipment.py`, `pob.py`, `damage.py`) sustituye una pieza por el texto exacto del juego.
- Las pasivas que ofrecen varias opciones, como los tatuajes del cuarto acto, no dicen nada en `tree.tsv`: lo que dan sale de `Build.choices` y `assets/choices.tsv` (`pob.py`, `passives.py`, `equipment.py`). Para leer lo que da una pasiva del personaje, `Tree.text` con su opción, no `Node.stats`.
- La opción que necesita la build se deduce de sus habilidades (`granted.py`, `asked_options`), porque un `.build` no la dice: `plan.py` y `goalmodel.py` no enseñan la del personaje como si fuera la de la build.

- Filtro de objetos (`lootfilter.py`, `goal.py`, `window.py`, `buildsview.py`, ajustes `filter_level` y `filter_follow`), pedido por el usuario: parte del de NeverSink y conserva su idea y sus niveles. No se quita ni cambia ninguna de sus reglas; las de la build se añaden en verde. Lo que falta va delante de todo; lo demás, detrás de los avisos de objetos valiosos, para no rebajarlos. Las piezas del mismo tipo solo llevan el borde.
- Un nombre de base o una clase que el juego no conozca invalida el filtro entero (`lootfilter.py`): las runas, gemas y materiales se escriben como en el de NeverSink, y las bases salen de los datos del juego.

## Datos e imágenes

- `assets/filters/` son los siete filtros normales de NeverSink, sin tocar, con su licencia. Son la reserva: `filterupdate.py` descarga los nuevos a `data/filters/`, pedido por el usuario, sin temporizadores. Conviene sustituirlos con cada versión de la app.

- `build_craft.py` va después de `build_mods.py`; `build_sources.py` y `build_pictures.py`, después de `build_tree.py`. La tabla de jefes de `build_sources.py` se escribe a mano y se revisa con cada versión del juego.
- `build_look.py` dibuja `assets/look/*.png` y `build_icons.py`, `assets/icons/`: aspecto pintado y gastado, como lo quiere el usuario, nada de vectores limpios. `art.py` elige la familia por el nombre de la base y el acabado por su nivel, y el símbolo de una gema por sus etiquetas.
- `build_art.py` saca `assets/art/` y `assets/treemap.tsv` de la exportación oficial del árbol.
- `pictures.py` descarga las imágenes reales a `data/pictures/`, nunca al repositorio: equipo y gemas, de repoe-fork con el índice `assets/pictures.tsv` (`build_pictures.py`); divisas y materiales, de poe.ninja. Los dibujos propios son la reserva.
- Consumo (`release.py`, `overlay.py`, `window.py`, `planpanel.py`, `planview.py`, `goalview.py`, `buildsview.py`, `itemview.py`), pedido por el usuario: la app no debe quitarle recursos al juego. En reposo no gasta nada (sin temporizadores periódicos), lo que se deja de enseñar se libera con `release.py` (`release`, `swap`) y la ventana cerrada se oculta y se reutiliza sin ponerse al día.
- Animaciones de los paneles (`overlay.py`, `theme.py`, `assets/look/base.css`): no cambian la escala de nada que contenga texto; GTK redibuja todas las letras en cada fotograma y guarda cada tamaño.
- CSS de GTK (`build_look.py`, `art.py`, `window.py`, `overlay.py`): el centro de un `border-image` no se pinta (va en los `-fill.png`), un fondo `repeat` más alto que su caja se desborda (`repeat-x`) y la clase `floating` es de libadwaita.
