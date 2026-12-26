# PathCompanion

Aplicación de escritorio para Path of Exile 2 (PoE1 más adelante). Muestra sobre el juego un análisis del objeto que copies: DPS, vida y resistencias totales, tiers, lo difícil que es conseguir cada modificador y huecos libres. También prepara su búsqueda en la web oficial de trade.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Instalar

Para Linux con Wayland y un compositor compatible con layer-shell (probado en niri).

    sudo pacman -S --needed gtk4 libadwaita gtk4-layer-shell python-gobject python-cairo wl-clipboard libsoup3
    ./scripts/setup

`setup` añade PathCompanion al menú de aplicaciones. También puedes abrirlo con `./pathcompanion`.

Asigna los atajos en la pestaña «Shortcuts» (solo niri). La app avisa si una combinación ya está ocupada y la guarda en `cfg/pathcompanion.kdl`, dentro de tu configuración de niri. La primera vez añade una línea `include` a `config.kdl` y deja una copia en `config.kdl.antes-de-pathcompanion`.

Si defines un atajo a mano, incluye siempre `repeat=false`: garantiza una sola lectura del portapapeles por pulsación.

Los ejemplos de abajo usan Mod+X para inspeccionar y Mod+Shift+X para guardar como equipado. El panel del plan tiene su propio atajo, «Show or hide the plan».

## Usar

1. Con el juego en inglés, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa Mod+X. El panel se oculta solo a los 15 segundos, o antes con su botón de cerrar. Repetir Mod+X con el mismo objeto también lo cierra.

De un vistazo, el panel muestra:

- **Tabla:** los datos del objeto y su diferencia con lo que llevas (▲ mejor, ▼ peor).
- **Puntos:** prefijos y sufijos ocupados (●) y libres (○).
- **Barra de cada modificador:** el triángulo es el valor de este objeto y las marcas de abajo, los tiers. Pon el ratón encima, o sobre el tier, para ver los detalles.

El panel acepta clics: pulsa un modificador para marcarlo y arrastra los extremos de su barra para elegir los valores que buscas (en la ventana también con las flechas, y con Mayús para el máximo). Los iconos de la cabecera lo abren en la ventana o lo cierran. No se oculta con el ratón encima y, si haces clic en él, se queda hasta que lo cierres. Desde él también puedes guardar el objeto en tu equipo. Los clics fuera del panel van al juego.

Los colores son propios, con un aire a Path of Exile. En «Settings» puedes usar los del sistema, y cambiar la posición del panel, su cierre y los valores de búsqueda.

## Tiers y calidad

Cada modificador muestra:

- **Tier**, por ejemplo «T3 of 9». T1 es siempre el mejor; el total es el de esa base.
- **Rango** de valores de su tier y en qué punto cayó la tirada: 0% es el mínimo y 100% el máximo.
- **Lo que cuesta conseguirlo**: «1 in 50» significa que uno de cada 50 prefijos (o sufijos) nuevos en esa base, con ese nivel de objeto, sale con ese tier o uno mejor.

Los modificadores se ordenan por esa dificultad. Difícil no siempre significa útil: depende de tu build.

