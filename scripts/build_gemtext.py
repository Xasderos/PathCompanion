"""Genera assets/gemtext.tsv, con lo que hace cada gema, a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_gemtext.py <carpeta>, con Gems.lua, Skills/ y StatDescriptions/ de PathOfBuilding-PoE2, src/Data.
Lee las tablas de Lua como texto, sin ejecutarlas. Origen y licencias en assets/tree-LICENSE.md. Formato en src/pathcompanion/gemtext.py.
"""
import re
import sys
from itertools import groupby
from pathlib import Path

LEVELS = 40
TOKEN = re.compile(r'\s+|--[^\n]*|("(?:[^"\\]|\\.)*")|(-?\d+\.?\d*(?:e[+-]?\d+)?)|([\w.:]+)|(.)', re.S)
FUNCTION = re.compile(r"\n(\t+)\w+ = function.*?\n\1end,", re.S)
# Parte final del nombre de cada transformación: (divisor, decimales).
DIVISORS = {"divide_by_two": 2, "divide_by_ten": 10, "divide_by_one_hundred": 100, "divide_by_one_thousand": 1000, "divide_by_ten_thousand": 10000,
            "milliseconds_to_seconds": 1000, "per_minute_to_per_second": 60}
OTHERS = {"negate": lambda n: -n, "multiplicative_damage_modifier": lambda n: 100 + n, "multiply_by_one_hundred": lambda n: n * 100,
          "multiply_by_four": lambda n: n * 4, "one_hundred_divide_by_value": lambda n: round(100 / n, 2),
          "divide_by_one_hundred_and_negate": lambda n: -n / 100, "canonical_line": lambda n: n, "canonical_stat": lambda n: n, "reminderstring": lambda n: n}


def parse(text):
    """Una tabla de Lua como diccionario. Lo que no es un texto, un número o una tabla queda en None, salvo true."""
    tokens = [m for m in TOKEN.finditer(text) if m.lastindex]
    place = 0

    def skip():
        nonlocal place
        depth = 0
        while depth or tokens[place][0] not in (",", "}", "]"):
            depth += (tokens[place][0] in ("(", "{", "[")) - (tokens[place][0] in (")", "}", "]"))
            place += 1

    def value():
        nonlocal place
        token = tokens[place]
        if token[0] == "{":
            return table()
        if tokens[place + 1][0] in (",", "}", "]"):
            place += 1
            if token[1]:
                return re.sub(r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], token[1][1:-1])
            if token[2]:
                number = float(token[2])
                return int(number) if number.is_integer() else number
            return True if token[0] == "true" else None
        skip()
        return None

    def table():
        nonlocal place
        place += 1
        found, position = {}, 0
        while tokens[place][0] != "}":
            if tokens[place][0] == "[":
                place += 1
                name = tokens[place][0] if tokens[place][3] else None
                key = value()
                key = name if key is None else key
                place += 2  # ] =
            elif tokens[place][3] and tokens[place + 1][0] == "=":
                key = tokens[place][0]
                place += 2
            else:
                position += 1
                key = position
            found[key] = value()
            if tokens[place][0] == ",":
                place += 1
        place += 1
        return found

    return table()


def items(table):
    """Los elementos de una lista de Lua."""
    return [table[n] for n in sorted(k for k in table or {} if isinstance(k, int))]


def plain(text):
    text = re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text)
    return " ".join(re.sub(r"\w+\|(\w+)\]", r"\1", text).split())  # en algún texto falta el corchete que abre


class Descriptions:
    def __init__(self, folder):
        self._files = {f.stem.casefold(): f for f in sorted(folder.rglob("*.lua"))}
        self._scopes, self.unknown = {}, set()

    def _scope(self, name):
        """Las tablas de esa descripción, de la más concreta a la más general."""
        name = name.rsplit("/", 1)[-1].casefold()
        if name not in self._scopes:
            text = self._files[name].read_text("utf-8")
            table = parse(text[text.index("return {") + 7:])
            self._scopes[name] = [table, *(self._scope(table["parent"]) if table.get("parent") else [])]
        return self._scopes[name]

    @staticmethod
    def _known(kind):
        return kind in OTHERS or re.sub(r"_\ddp(_if_required)?$", "", kind) in DIVISORS

    @staticmethod
    def _change(kind, number):
        if kind in OTHERS:
            return OTHERS[kind](number)
        base, _, decimals = re.fullmatch(r"(.*?)(_(\ddp)(?:_if_required)?)?", kind).groups()
        number /= DIVISORS[base]
        return round(number, int(decimals[0])) if decimals else round(number, 1) if base == "per_minute_to_per_second" else number

    def lines(self, scope, stats):
        """{posición: línea} de los efectos {stat: valor}."""
        chosen, scopes = {}, self._scope(scope)
        for stat, value in stats.items():
            depth = next((d for d, table in enumerate(scopes) if stat in table), None)
            if value and depth is not None:
                chosen[-depth, scopes[depth][stat]] = scopes[depth][scopes[depth][stat]]
        found = {}
        for order, entry in sorted(chosen.items()):
            values = [stats.get(stat, 0) for stat in items(entry["stats"])]
            option = next((o for o in items(entry.get(1)) if not o.get("gem_quality") and self._fits(o, values)), None)
            if not option:
                continue
            if unknown := {change["k"] for change in items(option) if not self._known(change["k"])}:
                self.unknown |= unknown  # mejor sin la línea que con una cifra equivocada
                continue
            for change in items(option):
                values[change["v"] - 1] = self._change(change["k"], values[change["v"] - 1])

            def number(match):
                value = values[int(match[1] or 0)]
                return f"{value:{'+' if match[2] else ''}.10g}"

            text = re.sub(r"\{(\d?)(?::(\+?)d)?\}", number, option["text"]).replace("%%", "%")
            if line := " \\n ".join(filter(None, map(plain, text.split("\n")))):
                found[order] = line
        return found

    @staticmethod
    def _fits(option, values):
        for limit, value in zip(items(option["limit"]), values):
            low, high = limit[1], limit[2]
            if value == high if low == "!" else (high != "#" and value > high) or (low != "#" and value < low):
                return False
        return True


