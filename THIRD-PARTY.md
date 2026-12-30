# Material de terceros

El código de PathCompanion y sus gráficos propios se publican bajo GPL-3.0-or-later ([LICENSE](LICENSE)). El material de esta página **no está cubierto por esa licencia** y conserva la suya.

| Material | Archivos | Origen | Licencia |
|---|---|---|---|
| Textos y datos del juego | Datos de `assets/` (`.json` y `.tsv`) | Grinding Gear Games, a través de las fuentes de abajo | Propiedad de GGG; sin licencia explícita |
| Árbol de pasivas y recetas de las unciones | `assets/tree.tsv`, `assets/anoints.tsv`, `assets/treemap.tsv` | [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export), exportación oficial de GGG | El repositorio no indica licencia |
| Arte del árbol: iconos, marcos y retratos | `assets/art/` | La misma exportación oficial | Propiedad de GGG; el repositorio no indica licencia |
| Pesos de los modificadores | Dentro de `assets/mods.json` | Krakenbul, publicados por [PoE2DB](https://poe2db.tw/us/weightings) | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/): atribución, sin uso comercial y compartir igual |
| Modificadores, niveles, rangos y rutas de imágenes | `assets/mods.json`, `assets/craft.json`, `assets/pictures.tsv` | [repoe-fork](https://github.com/repoe-fork/poe2) | Repositorio MIT; no aclara los derechos sobre los datos |
| Gemas, equipo, runas, daño, recetas y filtros de trade | `assets/gems.tsv`, `supports.tsv`, `gemtext.tsv`, `gear.tsv`, `runes.tsv`, `augments.tsv`, `damage.tsv`, `granted.tsv`, `choices.tsv` y parte de `tree.tsv`, `mods.json` y `craft.json` | [Path of Building](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) | MIT (texto abajo) |
| Tier de los únicos, gemas de linaje y Liquid Emotions, y lista de bases raras | Dentro de `assets/sources.tsv` y de `src/pathcompanion/craft.py` | [NeverSink's Filter for PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) | MIT, Copyright (c) 2026 NeverSink; mismo texto que el de Path of Building |
| Filtro de objetos en sus siete niveles | `assets/filters/`, y dentro del filtro que crea la app | [NeverSink's Filter for PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) | MIT, Copyright (c) 2026 NeverSink ([texto](assets/filters/LICENSE)) |
| Qué suelta cada jefe | Dentro de `assets/sources.tsv` | Datos recogidos a mano de [Maxroll](https://maxroll.gg/poe2/resources/boss-loot-table-cheat-sheet), [ExileScope](https://exilescope.com/bosses/) y [GameSteed](https://www.gamesteed.org/guide/path-of-exile-2-all-lineage-support-gems) | Solo hechos del juego, con redacción propia; sus textos no se incluyen |

Las imágenes del equipo, las gemas, las divisas y los materiales no están en el repositorio: la app las descarga de [repoe-fork](https://repoe-fork.github.io/poe2/) (equipo y gemas, con las rutas de `assets/pictures.tsv`) y de [poe.ninja](https://poe.ninja) (divisas y materiales) al mostrarlas y las guarda en el equipo del usuario. Son propiedad de GGG, sin licencia explícita, y se retirarán si un titular lo pide.

Los archivos se han adaptado: se han seleccionado, combinado y convertido de formato con los programas `scripts/build_*.py`. Más detalles en [assets/mods-LICENSE.md](assets/mods-LICENSE.md) y [assets/tree-LICENSE.md](assets/tree-LICENSE.md).

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Retirada de contenido / Takedown requests

Si tienes derechos sobre algún material y quieres que se retire o se corrija su atribución, abre una incidencia en este repositorio indicando los archivos. Se retirará.

If you hold rights to any material included here and want it removed or its attribution corrected, please open an issue in this repository naming the files. It will be removed.

## Licencia MIT de Path of Building

    Copyright (c) 2016 David Gowor

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.


## Licencia MIT de repoe-fork

Su archivo de licencia no indica el titular; se reproduce tal como está publicado.

    Copyright <YEAR> <COPYRIGHT HOLDER>

El texto del permiso y de la exención de garantía es el mismo que el de Path of Building.
