# PathCompanion

Companion personal para Path of Exile. Primero PoE2; PoE1 después. El modelo de datos distingue el juego desde el principio.
Idioma: documentación y respuestas en español; identificadores de código en inglés.

## Regla principal

La integridad de la cuenta del usuario va por delante de cualquier función.
Lee `docs/COMPLIANCE.md` antes de diseñar o cambiar cualquier función que toque red, juego, logs, portapapeles, pantalla, teclado o cuenta.

- Si algo no está claramente permitido por la documentación oficial de GGG, **no se implementa**: se explica la duda al usuario.
- Que otra herramienta conocida lo haga no es una justificación.
- Nunca pidas, leas ni guardes contraseñas, `POESESSID` ni cookies.
- No accedas al proceso, la memoria, el tráfico ni los archivos del juego. Tampoco durante el desarrollo o la depuración.
- No generes entradas de teclado o ratón, ni macros.
- No llames a endpoints de pathofexile.com que no estén documentados (incluidos los internos de la web de trade).
- No debilites `scripts/check_compliance.py`, los hooks ni `.claude/settings.json` para que pase un cambio. Ampliar lo permitido exige fuente oficial, actualizar `docs/COMPLIANCE.md` y aprobación explícita del usuario.

## Estado: fase 1

App de escritorio independiente (no web) con un overlay para inspeccionar objetos copiados con Ctrl+C y compararlos con el equipo del personaje.
Solo `net.py` se conecta a internet, y solo a poe.ninja y StashSage (aprobado por el usuario); nunca a GGG. Sin lectura de logs. El verificador lo impide. Condiciones del overlay en `docs/COMPLIANCE.md`.

## Técnica

- Python del sistema, GTK4, libadwaita, gtk4-layer-shell, libsoup y libsecret, solo con paquetes de la distribución. Sin pip ni npm; añadir una dependencia requiere aprobación.
- Entorno del usuario: CachyOS, niri (Wayland), cliente del juego en inglés (el único idioma que interpreta `item.py`). Los atajos los ejecuta niri: `shortcuts.py` lee toda su configuración, pero solo escribe `cfg/pathcompanion.kdl` (y su `include`). No edites los demás archivos de niri del usuario.
- `item.py` interpreta el texto del juego, `pob.py` los códigos de Path of Building, `equipment.py` guarda y compara el equipo, `sync.py` relee la build enlazada cuando cambia, `clipboard.py` hace la lectura única `overlay.py` contiene la aplicación residente y el panel, `window.py` la ventana principal, `search.py` busca objetos parecidos según los modificadores marcados, `price.py` ordena modificadores y prepara filtros, `market.py` consulta precios a través de `net.py`, `keyring.py` guarda la clave de StashSage, `settings.py` guarda los ajustes, `theme.py` aplica los colores del sistema y `tray.py` pone el icono en la barra.
- La ventana nunca lee el portapapeles (GGG exige una pulsación de tecla por lectura): el usuario pega con Ctrl+V. No añadas botones que lo lean.
- PoB no exporta el DPS de las armas ni aplica catalizadores: `equip` sustituye una pieza por el texto exacto del juego.
- Las opciones nuevas o preferencias de comportamiento se hacen configurables: valor por defecto en `settings.py` y control en la pestaña «Ajustes».
- Base de datos: `data/pathcompanion.db` (fuera de git).
- Una migración ya aplicada no se edita: se crea otra. El migrador comprueba su hash.

## Comandos

- `./scripts/setup` activa el hook de git, crea la base de datos y añade la app al menú
- `./scripts/test` pasa el verificador y los tests
- `./pathcompanion [open]|inspect|equip|link|import|hide|quit|migrate`

## Git

El usuario ha pedido commits automáticos: al terminar cada cambio coherente y con `./scripts/test` en verde, haz commit sin preguntar, con mensaje en español.
Nunca uses `--no-verify` ni hagas push sin que lo pida.
