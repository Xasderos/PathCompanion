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
- No debilites `scripts/check-compliance.ts`, los hooks ni `.claude/settings.json` para que pase un cambio. Ampliar lo permitido exige fuente oficial, actualizar `docs/COMPLIANCE.md` y aprobación explícita del usuario.

## Estado: fase 0

Solo local. No hay código de red ni lectura de logs, y el verificador lo impide.

## Técnica

- Node 26 ejecutando TypeScript directamente (solo sintaxis de tipos borrable) y `node:sqlite`. Cero dependencias npm; añadir una requiere aprobación.
- Base de datos: `data/pathcompanion.db` (fuera de git). Esquema en `db/migrations/NNN_nombre.sql`.
- Una migración ya aplicada no se edita: se crea otra. El migrador comprueba su hash.

## Comandos

- `npm run db:migrate` crea o actualiza la base de datos
- `npm run check` pasa el verificador de cumplimiento
- `npm test` pasa el verificador y los tests
