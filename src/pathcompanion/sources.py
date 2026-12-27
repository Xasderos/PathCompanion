"""Lo difícil que es conseguir cada único y cada gema de linaje, dónde sale y qué únicos más fáciles se le parecen. Solo calcula.

Los datos son assets/sources.tsv, que genera scripts/build_sources.py. Origen en assets/tree-LICENSE.md.
"""
import re
from dataclasses import dataclass

from pathcompanion.gemtext import gem_text
from pathcompanion.passives import find_gear, find_gem, load_rows, load_tree
from pathcompanion.upgrades import find_base

UNKNOWN = 2  # tier de lo que no está en los datos
RARITY = ("extremely rare", "very hard to get", "uncommon", "common")
FEW = 3
_loaded = {}
_WORD = re.compile(r"[a-z]{3,}")
_COMMON = {"the", "you", "your", "with", "for", "and", "per", "from", "are", "have", "that", "this", "when", "increased", "reduced", "more", "less", "maximum",
           "chance", "gain", "while", "all", "every", "second", "seconds", "recently", "been", "has", "them", "their", "can", "cannot", "other", "each", "also", "against", "based", "would", "instead", "into", "used", "during",
           "effect", "level", "additional", "extra", "nearby", "allies", "allie", "presence", "last", "one", "only", "over", "than", "global", "rate", "rating"}
DOWNSIDE = re.compile(r"-\(?\d|.*\b(reduced|less|lose|no|can't|cannot use|enemies .*are increased)\b(?!.*\b(requirement|cost|charges used|duration on you))", re.IGNORECASE)
_ALWAYS_GOOD = {"life", "resistance"}
# Lo que solo sirve a quien juega con ello: si la build no lo hace, el objeto no le interesa.
_SPECIAL = {"minion", "totem", "companion", "warcry", "curse", "offering", "banner", "mark", "ballista", "attack", "spell", "projectile", "melee", "bow", "crossbow",
            "spear", "mace", "quarterstaff", "poison", "ignite", "freeze", "shock", "bleeding", "block", "rage", "chaos", "physical", "fire", "cold", "lightning",
            "flask", "charm", "evasion", "energy", "mana"}
# Las que se consiguen en su forma normal: un orbe no hace nada en frascos, charms ni joyas.
_NEVER_NORMAL = {"Life Flasks", "Mana Flasks", "Charms", "Jewels", "Relics"}


def _source(name):
    if "sources" not in _loaded:
        _loaded["sources"] = {key.casefold(): (int(tier), place) for key, tier, place in load_rows("sources.tsv")}
    return _loaded["sources"].get(name.casefold())


def tier(name):
    """De 0, lo más raro, a 3, lo corriente."""
    found = _source(name)
    return found[0] if found else UNKNOWN


def rarity(name):
    return f"Tier {tier(name)}, {RARITY[tier(name)]}"


def has_place(name):
    """Si lo suelta un jefe o un sitio concreto."""
    found = _source(name)
    return bool(found and found[1])


def obtainable(name):
    found = _source(name)
    return not found or found[1] != "-"


def where(name):
    """Dónde se consigue, o "" si no se conoce el objeto."""
    found = _source(name)
    if not found:
        return ""
    if found[1] == "-":
        return "It no longer drops. Only copies that already exist can be traded"
    if found[1]:
        return found[1]
    gear = find_gear(name)
    if not gear:
        return "Not tied to a known boss. Can drop anywhere in the endgame"
    base = find_base(gear.base)
    chance = f", or try an Orb of Chance on a Normal {gear.base}" if base and base[0] not in _NEVER_NORMAL and gear.base != "Ring" else ""
    return f"Not tied to a known boss. Can drop anywhere{chance}"


def tokens(text):
    """Las palabras que dicen algo de un modificador, en singular."""
    return {w for w in (w[:-1] if w.endswith("s") and not w.endswith("ss") else w for w in _WORD.findall(text.lower())) if w not in _COMMON}


