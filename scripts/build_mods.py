"""Genera assets/mods.json a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_mods.py <carpeta> <AAAA-MM-DD>, con estos archivos en la carpeta:
  mods.min.json, mods_by_base.min.json, base_items.min.json   https://repoe-fork.github.io/poe2/
  poids-poe2db.json                                           repositorio ShigenoTV/Augur, tools/theorycraft/donnees
  TradeSiteStats.lua                                          PathOfBuilding-PoE2, src/Data
Licencias y atribución en assets/mods-LICENSE.md.
"""
import json
import re
import sys
from pathlib import Path

GROUPS = {"explicit", "fractured", "crafted", "desecrated", "implicit", "enchant", "rune"}
SKIPPED = re.compile(r"Hidden|Heist|Contracts|Blueprints|Fishing|Expedition|Memories|Ultimatum|Sentinels|Coin|Misc")
MAX_UNKNOWN = 0.15  # con más pesos sin medir, las probabilidades de esa base engañarían


def plain(text):
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text)


def weight_page(item_class, tags):
    page = item_class.replace(" ", "_")
    armour = next((t.removesuffix("_armour") for t in tags if re.fullmatch(r"(str|dex|int)(_(dex|int))*_armour", t)), "")
    return f"{page}_{armour}" if item_class in ("Body Armours", "Boots", "Gloves", "Helmets") else page


def build(folder, date):
    def read(name):
        return json.loads((folder / name).read_text("utf-8"))

    mods, by_base, base_items = read("mods.min.json"), read("mods_by_base.min.json"), read("base_items.min.json")
    weights = read("poids-poe2db.json")
    used, pools, bases, shared = {}, [], {}, set()
    for item_class, groups in by_base.items():
        if not item_class or SKIPPED.search(item_class):
            continue
        for tags, group in groups.items():
            page = weights["pages"].get(weight_page(item_class, tags.split(",")), {}).get("poids", {})
            pool = {}
            for kind in ("prefix", "suffix"):
                ladders = [sorted(tiers.items(), key=lambda t: t[1]) for tiers in group["mods"].get(kind, {}).values()]
                ladders = [[t for t in ladder if mods[t[0]].get("text")] for ladder in ladders]
                ladders = [ladder for ladder in ladders if ladder]
                count = sum(map(len, ladders))
                known = sum(name in page for ladder in ladders for name, _ in ladder)
                usable = count and known / count >= 1 - MAX_UNKNOWN
                pool[kind] = [[[name, page.get(name) if usable else None] for name, _ in ladder] for ladder in ladders]
                for ladder in ladders:
                    for name, level in ladder:
                        used[name] = [mods[name]["name"], level, plain(mods[name]["text"])]
            if not pool["prefix"] and not pool["suffix"]:
                continue
            # Los de un mismo grupo no pueden ir juntos en un objeto: solo interesa si hay más de uno en la base.
            groups = [group for ladders in pool.values() for ladder in ladders for group in set(mods[ladder[0][0]].get("groups", []))]
            shared |= {group for group in groups if groups.count(group) > 1}
            if pool not in pools:
                pools.append(pool)
            for base in group["bases"]:
                bases.setdefault(item_class, {})[base_items[base]["name"]] = pools.index(pool)

    stats = {group: {} for group in sorted(GROUPS)}
    lua = (folder / "TradeSiteStats.lua").read_text("utf-8")
    for stat, text in re.findall(r'\["id"\] = "([^"]+)",\s*\["text"\] = "((?:[^"\\]|\\.)*)"', lua):
        group = stat.split(".")[0]
        if group in GROUPS:
            text = text.replace("\\n", "\n").replace('\\"', '"')
            stats[group].setdefault(text, []).append(stat.removeprefix(group + "."))
    exclusive = {name: group for name in used for group in mods[name].get("groups", [])[:1] if group in shared}
    return {"date": date, "weights_date": weights["date_releve"], "mods": used, "exclusive": exclusive, "pools": pools, "bases": bases, "stats": stats}


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "assets" / "mods.json"
    data = build(Path(sys.argv[1]), sys.argv[2])
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(data['mods'])} modificadores, {len(data['pools'])} grupos de bases, {target.stat().st_size // 1024} KB")
