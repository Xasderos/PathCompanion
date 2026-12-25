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
| Leer el log del juego | El usuario sabe qué se hace con los datos | Desactivado; requiere aprobación. Solo lectura y nunca puede disparar una acción en el juego |
| API oficial | Ver abajo | Bloqueada hasta tener registro |

## Overlay: condiciones que debe mantener

- El usuario copia el objeto con el Ctrl+C del propio juego. La app **nunca** envía esa tecla ni ninguna otra.
- Un segundo atajo manual, definido en el compositor, provoca una única lectura. Se descarta la autorrepetición de la tecla mantenida.
- Los atajos los gestiona niri. La app solo escribe su propio archivo de atajos, siempre con `repeat=false`, y no acepta los que taparían Ctrl+C o Ctrl+V. Para elegir uno, lee el teclado únicamente en su diálogo y con él enfocado.
- La ventana principal nunca lee el portapapeles: GGG lo limita a pulsaciones de tecla, así que no hay botones de lectura y el usuario pega con Ctrl+V.
- Sin vigilancia del portapapeles, temporizadores de lectura ni hooks globales de teclado. El único temporizador oculta nuestro panel.
- `inspect` solo usa el texto para mostrar el panel y lo que el usuario pida desde él (verlo en la ventana o guardarlo como equipado), sin volver a leer el portapapeles. También consulta su precio (ver «Precios»). `equip` guarda en la base de datos local el objeto que el usuario marca como equipado (aprobado el 2026-12-25) y no envía nada. Lo que no es un objeto se descarta.
- El panel es una superficie independiente del compositor (layer-shell). No se engancha al juego, no lee la pantalla y no recibe el teclado.
- El panel de un objeto acepta clics para sus propios controles (pedido por el usuario el 2026-12-25). Solo afectan a esta aplicación y a sus datos locales: nunca se reenvían al juego ni provocan acciones en él. Los avisos dejan pasar los clics.

## Importar el personaje desde Path of Building

Aprobado por el usuario el 2026-12-25. PoB obtiene el personaje por la API oficial con su propio registro; el usuario exporta un código y nuestra app lo lee en local.

- La app no inicia sesión, no contacta con GGG ni con PoB, y no lee los tokens ni la configuración de PoB.
- **Prohibido usar el `client_id` de PoB** o de cualquier otra app: sería suplantarla ante GGG.
- El código se lee del portapapeles una vez por orden manual.
- Con `link`, la app relee el archivo local de esa build si ha cambiado, solo cuando el usuario consulta o equipa un objeto, o abre la ventana principal o vuelve a ella. No provoca ninguna petición a GGG ni automatiza PoB: importar allí sigue siendo manual.
- `Settings.xml` de PoB contiene su sesión y no se abre nunca.
- Se trata como contenido no fiable: tamaño limitado y sin entidades XML.
- La mochila y el alijo de PoE2 no están en la API oficial. No se buscarán por otras vías.

## Precios: conexión a servicios de terceros

El usuario aprobó el 2026-12-25 que la app se conecte a internet para consultar precios. La app **no contacta con GGG**: solo con los dos servicios siguientes, que documentan una API para otras aplicaciones. La lista está en `net.py` y en el verificador.

| Servicio | Para qué | Condiciones que cumplimos |
|---|---|---|
| [poe.ninja](https://poe.ninja/docs/api) | Únicos, divisas y similares | Solo los endpoints de economía. Una descarga por lista y hora como máximo. La app se identifica; el usuario puede añadir un contacto |
| [StashSage](https://rheinze08.github.io/StashSage/) | Estimación de raros | Clave personal que pide el usuario. Máximo 30 consultas por minuto; se respeta `Retry-After` |

- A poe.ninja no se le envía el objeto. A StashSage se le envía su texto, sin la nota de precio, y nunca el personaje ni la cuenta.
- La búsqueda por modificadores (`search.py`) es local: compara los parecidos que ya ha devuelto StashSage y los objetos con nota de precio que el usuario ha inspeccionado. No hace peticiones propias.
- Esos objetos con nota se guardan solo en la base de datos local, un tiempo limitado, a partir de la misma lectura manual de `inspect` o de lo que el usuario pega. Se puede desactivar y borrar. Los parecidos de StashSage no se guardan en disco: no autoriza a redistribuir sus anuncios como conjunto de datos.
- La clave de StashSage se guarda en el llavero del sistema, nunca en la base de datos, logs ni git.
- Sin redirecciones ni reintentos en bucle. Cada consulta nace de un objeto que el usuario inspecciona o de abrir los ajustes. Se puede desactivar en «Ajustes».
- La API interna de la web de trade sigue prohibida, aunque la usen otras herramientas: GGG no la documenta y la aprobación del usuario no sustituye a una fuente oficial.
- StashSage entrena sus modelos con anuncios públicos de trade por su cuenta; no documenta si GGG se lo ha autorizado. Si el servicio cambia o GGG se pronuncia, se revisa.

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
