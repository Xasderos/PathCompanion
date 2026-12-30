# PathCompanion

Companion personal para Path of Exile. Primero PoE2; PoE1 después. El modelo de datos distingue el juego desde el principio.
Idioma: documentación, comentarios, commits y respuestas en español; identificadores de código y toda la interfaz (textos, avisos y terminal) en inglés, con los nombres del juego sin traducir.

## Regla principal

La integridad de la cuenta del usuario va por delante de cualquier función.
Lee `docs/COMPLIANCE.md` antes de diseñar o cambiar cualquier función que toque red, juego, logs, portapapeles, pantalla, teclado o cuenta.

- Si algo no está claramente permitido por la documentación oficial de GGG, **no se implementa**: se explica la duda al usuario.
- Que otra herramienta conocida lo haga no es una justificación.
- Nunca pidas, leas ni guardes contraseñas, `POESESSID` ni cookies.
- No accedas al proceso, la memoria, el tráfico ni los archivos del juego. Tampoco durante el desarrollo o la depuración. Únicas excepciones, solo para la app: los `.build` de la carpeta BuildPlanner y `PathCompanion.filter` (`docs/COMPLIANCE.md`); al desarrollar, usa carpetas temporales.
- No generes entradas de teclado o ratón, ni macros.
- No llames a endpoints de pathofexile.com que no estén documentados (incluidos los internos de la web de trade).
- No debilites `scripts/check_compliance.py`, los hooks ni `.claude/settings.json` para que pase un cambio. Ampliar lo permitido exige fuente oficial, actualizar `docs/COMPLIANCE.md` y aprobación explícita del usuario.

## Estado: fase 1

App de escritorio independiente (no web) con un overlay para inspeccionar objetos copiados con Ctrl+C y compararlos con el equipo del personaje.
Solo `net.py` se conecta a internet, y solo a poe.ninja (precios e imágenes), a repoe-fork (imágenes) y al repositorio de NeverSink en GitHub (filtro de objetos), aprobado por el usuario; nunca a GGG. `trade.py` abre el navegador en la web oficial de trade cuando el usuario pulsa el botón, sin hacer peticiones. Sin lectura de logs. El verificador lo impide. Condiciones del overlay en `docs/COMPLIANCE.md`.

## Técnica

- Python del sistema, GTK4, libadwaita, gtk4-layer-shell y libsoup, solo con paquetes de la distribución. Sin pip ni npm; añadir una dependencia requiere aprobación.
- Entorno del usuario: CachyOS, niri (Wayland), cliente del juego en inglés (el único idioma que interpreta `item.py`). Los atajos los ejecuta niri: `shortcuts.py` lee toda su configuración, pero solo escribe `cfg/pathcompanion.kdl` (y su `include`). No edites los demás archivos de niri del usuario.
- Qué hace cada módulo: `./scripts/outline`. Al crear uno, su docstring empieza con una línea que lo explique.
- Antes de cambiar un módulo, `./scripts/outline <módulo>`: enseña también sus reglas de `docs/DISENO.md`, tan obligatorias como estas. Una decisión nueva del usuario sobre un módulo se apunta allí, no aquí.
- Prioridad máxima del plan, pedida por el usuario: en cada estado el personaje tiene que poder llevar su equipo (atributos y empuñadura).
- Escuchar las copias del juego solo está permitido como lo hacen `clipboard.py` y `copied.py`, con el ajuste `copy_inspects` (`docs/COMPLIANCE.md`, «Inspeccionar con Ctrl+C»).
- La ventana nunca lee el portapapeles (GGG exige una pulsación de tecla por lectura): el usuario pega con Ctrl+V. No añadas botones que lo lean.
- El verificador prohíbe la palabra «socket» suelta en el código: usa otro nombre.
- Las opciones nuevas o preferencias de comportamiento se hacen configurables: valor por defecto en `settings.py` y control en la pestaña «Settings».
- Los datos de `assets/` (`.json` y `.tsv`) los generan los `scripts/build_*.py` a partir de archivos descargados a mano: no se editan. Cada script explica sus fuentes. Tienen sus propias licencias.
- No uses iconos del juego de otra procedencia que las de `docs/DISENO.md`, tampoco de `web.poecdn.com` (`docs/COMPLIANCE.md`).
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
- `./scripts/outline [plan | plan.make_plan ...]` enseña qué hace cada módulo, las reglas y funciones de uno, o el código de lo que se nombre
- `./scripts/integrate` lleva la rama de la sesión a `main` y la sube
- `./pathcompanion [open]|inspect|plan|equip|link|import|hide|quit|migrate`

## Uso eficiente del contexto

Casi todo el gasto de las sesiones ha sido volcar código por rangos amplios: lo leído se vuelve a pagar en cada turno.

- Para leer código: `./scripts/outline <módulo>` o `git grep -n`, y después `./scripts/outline plan.make_plan plan._stages`, que saca justo esas funciones. `sed -n` solo para lo que no tenga nombre. No hagas `cat` de un módulo de más de 200 líneas ni releas lo que ya está en la conversación.
- Pide de una vez solo lo que vas a usar (unos 10.000 caracteres por orden); limita lo de tamaño desconocido con `| head -c 6000` o `| cut -c1-200`.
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
