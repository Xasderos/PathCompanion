# PathCompanion

Aplicación de escritorio para Path of Exile 2 (PoE1 más adelante). Muestra sobre el juego un análisis del objeto que copies: DPS, vida y resistencias totales, tiers, calidad de las tiradas y huecos libres.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Instalar

Para Linux con Wayland y un compositor compatible con layer-shell (probado en niri).

    sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo wl-clipboard
    ./scripts/setup

Añade un atajo en el bloque `binds` de niri. `repeat=false` es obligatorio: garantiza una lectura por pulsación.

    Mod+X repeat=false { spawn "/ruta/a/PathCompanion/pathcompanion" "inspect"; }

## Usar

1. Con el juego en inglés, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa Mod+X. El panel se oculta solo a los 15 segundos.

El porcentaje indica en qué punto de su rango cayó la tirada: 0% es el mínimo y 100% el máximo.

La app lee el portapapeles una vez por cada pulsación de Mod+X, solo para mostrar el panel. No lo guarda ni lo envía, no se conecta a internet y no interactúa con el juego.

## Desarrollar

`./scripts/test` pasa el verificador de cumplimiento y los tests. Normas: [docs/COMPLIANCE.md](docs/COMPLIANCE.md).
