"""Genera assets/granted.tsv, con las habilidades con nivel propio que da cada base y cada único, a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_granted.py <carpeta>, con Bases/ y Uniques/ de PathOfBuilding-PoE2, src/Data (MIT), en la carpeta.

Las que no dicen su nivel («Parry», «Raise Shield»…) suben con el personaje y no hacen falta aquí.

Columnas: nombre de la base o del único, y sus habilidades separadas por «|».
"""
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
GRANTS = re.compile(r"Grants Skill: Level \(?[\d-]+\)? ([^\n\"\\]+)")


def skills(text):
    return list(dict.fromkeys(name.strip() for name in GRANTS.findall(text)))


def main(folder):
    found = {}
    for path in sorted((folder / "Bases").glob("*.lua")):
        for block in path.read_text(encoding="utf-8").split("\nitemBases[")[1:]:
            name = re.search(r'\bname = "([^"]+)"', block) or re.match(r'"([^"]+)"', block)
            if granted := skills(block):
                found.setdefault(name[1], []).extend(granted)
    for path in sorted((folder / "Uniques").rglob("*.lua")):
        for block in re.findall(r"\[\[\n?(.*?)\]\]", path.read_text(encoding="utf-8"), re.DOTALL):
            if granted := skills(re.sub(r"\{[^{}]*\}", "", block)):
                found.setdefault(block.partition("\n")[0].strip(), []).extend(granted)
    rows = [f"{name}\t{'|'.join(dict.fromkeys(names))}\n" for name, names in sorted(found.items())]
    (ASSETS / "granted.tsv").write_text("".join(rows), encoding="utf-8")
    print(f"{len(rows)} items")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
