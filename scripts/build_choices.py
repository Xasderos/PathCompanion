"""Genera assets/choices.tsv, con lo que da cada opción de las pasivas que ofrecen varias, a partir de un archivo ya descargado. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_choices.py <tree.json>, el de la última versión del árbol en src/TreeData de PathOfBuilding-PoE2 (MIT).

Son recompensas de misiones, como los tatuajes del cuarto acto, y pasivas de ascendencia. Path of Building guarda cuál se eligió por su identificador.

Columnas: pasiva, identificador de la opción, su nombre y sus efectos separados por «; ».
"""
import json
import sys
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "choices.tsv"


def build(nodes):
    return [(int(key), option["effectId"], option["name"], "; ".join(" ".join(line.split()) for line in option.get("stats", [])))
            for key, node in nodes.items() if node.get("isMultipleChoiceVariant") for option in node["options"]]


if __name__ == "__main__":
    rows = sorted(build(json.loads(Path(sys.argv[1]).read_text("utf-8"))["nodes"]))
    OUTPUT.write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), "utf-8")
    print(f"{OUTPUT.name}: {len(rows)}")
