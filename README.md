# PathCompanion

Aplicación de escritorio para jugar a Path of Exile 2 en Linux. Copia un objeto en el juego y verás encima un panel con su análisis, comparado con lo que llevas. También prepara un plan por fases para acercar tu personaje a una build.

La interfaz está en inglés, como el cliente del juego que necesita. PoE1 llegará más adelante.

> This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Funciones

- **Análisis de objetos sobre el juego:** DPS, vida y resistencias totales, tier y rango de cada modificador, lo difícil que es conseguirlo y los huecos libres.
- **Tu personaje de un vistazo:** inventario, resistencias, árbol de pasivas y gemas, importados desde Path of Building. Al inspeccionar un objeto, compáralo con tu plan o con lo que llevas.
- **Precios:** los de las divisas y similares, de poe.ninja. Para el equipo, abre la web oficial de trade en tu navegador con la búsqueda preparada.
- **Builds:** crea y organiza los archivos `.build` del planificador de PoE2, también a partir de un código o archivo de Path of Building.
- **Filtro de objetos:** el de NeverSink, en cualquiera de sus niveles, con lo que tu build necesita destacado.
- **Editor visual de builds:** cambia el equipo sobre un inventario, las pasivas sobre el árbol y las gemas con sus asistencias, y mira cuánto costaría fabricar cada pieza.
- **Plan hacia una build:** qué cambiar y en qué orden (resistencias, habilidades, ascendencia, pasivas y equipo), procurando que siempre puedas llevar tus piezas. Dice qué hacer ahora, deja posponer pasos y comprueba lo que marcas cuando actualizas el personaje.
- **Recetas de fabricación** para las piezas raras del plan, pensadas para SSF.
- **Guía de fabricación paso a paso:** copia un objeto y te dice qué usar para convertirlo en una pieza de tu build. Vuelve a copiarlo tras cada paso y decide contigo cómo seguir y cuándo parar, según tu presupuesto.
- **¿Merece la pena llevarlo?** Indica si un objeto te conviene en algún momento del plan, aunque sea de forma temporal, desde cuándo y hasta cuándo, y estima cómo cambia el daño de cada habilidad. Si encaja, guárdalo y el plan te dirá cuándo ponértelo.

La [guía completa](docs/GUIA.md) explica cada una, con sus límites.

## Instalación

### Requisitos

