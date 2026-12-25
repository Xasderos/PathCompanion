# PathCompanion

Aplicación de escritorio para Path of Exile 2 (PoE1 más adelante). Muestra sobre el juego un análisis del objeto que copies: DPS, vida y resistencias totales, tiers, calidad de las tiradas y huecos libres.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Instalar

Para Linux con Wayland y un compositor compatible con layer-shell (probado en niri).

    sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo wl-clipboard
    ./scripts/setup

Añade un atajo en el bloque `binds` de niri. `repeat=false` es obligatorio: garantiza una lectura por pulsación.

    Mod+X repeat=false { spawn "/ruta/a/PathCompanion/pathcompanion" "inspect"; }
    Mod+Shift+X repeat=false { spawn "/ruta/a/PathCompanion/pathcompanion" "equip"; }

## Usar

1. Con el juego en inglés, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa Mod+X. El panel se oculta solo a los 15 segundos.

El porcentaje indica en qué punto de su rango cayó la tirada: 0% es el mínimo y 100% el máximo.

## Importar tu personaje

En Linux, Path of Building funciona de forma nativa con [rusty-path-of-building](https://github.com/meehl/rusty-path-of-building).

1. Abre `rusty-path-of-building poe2` y entra en Import/Export Build.
2. Pulsa «Authorize with Path of Exile», inicia sesión en la web oficial e importa las pasivas y el equipo.
3. Genera el código de exportación y cópialo.
4. Ejecuta `./pathcompanion import "NombreDelPersonaje"`.

Desde entonces, Mod+X compara cada objeto con lo que llevas. Importar de nuevo sustituye todo el equipo guardado.

Path of Building no exporta el DPS de las armas. Para compararlo, copia tu arma equipada en el juego con Ctrl+C y pulsa Mod+Shift+X. Haz lo mismo cuando cambies una pieza. Si hay dos huecos posibles, usa `./pathcompanion equip "Ring 2"`.

## Privacidad

La app lee el portapapeles una vez por cada orden tuya. Solo guarda, en `data/`, el personaje que importas y las piezas que marcas como equipadas. No se conecta a internet, no pide tus credenciales y no interactúa con el juego.

## Desarrollar

`./scripts/test` pasa el verificador de cumplimiento y los tests. Normas: [docs/COMPLIANCE.md](docs/COMPLIANCE.md).
