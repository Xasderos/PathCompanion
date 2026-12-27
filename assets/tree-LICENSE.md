# Origen y licencia de tree.tsv, anoints.tsv, treemap.tsv, art/, gems.tsv, supports.tsv, gemtext.tsv, gear.tsv, runes.tsv, augments.tsv, sources.tsv, granted.tsv, choices.tsv y damage.tsv

Los generan `scripts/build_tree.py`, `scripts/build_sources.py`, `scripts/build_granted.py`, `scripts/build_choices.py`, `scripts/build_gemtext.py` y `scripts/build_art.py`, y **no comparten licencia con el resto del repositorio**. Versión de los datos: PoE2 1.0.1.

- **`tree.tsv`** (pasivas, efectos y conexiones): exportación oficial de GGG,
  [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export).
- **`anoints.tsv`** (receta de cada unción): la misma exportación.
- **`treemap.tsv`** (posiciones y recortes) y **`art/`** (iconos, marcos y retratos): la misma exportación, adaptada con `scripts/build_art.py`. Su
  repositorio no indica licencia; el arte es propiedad de Grinding Gear Games.
- **`gems.tsv`** (nombre, nivel, familia, tier y atributos de cada gema), **`supports.tsv`** (tipos de habilidad que admite cada gema de asistencia), **`gemtext.tsv`** (descripción y efectos de cada gema), **`gear.tsv`** (nivel y atributos que exige cada base, y base y modificadores
  de cada único), **`runes.tsv`** (runas de resistencia elemental), **`augments.tsv`** (lo que da cada runa, núcleo o ídolo en cada pieza), **`damage.tsv`** (daño de armas y habilidades), **`granted.tsv`** (habilidades que da cada base y cada único), **`choices.tsv`** (lo que da cada opción de las pasivas que ofrecen varias) y, en `tree.tsv`, el oro que cuesta devolver una pasiva (fila `R`): datos de
  [Path of Building](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2).
- **`sources.tsv`** (tier y procedencia de cada único, gema de linaje y Liquid Emotion): los tiers, de [NeverSink's Filter for PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) (MIT). Qué suelta cada jefe
  son datos recogidos a mano, con redacción propia, y contrastados en [Maxroll](https://maxroll.gg/poe2/resources/boss-loot-table-cheat-sheet), [ExileScope](https://exilescope.com/bosses/) y
  [GameSteed](https://www.gamesteed.org/guide/path-of-exile-2-all-lineage-support-gems); los que ya no se consiguen, de Path of Building.

Los datos del juego son propiedad de Grinding Gear Games. Este proyecto no está afiliado a GGG ni cuenta con su aprobación.
Resumen de todo el material ajeno, avisos de licencia y cómo pedir su retirada: [THIRD-PARTY.md](../THIRD-PARTY.md).