- Linux con Wayland y un compositor compatible con layer-shell. Solo se ha probado en CachyOS con [niri](https://github.com/YaLTeR/niri).
- Path of Exile 2 con el cliente en **inglés**.
- Opcional: [rusty-path-of-building](https://github.com/meehl/rusty-path-of-building), para importar tu personaje.

### Pasos

1. Instala las dependencias. En Arch, CachyOS y derivadas:

       sudo pacman -S --needed git python gtk4 libadwaita gtk4-layer-shell python-gobject python-cairo wl-clipboard libsoup3

   En otras distribuciones, busca los paquetes equivalentes. No hace falta pip.

2. Descarga la app y prepárala:

       git clone https://github.com/Xasderos/PathCompanion.git
       cd PathCompanion
       ./scripts/setup

   `setup` crea la base de datos local y añade PathCompanion al menú de aplicaciones. La app se ejecuta desde esa carpeta: si la mueves, repite `./scripts/setup`.

3. Abre PathCompanion desde el menú o con `./pathcompanion`.

### Atajos de teclado

**En niri**, asígnalos en la pestaña «Shortcuts». La app avisa si una combinación ya está ocupada. Los guarda en `cfg/pathcompanion.kdl`, dentro de tu configuración de niri; la primera vez añade una línea `include` a `config.kdl` y deja una copia en `config.kdl.antes-de-pathcompanion`.

**En otros compositores**, crea atajos que ejecuten estas órdenes con la ruta completa:

| Acción | Orden |
|---|---|
| Inspeccionar el objeto copiado | `pathcompanion inspect` |
| Guardarlo como equipado | `pathcompanion equip` |
| Mostrar u ocultar el plan | `pathcompanion plan` |
| Ocultar los paneles | `pathcompanion hide` |

Si los defines a mano, desactiva la repetición al mantener la tecla (`repeat=false` en niri). Así hay una sola lectura del portapapeles por pulsación, como exige GGG.

### Actualizar

Cierra la app con «Quit» y ejecuta en su carpeta:

    git pull
    ./scripts/setup

### Desinstalar

1. Cierra la app con «Quit».
2. En niri, borra `cfg/pathcompanion.kdl` y la línea `include` que lo menciona en `config.kdl`.
3. Borra el acceso del menú y el icono:

       rm ~/.local/share/applications/io.github.pathcompanion.desktop
       rm ~/.local/share/icons/hicolor/scalable/apps/io.github.pathcompanion.svg
       rm -f ~/.config/autostart/io.github.pathcompanion.desktop

4. Si creaste el filtro de objetos, bórralo antes en «Builds» o elimina `PathCompanion.filter` de la carpeta de filtros del juego.
5. Borra la carpeta de PathCompanion. Dentro está `data/`, con tu personaje y tus ajustes.

## Primeros pasos

### 1. Inspecciona un objeto

1. En el juego, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa tu atajo de «Inspect item». En niri puedes ahorrártelo con «Inspect with Ctrl+C alone», en «Settings».

El panel se oculta solo a los 15 segundos, o al repetir el atajo. También puedes pegar el objeto con Ctrl+V en la pestaña «Inspect».

### 2. Añade tu personaje

1. En Path of Building (`rusty-path-of-building poe2`), abre Import/Export Build, autoriza la conexión e importa las pasivas y el equipo.
2. Guarda la build.
3. En PathCompanion, pulsa «Link saved build» y elígela.

Desde ese momento, puedes comparar cada objeto con lo que llevas: pulsa «Compare with equipped». Cuando cambies de equipo, pulsa «Update in Path of Building» para abrirlo, y vuelve a importar y guardar allí: el personaje y el plan se actualizan solos.

### 3. Sigue una build

1. En la pestaña «Builds», pulsa «Add file» para añadir un archivo `.build`, o «Import from PoB» para crearlo desde un código o archivo de Path of Building. En ese caso se marca como objetivo y se abre su plan.
2. Pulsa su estrella para marcarla como objetivo.
3. Si quieres adaptarla, pulsa «Customise» y cambia su equipo, pasivas o gemas.
4. Pulsa «Plan» para ver los pasos, o usa el atajo «Show or hide the plan» para tenerlos sobre el juego.

## Si algo no funciona

- **El panel no reconoce el objeto:** comprueba que el juego está en inglés y vuelve a copiarlo.
- **No aparece el panel:** comprueba que tu compositor admite layer-shell y prueba `./pathcompanion inspect` en una terminal después de copiar un objeto.
- **No se compara el DPS del arma:** Path of Building no lo exporta. Copia tu arma equipada y pulsa el atajo de «Save as equipped».
- **La búsqueda de trade no se abre bien:** GGG no documenta el formato de esos enlaces y puede haberlo cambiado. Abre una incidencia.

## Privacidad y normas del juego

El overlay lee el portapapeles una vez por cada pulsación del atajo. Si activas «Inspect with Ctrl+C alone», desactivado de entrada, el compositor avisa a la app de cada copia y esta la lee una vez, solo con el juego en primer plano; lo que copias en otros programas no se lee. La ventana no lo lee: pegas tú con Ctrl+V. Solo guarda, en `data/`, el personaje que importas (nivel, equipo, pasivas y gemas), la build objetivo y los pasos del plan, hechos y pendientes, las piezas que marcas como equipadas, tus ajustes y la última lista de precios y las imágenes de repoe-fork y poe.ninja. De Path of Building solo lee el archivo de la build enlazada y los que elijas para importar, nunca su sesión. De las carpetas del juego solo lee y modifica los `.build` de `BuildPlanner`; para encontrarla, lee la lista de bibliotecas de Steam. Si creas el filtro de objetos, escribe también `PathCompanion.filter` junto a esa carpeta y mira si allí hay filtros de NeverSink más recientes. Solo se conecta a poe.ninja, para los precios y las imágenes, y a repoe-fork (GitHub Pages), para las imágenes del equipo y las gemas; no les envía el objeto. Si creas el filtro, también descarga de GitHub la última versión del de NeverSink. «Search on trade» abre tu navegador, y la búsqueda va en la dirección. No pide tus credenciales del juego ni interactúa con él.

La app está diseñada para respetar las normas de GGG, pero no hay garantía: GGG decide. Los criterios, las fuentes y las dudas conocidas están en [docs/COMPLIANCE.md](docs/COMPLIANCE.md).

## Desarrollar

`./scripts/test` pasa el verificador de cumplimiento y los tests; `./scripts/outline` enseña un índice del código, las reglas de cada módulo ([docs/DISENO.md](docs/DISENO.md)) o una función por su nombre. Lee antes [docs/COMPLIANCE.md](docs/COMPLIANCE.md): no se aceptan cambios que lean la memoria, el tráfico o los archivos del juego, ni que automaticen acciones.

`main` no admite commits directos: trabaja en una rama. Para llevar varios cambios a la vez, usa un worktree de git por cada uno; tiene su propia base de datos y no interfiere con la app que tienes abierta. Con permiso de escritura en el repositorio, `./scripts/integrate` une tu rama con `main`, pasa los tests y la sube; si no, envía un pull request.

Para actualizar tiers, pesos y filtros tras un parche, sigue las instrucciones de `scripts/build_mods.py` y, después, las de `scripts/build_craft.py`. Para el árbol y las gemas, las de `scripts/build_tree.py` y `scripts/build_gemtext.py`; para el arte del árbol, las de `scripts/build_art.py`.

Las texturas propias las dibuja `scripts/build_look.py`, y los iconos, `scripts/build_icons.py`. Estos dos y `build_art.py` necesitan Pillow; los dos primeros, también numpy, y `build_icons.py`, `rsvg-convert` e ImageMagick. La app no los usa.

## Licencia

El código y los gráficos propios son software libre bajo la [GPL, versión 3](LICENSE) o cualquier versión posterior, sin ninguna garantía.

**La GPL no cubre los datos ni el arte de terceros de `assets/`.** El material del juego pertenece a Grinding Gear Games, y los pesos de los modificadores tienen una licencia que prohíbe el uso comercial. Orígenes, licencias y cómo pedir una retirada: [THIRD-PARTY.md](THIRD-PARTY.md).
