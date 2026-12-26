# Origen y licencia de tree.tsv, treemap.tsv, art/, gems.tsv, supports.tsv, gemtext.tsv, gear.tsv, runes.tsv y damage.tsv

Los generan `scripts/build_tree.py`, `scripts/build_gemtext.py` y `scripts/build_art.py`, y **no comparten licencia con el resto del repositorio**. Versión de los datos: PoE2 1.0.1.

- **`tree.tsv`** (pasivas, efectos y conexiones): exportación oficial de GGG,
  [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export).
- **`treemap.tsv`** (posiciones y recortes) y **`art/`** (iconos, marcos y retratos): la misma exportación, adaptada con `scripts/build_art.py`. Su
  repositorio no indica licencia; el arte es propiedad de Grinding Gear Games.
- **`gems.tsv`** (nombre, nivel, familia, tier y atributos de cada gema), **`supports.tsv`** (tipos de habilidad que admite cada gema de asistencia), **`gemtext.tsv`** (descripción y efectos de cada gema), **`gear.tsv`** (nivel y atributos que exige cada base, y base y modificadores
  de cada único), **`runes.tsv`** (runas de resistencia elemental), **`damage.tsv`** (daño de armas y habilidades) y, en `tree.tsv`, el oro que cuesta devolver una pasiva (fila `R`): datos de
  [Path of Building](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2).

Los datos del juego son propiedad de Grinding Gear Games. Este proyecto no está afiliado a GGG ni cuenta con su aprobación.
Resumen de todo el material ajeno, avisos de licencia y cómo pedir su retirada: [THIRD-PARTY.md](../THIRD-PARTY.md).
