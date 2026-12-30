# Cumplimiento de las normas de GGG

Revisado el 2026-12-25. Volver a leer las fuentes antes de cada fase nueva y antes de cada versión: GGG puede cambiarlas sin aviso.

Fuentes oficiales:

- [Developer Docs: políticas, macros, overlays, límites](https://www.pathofexile.com/developer/docs)
- [Autorización OAuth](https://www.pathofexile.com/developer/docs/authorization)
- [Referencia de la API](https://www.pathofexile.com/developer/docs/reference)
- [Exportaciones de datos](https://www.pathofexile.com/developer/docs/data)
- [Términos de uso](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy)

Esto es un resumen de trabajo, no asesoramiento legal ni una garantía: GGG decide. Si difiere de la fuente, manda la fuente.

## Prohibido siempre

| Qué | Motivo |
|---|---|
| Leer o escribir la memoria del juego, inyectar código, enganchar el proceso | ToU 7b y 7i. Las apps que interactúan con el juego conllevan cierre inmediato de la cuenta |
| Modificar, extraer o descompilar archivos del juego | ToU 7b, 7i y Developer Docs |
| Capturar o descifrar el tráfico, o conectarse a los servidores con otro cliente | ToU 7e, 7i |
| Bots y acciones automáticas (temporizadores, reacción a logs, lectura de pantalla) | ToU 7c y reglas de macros |
| Endpoints internos o no documentados, incluidos los de la web de trade | Developer Docs: «Available Resources», ToU 7i |
| Extraer datos (scraping) de pathofexile.com | ToU 7f |
| Pedir o guardar contraseña, `POESESSID` o cookies | ToU, cláusula de contraseñas (16) |
| Eludir límites de peticiones | ToU, cláusula de APIs (22) |
| Monetizar, o aparentar ser oficial | Developer Docs, ToU 6 |

## Permitido por GGG con condiciones, NO habilitado aquí

| Qué | Condiciones oficiales | Decisión del proyecto |
|---|---|---|
| Macros | Pulsación manual, función fija, una sola acción en el juego | No se harán |
| Leer la pantalla | Una lectura por pulsación manual, usuario informado | No se hará |
| Leer el portapapeles | Una lectura por pulsación manual, usuario informado | **Habilitado el 2026-12-25** para inspeccionar objetos a petición del usuario. Ver «Overlay» |
| Leer el log del juego | El usuario sabe qué se hace con los datos | Descartado por el usuario el 2026-12-30: aporta poco |
| API oficial | Ver abajo | Bloqueada hasta tener registro |

## Overlay: condiciones que debe mantener

- El usuario copia el objeto con el Ctrl+C del propio juego. La app **nunca** envía esa tecla ni ninguna otra.
- Un segundo atajo manual, definido en el compositor, provoca una única lectura, salvo con «Inspeccionar con Ctrl+C» (abajo). Se descarta la autorrepetición de la tecla mantenida. Repetir el atajo con el panel abierto lo cierra, por defecto sin leer nada; con la guía de fabricación abierta sí lee, una vez por pulsación, y lo cierra si el objeto no ha cambiado.
- Los atajos los gestiona niri. La app solo escribe su propio archivo de atajos, siempre con `repeat=false`, y no acepta los que taparían Ctrl+C o Ctrl+V. Para elegir uno, lee el teclado únicamente en su diálogo y con él enfocado.
- La ventana principal nunca lee el portapapeles: GGG lo limita a pulsaciones de tecla, así que no hay botones de lectura y el usuario pega con Ctrl+V.
- Sin temporizadores de lectura ni hooks globales de teclado, y sin vigilancia del portapapeles, salvo con «Inspeccionar con Ctrl+C» (abajo). El único temporizador oculta nuestro panel.
- `inspect` solo usa el texto para mostrar el panel y lo que el usuario pida desde él (verlo en la ventana o guardarlo como equipado), sin volver a leer el portapapeles. También consulta su precio (ver «Precios»). `equip` guarda en la base de datos local el objeto que el usuario marca como equipado (aprobado el 2026-12-25) y no envía nada. Lo que no es un objeto se descarta.
- El panel es una superficie independiente del compositor (layer-shell). No se engancha al juego, no lee la pantalla y no recibe el teclado.
- El panel de un objeto acepta clics para sus propios controles (pedido por el usuario el 2026-12-25). Solo afectan a esta aplicación y a sus datos locales: nunca se reenvían al juego ni provocan acciones en él. Los avisos dejan pasar los clics.
- Al abrir un panel con su atajo, una superficie propia y casi transparente (opacidad de 1/255) cubre la pantalla unos segundos (configurable) para que el ratón pueda llegar a él aunque el juego lo confine (problema comunicado por el usuario el 2026-12-26). Solo recibe el ratón, como el panel: no mueve el cursor, no genera ni reenvía entradas, no guarda nada y no toca el juego. El clic que la cierra se descarta. Se quita al entrar en el panel, al hacer clic o al pasar el tiempo.
- El panel del plan (pedido por el usuario el 2026-12-26) cumple lo mismo. Se muestra y se oculta con su propio atajo, no lee el portapapeles ni nada del juego, y los pasos solo los marca el usuario. Al mostrarlo, o al inspeccionar un objeto, se releen el `.build` objetivo y la build enlazada de PoB, siempre por esa pulsación.

### Inspeccionar con Ctrl+C

Aprobado por el usuario el 2026-12-27, **conociendo esta duda**. Los Developer Docs dicen: «Reading from the screen or clipboard may only be performed once per manual key press» (cita vista ese día en un buscador, no en la página: volver a comprobarla). Una lectura por cada Ctrl+C manual encaja con la frase, pero GGG no aclara si vale reaccionar al cambio del portapapeles en vez de a la tecla, que niri no puede compartir con el juego. Condiciones:

- Ajuste «Inspect with Ctrl+C alone», **desactivado por defecto**, que explica lo que hace y esta duda. Al desactivarlo termina la escucha.
- El compositor avisa de cada copia (`wl-paste --watch`): sin temporizadores ni consultas repetidas. Una copia, una lectura como máximo.
- En cada aviso, `copied.py`, un programa aparte, pregunta primero a niri qué ventana está activa. Si no es la del juego, termina **sin leer** el contenido. No consulta nada al juego ni a su proceso.
- `wl-paste` pide el contenido al programa de origen para ofrecérselo a `copied.py`; en las copias hechas fuera del juego se descarta sin que nadie lo lea. No se escuchan las imágenes.
- Lo que ya estaba copiado al empezar la escucha no se lee: no viene de una pulsación.
- Solo muestra u oculta nuestro panel. Lo que no es un objeto se descarta sin mostrarlo ni guardarlo. Nunca equipa ni provoca acciones en el juego.
- Si GGG aclara que no vale, se retira.

## Importar el personaje desde Path of Building

Aprobado por el usuario el 2026-12-25. PoB obtiene el personaje por la API oficial con su propio registro; el usuario exporta un código y nuestra app lo lee en local.

- La app no inicia sesión, no contacta con GGG ni con PoB, y no lee los tokens ni la configuración de PoB.
- **Prohibido usar el `client_id` de PoB** o de cualquier otra app: sería suplantarla ante GGG.
- El código se lee del portapapeles una vez por orden manual.
- Con `link`, la app relee el archivo local de esa build si ha cambiado, cuando el usuario consulta o equipa un objeto, o abre la ventana principal o vuelve a ella.
- **Seguir la build enlazada** (aprobado por el usuario el 2026-12-30): con el ajuste «Follow the linked build», activado por defecto, también la relee en cuanto el usuario la guarda en PoB. El sistema avisa del cambio, sin consultas repetidas. Solo se vigila ese archivo, que es de PoB y no del juego; ni su carpeta, ni `Settings.xml`, ni nada de GGG. Actualiza el personaje, el plan y, si el usuario lo guardó, el `.build` del plan. No provoca ninguna petición a GGG ni automatiza PoB: importar allí sigue siendo manual.
- «Update in Path of Building» (aprobado por el usuario el 2026-12-27) solo abre el programa, como desde el menú de aplicaciones, y solo al pulsar el botón. Ejecuta siempre `rusty-path-of-building poe2`, sin más argumentos: no le pide que importe, no maneja su ventana ni ejecuta o modifica su código. Lo que PoB haga al abrirse (por ejemplo, comprobar su sesión) es cosa suya, igual que si lo abre el usuario. Las normas de GGG no tratan de abrir otro programa; automatizar la importación sigue descartado.
- `Settings.xml` de PoB contiene su sesión y no se abre nunca.
- Se trata como contenido no fiable: tamaño limitado y sin entidades XML.
- La mochila y el alijo de PoE2 no están en la API oficial. No se buscarán por otras vías.

## Imágenes del juego

Los términos de uso no permiten copiar los materiales de GGG sin permiso, y no se ha encontrado ninguna norma que autorice los iconos del juego en herramientas de terceros. Revisado el 2026-12-26:

- **Marcos, texturas e iconos de reserva: dibujos propios**, hechos por `scripts/build_look.py` y `scripts/build_icons.py`. Se ven mientras no hay imagen real o si se desactivan.
- **Equipo, únicos y gemas: imágenes reales de [repoe-fork](https://repoe-fork.github.io/poe2/)**, pedidas por el usuario el 2026-12-27, con el compromiso de retirarlas si hay una reclamación. **Dudas**: no hay fuente oficial que lo permita, son arte de GGG que un tercero ha extraído del juego, y la licencia MIT de ese repositorio no aclara los derechos sobre ellas. Solo las de `https://repoe-fork.github.io/poe2/Art/` que indica `assets/pictures.tsv`, un índice de texto sin imágenes. No se contacta con GGG.
- **Divisas, materiales y gemas de linaje: imágenes reales de poe.ninja**, aprobadas por el usuario el 2026-12-26 **conociendo esta duda**: no hay permiso explícito de GGG para usarlas, y no hemos podido leer las condiciones de poe.ninja sobre sus imágenes (su web rechaza la consulta). Solo las de `https://assets.poe.ninja/poe2/items/` que indican sus listas de economía.
- Condiciones de ambas:
  - Nunca las de `web.poecdn.com`, que es de GGG.
  - Se guardan en `data/pictures/`, en el equipo del usuario. **Nunca van en el repositorio** ni se redistribuyen.
  - Cada una se descarga una sola vez, cuando se muestra, y de una en una. Tras un error se espera, como mínimo, lo que pida `Retry-After`.
  - Se desactivan en «Settings», y con las consultas desactivadas no se descarga nada.
  - Si GGG, repoe-fork, poe.ninja u otro titular lo reclama, se retiran, como el resto de las imágenes.
- **Árbol de pasivas** (iconos, marcos y retratos de clase): solo de la exportación oficial que enlazan los Developer Docs, [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export). No indica licencia; está en `assets/art/` para poder retirarla entera si GGG lo pide.

## Archivos .build del planificador

Aprobado por el usuario el 2026-12-25. La app añade, duplica, renombra, modifica y elimina archivos `.build` en la carpeta `BuildPlanner` del usuario. Con el filtro de objetos (abajo), es la única excepción a no tocar archivos relacionados con el juego.

Fuente oficial: sección «Build Planner» de los [Developer Docs](https://www.pathofexile.com/developer/docs/game#buildplanner). Revisada el 2026-12-25 con el texto que aportó el usuario:

- Son archivos «that can be created manually or by tools», y el planificador está «designed for players to import builds from third-party sources».
- «All *.build files should be added here», en `Documents/My Games/Path of Exile 2/BuildPlanner`. El juego detecta los cambios por sí solo.
- El formato es JSON, versión 1 (experimental): puede cambiar. No admite metagemas: la app las apunta como texto en `description`, nunca en `skills`.

Condiciones:

- Por defecto usa la carpeta que documenta GGG. Para encontrarla lee la lista de bibliotecas de Steam (`libraryfolders.vdf`), que no es del juego. El verificador solo admite esas dos rutas, y solo en `builds.py` (aprobado por el usuario el 2026-12-25).
- Si `BuildPlanner` no existe, la crea al abrir la ventana (pedido por el usuario), pero no las carpetas que la contienen. El usuario puede elegir otra en «Ajustes», siempre con ese nombre.
- Solo abre y modifica los `.build` que están directamente en ella; ni subcarpetas, ni enlaces simbólicos, ni otros archivos. Para guardar usa un temporal, `.pathcompanion.tmp`, en la misma carpeta.
- Cada cambio nace de una acción del usuario: una pulsación en la app o, solo para el `.build` del plan, guardar su build en PoB. La carpeta se relee al abrir la ventana o volver a ella; no se vigila en segundo plano.
- El `.build` del plan, si el usuario lo ha guardado, se reescribe con la fase por la que va (pedido por el usuario el 2026-12-27). Solo tras una pulsación suya en la app o en sus atajos, o al guardar él en PoB su build enlazada (aprobado el 2026-12-30), y solo si el archivo sigue exactamente como lo dejó la app.
- Eliminar mueve a la papelera. Un archivo que cambió fuera de la app no se sobrescribe.
- No provoca ninguna acción en el juego, no se conecta a la red y no abre los enlaces de las builds.
- La instalación del juego, su configuración y sus logs siguen prohibidos.

## Filtro de objetos

Pedido por el usuario el 2026-12-30: un filtro basado en el público de NeverSink, adaptado a la build objetivo.

Fuentes oficiales: GGG admite filtros hechos por los jugadores y documenta [su sintaxis](https://www.pathofexile.com/item-filter/about); el juego deja elegir los de su carpeta de documentos. El filtro solo cambia cómo se ven los objetos en el suelo.

**Dudas, comunicadas al usuario**: esas páginas se han visto en un buscador y la de la sintaxis es de PoE1. No se ha encontrado una frase de GGG sobre programas que escriban en esa carpeta, como la que hay para los `.build`. La ruta, `Documents/My Games/Path of Exile 2`, sale de la cabecera del filtro de NeverSink, publicado también en la web oficial.

Condiciones:

- Escribe un único archivo, `PathCompanion.filter`, en la carpeta que contiene `BuildPlanner`, con un temporal, `.pathcompanion.tmp`. No crea esa carpeta.
- Solo se crea si el usuario pulsa el botón. Después se pone al día con las mismas acciones que el `.build` del plan, y solo si sigue como lo dejó la app: la primera línea lleva su huella. Uno cambiado no se toca; sustituirlo o borrarlo exige pulsar el botón y lo mueve a la papelera.
- De los demás archivos de esa carpeta solo lee los de NeverSink, por su nombre exacto, por si son más recientes que los de la app. Nunca la configuración del juego ni los filtros en línea, ni sigue enlaces simbólicos.
- **Actualización automática** (pedida por el usuario el 2026-12-30, porque cada liga trae objetos nuevos): descarga el filtro de NeverSink de su [repositorio público](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) (MIT), en `raw.githubusercontent.com`. No contacta con GGG ni con FilterBlade.
  - Solo si el usuario ha creado el filtro, y solo el nivel elegido: como mucho una vez al día por nivel, al usar la app, sin temporizadores. Tras un error se espera una hora o lo que pida `Retry-After`.
  - No envía nada del usuario ni su contacto. Se desactiva en «Settings», y con las consultas a internet desactivadas tampoco se descarga.
  - Lo descargado se guarda en `data/filters/` y no es de fiar: se rechaza si es demasiado grande, está incompleto, no lleva la cabecera de NeverSink o carga otros archivos.
- No recarga el filtro en el juego: lo hace el usuario.
- Si GGG se pronuncia en contra, se retira.

## Precios: conexión a poe.ninja

El usuario aprobó el 2026-12-25 que la app se conecte a internet para consultar precios. La app **no contacta con GGG**: solo con [poe.ninja](https://poe.ninja/docs/api), que documenta una API para otras aplicaciones, con repoe-fork para las imágenes (ver «Imágenes del juego») y con GitHub para el filtro de NeverSink (ver «Filtro de objetos»). Las direcciones están en `net.py` y en el verificador.

- Solo para divisas y similares, para los materiales de las recetas (aprobado el 2026-12-26) y para la lista de ligas. Solo los endpoints de economía. Una descarga por lista y hora como máximo; se respeta `Retry-After`.
- No se envía el objeto. La app se identifica; el usuario puede añadir un contacto.
- Sin redirecciones ni reintentos en bucle. Cada consulta nace de un objeto que el usuario inspecciona, de desplegar una receta del plan (solo si se elige por precio, que viene desactivado), de buscar en trade sin liga elegida de abrir los ajustes o de mostrar algo con imagen (ver «Imágenes del juego»; la lista que dice cuál es sirve una semana). Se puede desactivar en «Ajustes».

## Enlace a la web de trade

Aprobado por el usuario el 2026-12-25, **conociendo las dudas de abajo**. Al pulsar «Search on trade» (en los pasos del plan, «Open in browser», tras ajustar la búsqueda), `trade.py` abre el navegador del usuario en la web oficial con la búsqueda puesta en la dirección.

Fuente oficial: [notas del parche 3.29.3b](https://www.pathofexile.com/forum/view-thread/4001117) (Kieren_GGG, 2026-09-04): las URL de búsqueda «encode the entire search» y «you can share URLs without actually performing the search».

Dudas aceptadas:

- La nota es de PoE1. No hemos encontrado una equivalente para PoE2.
- GGG no documenta el formato de la dirección (JSON con gzip y base64) ni los identificadores de los filtros. Los identificadores vienen de los datos publicados por Path of Building, que los obtiene de la web de trade. El filtro del DPS de un arma (`equipment_filters`, `dps`) no viene en esos datos y no se ha podido comprobar desde la app: si no valiera, se quita.

Condiciones:

- La app no hace ninguna petición a esa web ni lee sus resultados: el usuario los ve en su navegador.
- Una pulsación, una página. Nunca se abre sola ni en bucle, y no realiza ninguna acción en el juego.
- El verificador solo admite esa dirección, y solo en `trade.py`.
- La API interna de trade sigue prohibida, aunque la usen otras herramientas. Tampoco se llama a ella al actualizar los datos.
- Si GGG se pronuncia en contra, se retira.

## Datos de modificadores

`assets/mods.json` y `assets/craft.json` se generan a mano con `scripts/build_mods.py` y `scripts/build_craft.py`, y viajan con la app, que no descarga nada para usarlos. Las recetas para fabricar piezas y la guía paso a paso son solo texto: la app no aplica monedas ni actúa en el juego. La guía avanza cuando el usuario vuelve a copiar el objeto, con las mismas lecturas que inspeccionar, y conserva en memoria, sin guardarlo, el último objeto de cada pieza a medias. Procede de repoe-fork, PoE2DB y Path of Building; licencias en `assets/mods-LICENSE.md`. Nosotros no extraemos nada de los archivos del juego. GGG no publica estos datos ni los pesos.

### Publicación del material de terceros

El usuario decidió el 2026-12-26 publicar la app con todos sus datos y con el arte de la exportación oficial del árbol, **conociendo esta duda**: no hemos encontrado un permiso explícito de GGG para redistribuirlos. Condiciones:

- `THIRD-PARTY.md` indica el origen y la licencia de cada material, y que la GPL del código no lo cubre.
- Sin uso comercial: lo exigen la licencia de los pesos y las normas de GGG.
- Si un titular lo reclama, se retira, también del historial de git.

## API oficial: requisitos antes de escribir código que contacte con GGG

Al revisar los docs, GGG indicaba que **no puede procesar solicitudes nuevas de registro**. Además exige un `User-Agent` con esta forma:
`OAuth {clientId}/{version} (contact: {contacto})`.
Sin registro no hay `clientId`, y por eso la app no hace ninguna petición a GGG, tampoco a los endpoints públicos. Es una lectura prudente nuestra; se puede consultar a GGG.

Cuando haya registro:

1. Lista cerrada de URLs documentadas; sin seguir redirecciones.
2. OAuth Authorization Code + PKCE (S256) con cliente público, comprobando `state`. Nunca un secreto en el código.
3. Scopes mínimos. Tokens en el llavero del sistema, nunca en la base de datos, logs ni git.
4. Interpretar `X-Rate-Limit-*` y `Retry-After`. Una sola petición a la vez, límites persistentes entre reinicios.
5. Ante un 4xx, parar; no reintentar en bucle. Demasiadas peticiones inválidas restringen el acceso.
6. El contacto lo elige el usuario; no usar su correo personal sin permiso.

Disponible para PoE2 según los docs: perfil, personajes, ligas, filtros de objetos, histórico horario del Currency Exchange y castillos de endgame.
**Solo PoE1:** alijo de la cuenta y alijos públicos.
Los scopes `service:*` no están disponibles para clientes públicos (apps de escritorio).

El árbol de pasivas de PoE2 tiene exportación oficial: [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export).

## Lista para cada función nueva

- [ ] ¿Hay una fuente oficial que lo permita claramente? Enlace y fecha.
- [ ] ¿Funciona totalmente separada del juego?
- [ ] ¿Sin entradas automáticas ni lecturas en segundo plano no informadas?
- [ ] ¿Sin credenciales y con los mínimos datos personales?
- [ ] ¿Aprobada por el usuario si amplía lo permitido?

Un «no» o una duda significa que no se implementa.

## Aviso obligatorio si se publica

> This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
