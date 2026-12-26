# Origen y licencia de mods.json y craft.json

`mods.json` lo genera `scripts/build_mods.py` y **no comparte licencia con el resto del repositorio**. Reúne:

- **Modificadores, niveles y rangos**: [repoe-fork](https://repoe-fork.github.io/poe2/), con licencia MIT en su repositorio, que no aclara los derechos sobre los datos.
- **Pesos**: estimados por **Krakenbul** y publicados por [PoE2DB](https://poe2db.tw/us/weightings) (© 2014-2026 PoE2DB), con
  licencia [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). Tomados de la recopilación de
  [Augur](https://github.com/ShigenoTV/Augur). Solo se conservan los valores de cada modificador y los de las bases con al menos el 85% medido.
- **Identificadores de los filtros de trade**: `TradeSiteStats.lua` de
  [Path of Building](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2).

`craft.json` lo genera `scripts/build_craft.py` con las mismas reservas: los modificadores de esencias, profanación, Bloodmarks y
aleaciones salen de repoe-fork y de `Essence.lua`, `ModVeiled.lua` y `ModBloodmarked.lua` de Path of Building. No contiene pesos.
No se usan datos de Craft of Exile, que no publica una API ni una licencia para reutilizarlos.

Los pesos exigen mantener esta atribución, no permiten uso comercial y obligan a compartir igual los datos derivados.
Los pesos son estimaciones de la comunidad: no salen de los archivos del juego y GGG no los publica.
Los datos del juego son propiedad de Grinding Gear Games. Este proyecto no está afiliado a GGG ni cuenta con su aprobación.
Resumen de todo el material ajeno, avisos de licencia y cómo pedir su retirada: [THIRD-PARTY.md](../THIRD-PARTY.md).
