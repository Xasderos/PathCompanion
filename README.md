# PathCompanion

Aplicación de escritorio para Path of Exile 2 (PoE1 más adelante). Muestra sobre el juego un análisis del objeto que copies: DPS, vida y resistencias totales, tiers, calidad de las tiradas y huecos libres.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Instalar

Para Linux con Wayland y un compositor compatible con layer-shell (probado en niri).

    sudo pacman -S --needed gtk4 libadwaita gtk4-layer-shell python-gobject python-cairo wl-clipboard libsoup3 libsecret
    ./scripts/setup

`setup` añade PathCompanion al menú de aplicaciones. También puedes abrirlo con `./pathcompanion`.

Asigna los atajos en la pestaña «Atajos» (solo niri). La app avisa si una combinación ya está ocupada y la guarda en `cfg/pathcompanion.kdl`, dentro de tu configuración de niri. La primera vez añade una línea `include` a `config.kdl` y deja una copia en `config.kdl.antes-de-pathcompanion`.

Si defines un atajo a mano, incluye siempre `repeat=false`: garantiza una sola lectura del portapapeles por pulsación.

Los ejemplos de abajo usan Mod+X para inspeccionar y Mod+Shift+X para guardar como equipado.

## Usar

1. Con el juego en inglés, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa Mod+X. El panel se oculta solo a los 15 segundos, o antes con su botón de cerrar. Repetir Mod+X con el mismo objeto también lo cierra.

El panel acepta clics: marca en él los modificadores que quieras buscar. No se oculta con el ratón encima y, si haces clic en él, se queda hasta que lo cierres. Desde él también puedes guardar el objeto en tu equipo. Los clics fuera del panel van al juego.

El porcentaje indica en qué punto de su rango cayó la tirada: 0% es el mínimo y 100% el máximo.

Los colores siguen el tema del sistema, también si cambia con la app abierta. Eso, la posición del panel, su cierre y los valores de búsqueda se cambian en «Ajustes».

## Precios

El precio aparece en el propio panel al inspeccionar:

- **Únicos, divisas y similares:** de [poe.ninja](https://poe.ninja/poe2/economy), sin configurar nada. En los únicos es orientativo: no tiene en cuenta tus tiradas.
- **Objetos raros:** una estimación de [StashSage](https://rheinze08.github.io/StashSage/), más un precio calculado por la app según los modificadores que marques. Necesita una clave gratuita, que se aprueba a mano: entra en su Discord, escribe por privado al bot «StashSage Serve» `!apikey request` seguido de para qué la quieres, y pega la clave en «Ajustes». Se guarda en el llavero del sistema.

### Búsqueda por modificadores

La app compara los modificadores marcados con los de objetos cuyo precio conoce y muestra la mediana. Si hay menos de tres parecidos, baja el valor mínimo al 80% y al 60%, y después descarta modificadores: primero los que nadie tiene y luego los menos importantes, hasta la mitad de los marcados. El panel dice siempre qué ha relajado. Al marcar o desmarcar, el precio se recalcula al momento, sin más consultas.

Los objetos con precio salen de dos sitios:

- Los parecidos que devuelve StashSage para tu objeto. Son pocos y los elige por el objeto completo, así que desmarcar modificadores no trae otros nuevos.
- Los objetos raros y mágicos que tú inspecciones y cuyo texto incluya una nota de precio (`Note: ~b/o 5 divine`). Se guardan 14 días en tu equipo. Funciona sin clave, pero empieza vacío.

Son precios pedidos, no ventas. En «Ajustes» también eliges la liga o desactivas la conexión.

## Preparar una búsqueda en trade

Está en el propio panel al inspeccionar. Para copiar el texto de los filtros, pulsa «Abrir en la ventana»: conserva lo que hayas marcado. Los modificadores salen ordenados por tier y, a igual tier, por tirada; los implícitos, runas y encantamientos van al final. Marca los que quieras tener en cuenta y usa los filtros resultantes en la web oficial de trade.

La app no busca por ti en la web de trade: GGG no ofrece una API pública para ello y prohíbe usar la interna. El orden tampoco refleja la probabilidad real de cada modificador, que el juego no muestra.

## Importar tu personaje

En Linux, Path of Building funciona de forma nativa con [rusty-path-of-building](https://github.com/meehl/rusty-path-of-building).

1. Abre `rusty-path-of-building poe2` y entra en Import/Export Build.
2. Pulsa «Authorize with Path of Exile», inicia sesión en la web oficial e importa las pasivas y el equipo.
3. Guarda la build con el nombre de tu personaje.
4. En PathCompanion, pulsa «Enlazar build guardada» y elígela.

Desde entonces, cada objeto se compara con lo que llevas. Cuando cambies de equipo, vuelve a importar y guarda en Path of Building: la app recoge el cambio al volver a la ventana o en la siguiente consulta.

También puedes pegar un código de exportación con «Importar un código», sin sincronización.

Path of Building no exporta el DPS de las armas. Para compararlo, copia tu arma equipada en el juego con Ctrl+C y pulsa Mod+Shift+X, o pégala en «Inspeccionar» y guárdala en su hueco. Esa copia se conserva hasta que la pieza cambie en Path of Building.

Al cerrar la ventana, la app sigue en segundo plano para que el overlay responda al instante. Mientras está en marcha, su icono aparece en la bandeja de la barra (si admite StatusNotifierItem); púlsalo para abrir la ventana. Para cerrarla del todo, usa «Salir» en el menú o Ctrl+Q.

Las mismas acciones están disponibles en la terminal: `./pathcompanion ayuda`.

## Privacidad

El overlay lee el portapapeles una vez por cada pulsación del atajo. La ventana no lo lee: pegas tú con Ctrl+V. Solo guarda, en `data/`, el personaje que importas, las piezas que marcas como equipadas y los objetos con nota de precio que inspeccionas (se puede desactivar y borrar). De Path of Building solo lee el archivo de la build enlazada, nunca su sesión. Solo se conecta a poe.ninja y a StashSage para los precios; a StashSage le envía el texto del objeto raro que inspeccionas, y nunca tu personaje ni tu cuenta. No pide tus credenciales del juego ni interactúa con él.

## Desarrollar

`./scripts/test` pasa el verificador de cumplimiento y los tests. Normas: [docs/COMPLIANCE.md](docs/COMPLIANCE.md).
