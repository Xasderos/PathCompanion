"""Qué unción pide la build en el amuleto, lo rara que es y cuáles más baratas poner mientras tanto. Solo calcula.

Los datos son assets/anoints.tsv, que genera scripts/build_tree.py; lo raro que es cada ingrediente, assets/sources.tsv.
"""
import re
from dataclasses import dataclass

from pathcompanion.passives import load_rows, load_tree
from pathcompanion.sources import DOWNSIDE, RARITY, tier, tokens, worth

PLACE = "Decanter of Madness, in The Withered Willow of your Atlas. Elder Madox's quest Strange Reflection opens it"
FIXED = {"Corrupted", "Mirrored", "Sanctified"}  # en estos amuletos ya no se puede
_LINE = re.compile(r"Allocates (.+?)(?: \(enchant\))?")
_EASY = 2  # tier desde el que una unción es barata
_loaded = {}


@dataclass(frozen=True)
class Anoint:
    node: int
    emotions: tuple[str, ...]  # en el orden en que se ponen, que cambia el resultado

    @property
    def name(self):
        return load_tree().nodes[self.node].name

    @property
    def stats(self):
        return load_tree().nodes[self.node].stats.split("; ")

    @property
    def tier(self):
        """El del ingrediente más raro."""
        return min(map(tier, self.emotions))

    @property
    def easy(self):
        return self.tier >= _EASY

    @property
    def rarity(self):
        return f"Tier {self.tier}, {RARITY[self.tier]}"

    @property
    def recipe(self):
        return " → ".join(self.emotions)


def all_anoints():
    """{pasiva: Anoint}"""
    if not _loaded:
        _loaded.update({int(node): Anoint(int(node), tuple(emotions)) for node, *emotions in load_rows("anoints.tsv")})
    return _loaded


def named(line, words=()):
    """La unción que nombra una línea de un amuleto, o None. Si varias notables se llaman igual, la que más encaja con la build."""
    match = _LINE.fullmatch(line.strip())
    found = [a for a in all_anoints().values() if match and a.name.casefold() == match[1].casefold()]
    return max(found, key=lambda a: worth(tokens(" ".join(a.stats)), set(), words)[0] if words else 0, default=None)


def asked(rows, words=()):
    return list(dict.fromkeys(filter(None, (named(row, words) for row in rows))))


def cheap(wanted, words, taken, usable, count):
    """Hasta «count» unciones baratas que sirven a la build, de más a menos útiles. «wanted»: la suya; «words»: lo que hace.

    «taken» son las pasivas que tiene o tendrá en el árbol, donde la unción se perdería; «usable(unción)» dice si podría llevarlo todo.
    """
    target, found = tokens(" ".join(wanted.stats)), []
    for anoint in all_anoints().values():
        if not anoint.easy or anoint.node in taken or anoint == wanted or "n" not in load_tree().nodes[anoint.node].flags \
                or any(DOWNSIDE.match(line) for line in anoint.stats):
            continue
        own = tokens(" ".join(anoint.stats))
        value, foreign = worth(own, target, words)
        if value > 0 and not foreign:
            found.append((value / (len(own) + 4) ** 0.5, anoint))
    found.sort(key=lambda f: (-f[0], f[1].name))
    chosen = []
    for _, anoint in found:
        if len(chosen) == count:
            break
        if anoint.name not in {a.name for a in chosen} and usable(anoint):
            chosen.append(anoint)
    return chosen
