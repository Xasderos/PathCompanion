# PathCompanion

Companion personal para Path of Exile. Primero PoE2; PoE1 después. El modelo de datos distingue el juego desde el principio.
Idioma: documentación, comentarios, commits y respuestas en español; identificadores de código y toda la interfaz (textos, avisos y terminal) en inglés, con los nombres del juego sin traducir.

## Regla principal

La integridad de la cuenta del usuario va por delante de cualquier función.
Lee `docs/COMPLIANCE.md` antes de diseñar o cambiar cualquier función que toque red, juego, logs, portapapeles, pantalla, teclado o cuenta.

- Si algo no está claramente permitido por la documentación oficial de GGG, **no se implementa**: se explica la duda al usuario.
- Que otra herramienta conocida lo haga no es una justificación.
- Nunca pidas, leas ni guardes contraseñas, `POESESSID` ni cookies.
- No accedas al proceso, la memoria, el tráfico ni los archivos del juego. Tampoco durante el desarrollo o la depuración. Única excepción, solo para la app: los `.build` de la carpeta BuildPlanner (`docs/COMPLIANCE.md`); al desarrollar, usa carpetas temporales.
- No generes entradas de teclado o ratón, ni macros.
- No llames a endpoints de pathofexile.com que no estén documentados (incluidos los internos de la web de trade).
- No debilites `scripts/check_compliance.py`, los hooks ni `.claude/settings.json` para que pase un cambio. Ampliar lo permitido exige fuente oficial, actualizar `docs/COMPLIANCE.md` y aprobación explícita del usuario.

## Estado: fase 1

App de escritorio independiente (no web) con un overlay para inspeccionar objetos copiados con Ctrl+C y compararlos con el equipo del personaje.
Solo `net.py` se conecta a internet, y solo a poe.ninja (precios e imágenes) y a repoe-fork (imágenes), aprobado por el usuario; nunca a GGG. `trade.py` abre el navegador en la web oficial de trade cuando el usuario pulsa el botón, sin hacer peticiones. Sin lectura de logs. El verificador lo impide. Condiciones del overlay en `docs/COMPLIANCE.md`.

## Técnica

- Python del sistema, GTK4, libadwaita, gtk4-layer-shell y libsoup, solo con paquetes de la distribución. Sin pip ni npm; añadir una dependencia requiere aprobación.
- Entorno del usuario: CachyOS, niri (Wayland), cliente del juego en inglés (el único idioma que interpreta `item.py`). Los atajos los ejecuta niri: `shortcuts.py` lee toda su configuración, pero solo escribe `cfg/pathcompanion.kdl` (y su `include`). No edites los demás archivos de niri del usuario.
- Qué hace cada módulo: `./scripts/outline`. Al crear uno, su docstring empieza con una línea que lo explique.
- `goal.py`, `itemview.py` y `gemview.py` son comunes a la ventana y a los paneles: no dupliques su lógica. `goalmodel.py`, `plan.py`, `kept.py`, `upgrades.py`, `progress.py`, `sources.py`, `runes.py`, `anoints.py`, `links.py`, `granted.py`, `craft.py`, `verdict.py` y `moment.py` solo calculan, sin interfaz ni archivos.
- `craft.py` propone la receta de materiales más fáciles de conseguir, porque el usuario la quiere como opción SSF y trade como alternativa; la más barata, solo si recibe precios.
- La ventana nunca lee el portapapeles (GGG exige una pulsación de tecla por lectura): el usuario pega con Ctrl+V. No añadas botones que lo lean.
- Prioridad máxima del plan, pedida por el usuario: en cada estado el personaje tiene que poder llevar su equipo (atributos y empuñadura). También con las piezas por venir (`Outfit.coming`) y al inspeccionar o equipar un objeto. Todo cambio que proponga `plan.py` o `upgrades.py` se comprueba con `Outfit.harm`.
- «Compare with plan» responde a si el objeto se puede llevar en algún momento del plan y si compensa, aunque sea por un tiempo (`moment.py`): lo quiere así el usuario.
- El plan deja lo más difícil para el final (únicos de tier 0 y 1, gemas de linaje, runas «Perfect», unciones de tier 0), propone mientras tanto varias opciones más fáciles y dice dónde se consigue cada cosa: lo quiere así el usuario.
- Huecos de asistencia (`links.py`), con los niveles que dio el usuario: tres por gema desde el 30; cuatro desde el 70 y cinco desde el 85, solo en las 3 que más daño hacen; el resto, al final. Las habilidades que da un objeto o la ascendencia (`granted.py`) los abren con su nivel, y los vacíos de una exportación de PoB se dan por no tenidos. El verificador prohíbe la palabra «socket» suelta en el código: usa otro nombre.
- Lo que se marca del plan son claves de `progress.keys` (cada pasiva, gema o runa por separado), para que valgan aunque el plan se reparta de otra forma: no cambies su formato sin convertir las guardadas.
- PoB no exporta el DPS de las armas ni aplica catalizadores: `equip` sustituye una pieza por el texto exacto del juego.
- Las opciones nuevas o preferencias de comportamiento se hacen configurables: valor por defecto en `settings.py` y control en la pestaña «Settings».
- Los datos de `assets/` (`.json` y `.tsv`) los generan los `scripts/build_*.py` a partir de archivos descargados a mano: no se editan. Cada script explica sus fuentes y qué genera; `build_craft.py` va después de `build_mods.py`, y `build_sources.py`, después de `build_tree.py`; su tabla de jefes se escribe a mano y se revisa con cada versión del juego. Tienen sus propias licencias.
- Imágenes: `assets/look/*.png` son dibujos propios de `scripts/build_look.py`, y `assets/icons/`, de `scripts/build_icons.py` (aspecto pintado y gastado, como lo quiere el usuario: nada de vectores limpios; `art.py` elige la familia por el nombre de la base y el acabado por su nivel, y el símbolo de una gema por sus etiquetas); `assets/art/` y `assets/treemap.tsv`, de `scripts/build_art.py` con la exportación oficial del árbol. Las reales las descarga `pictures.py` a `data/pictures/`, nunca al repositorio: equipo y gemas, de repoe-fork con el índice `assets/pictures.tsv` (`scripts/build_pictures.py`, después de `build_tree.py`); divisas y materiales, de poe.ninja. Los dibujos propios son la reserva. No uses iconos del juego de otra procedencia, tampoco de `web.poecdn.com` (`docs/COMPLIANCE.md`).
- CSS de GTK: el centro de un `border-image` no se pinta (va en los `-fill.png`), un fondo `repeat` más alto que su caja se desborda (`repeat-x`) y la clase `floating` es de libadwaita.
- Base de datos: `data/pathcompanion.db` (fuera de git).
- Una migración ya aplicada no se edita: se crea otra. El migrador comprueba su hash.

