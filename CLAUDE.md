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
Solo `net.py` se conecta a internet, y solo a poe.ninja, precios e imágenes (aprobado por el usuario); nunca a GGG. `trade.py` abre el navegador en la web oficial de trade cuando el usuario pulsa el botón, sin hacer peticiones. Sin lectura de logs. El verificador lo impide. Condiciones del overlay en `docs/COMPLIANCE.md`.

## Técnica

- Python del sistema, GTK4, libadwaita, gtk4-layer-shell y libsoup, solo con paquetes de la distribución. Sin pip ni npm; añadir una dependencia requiere aprobación.
- Entorno del usuario: CachyOS, niri (Wayland), cliente del juego en inglés (el único idioma que interpreta `item.py`). Los atajos los ejecuta niri: `shortcuts.py` lee toda su configuración, pero solo escribe `cfg/pathcompanion.kdl` (y su `include`). No edites los demás archivos de niri del usuario.
- `item.py` interpreta el texto del juego, `pob.py` los códigos de Path of Building, `equipment.py` guarda y compara el equipo, `sync.py` relee la build enlazada cuando cambia, `clipboard.py` hace la lectura única `overlay.py` contiene la aplicación residente y el panel, `window.py` la ventana principal, `itemview.py` la vista de un objeto común a los dos, `rangebar.py` la barra que muestra y ajusta el rango de un modificador, `affixes.py` los tiers y la rareza de los modificadores, `trade.py` los filtros y el enlace de trade, `market.py` consulta poe.ninja a través de `net.py`, `builds.py` gestiona los archivos `.build` y `buildsview.py` su pestaña y su editor, `pobgoal.py` convierte una build de Path of Building en un `.build` e `importview.py` es su ventana, `passives.py` los datos del árbol y las gemas y la ruta entre dos árboles, `attributes.py` los atributos que tiene y exige el personaje, `upgrades.py` las resistencias y las piezas intermedias, `plan.py` las fases para acercar el personaje a una build y `planview.py` su ventana, `goal.py` el plan hacia la build objetivo y el precio de sus recetas, que comparten la ventana y los paneles, `planpanel.py` el panel del plan sobre el juego, `craft.py` la receta para fabricar una pieza rara del plan (la de materiales más fáciles de conseguir, porque el usuario la quiere como opción SSF y trade como alternativa; la más barata solo si recibe precios), `verdict.py` si un objeto mejora ese plan, `damage.py` la estimación del daño por habilidad y de la vida, `settings.py` guarda los ajustes, `goalmodel.py` los cambios sobre la build objetivo (piezas, afijos, árbol y gemas) sin interfaz, `goalview.py` su editor visual, `gems.py` la compatibilidad de las gemas de asistencia y las metagemas, `treeview.py` el árbol dibujado, `inventory.py` el equipo como en el juego, `characterview.py` la pestaña del personaje, `art.py` los iconos y retratos, `pictures.py` las imágenes reales de poe.ninja, `gemtext.py` lo que hace cada gema, `gemview.py` esa descripción al pasar el ratón, `theme.py` el aspecto (colores propios o del sistema, con el CSS de `assets/look/`) y `tray.py` pone el icono en la barra.
- La ventana nunca lee el portapapeles (GGG exige una pulsación de tecla por lectura): el usuario pega con Ctrl+V. No añadas botones que lo lean.
- Prioridad máxima del plan, pedida por el usuario: en cada estado el personaje tiene que poder llevar su equipo (atributos y empuñadura). Todo cambio que proponga `plan.py` o `upgrades.py` se comprueba con `Outfit`.
- PoB no exporta el DPS de las armas ni aplica catalizadores: `equip` sustituye una pieza por el texto exacto del juego.
- Las opciones nuevas o preferencias de comportamiento se hacen configurables: valor por defecto en `settings.py` y control en la pestaña «Settings».
- `assets/mods.json` se genera con `scripts/build_mods.py` a partir de archivos descargados a mano; no se edita. Tiene su propia licencia. `assets/craft.json` sale después, con `scripts/build_craft.py`. Lo mismo `assets/tree.tsv`, `assets/gems.tsv`, `assets/supports.tsv`, `assets/gear.tsv`, `assets/runes.tsv` y `assets/damage.tsv`, con `scripts/build_tree.py`, y `assets/gemtext.tsv`, con `scripts/build_gemtext.py`.
- Imágenes: `assets/look/*.png` y `assets/icons/` son dibujos propios de `scripts/build_look.py`; `assets/art/` y `assets/treemap.tsv`, de `scripts/build_art.py` con la exportación oficial del árbol. Las de divisas, materiales y gemas de linaje las descarga `pictures.py` de poe.ninja a `data/pictures/`, nunca al repositorio. No uses iconos del juego de otra procedencia, tampoco de `web.poecdn.com` (`docs/COMPLIANCE.md`).
- CSS de GTK: el centro de un `border-image` no se pinta (va en los `-fill.png`), un fondo `repeat` más alto que su caja se desborda (`repeat-x`) y la clase `floating` es de libadwaita.
- Base de datos: `data/pathcompanion.db` (fuera de git).
- Una migración ya aplicada no se edita: se crea otra. El migrador comprueba su hash.

## Pendiente

- Tercer conjunto de armas en el `.build` del plan, y metagemas como tales: esperar a que GGG los admita en el formato. Mientras, `gems.py` guarda las metagemas como texto en la descripción y el plan las lee de ahí.
- Límites al importar de Path of Building (`pobgoal.py`), que el usuario quiere resolver cuando haya soporte. Al tocar los `.build`, o si GGG publica otra versión del formato, vuelve a leer su documentación oficial y compara:
  - Dependen de GGG: joyas (hoy, líneas «Jewel: …» en la descripción, sin su hueco del árbol), metagemas (`read_metas` las recupera de la descripción) y nivel y calidad de las gemas (no hay campo; Path of Building los exporta como texto). Al admitirse, cambia también `plan.py`, el editor y los límites de `docs/GUIA.md`, y sigue leyendo las builds ya guardadas con el apaño.
  - No dependen de GGG, solo faltan por hacer: unir las etapas de una guía en un archivo (el formato ya tiene `level_interval`) y traer las notas. No añadirlo sin que lo pida.
- Daño y defensas en los pasos del plan (salvo las resistencias elementales, que sí pidió; al valorar un objeto, también pidió comparar por habilidad): el usuario lo retomará más adelante. No añadirlo sin que lo pida.

## Documentación

`README.md` es la portada pública: funciones, instalación y primeros pasos. El detalle de cada función va en `docs/GUIA.md`. Todo material ajeno nuevo se añade a `THIRD-PARTY.md`; el código es GPL-3.0-or-later.

## Comandos

- `./scripts/setup` activa el hook de git, crea la base de datos y añade la app al menú
- `./scripts/test` pasa el verificador y los tests
- `./scripts/integrate` lleva la rama de la sesión a `main` y la sube
- `./pathcompanion [open]|inspect|plan|equip|link|import|hide|quit|migrate`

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
