"""Genera assets/tree.tsv, assets/gems.tsv y assets/gear.tsv a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_tree.py <carpeta>, con estos archivos en la carpeta:
  data.json              exportación oficial del árbol: https://github.com/grindinggear/poe2-skilltree-export
  Gems.lua, Misc.lua, Skills/, Bases/ y Uniques/     PathOfBuilding-PoE2, src/Data
Origen y licencias en assets/tree-LICENSE.md. Columnas de cada tipo de fila en src/pathcompanion/passives.py.
"""
import json
import re
import sys
from pathlib import Path

FLAGS = {"isNotable": "n", "isKeystone": "k", "isJewelSocket": "j", "isGenericAttribute": "a", "isFree": "f", "isMultipleChoiceOption": "f",
         "isMastery": "m"}


def plain(text):
    text = re.sub(r"<[^<>{}]+>\{([^{}]*)\}", r"\1", text)
    return " ".join(re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text).split())


def stats(node):
    return "; ".join(plain(line) for text in node["stats"] for line in text.split("\n"))


def build_tree(data):
    nodes = {key: node for key, node in data["nodes"].items() if key != "root"}
    starts = {index: key for key, node in nodes.items() for index in node.get("classStartIndex", [])}
    rows = []
    for index, info in enumerate(data["classes"]):
        rows.append(("C", info["name"], starts[index]))
        for owner in (info, *info["ascendancies"]):
            for base, override in dict(owner.get("overridePairs") or {}).items():
                node = data["skillOverrides"].get(str(override)) or nodes.get(str(override))
                if node:
                    rows.append(("V", base, owner.get("id") or owner["name"], node["id"] or "", plain(node["name"]), stats(node)))
        for ascendancy in info["ascendancies"]:
            rows.append(("A", ascendancy["id"], ascendancy["name"], info["name"]))
    for key, node in nodes.items():
        flags = "".join(sorted({letter for flag, letter in FLAGS.items() if node.get(flag)}))
        flags += "s" * ("classStartIndex" in node or bool(node.get("isAscendancyStart")))
        flags += "w" * any("Gain an additional" in text and "Weapon Set]" in text for text in node["stats"])
        near = {n for n in (*node["out"], *node["in"]) if n in nodes and int(n) > int(key)}
        near |= {n for n in nodes[key]["out"] if n in nodes and key not in nodes[n]["in"]}
        needs = node.get("unlockConstraint", {}).get("nodes", [])
        rows.append(("N", key, node["id"] or "", node.get("ascendancyId") or "", flags, plain(node["name"]), stats(node),
                     ",".join(sorted(near, key=int)), ",".join(map(str, needs)), node.get("grantedPassivePoints") or 0,
                     node.get("weaponPassivePointsGranted") or 0))
    return rows


def build_gems(folder):
    skills = "".join(f.read_text("utf-8") for f in sorted((folder / "Skills").glob("*.lua")))
    levels = {}
    for name, body in re.findall(r'\nskills\["(\w+)"\] = \{(.*?)\n\}', skills, re.S):
        levels[name] = {int(n): int(level) for n, level in re.findall(r"\n\t\t\[(\d+)\] = \{[^\n]*?levelRequirement = (\d+)", body)}
    rows = {}
    for key, body in re.findall(r'\n\t\["([^"]+)"\] = \{(.*?)\n\t\}', (folder / "Gems.lua").read_text("utf-8"), re.S):
        def value(name):
            found = re.search(rf'\n\t\t{name} = "?([^",\n]*)', body)
            return found[1] if found else ""

        support = "support = true" in body
        kind = "s" if support else "m" if re.search(r"\bmeta = true", body) else ""
        level = 0 if support else levels.get(value("grantedEffectId"), {}).get(int(value("Tier") or 0), 0)
        game = value("gameId").rsplit("/", 1)[-1]
        rows[game] = (game, value("name"), kind, level)
        rows.setdefault(key.rsplit("/", 1)[-1], (key.rsplit("/", 1)[-1], value("name"), kind, level))
    return sorted(rows.values())


def build_respec(folder):
    """Oro por devolver una pasiva a cada nivel, y cuántas veces más cuesta una de ascendencia."""
    text = (folder / "Misc.lua").read_text("utf-8")
    prices = re.search(r"goldRespecPrices = \{([^}]*)\}", text)[1].replace(" ", "").strip(",")
    return [("R", prices, re.search(r'"AscendancyRespecCost"\] = (\d+)', text)[1])]


def build_gear(folder):
    """Nivel que exige cada base y cada objeto único, sin los que no exigen ninguno."""
    levels = {}
    for file in sorted((folder / "Bases").glob("*.lua")):
        for body in re.findall(r'itemBases\["[^"]+"\] = \{(.*?)\n\}', file.read_text("utf-8"), re.S):
            level = re.search(r"req = \{[^}]*level = (\d+)", body)
            name = re.search(r'\tname = "([^"]+)"', body)[1]
            levels[name] = min(levels.get(name, 100), int(level[1]) if level else 0)
    uniques = {}
    for file in sorted((folder / "Uniques").rglob("*.lua")):
        for text in re.findall(r"\[\[\n(.*?)\]\]", file.read_text("utf-8"), re.S):
            lines = text.splitlines()
            bases = [line.rpartition("}")[2] for line in lines[1:4]]
            own = [int(n) for n in re.findall(r"^(?:Requires Level|LevelReq:?) (\d+)", text, re.M)]
            uniques[lines[0]] = max([levels[b] for b in bases if b in levels][-1:] + own, default=0)
    return sorted((name, level) for name, level in (levels | uniques).items() if level)


if __name__ == "__main__":
    source, assets = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "assets"
    for name, rows in (("tree.tsv", build_tree(json.loads((source / "data.json").read_text("utf-8"))) + build_respec(source)),
                       ("gems.tsv", build_gems(source)), ("gear.tsv", build_gear(source))):
        (assets / name).write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), "utf-8")
        print(f"{name}: {len(rows)} filas, {(assets / name).stat().st_size // 1024} KB")