## Pendiente

Detalle en `docs/PENDIENTE.md`: léelo antes de tocar los `.build`, `pobgoal.py`, `gems.py` o los pasos del plan.

- Esperan a que GGG los admita en el formato `.build`: tercer conjunto de armas, metagemas, joyas, y nivel y calidad de las gemas.
- No añadir sin que el usuario lo pida: daño y defensas en los pasos del plan.

## Documentación

`README.md` es la portada pública: funciones, instalación y primeros pasos. El detalle de cada función va en `docs/GUIA.md`. Todo material ajeno nuevo se añade a `THIRD-PARTY.md`; el código es GPL-3.0-or-later.

## Comandos

- `./scripts/setup` activa el hook de git, crea la base de datos y añade la app al menú
- `./scripts/test [test_plan | test_plan.PlanTest]` pasa el verificador y los tests, todos o los que se digan; solo detalla los fallos
- `./scripts/outline [módulo ...]` enseña qué hace cada módulo, o las clases y funciones de los que se digan, con sus líneas
- `./scripts/integrate` lleva la rama de la sesión a `main` y la sube
- `./pathcompanion [open]|inspect|plan|equip|link|import|hide|quit|migrate`

## Uso eficiente del contexto

Casi todo el gasto de las sesiones ha sido volcar archivos enteros: lo leído se vuelve a pagar en cada turno.

- Antes de leer código, `./scripts/outline <módulo>` o `git grep -n`; después, solo las líneas necesarias (`sed -n 120,180p`). No hagas `cat` de un módulo de más de 200 líneas ni releas lo que ya está en la conversación.
- No imprimas `assets/*.json` ni `assets/*.tsv`: tienen líneas enormes. Filtra con un script y limita la salida.
- De `docs/GUIA.md`, tras `grep -n '^#'`, lee solo la sección que toque. Con `docs/COMPLIANCE.md` manda la regla principal.
- Mientras editas, pasa los tests del módulo; el hook los pasa todos en cada commit.
- Capturas de la app: solo si el cambio es visual, recortadas a la zona y varias en una imagen.

## Sesiones simultáneas

Puede haber varias sesiones a la vez. La copia principal (rama `main`) es la app que usa el usuario: no se edita en ella ni se cambia de rama.

- Antes del primer cambio, si no estás ya en un worktree, crea uno con `EnterWorktree` (o `git worktree add --no-track -b <tema> .claude/worktrees/<tema> origin/main`). Trabaja y haz los commits solo ahí.
- Al terminar cada cambio coherente, `./scripts/integrate`: por turnos, une `main` a tu rama, pasa los tests, sube y actualiza la copia principal. Si hay conflicto, conserva la intención de ambos cambios, haz commit y repítelo; si no está claro, pregunta.
- No toques worktrees, ramas ni cambios sin guardar de otras sesiones. No uses `git stash`: es común a todos los worktrees.
- Migraciones: si al integrar coincide el número con otra, renumera la tuya (aún sin publicar) y borra la base de datos de tu worktree.
- Archivos generados de `assets/`: ante un conflicto, no los mezcles a mano; ejecuta de nuevo su script.
- Cada worktree tiene su base de datos (vacía) y su propia instancia de la app, y no puede cambiar los atajos de niri ni ejecutar `./scripts/setup`.
- Al acabar la sesión, con todo integrado, borra tu worktree y tu rama (`git branch -d`, nunca `-D`).

## Git

El usuario ha pedido commits automáticos: al terminar cada cambio coherente y con `./scripts/test` en verde, haz commit sin preguntar, con mensaje en español.
También ha pedido push automático (2026-12-26): después de cada cambio, `./scripts/integrate`. El repositorio es **público**: antes del commit, comprueba que no incluye datos personales, nombres de sus personajes, claves ni capturas sin su permiso, y que el material ajeno nuevo está en `THIRD-PARTY.md`.
Si el push se rechaza, repite `./scripts/integrate`; si persiste, no lo fuerces: mira qué ha cambiado en GitHub y explícaselo. Nunca uses `--no-verify` ni `--force`, ni reescribas el historial, sin que lo pida.