def _count(totals, words, times=1):
    for word in words:
        totals[word] = totals.get(word, 0) + times


def _uniques():
    """{clase: [(nombre, base, nivel, modificadores, palabras)]}, y cuánto dice cada palabra: más, cuantos menos únicos la tengan."""
    if "uniques" not in _loaded:
        found, seen = {}, {}
        for name, level, base, modifiers, _ in load_rows("gear.tsv"):
            if place := base and find_base(base):
                words = tokens(modifiers)
                _count(seen, words)
                found.setdefault(place[0], []).append((name, base, int(level), modifiers.split(" | "), words))
        total = sum(map(len, found.values()))
        _loaded["uniques"] = found, {word: (total / count) ** 0.3 - 1 for word, count in seen.items()}
    return _loaded["uniques"]


def build_words(skills, passives):
    """{palabra: peso} de lo que hace una build: las etiquetas de sus gemas y lo que más repiten sus notables."""
    _, weights = _uniques()
    tree, found = load_tree(), {}
    for skill in skills:
        gem = find_gem(skill)
        if gem and gem.kind != "s" and (text := gem_text(skill)):
            _count(found, tokens(text.tags), 4)
    for node in passives:
        info = tree.nodes.get(node)
        if info and set(info.flags) & {"n", "k"}:
            _count(found, tokens(info.stats))
    best = sorted(found, key=lambda w: (-found[w] * weights.get(w, 0), w))[:30]
    return {word: min(1, found[word] / 4) for word in best if found[word] > 1}


def worth(own, target, words):
    """(cuánto sirven esas palabras, las que son de otra forma de jugar). «target»: las de lo que se sustituye; «words»: lo que hace la build."""
    _, weights = _uniques()
    return sum(weights.get(w, 0) * (2 * (w in target) + words.get(w, 0)) + (w in _ALWAYS_GOOD) for w in own), (own & _SPECIAL) - target - set(words)


@dataclass
class Option:
    name: str
    base: str
    level: int
    lines: list[str]  # los modificadores por los que interesa
    downside: str = ""  # el primero que perjudica


def similar(name, item_class, asked, words, level, usable, count):
    """Hasta «count» únicos más fáciles que «name» y de su misma clase, de más a menos parecidos. «asked»: sus modificadores.

    «words» es lo que hace la build; «level», el último en el que hacen falta; «usable(base, líneas)» dice si se podrían llevar.
    """
    uniques, _ = _uniques()
    known, mine = find_gear(name), max(1, tier(name))  # nada de lo que ya es un objetivo a largo plazo por sí mismo
    target, found = tokens(" ".join(asked)), []
    for other, base, needs, modifiers, own in uniques.get(item_class, ()):
        # De lo corriente, lo que se pueda llevar antes.
        easier = tier(other) > mine or tier(other) == mine == 3 and known and needs < known.level
        if other == name or not easier or not obtainable(other) or needs > level:
            continue
        foreign = worth(own, target, words)[1]

        def value(texts):
            return worth(texts, target, words)[0]

        good = [m for m in modifiers if not DOWNSIDE.match(m)]
        useful = set().union(*map(tokens, good))
        score = value(useful) / (len(own) + 4) ** 0.5 - 2 * len(foreign) + (tier(other) == 3) / 2
        if value(useful) > 0:
            best = sorted((m for m in good if value(tokens(m)) > 0), key=lambda m: -value(tokens(m)) / (len(tokens(m)) + 1) ** 0.5)[:2]
            found.append((score, Option(other, base, needs, best, next((m for m in modifiers if m not in good), "")), modifiers))
    chosen = []
    for score, option, modifiers in sorted(found, key=lambda f: (-f[0], f[1].name)):
        if len(chosen) == count or score <= 0 and len(chosen) >= FEW:  # las que apenas encajan, solo para que haya donde elegir
            break
        if usable(option.base, modifiers):
            chosen.append(option)
    return chosen
