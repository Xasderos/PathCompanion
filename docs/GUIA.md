# Guía completa de PathCompanion

Todas las funciones en detalle. Para instalar la app y dar los primeros pasos, empieza por el [README](../README.md).

Los ejemplos usan Mod+X para inspeccionar y Mod+Shift+X para guardar como equipado; tú eliges los atajos.

- [Usar](#usar)
- [Tiers y calidad](#tiers-y-calidad)
- [Precios](#precios) y [búsqueda en trade](#buscar-en-trade)
- [Importar tu personaje](#importar-tu-personaje)
  - [La pestaña «Character»](#la-pestaña-character)
- [Builds del planificador](#builds-del-planificador)
  - [Importar una build de Path of Building](#importar-una-build-de-path-of-building)
  - [Personalizar una build](#personalizar-una-build)
  - [Planificar el camino](#planificar-el-camino)
  - [Cuándo conviene cambiar antes el árbol](#cuándo-conviene-cambiar-antes-el-árbol)
  - [El plan como `.build`](#el-plan-como-build)
  - [Fabricar una pieza en vez de comprarla](#fabricar-una-pieza-en-vez-de-comprarla)
  - [El filtro de objetos de tu build](#el-filtro-de-objetos-de-tu-build)
  - [Ver el plan sobre el juego](#ver-el-plan-sobre-el-juego)
  - [Saber si compensa llevar un objeto](#saber-si-compensa-llevar-un-objeto)
  - [Cómo se cuentan los puntos](#cómo-se-cuentan-los-puntos)

## Usar

1. Con el juego en inglés, pon el cursor sobre un objeto y pulsa Ctrl+C.
2. Pulsa Mod+X. El panel se oculta solo a los 15 segundos, o antes con su botón de cerrar. Volver a pulsar Mod+X también lo cierra, aunque hayas copiado otro objeto: púlsalo otra vez para verlo. En «Settings», «Repeat the shortcut or copy to close» permite que en ese caso muestre directamente el nuevo, o que nunca cierre.

**Sin el segundo atajo:** activa «Inspect with Ctrl+C alone» en «Settings» y el panel saldrá al copiar el objeto. Copiar otro lo cambia y repetir Ctrl+C sobre el mismo lo cierra. La app tiene que estar en marcha. Solo funciona en niri y con el juego de Steam: la app lee cada copia una vez y solo con la ventana del juego activa. Está desactivado de entrada porque GGG permite una lectura por pulsación, pero no menciona este método; los detalles están en [COMPLIANCE.md](COMPLIANCE.md#inspeccionar-con-ctrlc).

De un vistazo, el panel muestra:

- **Tabla:** los datos del objeto.
- **Puntos:** prefijos y sufijos ocupados (●) y libres (○).
- **Barra de cada modificador:** el triángulo es el valor de este objeto y las marcas de abajo, los tiers. Pon el ratón encima, o sobre el tier, para ver los detalles.

Tres botones lo comparan (el último, solo en armas, escudos, focos y carcajes):

- **«Compare with plan»** dice si compensa llevarlo en algún momento de tu plan, aunque sea por un tiempo (ver «[Saber si compensa llevar un objeto](#saber-si-compensa-llevar-un-objeto)»).
- **«Compare with equipped»** añade a la tabla la diferencia con lo que llevas (▲ mejor, ▼ peor). Después puedes guardarlo como equipado con «Equip», eligiendo el hueco en anillos y armas, o volver atrás con «Cancel». Solo cambia tu equipo en la app, no en el juego. Antes de equipar, avisa si te faltarían atributos para llevar el resto de tu equipo, ahora o más adelante en el plan. El atajo de guardar como equipado da el mismo aviso.

- **«Compare weapons»** lo prueba en cada mano de cada conjunto de armas (ver «[Comparar armas](#comparar-armas)»).

Si prefieres ver una de las dos primeras de entrada, elígela en «Settings», «Compare at once».

El panel acepta clics: pulsa un modificador para marcarlo y arrastra los extremos de su barra para elegir los valores que buscas (en la ventana también con las flechas, y con Mayús para el máximo). Los iconos de la cabecera lo abren en la ventana o lo cierran. No se oculta con el ratón encima y, si haces clic en él, se queda hasta que lo cierres. Los clics fuera del panel van al juego.

A veces el juego retiene el ratón y el borde del panel hace de barrera. Por eso, al abrir un panel (también el del plan), el ratón queda libre 3 segundos para que puedas entrar en él. Mientras tanto el juego no recibe el ratón; termina en cuanto entras en el panel o haces clic fuera, y ese primer clic no llega al juego. Si sales del panel y no puedes volver a entrar, ciérralo y ábrelo con su atajo. El tiempo se cambia en «Settings», «Seconds to reach the panel»; con 0 se desactiva.

Los colores son propios, con un aire a Path of Exile. En «Settings» puedes usar los del sistema, desactivar las animaciones («Animations») y cambiar la posición del panel, su cierre y los valores de búsqueda.

## Tiers y calidad

Cada modificador muestra:

- **Tier**, por ejemplo «T3 of 9». T1 es siempre el mejor; el total es el de esa base.
- **Rango** de valores de su tier y en qué punto cayó la tirada: 0% es el mínimo y 100% el máximo.
- **Lo que cuesta conseguirlo**: «1 in 50» significa que uno de cada 50 prefijos (o sufijos) nuevos en esa base, con ese nivel de objeto, sale con ese tier o uno mejor.

Los modificadores se ordenan por esa dificultad. Difícil no siempre significa útil: depende de tu build.

GGG no publica los pesos. Son estimaciones de Krakenbul publicadas por [PoE2DB](https://poe2db.tw/us/weightings) y no existen para todas las bases: faltan, entre otras, en espadas, hachas, garras, mayales, joyas y algunos escudos. Ahí se ordena por tier. Los datos van incluidos en la app; origen y licencias en [assets/mods-LICENSE.md](../assets/mods-LICENSE.md).

## Precios

- **Divisas y similares:** el precio de [poe.ninja](https://poe.ninja/poe2/economy) aparece en el panel.
- **Imágenes reales:** el equipo, los únicos, las gemas, las divisas y los materiales de las recetas se ven con su imagen del juego. Se descarga la primera vez que se muestra, de repoe-fork (equipo y gemas) o de poe.ninja (divisas y materiales), y se guarda en tu equipo. Hasta entonces, y si no la hay, se ve un dibujo propio. Se desactiva en «Settings», con «Show game pictures».
- **Equipo, también el único:** «Search on trade» abre la web oficial en tu navegador con la búsqueda puesta, para que veas a cuánto se venden los parecidos.

### Buscar en trade

De entrada se marcan los cuatro mejores modificadores y cada uno se busca desde el mínimo de su tier. Marca o desmarca los que quieras, y pulsa el rango («from 80 · T3») para ver las barras y cambiar el mínimo o poner un máximo. Las marcas de la barra señalan dónde empieza cada tier.

En «Base» eliges si vale cualquier base de esa clase de objeto o solo la suya.

Los objetos únicos se buscan por su nombre exacto. Solo se marcan los modificadores que varían entre copias, empezando por tus mejores tiradas, y se buscan desde tu valor: el mínimo del rango lo cumplen todas. Se cambia en «Settings».

Si salen pocos resultados, desmarca alguno o baja su mínimo. En «Settings» eliges la liga, cuántos se marcan, si se parte del valor del objeto y qué vendedores se incluyen.

La app no se conecta a la web de trade ni lee sus resultados. GGG no documenta el formato de estos enlaces, así que pueden dejar de funcionar si lo cambia.

## Importar tu personaje

En Linux, Path of Building funciona de forma nativa con [rusty-path-of-building](https://github.com/meehl/rusty-path-of-building).

1. Abre `rusty-path-of-building poe2` y entra en Import/Export Build.
2. Pulsa «Authorize with Path of Exile», inicia sesión en la web oficial e importa las pasivas y el equipo.
3. Guarda la build con el nombre de tu personaje.
4. En PathCompanion, pulsa «Link saved build» y elígela.

Desde entonces, cada objeto se compara con lo que llevas. Cuando cambies de equipo, pulsa «Update in Path of Building» en la página del personaje: abre el programa para que vuelvas a importar y guardes la build. La app recoge el cambio en cuanto guardas y pone al día también el plan, su panel y su `.build`, si lo habías guardado. Para que lo haga solo al volver a la ventana o en la siguiente consulta, desactiva «Follow the linked build» en «Settings».

También puedes pegar un código de exportación con «Import a code», sin sincronización.

Path of Building no exporta el DPS de las armas. Para compararlo, copia tu arma equipada en el juego con Ctrl+C y pulsa Mod+Shift+X, o pégala en «Inspect» y guárdala en su hueco. Esa copia se conserva hasta que la pieza cambie en Path of Building.

Al cerrar la ventana, la app sigue en segundo plano para que el overlay responda al instante. Mientras está en marcha, su icono aparece en la bandeja de la barra (si admite StatusNotifierItem); púlsalo para abrir la ventana, o con el botón derecho para ir directamente a una pestaña o salir. Para cerrarla del todo, usa «Quit» en ese menú o en el de la ventana, o Ctrl+Q. Con «Start when you log in», en «Settings», arranca en segundo plano al iniciar sesión, en los escritorios que admiten la carpeta `autostart`.

Antes de una actualización que cambie la base de datos, la app guarda una copia en `data/backups/` y conserva las tres últimas. Para recuperar una, cierra la app y ponla en lugar de `data/pathcompanion.db`, con la versión de la app de entonces.

Las mismas acciones están disponibles en la terminal: `./pathcompanion help`.

### La pestaña «Character»

Muestra tu personaje activo. Si has importado varios, cámbialo pulsando su nombre.

- **Equipment:** tu equipo colocado como en el inventario del juego, con los conjuntos de armas en «I» y «II». Pasa el ratón por una pieza para ver sus modificadores o púlsala para abrir sus detalles. «DPS?» indica que falta el daño de esa arma. Al lado están tus resistencias, estimadas y sin recortar al máximo del 75 %, y la vida y las defensas que suman las piezas.
- **Passives:** tu árbol. Arrastra para moverlo y usa la rueda para acercarlo.
- **Gems:** tus habilidades con sus gemas de asistencia. Pasa el ratón por una gema para ver [lo que hace](#qué-hace-cada-gema).

Esta pestaña solo muestra lo que importas de Path of Building. Para probar cambios, personaliza una build.

## Builds del planificador

La pestaña «Builds» gestiona los archivos `.build` que lee el planificador de PoE2. Si el juego está instalado con Steam, la app encuentra sola la carpeta `BuildPlanner` (en `Documents/My Games/Path of Exile 2`, dentro del prefijo de Proton) y la crea si no existe. En «Settings» puedes usar otra.

- **Import from PoB** crea la build a partir de un código o archivo de Path of Building, y [su plan](#importar-una-build-de-path-of-building).
- **Add file** copia a esa carpeta un `.build` descargado; **New** crea una build vacía.
- Al pulsar una build, o su botón «Customise», se abre el [editor visual](#personalizar-una-build).
- El plan guardado de una build no sale como otra build: su fila dice con qué nombre está en el juego («In the game: “X · plan” follows your phase») y, si es una copia antigua, que no cambia. Se borra desde el menú de tres puntos. Al borrar la build se borran también sus planes. Solo sale aparte un plan que no se sabe de qué build es, o el que has elegido como objetivo.
- El menú de tres puntos la duplica, la renombra (también el archivo) o la mueve a la papelera. Con «Edit names, notes and levels» cambias los datos del archivo uno a uno, incluidos los niveles y las notas de cada elemento.

En ese último editor, las pasivas y gemas se identifican como en el archivo (por ejemplo, `Metadata/Items/Gems/SkillGemShroud`), y la app no comprueba que existan en el juego. El planificador del juego no admite metagemas.

### Importar una build de Path of Building

Sirve para seguir la build de una guía o de otra persona. Para añadir tu propio personaje usa la pestaña «Character».

1. En «Builds», pulsa «Import from PoB».
2. Pega el código con Ctrl+V, o pulsa «Choose a file» y elige el `.xml` de una build guardada o un `.txt` con el código. Los enlaces no sirven: ábrelos en el navegador y copia el código.
3. Si trae varios árboles, conjuntos de gemas o de equipo, elige cuáles. De entrada salen los que estaban abiertos en Path of Building; al cambiar de árbol se eligen los que lo acompañan, por su nombre. Si tiene etapas para subir de nivel, elige aquí la final.
4. Repasa las [etapas](#etapas-para-subir-de-nivel), si las hay.
5. Pulsa «Import».

Lo que dan las runas aparece con «(rune)», como en el juego: cuenta al comparar, pero no se pide en trade ni en la receta, porque se ponen después. En las builds importadas antes de que existiera esta marca las runas se siguen tratando como modificadores: vuelve a importarlas.

Se crea el `.build` de la build y se abre su plan, calculado desde tu personaje activo. Además, según lo que marques:

- **Include the author's notes** pone las notas generales en la descripción. Solo aparece si las hay. Las de cada pasiva y gema van siempre en su elemento, y las de cada hueco, en la descripción.
- **Set as your goal** la pone como objetivo, en lugar del que tuvieras.
- **Save the plan as .build too** (desactivado) guarda también el plan en otro `.build`, como el botón [«Save .build»](#planificar-el-camino). Sale dentro de la fila de su build, con «· plan» en el nombre, y solo sirve para verlo en el planificador del juego: la app no lo necesita.
- **Replace the version you already have** aparece si ya hay una build con ese nombre. La sustituye y conserva su estrella y los pasos del plan que marcaste y siguen pendientes; la anterior, con los cambios que le hicieras, va a la papelera. Sale marcado si parecen la misma build (misma ascendencia y casi las mismas pasivas). Sin marcar, se crea otra, con su plan sin marcas.

El plan se calcula con el equipo que la app conoce de tu personaje. Marcar un paso no cambia ese equipo: para que el paso desaparezca, [equipa la pieza en la app o vuelve a importar el personaje](#planificar-el-camino).

Lo que sale marcado se elige en «Settings». Sin personaje solo se crea la build.

#### Etapas para subir de nivel

Muchas guías traen un árbol para cada tramo. Con «Add the levelling stages» se juntan en un solo `.build`, y cada pasiva, gema y pieza lleva los niveles en que se usa. El planificador del juego las muestra al llegar a cada nivel.

- La app marca los árboles que parecen etapas anteriores al elegido y propone desde qué nivel empieza cada uno. Lo toma de su nombre («Level 12-30») o, si no lo dice, del nivel en que tendrías puntos para completar el anterior. **Es una estimación: repásala.**
- Quita la marca de las versiones que no sean una etapa, como una variante más barata de la build final.
- Las gemas y el equipo de cada etapa son los que se llaman como su árbol. Si no se encuentran, un aviso lo dice.
- La ascendencia es la de la build final. Las joyas y metagemas de cada etapa van en la descripción, con sus niveles.

El plan [sigue esas etapas](#planificar-el-camino), también en las pasivas.

Límites:

- El formato `.build` no admite joyas ni metagemas: se apuntan en la descripción. El plan cuenta las metagemas, pero no las joyas.
- No se importan la configuración ni el nivel y la calidad de las gemas.
- Las pasivas que la app no conoce, por ejemplo de otra versión del árbol, se quedan fuera y se avisa de cuántas son.

### Personalizar una build

«Customise» sirve para adaptar una build antes de planificar el camino hacia ella. Tiene tres pestañas:

- **Gear:** pulsa un hueco para elegir una base o un único, o para poner lo que llevas con «Use what you wear». En las piezas raras puedes añadir y quitar prefijos y sufijos, y mover la barra de cada uno para elegir su tier y su valor. Solo se ofrecen los que pueden salir en esa base. Debajo se resume lo que costaría fabricarla.
- **Passives:** pulsa una pasiva para añadirla con el camino que le falte, o para quitarla con las que dependan de ella. Puedes buscarlas por nombre o efecto, cambiar la clase y la ascendencia, y elegir si las nuevas son comunes («Shared») o de un conjunto de armas. El tercero («Set III», y «III» en «Gear») aparece cuando la build tiene la pasiva de ascendencia que lo da, o si ya lo usa. Arriba a la derecha se cuentan los puntos. Si alguna queda sin conectar, puedes quitarla o dejar que el plan busque cómo unirla.
- **Gems:** añade, cambia o quita habilidades y sus gemas de asistencia, hasta cinco por habilidad. Debajo están las metagemas, con las habilidades y gemas de asistencia que llevan dentro.

El archivo no cambia hasta que guardas. Ctrl+Z deshace el último cambio.

- **Save** guarda los cambios en la misma build.
- **Save as a copy** conserva la original y crea otra, con «(custom)» en el nombre.
- **Save and plan** guarda y abre el plan.

La línea de abajo avisa si te pasas de puntos o si las piezas de las dos manos no parecen compatibles. Son avisos: puedes guardar igualmente.

Límites:

- Los modificadores híbridos ocupan varias líneas y se ajustan con una sola barra. Al abrir una build, dos líneas que podrían ser un híbrido o dos modificadores simples se leen como híbrido si van seguidas y sus valores caben en el mismo tier.
- La compatibilidad de las gemas de asistencia sigue los datos y las reglas de Path of Building. Es orientativa: las que no parecen funcionar salen en rojo y no se ofrecen salvo que lo pidas, pero puedes usarlas.
- El planificador del juego no admite metagemas. La app las apunta en la descripción de la build («Meta gem: Cast on Critical with Comet»), así que en el juego se ven como texto. Con metagemas, el plan cuenta también lo que llevan engarzado.
- Edita lo que la build lleva al final. Las piezas anteriores, para subir de nivel, se conservan sin cambios.
- Las líneas en rojo de «Other lines» no pueden salir al azar en esa base, o no les queda sitio. Pueden ser implícitos o venir de esencias o de la profanación.

### Qué hace cada gema

Pasa el ratón por una gema para ver sus etiquetas, su descripción y sus efectos con cifras. Funciona en la pestaña «Character», en el editor de builds, en la lista para elegir gema y en los pasos del plan, también en el panel sobre el juego. En esa lista, además, la descripción está a la vista y puedes buscar por ella.

- Los efectos de tus habilidades son los del nivel de tu gema. En los demás sitios, los de nivel 20.
- Son los valores de la gema sola: no cuentan tu equipo, tus pasivas, la calidad ni las gemas de asistencia.
- Los textos están en inglés, como en el juego. Unas pocas gemas no traen todos sus efectos en los datos de Path of Building.

### Planificar el camino

«Plan», junto a cada build, compara con ella tu personaje activo y ordena por fases lo que falta:

La prioridad máxima es que **puedas llevar siempre tu equipo**. En cada fase el plan comprueba que cumples la fuerza, destreza e inteligencia de tus piezas y gemas y, si llevas dos armas a dos manos, que conservas la pasiva que lo permite. Para lograrlo:

- Conserva pasivas tuyas que la build no usa mientras tu equipo las necesite, aunque eso deje fuera otras de la build. Una nota indica cuáles.
- En las pasivas de atributo indica cuál elegir («Choose Strength: your gear needs it»), también en el `.build`.
- Cuenta también las piezas de la build que aún no tienes: cada una se comprueba en el momento en que toca ponérsela, con las anteriores ya cambiadas.
- Ordena las piezas para que las que dan atributos vayan antes que las que los exigen.
- No propone runas, piezas intermedias ni cambios de resistencias que te impidan llevar el resto o una pieza que viene después.
- Si un cambio te quita atributos que pedirá una pieza posterior, su paso avisa: «Later you will need +N Strength».
- Si aun así falta algo, el paso empieza por «First get +N Strength»: consíguelo antes de hacer el cambio.
- Cuenta también las gemas de la build, las que tienes y las que faltan: lo que exige cada habilidad al subir de nivel contigo y los 5 puntos que suma cada gema de asistencia, desde que toca engarzarla. Con eso elige las pasivas de atributo libres («Choose Intelligence: your gems need it»). Si aun así falta algo, un paso «Get +N Intelligence to use X» dice qué gema de la build lo exige, cuánto hará falta más adelante y si el propio plan lo cubre después. El árbol de la build no se cambia por las gemas, pero sí el orden y el atributo de las pasivas que ya tienes (ver «Cuándo conviene cambiar antes el árbol»). «Skill gem level to plan for», en «Settings», es el nivel de gema hasta el que cuenta (20).
- Si ya te faltan atributos para algo que llevas, la primera fase es «Wear all your gear»: qué pieza o gema es y cuánto falta. Si el juego no la marca en rojo, es un efecto que la app no cuenta: marca el paso como hecho.

Las fases son:

1. **Resistencias elementales**, si no llegan al objetivo: recompensas de misiones pendientes, runas y, si no basta, qué piezas cambiar y qué buscar en ellas.
2. **Runas** baratas para los huecos libres de lo que llevas (ver «Runas»).
3. **Habilidades y armas** que ya puedes usar, con las gemas de asistencia que faltan o sobran. Van primero las que más daño hacen (ver «Huecos de las gemas»).
4. **Ascendencia**, si quedan puntos por asignar. Si hay que cambiarla, la fase explica los pasos: prueba, devolver los puntos, altar y asignarlos.
5. **Pasivas que puedes reasignar a tu nivel**: cuáles devolver y hasta dónde llegar con esos puntos. Cada fase deja un árbol válido. Va antes si compensa (ver abajo).
6. **Resto del equipo**, de lo más fácil a lo más difícil, con los modificadores que pide la build, los que ya tiene tu pieza y las resistencias que perderías al cambiarla.
7. **Siguientes niveles**, con las pasivas, gemas y piezas de cada tramo. Cada pasiva dice el nivel que da su punto, así que puedes ir gastándolos de uno en uno hacia la siguiente notable.
8. **Objetivos a largo plazo**, de menos a más raro: los únicos de tier 0 y 1, las mejores runas y las gemas de linaje («lineage»), que no se graban con gemas sin tallar. Mientras tanto se propone una normal de su misma familia. Aquí van también los últimos huecos de las gemas secundarias.

Las fases son un orden de prioridad, no una cola: mientras consigues equipo o gemas sigues subiendo de nivel, y esos puntos tienen su sitio sin esperar a que acabes la fase (ver «As you level up», en «Seguir el plan»). Si aún tienes pasivas por reasignar, eso va antes: los puntos nuevos parten de ese árbol.

Reasignar tampoco tiene que esperar. El plan lo reparte en cambios pequeños, cada uno con lo que se devuelve y la notable a la que lleva («Refund 2 and take 3 passives to reach X», con la lista de cada cosa), y puedes ir haciéndolos mientras consigues equipo y gemas. Solo esperan los que te impedirían llevar algo que llevas puesto.

### Cuándo conviene cambiar antes el árbol

El plan compara varios órdenes y adelanta los cambios del árbol si así te ahorras buscar atributos en el equipo, para lo que llevas ahora o para lo que vendrá:

- **«Change attribute passives»**: cambia el atributo de pasivas que ya tienes y vas a conservar, por ejemplo de destreza a fuerza. Es la primera fase. Cada línea dice cerca de qué notable está la pasiva, y el paso, qué pieza o gema necesita ese atributo y desde qué nivel. Solo usa las que te sobran en todo el plan.
- **«Reassign passives» antes que las gemas y las armas**: si los puntos que vas a reasignar dan lo que te falta. Se adelantan solo las fases necesarias, y su texto dice qué atributo cubren y para qué.

Solo lo propone si cubre al menos la mitad de lo que falta; si algo va a faltar menos de cinco niveles más adelante, te hace esperar. El árbol tampoco se adelanta si antes tienes que superar una prueba de ascendencia. Se quita en «Settings», «Change the tree first when it pays off».

Que el atributo se pueda cambiar sin devolver la pasiva, y por la mitad de oro, procede de guías de la comunidad, no de GGG: mira el precio en el juego antes de confirmar.

### Lo que cuesta en oro

Cada paso dice el oro aproximado de lo que te queda por hacer en él («Costs about 5,080 gold»), y cada fase y las notas del plan, el total:

- **Devolver una pasiva**: su precio al nivel en que toca hacerlo. Un punto de ascendencia cuesta cinco veces más.
- **Pasar una pasiva a otro conjunto de armas**: lo mismo, porque hay que devolverla y volver a cogerla. Pone en cuál está («now in weapon set 1»).
- **Cambiar el atributo de una pasiva**: la mitad.
- **Cambiar la opción de una pasiva de ascendencia**: se estima como devolver ese punto.
- **Rehacer las gemas que quitas** («reshape», con The Hooded One): es opcional y no se suma al total. GGG no publica el precio, solo adelantó que se parecería al de devolver una pasiva a tu nivel, así que es muy orientativo: el juego enseña el exacto antes de confirmar. La gema pierde la calidad y los huecos añadidos. Las de linaje no se pueden rehacer.

No se cuenta el oro que cobra el juego por comprar a otros jugadores o cambiar divisas.

### El plan como `.build`

Al guardar el plan como `.build`, cada elemento dice en el planificador del juego qué hacer con él:

- **Pasivas**: si toca ahora, a qué nivel o más tarde, hacia qué notable van, qué atributo elegir y, en rojo, cuál cambiar o a qué nivel devolverla. Las que conservas solo por tu equipo también lo dicen.
- **Gemas y piezas**: cuándo conseguir cada habilidad, gema de asistencia, pieza, runa y unción, y en rojo los atributos que necesitas antes.
- **Descripción**: qué tramo del plan es y qué hacer, paso a paso.

Lo que no lleva ninguna de esas notas, o solo su conjunto de armas, ya lo tienes.

**La descripción dice qué tramo es y qué hacer.** Empieza por «YOU ARE IN» (tu fase), «THIS FILE COVERS» (los niveles que abarca) y «ITS TREE SHOWS» (de qué fase es lo que se ve en el árbol). Después, «DO NOW», separado en pasivas, gemas y equipo; «NEXT LEVELS», en qué gastar cada nivel; cómo leer el árbol, y «AFTER THAT», lo que viene luego. «GOLD» dice cuánto oro queda por gastar en el plan.

**Dice a qué conjunto de armas va cada pasiva**, si tu árbol los usa. Cada nota lo pone («TAKE this passive for WEAPON SET 1», «REFUND this passive from WEAPON SET 2», «MOVE this passive from WEAPON SET 1 to WEAPON SET 2», o «SHARED» si vale con todos). En la descripción, los cambios van separados por conjunto, y «WEAPON SETS» enumera las pasivas que acabará teniendo cada uno a tu nivel, con el arma que pide la build.

**Solo enciende lo que toca.** El planificador ilumina igual lo que ya tienes y lo que te falta, así que el archivo no lleva las pasivas que ya tienes. Lo que veas encendido es lo siguiente que hacer:

- **No la tienes**: asígnala («DO NOW (4 of 6): TAKE this passive»). El número es el orden dentro del cambio.
- **Ya la tienes**: devuélvela. Lo dice en rojo («DO NOW (1 of 6): REFUND this passive») y a qué va su punto. Si lo que toca es cambiarle el atributo, pone «CHANGE its attribute».

Se enseña un cambio cada vez, hasta la siguiente notable: márcalo en la app y el archivo pasa al siguiente. Sin nada que reasignar, al subir de nivel se enciende el punto de cada nivel. Las del tercer conjunto de armas no se pueden dibujar y salen en la descripción. Con «Light up only what to do next» desactivado en «Settings», se ve el árbol entero de tu fase.

**Todas las notas empiezan por la orden**: «DO NOW», «AT YOUR LEVEL», «AT LEVEL 75», «LATER, not yet» o «LATER, you postponed it», y debajo dicen de qué fase son. Lo que ya había escrito el autor de la build va al final, como «Build note».

**Sigue tu fase.** A tu nivel, el archivo enseña el árbol, las gemas y el equipo de la fase por la que vas:

- Lo que marcas como hecho se queda, sin nota.
- Lo de las fases siguientes no se ve todavía, aunque ya tengas el nivel, y lo pospuesto tampoco. La excepción son las gemas que ya puedes usar, los puntos de ascendencia y las pasivas para las que ya tienes puntos libres, que se enseñan aunque vayas por otra fase; las de los próximos niveles aparecen una a una al subir. Las pasivas que devolverás en otra fase siguen a la vista y lo dicen en rojo («Refund it after phase 3»).
- Mientras la pieza o la gema definitiva sea de otra fase, en su sitio sale la provisional. Si hay varias hasta la definitiva, cada una se ve en sus niveles. Un único muy raro deja su hueco a uno de los más fáciles.
- El equipo que ya puedes llevar sale aunque su fase no haya llegado, con «AT YOUR LEVEL: get it when you can».

La app reescribe ese mismo archivo cuando abres el plan o su panel, marcas o pospones algo, cambias las opciones del plan, guardas un objeto para él, equipas una pieza o guardas en Path of Building la build enlazada; no lo vigila en segundo plano. Si subes de nivel sin abrir la app, lo que faltaba de tu nivel anterior aparece entero en el siguiente, para que no eches nada en falta.

Solo se toca si sigue como lo dejó la app. Si lo editas o le cambias el nombre, deja de seguir el plan y «Save .build» crea otro; si lo borras, no vuelve a aparecer. Un plan guardado con una versión anterior no cambia solo: al abrir el plan, la app lo avisa, y «Save .build» lo sustituye en el mismo archivo (el viejo va a la papelera). Si tienes otras copias, como «… · plan (2)», siguen siendo fotos fijas: bórralas en «Builds», en el menú de su build, y elige en el juego la que no lleva número.

Con «Saved plan follows your phase» desactivado en «Settings», el archivo enseña todas las fases a la vez, no cambia después y cada vez que guardas se crea otro.

### El filtro de objetos de tu build

La app puede crear un filtro para el juego: el de [NeverSink](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) con lo de tu build destacado en verde.

1. En «Builds», marca tu objetivo con la estrella y elige en «Strictness» cuánto quieres que oculte, de «Soft» a «Uber plus strict».
2. Pulsa «Create». Se guarda como `PathCompanion.filter`.
3. En el juego, elígelo en las opciones, en «Item Filter». Cada vez que cambie, recárgalo ahí mismo: el juego no lo hace solo.

Qué verás:

- **Fondo verde vivo, estrella y sonido:** lo que te falta. Únicos, bases raras, runas, gemas de linaje, emociones de las unciones y esencias de las recetas.
- **Fondo verde oscuro:** lo que ya tienes, por si sale uno mejor; lo que solo sirve mientras tanto; los frascos y charms, y las bases blancas y mágicas para fabricar, sin sonido.
- **Las bases de camino a la definitiva:** para cada pieza que te falta, las mejores del mismo tipo que se pueden llevar al nivel de cada zona, de cinco en cinco niveles. El filtro avanza contigo aunque no lo pongas al día. En anillos, amuletos, cinturones, cetros, frascos y charms no hay progresión, porque se eligen por lo que hacen. También se destaca la base de la pieza provisional que toca ahora.
- **Solo el borde verde:** piezas raras del mismo tipo que las de tu build, si NeverSink las enseña.

Lo demás se ve y se oculta como en el filtro original, y sus avisos de objetos valiosos se mantienen. Cuanto más estricto el nivel, menos se destaca: desde «Very strict», solo las bases raras de cierto nivel de objeto y nada de lo provisional.

El filtro se pone al día a la vez que el `.build` del plan. Se desactiva en «Settings», «Item filter follows the plan». Si lo editas a mano, la app deja de tocarlo.

**Versiones nuevas:** cuando NeverSink publica otra, por ejemplo con los objetos de una liga, la app la descarga de su repositorio de GitHub y rehace tu filtro. Lo mira como mucho una vez al día, al usar la app; se desactiva en «Settings», «Keep NeverSink's filter up to date». Sin conexión usa la última que tenga, y recargarlo en el juego sigue siendo cosa tuya.

Límites:

- El juego no deja distinguir un único por su nombre: se destacan todos los que comparten base con el tuyo.
- No mira los modificadores de los objetos ni destaca joyas.

### Cuánta resistencia buscar

El plan no pide el máximo desde el principio, cuando hay pocos recursos. El objetivo sube en una curva suave con tu nivel, ya contada la penalización de la campaña:

| Nivel | 10 | 20 | 30 | 40 | 50 | 60 | 65 |
|---|---|---|---|---|---|---|---|
| Objetivo | 5 % | 13 % | 24 % | 36 % | 51 % | 67 % | 75 % |

Desde el nivel 65 es tu **resistencia máxima**: 75 %, más o menos lo que le sumen o resten tu equipo, joyas y pasivas («+5% to Maximum Fire Resistance»), en cada elemento y sin pasar de 90 %. Si la build la va a subir y aún no tienes lo que la sube, el plan dice a cuánto llegar entonces, pero no lo pide antes.

Si te falta poco para la máxima, desde el nivel 65 el plan también propone cómo recuperarlo. Al inspeccionar o equipar un objeto se avisa de cada elemento que dejaría por debajo («Lightning Resistance would drop below 75%»), aunque el conjunto mejore. «+X% to all Elemental Resistances» suma a los tres, pero esos puntos no cuentan otra vez para el modificador de un solo elemento que pide la build.

Lo mismo vale para «Compare with plan» y para lo que se conserva al cambiar una pieza.

### No perder lo que ya tienes al cambiar una pieza

Cuando el plan pide cambiar una pieza, mira qué da la que llevas y se lo pide también a la nueva, en la búsqueda de trade y en la receta:

- **Resistencias**: lo que necesites para no bajar de lo que conviene a tu nivel, que crece hasta tu máxima (ver «[Cuánta resistencia buscar](#cuánta-resistencia-buscar)»). Lo que te sobra por encima no se pide. Si pierdes resistencia máxima, se avisa.
- **Daño**: en un arma, su DPS como mínimo («At least 360 DPS»). En lo demás, los modificadores que suben el daño de las habilidades de la build.
- **Atributos**: todos los que da.

Cada línea añadida dice «So you do not lose what yours gives». Una pieza rara tiene tres prefijos y tres sufijos: primero van los modificadores que pide la build y luego lo que quepa. Lo que no cabe, o lo que perderías con un único, sale como «You would lose…», para que lo compenses en otra pieza antes de cambiarla.

Si solo te faltan atributos («First get +20 Intelligence»), el paso dice qué anillo o amuleto cambiar, el que menos te hace perder, y busca uno con esos atributos y con lo que ya daba.

No cuenta las runas de la pieza actual, y cada pieza se compara con lo que llevas ahora. Al equipar una, el plan se rehace con ella. Si la búsqueda da pocos resultados, desmarca alguna línea; para quitarlo del todo, «Do not lose what you have», en «Settings».

### Únicos difíciles, qué usar mientras tanto y dónde se consiguen

Cada único y cada gema de linaje tiene un tier, del 0 (rarísimo) al 3 (corriente). Los de tier 0 y 1 van siempre al final del plan, aunque ya puedas llevarlos. «Uniques to leave for last», en «Settings», cambia cuáles.

- **Mientras tanto**: antes de cada único difícil o que exige más nivel, el paso «easier uniques until…» recomienda de 3 a 5 únicos más corrientes de la misma clase, para que elijas. Tienen modificadores parecidos o útiles para tus habilidades y pasivas, y puedes llevarlos sin perder el resto del equipo. Cada uno indica sus ventajas, su primera desventaja, la base, el tier y el nivel. Es una comparación de textos, no un cálculo de daño. Puede haber menos de 3 si no hay más que te sirvan, y desaparece si ya llevas uno de ellos.
- **«Where to find it»**: el jefe o lugar que lo suelta y cómo llegar a él. Si no se conoce ninguno, lo dice; en ese caso suele poder caer en cualquier parte o salir con un Orb of Chance.

El tier no es un dato oficial: GGG no lo publica. Sale del filtro de NeverSink, que clasifica por base, y de las tablas de botín de los jefes en la versión 1.0. Los que solo suelta un jefe del final son como mínimo de tier 1. Si varios únicos comparten base, su tier es aproximado.

### Huecos de las gemas

El plan no pide desde el principio las cinco gemas de asistencia de cada habilidad, sino las que caben en los huecos viables a cada nivel:

| Huecos | Desde el nivel | En qué gemas | Orbe |
|---|---|---|---|
| 2 | siempre | todas | ninguno |
| 3 | 30 | todas | Lesser Jeweller's Orb |
| 4 | 70 | las 3 que más daño hacen | Greater Jeweller's Orb |
| 5 | 85 | las 3 que más daño hacen | Perfect Jeweller's Orb |
| 4 y 5 | objetivos a largo plazo | las demás | los mismos |

- **Qué gemas son las principales**: una nota del plan las nombra. Se estiman con tu equipo y pasivas, el tiempo de recuperación y cuántas gemas de asistencia de daño les dedica la build. El daño de los esbirros, y el de las habilidades que necesitan un arma que aún no llevas, no se puede calcular: cuentan como la mejor de las demás.
- **Qué gemas de asistencia van antes**: las que ya llevas; después, en las habilidades de daño, las que parecen aumentarlo por su texto, y luego el orden de la build.
- Si una habilidad ya lleva más gemas de asistencia, el plan cuenta con esos huecos. Path of Building no exporta los vacíos: da por hecho que no los tienes, salvo los dos con los que sale toda gema.
- **Habilidades que da un objeto, la ascendencia o el propio tipo de arma** (la de un bastón, un ataque básico, «Parry», «Raise Shield»): sus huecos se abren solos, sin orbes, con el nivel de la habilidad: tres al 10, cuatro al 15 y cinco al 20. No cuentan entre las gemas principales.
  - Las de la ascendencia y los ataques básicos suben contigo: equivale a los niveles 36, 64 y 90 de personaje.
  - Si la da una opción de una pasiva de ascendencia y tienes elegida otra, el plan añade el paso de cambiarla, como «Change Formative Years to Slumborn Cunning». Un `.build` no dice qué opción se eligió: se deduce de sus habilidades. Si pide a la vez las de dos opciones, el plan va a por la que lleva más gemas de asistencia (si empatan, la que ya tienes) y una nota avisa.
  - La de un objeto tiene el nivel del objeto. Para abrir otro hueco, el plan te pide uno que la dé a más nivel, desde el nivel de personaje que lo permite. No cuentan los «+N to Level of…».
  - De Path of Building solo se importan las que llevan gemas de asistencia.
- En el `.build`, cada gema de asistencia aparece al nivel de su hueco. Las del final salen a los niveles 90 y 95, orientativos.

Los niveles son orientativos, no un requisito del juego. Se cambian en «Settings», igual que el número de gemas principales.

### Runas

- **Ahora**: para los huecos libres de lo que llevas, una runa de la misma familia que pide la build, pero de un grado menor y nunca «Perfect». Si la build no dice cuál, propone una que siempre ayuda: vida en la armadura y daño en las armas. No ocupa los huecos de las de resistencias.
- **En las piezas intermedias raras**, qué runas ponerles mientras tanto.
- **Las de la build**, después de su pieza. Las «Perfect», las que no tienen grados y las de una pieza difícil van a los objetivos a largo plazo.

El plan reconoce las runas de una build por las líneas que dan, como las guarda la app al importar de Path of Building, o por su nombre. Se quitan del plan en «Settings», «Include runes».

### Unciones del amuleto

Si la build pide una unción («Allocates …» en el amuleto, o una notable suelta que no se une al árbol), el plan dice cuándo ponerla, con sus tres Liquid Emotions en orden, porque el orden cambia el resultado. En la versión 1.0 se unge en el Decanter of Madness, que se abre en los mapas: nada se propone antes del nivel 65.

- **Cuándo**: depende de su ingrediente más raro. Las de tier 2 y 3, en cuanto tengas el amuleto; las de tier 1, también, pero nunca antes del nivel de «Level for lineage support gems»; las de tier 0 y las de un amuleto difícil, en los objetivos a largo plazo.
- **Mientras tanto**: si la de la build es rara y vas a cambiar de amuleto o aún no toca ponerla, propone dos baratas que sirvan a tus habilidades y que no estén en tu árbol ni en el de la build. Si la de la build ya es barata, propone ponerla también en el amuleto actual. No aparece si el que llevas ya tiene una.
- Un amuleto corrupto, reflejado o santificado no se puede ungir: el paso avisa.
- La unción no cuenta para dar por conseguido el amuleto de la build, porque se pone después.

La rareza sale del filtro de NeverSink, no del precio. Se quitan del plan en «Settings», «Include anoints».

Cuando la pieza de la build es única o exige más nivel, el plan añade antes una **pieza intermedia**: una rara con los modificadores parecidos que ya se pueden encontrar a tu nivel (el segundo mejor tier disponible) y una base adecuada. No aparece si la que llevas ya da algo similar. Si faltan muchos niveles para la definitiva, hay más: una cada 12 niveles o más, con la mejor base y los modificadores de ese nivel («Boots: rare Stone Greaves, stand-in for…»). Los pasos de equipo tienen su botón «Search on trade», también en el panel sobre el juego: despliega la base, los modificadores y sus rangos para que los ajustes, y «Open in browser» abre la búsqueda. El mínimo empieza en lo que recomienda el plan (▼), pero la barra llega hasta el mejor tier que puede salir en esa base, por si buscas algo mejor. En los únicos basta el nombre; marca un modificador solo si quieres pedir una tirada mejor.

Las **notables y claves van antes que las pasivas pequeñas**. El plan elige las que salen a menos puntos cada una, contando las que tienen cerca; un hueco de joya vale la mitad. Las pequeñas que no llevan a ninguna quedan para el final y no gastan los puntos que se guardan para una notable. Solo van antes las que hacen falta para llevar tu equipo o si la build indica otro orden por niveles. En la ascendencia, los puntos van siempre a la notable más cercana, y el paso dice cuáles consigues.

Todo parte del nivel de tu personaje: lo que aún no puedes usar pasa a la fase del nivel que lo permite, y los puntos de ascendencia que te faltan, al nivel en que se suele superar cada prueba (22, 45, 65 y 75, orientativos). Si una fase devuelve pasivas, indica el oro aproximado al nivel que tendrás entonces.

El plan se rehace cuando equipas una pieza en la app (con «Equip» o su atajo) y cuando vuelves a importar y guardar el personaje en Path of Building. Los demás pasos puedes marcarlos tú mientras tanto.

Al equipar una pieza:

- Si es la de la build, o una rara con **todos los modificadores que pide**, su paso desaparece y cuenta en el progreso. No importa el nombre. Basta con el 90 % de cada valor; se cambia en «Settings», «Match to count gear as done (%)». Las runas no cuentan. Un arma tiene que ser además de la misma clase y de una base de nivel igual o superior.
- Si solo tiene algunos, el paso dice cuántos («3 of 5 modifiers done») y los señala con «Done».
- El aviso al equipar dice qué paso de ese hueco has completado o acercado, y el panel pasa a la siguiente fase pendiente si has terminado la que veías.
- Si después te pones una peor, el paso vuelve.

Si el texto de la build tiene líneas que no son modificadores, como un consejo del autor, el paso no se completa solo: márcalo tú.

«Save .build» guarda el plan en un archivo aparte, para seguirlo en el planificador del juego. Enseña la fase por la que vas y se pone al día solo: ver [«El plan como `.build`»](#el-plan-como-build).
En «Options», dentro del plan:

- **Quests done** (activado): cuenta con todos los puntos de pasivas que dan las misiones hasta cada nivel. Si te falta alguna, desactívalo e indica cuántos tienes; el plan no contará con más. Se guarda por personaje.
- **Passives per phase**, también en «Settings».
- **Follow the levelling stages** (activado): aparece si la build cambia de árbol según el nivel. El plan pasa por el árbol de cada etapa desde la que toca a tu nivel, y en cada cambio dice qué pasivas devolver y cuánto oro cuesta. Desactivado, las pasivas van directas al árbol final: se devuelven menos, pero las habilidades de una etapa pueden quedarse sin las pasivas que las apoyan. Se guarda para cada plan y personaje. Si la build tiene más de ocho cambios de árbol, sigue los mayores.

En «Settings» se cambian además el objetivo de resistencias (75, que es tu máxima aunque sea otra; 0 para no mirarlas), el nivel desde el que buscar gemas de linaje (65) si se proponen piezas intermedias, cuántos únicos más fáciles se recomiendan (5; 0 para ninguno), qué tiers se dejan para el final, si se incluyen las runas y los niveles de los huecos de las gemas.

### Fabricar una pieza en vez de comprarla

Las piezas raras del plan llevan, además del botón de trade, «How to craft it»: la receta para fabricarla, también en el panel sobre el juego. Dice qué base y nivel de objeto buscar, qué esencia usar, con qué orbes y presagios («omens») completar cada lado, cómo corregir los fallos en la Reforging Bench y cuándo profanar. Si un modificador solo sale de una esencia Perfect, la profanación, un Bloodmark o una aleación, lo indica.

- **Pensada para conseguirlo jugando (SSF)**: entre las formas de fabricar la pieza elige la que gasta materiales más fáciles de encontrar, no la más barata. Compara qué esencia usar, orbes normales, Greater o Perfect, con o sin omens de exaltación y cuánto exigir al objeto mágico. No necesita conexión.
- «Effort» resume el esfuerzo (low, moderate, high o very high) y «Gather, on average» dice cuántos materiales hacen falta de media, con la rareza de cada uno. Supone empezar con otra base en cada fallo. Desde «high» recomienda mirar antes el botón de trade.
- **La escala de rareza es nuestra**, porque GGG no publica con qué frecuencia aparece cada material: common 1, uncommon 4, rare 15, very rare 60 y extremely rare 250. El esfuerzo es bajo hasta 100, moderado hasta 500 y alto hasta 2000. Está al principio de `craft.py`.
- La profanación cuenta como un solo intento. No se cuentan reforjar, los Bloodmarks ni las aleaciones; el resumen lo avisa.
- Con «Choose recipes by price» (desactivado) elige la más barata según poe.ninja y añade el coste medio. Las bases cuentan por su rareza y no por su precio de mercado (ver «[Cuánto pedir según el nivel y la base](#cuánto-pedir-según-el-nivel-y-la-base)»).
- Los pesos son estimaciones de la comunidad. Si faltan para esa base, como en varias armas, la receta sale sin probabilidades ni esfuerzo.
- Siempre parte de una base nueva. Para seguir con un objeto que ya tienes, usa la [guía paso a paso](#guía-paso-a-paso-con-el-objeto-copiado). No fabrica únicos, joyas, frascos ni «charms».
- La Reforging Bench y los Bloodmarks llegaron con la versión 1.0. Los datos son de la 1.0.1.

Se desactiva en «Settings» con «Explain how to craft gear».

### Guía paso a paso con el objeto copiado

Con una build marcada como objetivo, inspecciona un objeto Normal, Magic o Rare y pulsa «Craft it». La guía parte de su base, su rareza y los modificadores que tiene, y dice qué hacer para convertirlo en una pieza que pide tu plan:

1. **«Do now»**: el siguiente paso, con sus materiales y lo que cuesta.
2. **«Then copy it again…»**: qué puede salir, con qué probabilidad, y qué harás en cada caso.
3. **«If it goes well, next»**: los pasos que quedarían si va saliendo bien.
4. **«What your build wants on it»**: qué modificadores ya tiene (✓), cuáles ocupa un tier peor (✗), cuáles faltan (○) y cuáles no pueden salir en él (–).

Usa el material en el juego y **vuelve a copiar el objeto**: la guía se abre sola, ya con el resultado, y decide de nuevo. Mientras está abierta, el panel no se oculta solo y su atajo vuelve a leer el objeto; si no ha cambiado, lo cierra. Si el objeto ya tiene modificadores, cópialo con Ctrl+Alt+C: hace falta saber cuáles son prefijos y cuáles sufijos.

**Cuándo parar.** Elige el presupuesto para toda la pieza con «−» y «+» (o en «Settings», «Crafting budget per item»; 100 Exalted Orbs de entrada). La guía busca tantos modificadores como permita de media lo que queda, y avisa en estos casos:

| Aviso | Qué significa |
|---|---|
| «Go for 3 of 4 modifiers» | Con lo que queda es realista llegar a tres. Dice cuánto costaría otro más. |
| «Give up on this one and start over» | Sale más barato empezar con otra base que arreglar esta. |
| «Stop here» / «Stop: the budget is spent» | Otro modificador costaría más de lo que queda. Mira con «Compare with plan» si ya compensa llevarlo. |
| «Do not craft it with this budget» | No llega ni para el primero: mejor buscarlo en trade. |
| «Stop: it is done» | Tiene todo lo que puede tener. |

- **Los costes son medias**, no topes: con mala suerte se gasta bastante más. Se cuentan en Exalted Orbs («ex») según lo raro que es cada material, con la misma escala propia que las recetas, o con los precios de poe.ninja si activas «Choose recipes by price».
- **Lo gastado se deduce** comparando cada copia con la anterior. El texto no dice si el orbe era Greater ni si usaste un omen: si el cambio encaja con lo aconsejado, se cuenta lo aconsejado. Las bases nuevas del mismo tipo se suman a la misma pieza. «Reset» lo pone a cero, y se olvida al cerrar la app.
- Si el objeto sirve para varias piezas del plan, elige la que más modificadores pueda tener; «Another piece» cambia de una a otra.
- Cuenta con orbes de Transmutation, Augmentation, Regal, Exalted, Chaos y Annulment, sus omens de lado, las esencias y la profanación, cuyas probabilidades son aproximadas. También con los [recursos difíciles](#fracturar-reforjar-whittling-y-corromper) de abajo. Lo que solo sale de un Bloodmark o una aleación lo deja para el final.

#### Cuánto pedir según el nivel y la base

- **A niveles bajos basta con menos.** La guía acepta tiers peores según tu nivel: la mitad del valor que pide el plan hasta el nivel 20, cada vez más después y el valor entero desde el 75. Cada modificador dice desde qué valor basta. Se cambia con «Settle for less at low levels».
- **Las bases más raras merecen más intentos.** Se valoran por lo difícil que es encontrarlas, nunca por su precio de mercado, con la misma escala que los materiales. Se cambia con «Spend more on rarer bases»:

| Rareza | Qué bases | Presupuesto | Lo que cuenta otra igual |
|---|---|---|---|
| Common | Las que caen en cualquier zona | Un tercio | 0,25 ex |
| Uncommon | Nivel de objeto o nivel exigido de 65 o más | Dos tercios | 1 ex |
| Rare | Nivel de objeto 82 o más, o nivel exigido de 80; las que solo salen de un sitio concreto; las hechas en el Verisium Anvil; más de un 20 % de calidad | Entero | 3,75 ex |
| Very rare | Las que casi nunca caen, como Dusk Ring o Ancient Gauntlets; un hueco de runa de más; un 27 % de calidad | Entero | 15 ex |
| Extremely rare | Dos de esas cosas a la vez | Entero | 62,5 ex |

Una base que no sirve para la pieza (no puede salir la mitad de lo que pides o hay otras mucho mejores para tu nivel) se queda en un tercio, por rara que sea. Cuanto más rara es, más insiste la guía en arreglarla en vez de abandonarla. Qué tipos de base son raros sale de la lista «Exotic Bases» del filtro de NeverSink; los umbrales son nuestros, porque GGG no publica las probabilidades. Están en `base_rarity`, en `craft.py`.

#### Fracturar, reforjar, Whittling y corromper

La guía los propone solo cuando salen a cuenta:

- **Omen of Whittling** (con un Chaos Orb): quita el modificador de menor nivel. Se aconseja cuando ese es uno que sobra; en caso de empate, se cuenta como al azar.
- **Fracturing Orb**: bloquea para siempre un modificador al azar. Hacen falta cuatro que se puedan fracturar (los profanados no cuentan) y ninguno fracturado ya. La guía compara lo que costaría acabar según cuál salga.
- **Reforjar**: marca lo que sobra y lo cambia por modificadores al azar del mismo lado, fracturados. Se puede una sola vez y no en un objeto con algo fracturado. Si no llega a la meta, la guía cuenta con empezar otra base, aunque al volver a copiarlo mira si aún tiene arreglo.
- **Corromper** (Vaal Orb): solo al acabar, y como apuesta. Dice cuánto costaría hacer otro igual y lo desaconseja si no te queda para ello. Se quita con «Say when to corrupt». Las probabilidades, un cuarto por resultado y otras en joyería, son estimaciones de la comunidad: GGG no las publica.

Con seis modificadores y sin límite de presupuesto, el cálculo puede tardar unos segundos; el panel sigue respondiendo.

### Seguir el plan y marcar lo hecho

Arriba del todo está lo que importa ahora:

- **«Do now»**: lo que ya puedes hacer a tu nivel, con todo lo que hay que devolver, asignar, quitar o añadir y, si ayuda a decidir, el motivo. Lleva el primer paso de cada cosa (árbol, ascendencia, gemas, equipo…), para avanzar en varias a la vez, y al menos tres si los hay. Púlsalos para ir a su sitio en el plan.
- **«As you level up»**: en qué gastar cada uno de los próximos niveles, vayas por la fase que vayas: pasivas, gemas y piezas. Márcalos al llegar, sin tener que actualizar antes el personaje. Se enseñan cinco niveles; se cambia en «Settings», «Levels to plan ahead» (0 lo oculta).
- **«Progress»**: cuántos pasos llevas de todo el plan y cuánto de la build tiene ya tu personaje. Las notas del plan están plegadas en «What this plan takes into account».

Debajo, cada fase enseña cuánto llevas («3 of 5»), si está hecha («Done») o desde qué nivel se puede hacer. Solo se despliega la fase por la que vas; las demás, con su flecha. «Tick all» marca una fase entera, salvo lo pospuesto.

En cada paso puede poner:

| Texto | Qué significa |
|---|---|
| «First: X» | Conviene hacer antes otro paso: por ejemplo, devolver pasivas antes de gastar esos puntos, o conseguir la pieza antes que sus runas. |
| «Level 62» | Todavía no tienes el nivel. |
| «Optional» | Una pieza provisional cuando la de la build ya está a tu alcance: solo compensa si tardas en conseguirla. |
| «Not needed» | Has marcado otra pieza que ya cubre ese hueco. |
| «2 of 5» | Está a medias. Si además has pospuesto alguna parte, dice cuántas. |
| «Postponed» | Lo has dejado para más adelante, o necesita algo que has pospuesto («Postponed with: X»). |

**Marcar.** Las pasivas, gemas, runas y recompensas de un paso tienen cada una su casilla, así que puedes marcarlas según las consigues; con todas, el paso queda hecho. Las marcas se conservan aunque cambies el número de pasivas por fase. Al completar una fase, un aviso dice cuál es la siguiente y permite deshacerlo.

**Posponer.** El botón del reloj deja para más adelante un paso o una sola de sus partes (una pasiva, una gema…), en la ventana y en el panel sobre el juego. Lo pospuesto sale de «Do now», no te retiene en su fase y queda en la lista «Postponed» de la ventana, pero sigue contando como pendiente. Todo lo pospuesto, también lo arrastrado, se ve con una franja dorada. «Resume» o la flecha lo recuperan; marcarlo como hecho, también.

Al posponer algo se pospone también lo que lo necesita, que lo dice con «Postponed with: X» y vuelve solo al recuperarlo: las pasivas a las que se llega por ella, las runas de esa pieza, las pasivas que gastan los puntos de esa devolución, lo que sigue a esa prueba de ascendencia, o las piezas de la build y las pasivas con las que te faltarían atributos para llevar todo el equipo. También las piezas provisionales y las que solo dan resistencias, y los pasos de gemas que se quedarían sin los atributos que exigen al nivel al que el plan las cuenta; de varias opciones para un hueco, basta con que puedas llevar una. 

También se pospone lo que solo hacía falta para ello: si dejas para más adelante una pieza o una gema, los pasos que consiguen atributos para ella («Get +X to use…» y los cambios de atributo de tus pasivas) esperan con ella, salvo que los necesite otra cosa que sigue en el plan. Si hacen falta, pero menos, el paso dice cuánto basta por ahora. Las pasivas de la build no, porque la build las pide de todas formas.

Las gemas nunca detienen el árbol, porque siempre puedes usarlas a un nivel menor. El plan sigue contando con que harás lo pospuesto.

**Lo que se marca solo.** Al equipar un objeto en la app o actualizar el personaje en Path of Building, los pasos conseguidos desaparecen del plan y salen resumidos en «Achieved since you last looked», hasta que pulses «Got it».

**Marcas que no cuadran.** Si marcaste algo y el personaje, ya actualizado, sigue sin tenerlo, sale en «Check these again»: «Not done» quita la marca y «It is done» la conserva. La app solo pregunta si ha cambiado esa parte del personaje (el árbol, las gemas o ese hueco). Las pruebas de ascendencia y las recompensas de misiones no se pueden comprobar.

### Ver el plan sobre el juego

En «Builds», pulsa la estrella de una build para marcarla como objetivo de tu personaje. Después asigna un atajo a «Show or hide the plan»: muestra u oculta un panel con los pasos, independiente del de los objetos. Los dos pueden estar a la vez.

El panel se abre en «Do now»: lo que puedes hacer a tu nivel y, debajo, «As you level up», en qué gastar los próximos niveles. Las flechas recorren el plan entero, fase a fase, y «Do now» vuelve al principio. La barra es el avance de todo el plan. Las casillas son las mismas que en la ventana, y la flecha de cada paso muestra sus detalles. Al completar una fase pasa a la siguiente, con un botón para deshacerlo; se quita en «Settings», «Move on when a phase is done». No se oculta solo. Su posición se elige en «Settings».

### Saber si compensa llevar un objeto

Con una build marcada como objetivo, el botón «Compare with plan» del panel de un objeto dice si puedes llevarlo en algún momento del plan y si compensa, aunque sea de forma temporal. Sirve igual en la pestaña «Inspect».

La primera línea es el consejo:

| Consejo | Qué significa |
|---|---|
| «Worth wearing now» | Póntelo ya: mejora lo que llevas y no estorba al resto del plan. |
| «… until you get X» | Compensa mientras no consigas la pieza de la build. |
| «… but only until level 78» (o «until you equip X») | Compensa por un tiempo: después te faltarían atributos. Guarda tu pieza actual para volver a ponértela. |
| «Worth wearing from level 62» (o «after reassigning passives», «once you equip X») | Todavía no, pero sí más adelante. |
| «… only if you do not have X by then» | Cuando puedas llevarlo, la build ya usará otra pieza. |
| «You can wear it now, but it is not worth it» | Puedes llevarlo, pero nunca mejora lo que llevas. |
| «Your plan never gives you enough attributes to wear it» | Con este plan no podrás llevarlo; dice cuánto faltaría en el mejor momento. |

Debajo están el motivo y la comparación con tu pieza actual, hecha al nivel en que te lo pondrías. Para saber cuándo se puede llevar, recorre los niveles, los cambios de pasivas y las piezas que vienen en el plan, y mira en cada momento el nivel, los atributos y las manos libres. Si el objeto da atributos que te iban a faltar, cuenta a favor.

Para saber si compensa, tiene en cuenta, por orden:

1. **Las resistencias elementales** que te faltan para el objetivo, que sube durante la campaña.
2. **El daño**: la media de lo que cambian las habilidades de la build.
3. **La vida y el escudo de energía.**
4. **Los modificadores que pide la build** en ese hueco, comparados con los de tu pieza.

El resultado de la comparación es «Upgrade», «Not an upgrade», «Trade-off» (mejora una cosa y empeora otra; dice hacia dónde se inclina) o «About the same». En anillos y armas se valora cada hueco.

Debajo, «Estimated damage by skill» muestra cuánto cambia cada habilidad: primero las de la build, también las que aún no tienes, y después las demás. Con varios conjuntos de armas, cuenta el que más daño hace con ella; si cambias un arma, solo el suyo.

El daño y la vida son **estimaciones para comparar**, hechas con tu equipo, joyas y pasivas y las reglas de Path of Building. No cuentan gemas de asistencia, efectos condicionales («while on Low Life», «Recently»), precisión, penetración ni daño continuo, y no estiman esbirros ni ataques con escudo. Si el objeto tiene alguna línea de daño que no se cuenta, el panel lo avisa. Tampoco juzga armadura, evasión ni bloqueo. Para una cifra exacta, usa Path of Building.

Tampoco valora joyas, frascos ni «charms». El botón se quita en «Settings», «Compare with the plan».

### Comparar armas

«Compare weapons» enseña una lista con todos los huecos en los que cabe el arma: la mano principal y la otra, en cada conjunto. Junto a cada uno, cuánto cambia de media el daño de las habilidades de la build. Pulsa uno para ver:

- **«Weapon DPS»**: el de cada mano, antes y después. Path of Building no exporta el DPS, así que el de las armas importadas se calcula con su base, calidad y modificadores. El de las que copias del juego es el que muestra el juego.
- **«Estimated damage by skill»**: el daño por segundo de cada habilidad con ese conjunto, antes y después. Si con otro conjunto hace más, lo dice debajo.
- **«Show each hand»**: con dos armas, lo que hace cada una. Los ataques las alternan, así que el total es la media de las dos.

Si el arma necesita las dos manos, dice qué tendrías que quitarte. Las de dos manos solo se ofrecen en la otra mano si tus pasivas permiten llevar dos. El hueco que se abre de entrada es en el que más daño harías con ella.

Las cifras son estimaciones para comparar, con los mismos límites que en el apartado anterior. No hace falta tener una build como objetivo: sin ella, cuentan todas tus habilidades.

### Guardar un objeto para el plan

Si el objeto aporta algo, «Compare with plan» termina con «In your plan»: en qué hueco y cuándo encajaría, y el botón «Keep for your plan» para que el plan cuente con él. Pulsarlo otra vez lo quita. En el juego no cambia nada.

- **Ya puedes llevarlo:** el plan empieza por «Equip what you kept», y todo lo demás (resistencias, runas, piezas intermedias) se calcula con él puesto.
- **Exige más nivel u otras pasivas:** es un paso de la fase en la que podrás llevarlo.
- **Es la pieza que pide la build**, o una rara con todos sus modificadores: ocupa el lugar de su paso. Si no, es una pieza intermedia hasta conseguir la definitiva, también en «Save .build».
- **Te dejaría sin atributos** para llevar el resto, ahora o más adelante: no entra en el plan y dice cuánto falta, aunque el consejo sea llevarlo por un tiempo. Puedes guardarlo igualmente; entrará cuando sea posible.

Si guardas varios, el plan los combina: en cada hueco elige el que más aporta y solo añade otro para más adelante si lo mejora. La ventana del plan los muestra todos en «Items you kept», con el motivo de los que no encajan y un botón para quitarlos. Se guardan por personaje, sirven para cualquiera de sus builds y se van solos al equiparlos con la app. Si los equipas a través de Path of Building, quítalos tú.

Se desactiva en «Settings» con «Keep items for the plan»; los guardados no se pierden.

### Cómo se cuentan los puntos

Los puntos se cuentan por conjunto de armas, como en el juego: con cada uno valen las pasivas comunes y las suyas, y lo que gastas en un conjunto no resta a los otros. En cada conjunto se pueden especializar los puntos de misiones (hasta 24) y los que convierta tu ascendencia.

Límites:

- Si Path of Building repite una habilidad, porque al importar no borró las gemas anteriores, cuenta la última copia.
- La clase no se puede cambiar: si la build es de otra, un aviso lo indica y el plan solo se acerca a su árbol, sin la ascendencia.
- El coste en oro sale de los datos de Path of Building y es aproximado: cuenta todas las pasivas al mismo precio, también las de cada conjunto de armas.
- Los pasos para cambiar de ascendencia, los actos de las recompensas de resistencia y que una runa se pueda sustituir proceden de guías de la comunidad, no de GGG.
- Las resistencias son aproximadas: suman equipo, joyas, pasivas y misiones con el primer conjunto de armas, y restan la penalización de la campaña según tu nivel. No cuentan auras ni efectos condicionales. Tampoco lo que cambia la máxima solo a veces («while Shapeshifted»). La curva hasta el nivel 65 es propia de la app.
- La dificultad se mide por el nivel de objeto y el tier, no por el precio: un único de nivel bajo puede ser caro.
- Los requisitos de atributos siguen las reglas de Path of Building. No cuentan efectos condicionales ni joyas con radio. Lo que según ese cálculo ya no cumples al empezar se avisa en la primera fase, pero no condiciona los demás pasos. Al inspeccionar o equipar un objeto solo cuentan las gemas que llevas, a su nivel actual, no las que pide la build.
- El equipo se compara por el nombre de la pieza y los modificadores escritos en la build. El plan no calcula daño ni otras defensas, ni sabe qué piezas son mejores.
- El formato `.build` no incluye metagemas ni el tercer conjunto de armas; queda pendiente de que GGG lo amplíe. Las metagemas añadidas con «Customise» cuentan en el plan y «Save .build» las deja apuntadas en la descripción. El plan sí cuenta el tercer conjunto si aparece en la build, y «Customise» permite editarlo, pero «Save .build» lo omite y el planificador del juego puede ignorarlo. Los atributos de las pasivas genéricas solo aparecen si el autor los anotó.

Los datos del árbol son la exportación oficial de GGG, y los de gemas, runas, equipo y oro, de Path of Building. Van incluidos en la app: origen y licencias en [assets/tree-LICENSE.md](../assets/tree-LICENSE.md).
