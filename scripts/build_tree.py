"""Genera assets/tree.tsv, anoints.tsv, gems.tsv, supports.tsv, gear.tsv, runes.tsv, augments.tsv y damage.tsv a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_tree.py <carpeta>, con estos archivos en la carpeta:
  data.json              exportación oficial del árbol: https://github.com/grindinggear/poe2-skilltree-export
  Gems.lua, Misc.lua, ModRunes.lua, Skills/, Bases/ y Uniques/     PathOfBuilding-PoE2, src/Data
Origen y licencias en assets/tree-LICENSE.md. Columnas de cada tipo de fila en src/pathcompanion/passives.py.
"""
import json
import re
import sys
from pathlib import Path

FLAGS = {"isNotable": "n", "isKeystone": "k", "isJewelSocket": "j", "isGenericAttribute": "a", "isFree": "f", "isMultipleChoiceOption": "f",
         "isMastery": "m"}

METADATA = re.compile(r"(Selected |Has )?(Alt )?Variant|(Version|League|Source|Limited to|Sockets|Radius|LevelReq|Base Type Id|Implicits): |Requires Level")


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
        rows.append(("C", info["name"], starts[index], *(info[f"base_{a}"] for a in ("str", "dex", "int"))))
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


def build_anoints(data):
    """Pasiva y sus tres emociones, en el orden en que se ponen."""
    return [(key, *(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", emotion) for emotion in node["recipe"]))
            for key, node in sorted(data["nodes"].items()) if node.get("recipe")]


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
        # Las de linaje («lineage») no se graban con gemas sin tallar.
        kind = "l" if support and re.search(r"\blineage = true", body) else "s" if support else "m" if re.search(r"\bmeta = true", body) else ""
        level = 0 if support else levels.get(value("grantedEffectId"), {}).get(int(value("Tier") or 0), 0)
        folder_name, game = value("gameId").rsplit("/", 1)
        # La familia agrupa las que hacen lo mismo; el tier es el de la gema sin tallar que hace falta (0: ninguna).
        # Peso de cada atributo en lo que exige y nivel de personaje que pide cada nivel de la gema: de ahí sale el requisito.
        weights = ",".join(re.search(rf"req{a} = (\d+)", body)[1] if f"req{a} = " in body else "0" for a in ("Str", "Dex", "Int"))
        needs = levels.get(value("grantedEffectId"), {}) if not support else {}
        details = (value("name"), kind, level, value("gemFamily") if support else "", int(value("Tier") or 0) if support else 0, weights,
                   ",".join(str(needs.get(n, 0)) for n in range(1, max(needs, default=0) + 1)))
        rows[game] = (game, *details, folder_name.rsplit("/", 1)[-1])
        other = key.rsplit("/", 1)[-1]
        rows.setdefault(other, (other, *details, ""))
    return sorted(rows.values())


def build_supports(folder):
    """Con qué habilidades sirve cada gema de asistencia. Filas:

    A, gema, tipos de una de sus habilidades, tipos de sus esbirros
    S, gema de asistencia o metagema, tipos que exige, que excluye y que añade, y 1 si no mira los de los esbirros
    =, otro nombre de una gema, el del juego
    Lo que se exige y se excluye son expresiones en notación polaca inversa, con AND, OR y NOT.
    """
    effects = {}
    for file in sorted((folder / "Skills").glob("*.lua")):
        effects.update(re.findall(r'\nskills\["(\w+)"\] = \{\n(.*?)\n\}', file.read_text("utf-8"), re.S))

    def types(body, field):
        found = re.search(rf"\n\t{field} = \{{(.*?)\}}", f"\n{body}")
        return re.findall(r"SkillType\.(\w+)", found[1]) if found else []

    used = {t for body in effects.values() if "\tsupport = true" in body for field in ("requireSkillTypes", "excludeSkillTypes") for t in types(body, field)}
    rows = {}
    for key, body in re.findall(r'\n\t\["([^"]+)"\] = \{\n(.*?)\n\t\}', (folder / "Gems.lua").read_text("utf-8"), re.S):
        fields = dict(re.findall(r'\t(\w+) = "([^"]*)"', body))
        game, other = fields["gameId"].rsplit("/", 1)[-1], key.rsplit("/", 1)[-1]
        if other != game:
            rows["=", other, game] = None
        for name in (fields[k] for k in fields if k.startswith(("grantedEffectId", "additionalGrantedEffectId"))):
            effect = effects.get(name, "")
            if "\tsupport = true" in effect:
                rows["S", game, *(",".join(types(effect, f"{kind}SkillTypes")) for kind in ("require", "exclude")),
                     ",".join(t for t in types(effect, "addSkillTypes") if t in used), int("ignoreMinionTypes = true" in effect)] = None
            elif effect and "cannotBeSupported = true" not in effect and "\tsupport = true" not in body:
                rows["A", game, *(",".join(t for t in types(effect, field) if t in used) for field in ("skillTypes", "minionSkillTypes"))] = None
    return sorted(rows)


def build_respec(folder):
    """Oro por devolver una pasiva a cada nivel, y cuántas veces más cuesta una de ascendencia."""
    text = (folder / "Misc.lua").read_text("utf-8")
    prices = re.search(r"goldRespecPrices = \{([^}]*)\}", text)[1].replace(" ", "").strip(",")
    return [("R", prices, re.search(r'"AscendancyRespecCost"\] = (\d+)', text)[1])]


def build_gear(folder):
    """(nombre, nivel que exige, base, modificadores, atributos que exige) de cada base y objeto único.

    La base y los modificadores, solo en los únicos; los atributos, solo en las bases.
    """
    levels, needs = {}, {}
    for file in sorted((folder / "Bases").glob("*.lua")):
        for body in re.findall(r'itemBases\["[^"]+"\] = \{(.*?)\n\}', file.read_text("utf-8"), re.S):
            level = re.search(r"req = \{[^}]*level = (\d+)", body)
            name = re.search(r'\tname = "([^"]+)"', body)[1]
            levels[name] = min(levels.get(name, 100), int(level[1]) if level else 0)
            values = re.search(r"req = \{([^}]*)\}", body)
            values = dict(re.findall(r"(str|dex|int) = (\d+)", values[1])) if values else {}
            if values:  # con el mismo nombre, el requisito más alto
                needs[name] = tuple(map(max, needs.get(name, (0, 0, 0)), (int(values.get(a, 0)) for a in ("str", "dex", "int"))))
    uniques = {}
    for file in sorted((folder / "Uniques").rglob("*.lua")):
        for text in re.findall(r"\[\[\n(.*?)\]\]", file.read_text("utf-8"), re.S):
            lines = text.splitlines()
            bases = [line.rpartition("}")[2] for line in lines[1:4]]
            own = [int(n) for n in re.findall(r"^(?:Requires Level|LevelReq:?) (\d+)", text, re.M)]
            found = [b for b in bases if b in levels]
            uniques[lines[0]] = max([levels[b] for b in found][-1:] + own, default=0), *found[-1:], unique_mods(lines)
    rows = {name: (level,) for name, level in levels.items() if level or name in needs} | {name: values for name, values in uniques.items() if len(values) == 3}
    return sorted((name, *(*values, "", "")[:3], ",".join(map(str, needs.get(name, ()))) if len(values) == 1 else "") for name, values in rows.items())


def unique_mods(lines):
    """Modificadores de la variante actual, que es la última, sin los implícitos de la base."""
    start = next((i for i, line in enumerate(lines) if line.startswith("Implicits: ")), 1)
    implicits = int(lines[start].split()[1]) if start > 1 else 0
    current = str(sum(line.startswith("Variant: ") for line in lines))
    found = []
    for line in lines[start + 1 + implicits:]:
        if METADATA.match(line):
            continue
        variant = re.search(r"\{variant:([\d,]+)\}", line)
        if not variant or current in variant[1].split(","):
            found.append(re.sub(r"\{[^{}]*\}", "", line).strip())
    return " | ".join(filter(None, found))


def build_runes(folder):
    """(elemento, nivel, resistencia en armadura, nombre) de las runas de resistencia elemental."""
    rows = []
    for name, body in re.findall(r'\n\t\["([^"]*(?:Desert|Glacial|Storm) Rune)"\] = \{(.*?)\n\t\},', (folder / "ModRunes.lua").read_text("utf-8"), re.S):
        armour = re.search(r'\["armour"\] = \{(.*?)\n\t\t\}', body, re.S)[1]
        value, element = re.search(r'"\+(\d+)% to (\w+) Resistance"', armour).groups()
        rows.append((element, int(re.search(r"levelReq = (\d+)", armour)[1]), int(value), name))
    return sorted(rows)


GRADES = ("Lesser", "", "Greater", "Perfect")


def build_augments(folder):
    """Lo que da cada runa, núcleo o ídolo en cada tipo de pieza: (nombre, familia, grado, nivel, tipo de pieza, líneas).

    El grado va de 1, las «Lesser», a 4, las «Perfect»; 0 si no tiene varios.
    """
    found = re.findall(r'\n\t\["([^"]+)"\] = \{(.*?)\n\t\},', (folder / "ModRunes.lua").read_text("utf-8"), re.S)
    names, rows = {name for name, _ in found}, []
    for name, body in found:
        first, _, rest = name.partition(" ")
        family = rest if first in GRADES and f"Lesser {rest}" in names else name
        grade = GRADES.index(first if family == rest else "") + 1 if f"Lesser {family}" in names else 0
        for kind, part in re.findall(r'\n\t\t\["([^"]+)"\] = \{(.*?)\n\t\t\}', body, re.S):
            lines = re.findall(r'\n\t+"([^"]+)",', part.partition("statOrder")[0])
            rows.append((name, family, grade, int(re.search(r"levelReq = (\d+)", part)[1]), kind, " | ".join(lines)))
    return sorted(rows)


TYPES = ("Physical", "Fire", "Cold", "Lightning", "Chaos")
SKILL_TYPES = {"Attack", "Spell", "Melee", "Projectile", "Area", "Minion", "Slam", "Strike", "Warcry", "Totem", "Trap", "Triggered", "Bow", "Spear", *TYPES}


def build_damage(folder):
    """Datos para estimar el daño. Filas:

    W, base del arma, daño medio de cada tipo, crítico base, ataques por segundo
    S, identificador de la gema, attack o spell, tipos, armas que admite, 1 si tiene recuperación, crítico base,
       conversiones (tipo:% del físico, o +tipo:% de todo o tipo+:% del físico como extra) y daño por nivel: multiplicador del arma, o tipo:media
    """
    rows = []
    for file in sorted((folder / "Bases").glob("*.lua")):
        for name, body in re.findall(r'\tname = "([^"]+)",\n(.*?)\n\}', file.read_text("utf-8"), re.S):
            if weapon := re.search(r"\tweapon = \{([^}]*)\}", body):
                values = {key: float(value) for key, value in re.findall(r"(\w+) = ([\d.]+)", weapon[1])}
                damage = [(values.get(f"{t}Min", 0) + values.get(f"{t}Max", 0)) / 2 for t in TYPES]
                rows.append(("W", name, ",".join(f"{d:g}" for d in damage), f"{values.get('CritChanceBase', 0):g}", f"{values.get('AttackRateBase', 0):g}"))
    effects = {}
    for file in ("act_str", "act_dex", "act_int"):
        effects.update(re.findall(r'\nskills\["(\w+)"\] = \{\n(.*?)\n\}', (folder / "Skills" / f"{file}.lua").read_text("utf-8"), re.S))
    seen = set()
    for body in re.findall(r'\n\t\["[^"]+"\] = \{\n(.*?)\n\t\}', (folder / "Gems.lua").read_text("utf-8"), re.S):
        fields = dict(re.findall(r'\t(\w+) = "([^"]*)"', body))
        names = [fields[k] for k in ("grantedEffectId", *(f"additionalGrantedEffectId{n}" for n in range(1, 6))) if k in fields]
        found = next(filter(None, (skill_damage(effects[n]) for n in names if n in effects)), None)
        gem = fields.get("gameId", "").rsplit("/", 1)[-1]
        if found and gem not in seen:
            seen.add(gem)
            rows.append(("S", gem, *found))
    return sorted(set(rows))


def skill_damage(body):
    """La primera parte de la habilidad que hace daño, o None."""
    head, _, sets = body.partition("\n\tstatSets = {")
    types = set(re.findall(r"SkillType\.(\w+)\] = true", head.partition("skillTypes = {")[2].partition("}")[0]))
    weapons = re.search(r"\tweaponTypes = \{(.*?)\n\t\}", head, re.S)
    weapons = re.findall(r'\["([^"]+)"\] = true', weapons[1]) if weapons else []
    general = level_rows(head.partition("\n\tlevels = {")[2])
    if "Minion" in types and "Attack" not in types and "Spell" not in types:
        return None
    for part in re.split(r"\n\t\t\[\d+\] = \{", sets)[1:]:
        if '"base_deal_no_damage"' in part:
            continue
        names = re.findall(r'"([^"]+)"', part.partition("\n\t\t\tstats = {")[2].partition("}")[0])
        own = level_rows(part.partition("\n\t\t\tlevels = {")[2])
        merged = {n: {**general.get(n, {}), **own.get(n, {})} for n in range(1, 41)}
        crit = next((row["critChance"] for row in merged.values() if "critChance" in row), "0")
        changes = [f"{element.capitalize()}:{value}" for element, value in re.findall(
            r'"active_skill_base_physical_damage_%_to_convert_to_(\w+)", ([\d.]+)', part)]
        changes += [f"+{element.capitalize()}:{value}" for element, value in re.findall(r'"active_skill_base_all_damage_%_to_gain_as_(\w+)", ([\d.]+)', part)]
        changes += [f"{element.capitalize()}+:{value}" for element, value in re.findall(r'"active_skill_base_physical_damage_%_to_gain_as_(\w+)", ([\d.]+)', part)]
        attack = re.search(r"\battack = true", part)
        pairs = [(t, names.index(f"spell_minimum_base_{t.lower()}_damage"), names.index(f"spell_maximum_base_{t.lower()}_damage"))
                 for t in TYPES if f"spell_minimum_base_{t.lower()}_damage" in names and f"spell_maximum_base_{t.lower()}_damage" in names]
        if attack and any("baseMultiplier" in row for row in merged.values()):
            kind, levels = "attack", [merged[n].get("baseMultiplier", "1") for n in merged]
        elif pairs and all(len(row.get("values", ())) > max(b for _, _, b in pairs) for row in merged.values()):
            kind, levels = "spell", ["/".join(f"{t}:{(row['values'][a] + row['values'][b]) / 2:g}" for t, a, b in pairs) for row in merged.values()]
        else:
            continue
        return (kind, ",".join(sorted(types & SKILL_TYPES)), ",".join(sorted(weapons)), int(any("cooldown" in row for row in merged.values())),
                crit, ",".join(changes), " ".join(levels))
    return None


def level_rows(text):
    """{nivel: {campo: texto, "values": números sin nombre}} hasta donde acaba la tabla."""
    rows = {}
    for number, row in re.findall(r"\n\t+\[(\d+)\] = \{(.*)\}", re.split(r"\n\t{1,3}\}", text)[0]):
        plain = re.sub(r"\w+ = (?:\{[^}]*\}|[^,]*),?", "", row)
        rows[int(number)] = dict(re.findall(r"(\w+) = ([\d.-]+)", row)) | {"values": [float(n) for n in re.findall(r"-?[\d.]+", plain)]}
    return rows


if __name__ == "__main__":
    source, assets = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "assets"
    for name, rows in (("tree.tsv", build_tree(json.loads((source / "data.json").read_text("utf-8"))) + build_respec(source)),
                       ("anoints.tsv", build_anoints(json.loads((source / "data.json").read_text("utf-8")))),
                       ("gems.tsv", build_gems(source)), ("supports.tsv", build_supports(source)),
                       ("gear.tsv", build_gear(source)), ("runes.tsv", build_runes(source)), ("augments.tsv", build_augments(source)), ("damage.tsv", build_damage(source))):
        (assets / name).write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), "utf-8")
        print(f"{name}: {len(rows)} filas, {(assets / name).stat().st_size // 1024} KB")