GGG no publica los pesos. Son estimaciones de Krakenbul publicadas por [PoE2DB](https://poe2db.tw/us/weightings) y no existen para todas las bases: faltan, entre otras, en espadas, hachas, garras, mayales, joyas y algunos escudos. Ahí se ordena por tier. Los datos van incluidos en la app; origen y licencias en [assets/mods-LICENSE.md](assets/mods-LICENSE.md).

## Precios

- **Divisas y similares:** el precio de [poe.ninja](https://poe.ninja/poe2/economy) aparece en el panel.
- **Equipo, también el único:** «Search on trade» abre la web oficial en tu navegador con la búsqueda puesta, para que veas a cuánto se venden los parecidos.

### Buscar en trade

De entrada se marcan los cuatro mejores modificadores y cada uno se busca desde el mínimo de su tier. Marca o desmarca los que quieras, y pulsa el rango («from 80 · T3») para ver las barras y cambiar el mínimo o poner un máximo. Las marcas de la barra señalan dónde empieza cada tier.

Los objetos únicos se buscan por su nombre exacto. Solo se marcan los modificadores que varían entre copias, empezando por tus mejores tiradas, y se buscan desde tu valor: el mínimo del rango lo cumplen todas. Se cambia en «Settings».

Si salen pocos resultados, desmarca alguno o baja su mínimo. En «Settings» eliges la liga, cuántos se marcan, si se parte del valor del objeto y qué vendedores se incluyen.

La app no se conecta a la web de trade ni lee sus resultados. GGG no documenta el formato de estos enlaces, así que pueden dejar de funcionar si lo cambia.

## Importar tu personaje

En Linux, Path of Building funciona de forma nativa con [rusty-path-of-building](https://github.com/meehl/rusty-path-of-building).

1. Abre `rusty-path-of-building poe2` y entra en Import/Export Build.
2. Pulsa «Authorize with Path of Exile», inicia sesión en la web oficial e importa las pasivas y el equipo.
3. Guarda la build con el nombre de tu personaje.
4. En PathCompanion, pulsa «Link saved build» y elígela.

Desde entonces, cada objeto se compara con lo que llevas. Cuando cambies de equipo, vuelve a importar y guarda en Path of Building: la app recoge el cambio al volver a la ventana o en la siguiente consulta.

También puedes pegar un código de exportación con «Import a code», sin sincronización.

Path of Building no exporta el DPS de las armas. Para compararlo, copia tu arma equipada en el juego con Ctrl+C y pulsa Mod+Shift+X, o pégala en «Inspect» y guárdala en su hueco. Esa copia se conserva hasta que la pieza cambie en Path of Building.

Al cerrar la ventana, la app sigue en segundo plano para que el overlay responda al instante. Mientras está en marcha, su icono aparece en la bandeja de la barra (si admite StatusNotifierItem); púlsalo para abrir la ventana. Para cerrarla del todo, usa «Quit» en el menú o Ctrl+Q.

Las mismas acciones están disponibles en la terminal: `./pathcompanion help`.

## Builds del planificador

La pestaña «Builds» gestiona los archivos `.build` que lee el planificador de PoE2. Si el juego está instalado con Steam, la app encuentra sola la carpeta `BuildPlanner` (en `Documents/My Games/Path of Exile 2`, dentro del prefijo de Proton) y la crea si no existe. En «Settings» puedes usar otra.

- **Add file** copia a esa carpeta un `.build` descargado; **New** crea una build vacía.
- Los botones de cada build la duplican, la renombran (también el archivo) o la mueven a la papelera.
- Al pulsar una build puedes cambiar sus datos, pasivas, habilidades, gemas de asistencia y equipo: niveles, notas y elementos. El archivo solo cambia al pulsar «Save».

Las pasivas y gemas se identifican como en el archivo (por ejemplo, `Metadata/Items/Gems/SkillGemShroud`), y la app no comprueba que existan en el juego. El planificador del juego no admite metagemas. La app no convierte builds de Path of Building.

### Planificar el camino

«Plan», junto a cada build, compara con ella tu personaje activo y ordena por fases lo que falta:

La prioridad máxima es que **puedas llevar siempre tu equipo**. En cada fase el plan comprueba que cumples la fuerza, destreza e inteligencia de tus piezas y gemas y, si llevas dos armas a dos manos, que conservas la pasiva que lo permite. Para lograrlo:

- Conserva pasivas tuyas que la build no usa mientras tu equipo las necesite, aunque eso deje fuera otras de la build. Una nota indica cuáles.
- En las pasivas de atributo indica cuál elegir («Choose Strength: your gear needs it»), también en el `.build`.
- No propone runas, piezas intermedias ni cambios de resistencias que te impidan llevar el resto.
- Si aun así falta algo, el paso empieza por «First get +N Strength»: consíguelo antes de hacer el cambio.

Las fases son:

1. **Resistencias elementales**, si no llegan al objetivo: recompensas de misiones pendientes, runas y, si no basta, qué piezas cambiar y qué buscar en ellas.
2. **Habilidades y armas** que ya puedes usar, con las gemas de asistencia que faltan o sobran.
3. **Ascendencia**, si quedan puntos por asignar. Si hay que cambiarla, la fase explica los pasos: prueba, devolver los puntos, altar y asignarlos.
4. **Pasivas que puedes reasignar a tu nivel**: cuáles devolver y hasta dónde llegar con esos puntos. Cada fase deja un árbol válido.
5. **Resto del equipo**, de lo más fácil a lo más difícil, con los modificadores que pide la build, los que ya tiene tu pieza y las resistencias que perderías al cambiarla.
6. **Siguientes niveles**, con las pasivas, gemas y piezas de cada tramo.
7. **Objetivos a largo plazo**: las gemas de linaje («lineage»), que no se graban con gemas sin tallar. Mientras tanto se propone una normal de su misma familia.

Cuando la pieza de la build es única o exige más nivel, el plan añade antes una **pieza intermedia**: una rara con los modificadores parecidos que ya se pueden encontrar a tu nivel (el segundo mejor tier disponible) y una base adecuada. No aparece si la que llevas ya da algo similar. Los pasos de equipo tienen su botón «Search on trade».

Todo parte del nivel de tu personaje: lo que aún no puedes usar pasa a la fase del nivel que lo permite, y los puntos de ascendencia que te faltan, al nivel en que se suele superar cada prueba (22, 45, 65 y 75, orientativos). Si una fase devuelve pasivas, indica el oro aproximado al nivel que tendrás entonces.

El plan se rehace cuando vuelves a importar y guardar el personaje en Path of Building. Mientras tanto puedes marcar los pasos hechos.

«Save .build» crea una sola build con todas las fases, para seguirlas en el planificador del juego. El formato separa por nivel, así que las pasivas, gemas y piezas aparecen al llegar al suyo. Lo que se hace a tu nivel actual aparece todo a la vez, y cada elemento lleva la nota de su fase. Las pasivas que hay que devolver ahora no salen; la descripción resume cuántas son y su coste, y la lista está en la app. Si el plan cambia, vuelve a guardarlo: se crea otro archivo. 
En «Options», dentro del plan:

- **Quests done** (activado): cuenta con todos los puntos de pasivas que dan las misiones hasta cada nivel. Si te falta alguna, desactívalo e indica cuántos tienes; el plan no contará con más. Se guarda por personaje.
- **Passives per phase**, también en «Settings».

En «Settings» se cambian además el objetivo de resistencias (75%; 0 para no mirarlas), el nivel desde el que buscar gemas de linaje (65) y si se proponen piezas intermedias.

### Fabricar una pieza en vez de comprarla

Las piezas raras del plan llevan, además del botón de trade, «How to craft it»: la receta para fabricarla, también en el panel sobre el juego. Dice qué base y nivel de objeto buscar, qué esencia usar, con qué orbes y presagios («omens») completar cada lado, cómo corregir los fallos en la Reforging Bench y cuándo profanar. Si un modificador solo sale de una esencia Perfect, la profanación, un Bloodmark o una aleación, lo indica.

- **Pensada para conseguirlo jugando (SSF)**: entre las formas de fabricar la pieza elige la que gasta materiales más fáciles de encontrar, no la más barata. Compara qué esencia usar, orbes normales, Greater o Perfect, con o sin omens de exaltación y cuánto exigir al objeto mágico. No necesita conexión.
- «Effort» resume el esfuerzo (low, moderate, high o very high) y «Gather, on average» dice cuántos materiales hacen falta de media, con la rareza de cada uno. Supone empezar con otra base en cada fallo. Desde «high» recomienda mirar antes el botón de trade.
- **La escala de rareza es nuestra**, porque GGG no publica con qué frecuencia aparece cada material: common 1, uncommon 4, rare 15, very rare 60 y extremely rare 250. El esfuerzo es bajo hasta 100, moderado hasta 500 y alto hasta 2000. Está al principio de `craft.py`.
- La profanación cuenta como un solo intento. No se cuentan reforjar, los Bloodmarks ni las aleaciones; el resumen lo avisa.
- Con «Choose recipes by price» (desactivado) elige la más barata según poe.ninja y añade el coste medio. Cuenta 1 Exalted Orb por base, porque su precio no está allí.
- Los pesos son estimaciones de la comunidad. Si faltan para esa base, como en varias armas, la receta sale sin probabilidades ni esfuerzo.
- No aprovecha la pieza que ya llevas: siempre parte de una base nueva. No fabrica únicos, joyas, frascos ni «charms».
- La Reforging Bench y los Bloodmarks llegaron con la versión 1.0. Los datos son de la 1.0.1.

Se desactiva en «Settings» con «Explain how to craft gear».

### Ver el plan sobre el juego

En «Builds», pulsa la estrella de una build para marcarla como objetivo de tu personaje. Después asigna un atajo a «Show or hide the plan»: muestra u oculta un panel con los pasos, independiente del de los objetos. Los dos pueden estar a la vez.

El panel enseña una fase cada vez, empezando por la primera que tenga algo pendiente. Las flechas cambian de fase, la casilla marca un paso como hecho (también en la ventana) y la flecha de cada paso muestra sus detalles. No se oculta solo. Su posición se elige en «Settings».

### Saber si un objeto mejora el plan

Con una build marcada como objetivo, el panel que sale al inspeccionar un objeto dice si es una mejora para el plan. Sirve igual en la pestaña «Inspect». Tiene en cuenta, por orden:

1. **Si puedes llevarlo** ahora con el resto de tu equipo: nivel, atributos y manos libres. También avisa si dejarías de poder llevarlo todo al seguir el plan.
2. **Las resistencias elementales** que te faltan para el objetivo.
3. **El daño**: la media de lo que cambian las habilidades de la build.
4. **La vida y el escudo de energía.**
5. **Los modificadores que pide la build** en ese hueco, comparados con los de tu pieza.

El resultado es «Upgrade», «Not an upgrade», «Trade-off» (mejora una cosa y empeora otra; dice hacia dónde se inclina) o «About the same». En anillos y armas se valora cada hueco.

Debajo, «Estimated damage by skill» muestra cuánto cambia cada habilidad: primero las de la build, también las que aún no tienes, y después las demás. Con varios conjuntos de armas, cuenta el que más daño hace con ella; si cambias un arma, solo el suyo.

El daño y la vida son **estimaciones para comparar**, hechas con tu equipo, joyas y pasivas y las reglas de Path of Building. No cuentan gemas de asistencia, efectos condicionales («while on Low Life», «Recently»), precisión, penetración ni daño continuo, y no estiman esbirros ni ataques con escudo. Si el objeto tiene alguna línea de daño que no se cuenta, el panel lo avisa. Tampoco juzga armadura, evasión ni bloqueo. Para una cifra exacta, usa Path of Building.

Tampoco valora joyas, frascos ni «charms». Se desactiva en «Settings».

### Cómo se cuentan los puntos

Los puntos se cuentan por conjunto de armas, como en el juego: con cada uno valen las pasivas comunes y las suyas, y lo que gastas en un conjunto no resta a los otros. En cada conjunto se pueden especializar los puntos de misiones (hasta 24) y los que convierta tu ascendencia.

Límites:

- La clase no se puede cambiar: si la build es de otra, un aviso lo indica y el plan solo se acerca a su árbol, sin la ascendencia.
- El coste en oro sale de los datos de Path of Building y es aproximado: cuenta todas las pasivas al mismo precio, también las de cada conjunto de armas.
- Los pasos para cambiar de ascendencia, los actos de las recompensas de resistencia y que una runa se pueda sustituir proceden de guías de la comunidad, no de GGG.
- Las resistencias son aproximadas: suman equipo, joyas, pasivas y misiones con el primer conjunto de armas, y restan la penalización de la campaña según tu nivel. No cuentan auras ni efectos condicionales. Hasta el nivel 65 el objetivo es menor, con una escala propia de la app.
- La dificultad se mide por el nivel de objeto y el tier, no por el precio: un único de nivel bajo puede ser caro.
- Los requisitos de atributos siguen las reglas de Path of Building. No cuentan efectos condicionales ni joyas con radio. Lo que según ese cálculo ya no cumples al empezar no se exige, y el nivel que tendrán las gemas nuevas de la build tampoco se comprueba.
- El equipo se compara por el nombre de la pieza y los modificadores escritos en la build. El plan no calcula daño ni otras defensas, ni sabe qué piezas son mejores.
- El formato `.build` no incluye metagemas ni el tercer conjunto de armas; queda pendiente de que GGG lo amplíe. El plan sí cuenta el tercer conjunto si aparece en la build, pero «Save .build» lo omite. Los atributos de las pasivas genéricas solo aparecen si el autor los anotó.

Los datos del árbol son la exportación oficial de GGG, y los de gemas, runas, equipo y oro, de Path of Building. Van incluidos en la app: origen y licencias en [assets/tree-LICENSE.md](assets/tree-LICENSE.md).

## Privacidad

El overlay lee el portapapeles una vez por cada pulsación del atajo. La ventana no lo lee: pegas tú con Ctrl+V. Solo guarda, en `data/`, el personaje que importas (nivel, equipo, pasivas y gemas), la build objetivo y los pasos del plan que marcas, las piezas que marcas como equipadas, tus ajustes y la última lista de precios de poe.ninja. De Path of Building solo lee el archivo de la build enlazada, nunca su sesión. De las carpetas del juego solo lee y modifica los `.build` de `BuildPlanner`; para encontrarla, lee la lista de bibliotecas de Steam. Solo se conecta a poe.ninja para los precios, y no le envía el objeto. «Search on trade» abre tu navegador, y la búsqueda va en la dirección. No pide tus credenciales del juego ni interactúa con él.

## Desarrollar

`./scripts/test` pasa el verificador de cumplimiento y los tests. Normas: [docs/COMPLIANCE.md](docs/COMPLIANCE.md).

Para actualizar tiers, pesos y filtros tras un parche, sigue las instrucciones de `scripts/build_mods.py` y, después, las de `scripts/build_craft.py`. Para el árbol y las gemas, las de `scripts/build_tree.py`.
