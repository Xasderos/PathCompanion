"""Genera assets/craft.json a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_craft.py <carpeta> <AAAA-MM-DD>, después de build_mods.py, con estos archivos en la carpeta:
  mods.min.json, base_items.min.json                  https://repoe-fork.github.io/poe2/
  Essence.lua, ModVeiled.lua, ModBloodmarked.lua      PathOfBuilding-PoE2, src/Data
Licencias y atribución en assets/mods-LICENSE.md.
"""
import json
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
CLASSES = {
    "Helmet": "Helmets", "Body Armour": "Body Armours", "Gloves": "Gloves", "Boots": "Boots", "TowerShield": "Tower Shields",
    "Buckler": "Bucklers", "Focus": "Foci", "Targe": "Targes", "CrestShield": "Crest Shields", "Belt": "Belts", "Ring": "Rings",
    "Amulet": "Amulets", "Quiver": "Quivers", "Flail": "Flails", "Spear": "Spears", "Crossbow": "Crossbows", "Bow": "Bows",
    "One Hand Mace": "One Hand Maces", "Two Hand Mace": "Two Hand Maces", "One Hand Sword": "One Hand Swords",
    "Two Hand Sword": "Two Hand Swords", "One Hand Axe": "One Hand Axes", "Two Hand Axe": "Two Hand Axes", "Dagger": "Daggers",
    "Claw": "Claws", "Talisman": "Talismans", "TrapTool": "Traps", "Warstaff": "Quarterstaves", "Sceptre": "Sceptres",
    "Staff": "Staves", "Wand": "Wands"}
# Se usan sobre objetos raros, como las Perfect.
CORRUPTED = {f"Essence of {name}" for name in ("Hysteria", "Delirium", "Horror", "Insanity", "the Abyss", "the Breach")}
LORDS = {"ulaman_mod": "Ulaman", "amanamu_mod": "Amanamu", "kurgal_mod": "Kurgal"}


def plain(text):
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text)


def lua_mods(text):
    """Los modificadores con tipo de un archivo de Path of Building."""
    for line in text.splitlines():
        found = re.search(r'\{ type = "(Prefix|Suffix)", affix = "[^"]*", (.*?), statOrder = .*? level = (\d+),', line)
        if not found:
            continue
        keys, amounts, tags = (re.search(rf"{key} = \{{(.*?)\}}", line)[1] for key in ("weightKey", "weightVal", "modTags"))
        yield {"side": found[1].lower(), "lines": re.findall(r'"((?:[^"\\]|\\.)*)"', found[2]), "level": int(found[3]),
               "spawn": list(zip(re.findall(r'"([^"]+)"', keys), map(int, re.findall(r"\d+", amounts)))),
               "lord": next((name for tag, name in LORDS.items() if f'"{tag}"' in tags), "")}


def fits(mod, tags):
    # Cuenta la primera etiqueta que tenga la base, como en el juego.
    return next((amount > 0 for key, amount in mod["spawn"] if key in tags), False)


def build(folder, date):
    def read(name):
        return (folder / name).read_text("utf-8")

    mods, base_items = json.loads(read("mods.min.json")), json.loads(read("base_items.min.json"))
    known = json.loads((ASSETS / "mods.json").read_text("utf-8"))
    essences = {}
    for name, given in re.findall(r'name = "([^"]+)", type = "[^"]+", tierLevel = \d+, mods = \{(.*?)\}', read("Essence.lua")):
        for item_class, mod in re.findall(r'\["([^"]+)"\] = "([^"]+)"', given):
            info = mods.get(mod, {})
            if info.get("text"):
                essences.setdefault(CLASSES[item_class], []).append(
                    [name, name.startswith("Perfect ") or name in CORRUPTED, mod, info["generation_type"], plain(info["text"]).split("\n")])

    sources = {"desecrated": list(lua_mods(read("ModVeiled.lua"))), "bloodforged": list(lua_mods(read("ModBloodmarked.lua")))}
    tags = {info["name"]: set(info["tags"]) for info in base_items.values() if info.get("release_state") != "unreleased"}
    pools, bases = [], {}
    for item_class in CLASSES.values():
        for base in known["bases"].get(item_class, {}):
            pool = {source: [[m["side"], m["level"], m["lord"], m["lines"]] for m in found if fits(m, tags.get(base, ()))]
                    for source, found in sources.items()}
            if pool not in pools:
                pools.append(pool)
            bases.setdefault(item_class, {})[base] = pools.index(pool)
    alloys = [[info["generation_type"], plain(info["text"]).split("\n")] for mod, info in mods.items()
              if mod.startswith("Alloy") and info.get("text") and info["generation_type"] in ("prefix", "suffix")]
    return {"date": date, "essences": essences, "pools": pools, "bases": bases, "alloys": alloys}


if __name__ == "__main__":
    data = build(Path(sys.argv[1]), sys.argv[2])
    target = ASSETS / "craft.json"
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(f"{sum(map(len, data['essences'].values()))} esencias por clase, {len(data['pools'])} grupos de bases, "
          f"{len(data['alloys'])} de aleaciones, {target.stat().st_size // 1024} KB")
