"""Prepara el arte oficial del árbol de pasivas a partir de la exportación de GGG ya descargada. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_art.py <carpeta de poe2-skilltree-export>
Genera assets/treemap.tsv (posiciones, enlaces y recortes) y assets/art/ (iconos, marcos y retratos). Origen en assets/tree-LICENSE.md.
"""
import json
import math
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FRAMES = {"frame:KeystoneFrame": "keystone", "frame:NotableFrame": "notable", "frame:JewelFrame": "jewel",
          "frame:AscendancyFrameNotable": "asc-notable", "frame:AscendancyFrameNormal": "asc-normal"}
STATES = {"Unallocated": "off", "CanAllocate": "near", "Allocated": "on"}
SMALL = {"frame:PSSkillFrame": "normal.off", "frame:PSSkillFrameHighlighted": "normal.near", "frame:PSSkillFrameActive": "normal.on",
         "frame:AscendancyStartNode": "start.on"}
PORTRAIT = 560


def rect(frame):
    return tuple(frame["frame"][k] for k in "xywh")


def arc(centre, start, end):
    """(x, y, radio, ángulo inicial, ángulo final) por el lado corto, en el sentido de cairo."""
    x, y = centre
    first, last = (math.atan2(n["y"] - y, n["x"] - x) for n in (start, end))
    if (last - first) % math.tau > math.pi:
        first, last = last, first
    return round(x), round(y), round(math.hypot(start["x"] - x, start["y"] - y)), f"{first:.3f}", f"{first + (last - first) % math.tau:.3f}"


def main(source):
    data = json.loads((source / "data.json").read_text("utf-8"))
    art = ROOT / "assets" / "art"
    art.mkdir(exist_ok=True)
    rows, icons = [], {}
    for name, frame in json.loads((source / "assets/skills.json").read_text())["frames"].items():
        kind, icon = name.split(":", 1)
        icons.setdefault(icon, len(icons))
        rows.append(("I", icons[icon], kind.removesuffix("Active"), *rect(frame)))
    frames = json.loads((source / "assets/frame.json").read_text())["frames"]
    for name, frame in frames.items():
        key = SMALL.get(name) or next((f"{FRAMES[p]}.{STATES[name.removeprefix(p)]}" for p in FRAMES if name.removeprefix(p) in STATES), None)
        if key:
            rows.append(("F", key, *rect(frame)))
    nodes = {key: node for key, node in data["nodes"].items() if key != "root"}
    for key, node in nodes.items():
        rows.append(("N", key, round(node["x"]), round(node["y"]), icons.get(node["icon"], "")))
    for key, node in nodes.items():
        arcs = {c["to"]: c for c in node.get("connections", [])}
        for other in node["out"]:
            end = nodes.get(other)
            if not end or node.get("hideConnection") or end.get("hideConnection"):
                continue
            centre = None
            if arcs.get(other, {}).get("orbit"):
                centre = arcs[other]["orbitX"], arcs[other]["orbitY"]
            elif node["group"] == end["group"] and node["orbit"] == end["orbit"] and node["orbit"]:
                group = data["groups"][str(node["group"])]
                centre = group["x"], group["y"]
            rows.append(("E", key, other, *(arc(centre, node, end) if centre else [""] * 5)))
    (ROOT / "assets/treemap.tsv").write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), "utf-8")

    Image.open(source / "assets/skills.webp").convert("RGB").save(art / "skills.jpg", quality=90)
    Image.open(source / "assets/frame.webp").convert("RGBA").save(art / "frame.png", optimize=True)
    for file in sorted((source / "assets").glob("background-*.json")):
        image = Image.open(file.with_suffix(".webp")).convert("RGBA")
        for name, frame in json.loads(file.read_text())["frames"].items():
            owner, number = name.removeprefix("class").split(":Class")
            x, y, w, h = rect(frame)
            part = image.crop((x, y, x + w, y + h)).resize((PORTRAIT, PORTRAIT), Image.LANCZOS)
            flat = Image.new("RGB", part.size, (11, 10, 8))
            flat.paste(part, mask=part)
            flat.save(art / f"{owner}{number if number != '0' else ''}.jpg", quality=84)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