def by_level(values):
    """{valor*niveles seguidos|...}, desde el nivel 1. Un solo nivel no lleva cuenta."""
    runs = [(value, len(list(same))) for value, same in groupby(values)]
    return "{" + "|".join(f"{value}*{count}" if count > 1 else value for value, count in runs) + "}"


def merge(texts):
    """Una sola línea para todos los niveles, con lo que cambia de uno a otro entre llaves."""
    if len(set(texts)) == 1:
        return texts[0]
    words = [text.split() for text in texts]
    if len({len(line) for line in words}) > 1:
        return by_level(texts)
    return " ".join(options[0] if len(set(options)) == 1 else by_level(options) for options in zip(*words))


def facts(levels, support):
    """El coste y la recuperación."""
    def line(level):
        row, found = levels.get(level) or {}, []
        found += [f"{amount}{'%' if 'Percent' in kind else ''} {re.sub('Percent|PerMinute', '', kind)}{' per minute' if 'PerMinute' in kind else ''}"
                  for kind, amount in (row.get("cost") or {}).items() if amount]
        text = [f"Cost: {', '.join(found)}"] if found else []
        if multiplier := row.get("manaMultiplier"):
            text.append(f"Cost multiplier: {100 + multiplier:g}%" if support else "")
        if multiplier := row.get("reservationMultiplier"):
            text.append(f"Reservation multiplier: {100 + multiplier:g}%")
        if spirit := row.get("spiritReservationFlat"):
            text.append(f"{'Additional reservation' if support else 'Reservation'}: {spirit:g} Spirit")
        if cooldown := row.get("cooldown"):
            text.append(f"Cooldown: {cooldown:g} s")
        return " · ".join(filter(None, text))

    return merge([line(level) for level in levels])


def effect_lines(effect, described):
    """[líneas] de un efecto: su coste y, por cada parte, lo que hace. Los títulos de las partes empiezan por «#»."""
    support = bool(effect.get("support"))
    levels = {n: row for n, row in sorted((effect.get("levels") or {}).items()) if n <= LEVELS}
    parts, seen = [], set()
    for part in items(effect.get("statSets")):
        own, names = part.get("levels") or {}, items(part.get("stats"))
        fixed = [(stat[1], stat.get(2) or 0) for stat in items(part.get("constantStats"))]
        tables = []
        for level in levels:
            row, stats = own.get(level) or own.get(1) or {}, {}
            for number, name in enumerate(names, 1):
                # El tipo 3 depende de fórmulas propias del motor: sin su valor no se describe.
                if (row.get("statInterpolation") or {}).get(number) != 3:
                    stats[name] = stats.get(name, 0) + (row.get(number, 1) or 0)
            for name, value in fixed:
                stats[name] = stats.get(name, 0) + value
            tables.append(described.lines(part["statDescriptionScope"], stats))
        lines = [merge([table.get(key, "") for table in tables]) for key in sorted({key for table in tables for key in table})]
        lines = [line for line in dict.fromkeys(lines) if line not in seen]
        seen |= set(lines)
        if lines:
            parts.append((part.get("label") or "", lines))
    cost = facts(levels, support)
    found = [cost] if cost else []
    for title, lines in parts:
        found += [f"#{title}"] * (len(parts) > 1 and bool(title)) + lines
    return found


def build(folder):
    effects = {}
    for file in sorted((folder / "Skills").glob("*.lua")):
        effects.update(re.findall(r'\nskills\["(\w+)"\] = (\{\n.*?\n\})', file.read_text("utf-8"), re.S))
    described, rows, alias = Descriptions(folder / "StatDescriptions"), {}, {}
    gems = (folder / "Gems.lua").read_text("utf-8")
    for key, gem in parse(gems[gems.index("return {") + 7:]).items():
        names = [gem.get("grantedEffectId"), *(gem.get(f"additionalGrantedEffectId{n}") for n in range(1, 10))]
        granted = [parse(FUNCTION.sub("", effects[name])) for name in names if name in effects]
        if not granted:
            continue
        lines, blocks = [], [(effect, effect_lines(effect, described)) for effect in granted if not effect.get("hidden") or effect is granted[0]]
        for effect, found in blocks:
            title = effect.get("name")
            if lines and found and title and title != gem["name"]:
                lines.append(f"#{plain(title)}")
            lines += [line for line in found if line not in lines]
        description = next((plain(effect["description"]) for effect in granted if effect.get("description")), "")
        row = (plain(gem.get("tagString") or ""), description, *lines)
        game, other = gem["gameId"].rsplit("/", 1)[-1], key.rsplit("/", 1)[-1]
        rows[game] = row  # como en gems.tsv, vale la última
        alias[other] = game, row
    for other, (game, row) in alias.items():
        if other not in rows:
            rows[other] = ("=", game) if rows[game] == row else row
    if described.unknown:
        print("Transformaciones desconocidas:", *sorted(described.unknown))
    return sorted((key, *row) for key, row in rows.items())


if __name__ == "__main__":
    found = build(Path(sys.argv[1]))
    target = Path(__file__).resolve().parents[1] / "assets" / "gemtext.tsv"
    target.write_text("".join("\t".join(row) + "\n" for row in found), "utf-8")
    print(f"{target.name}: {len(found)} filas, {target.stat().st_size // 1024} KB")
