"""Genera assets/pictures.tsv, que dice dónde está la imagen de cada pieza de equipo y de cada gema. No contiene imágenes, no se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_pictures.py <carpeta>, con estos archivos de https://repoe-fork.github.io/poe2/ en la carpeta:
  base_items.json, uniques.json, skill_gems.json
Va después de build_tree.py: usa sus gemas. Columnas: nombre de la base o del único, o identificador de la gema; y ruta en ese sitio, sin «.webp».
Condiciones en docs/COMPLIANCE.md, «Imágenes del juego».
"""
import json
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
GEAR = ("Amulets", "Armours", "Belts", "Charms", "Flasks", "Jewels", "Offhand", "Quivers", "Rings", "Weapons")
BLANK = "Art/2DItems/Gems/New/BlankGem"  # gema sin dibujo: mejor el icono de la habilidad


def place(dds):
    return dds.removesuffix(".dds").replace(" ", "%20") if dds and dds.startswith("Art/") and dds.endswith(".dds") else ""


def look(entry):
    return place((entry.get("visual_identity") or {}).get("dds_file"))


def build(bases, uniques, skills, gems):
    """{nombre o identificador: ruta}. Si un nombre se repite, vale el primero que sale en el juego."""
    found = {}
    for entry in sorted(uniques.values(), key=lambda u: bool(u["is_alternate_art"])):
        if path := look(entry):
            found.setdefault(entry["name"], path)
    for entry in sorted(bases.values(), key=lambda b: b["release_state"] != "released"):
        path = look(entry)
        if path.startswith(tuple(f"Art/2DItems/{folder}/" for folder in GEAR)) and entry["name"]:
            found.setdefault(entry["name"], path)
    for key, gem in skills.items():
        name, path = key.rsplit("/", 1)[-1], look(bases.get(key, {}))
        if name in gems and (path := place(gem["icon_dds_file"]) or path if path in ("", BLANK) else path):
            found[name] = path
    return found


def main(folder):
    data = [json.loads((folder / f"{name}.json").read_text(encoding="utf-8")) for name in ("base_items", "uniques", "skill_gems")]
    gems = {line.split("\t")[0] for line in (ASSETS / "gems.tsv").read_text(encoding="utf-8").splitlines()}
    rows = [f"{name}\t{path}\n" for name, path in sorted(build(*data, gems).items())]
    (ASSETS / "pictures.tsv").write_text("".join(rows), encoding="utf-8")
    print(f"{len(rows)} imágenes")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
