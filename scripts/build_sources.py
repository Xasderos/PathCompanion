"""Genera assets/sources.tsv, con lo difícil que es conseguir cada único, cada gema de linaje y cada emoción de las unciones y dónde, a partir de archivos ya descargados. No se conecta a internet ni forma parte de la app.

Uso: python3 -I scripts/build_sources.py <carpeta>, después de build_tree.py, con estos archivos en la carpeta:
  filter.filter     «NeverSink's filter 2 - 0-SOFT.filter» de https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2 (MIT)
  Uniques/          PathOfBuilding-PoE2, src/Data (MIT)

Columnas: nombre, tier (0, lo más raro, a 3, lo corriente) y dónde se consigue ("" si no tiene un origen propio, "-" si ya no se puede).
El tier sale del botín de cada jefe si solo lo suelta él y, si no, del filtro, que clasifica por base. Lo que cae solo de un jefe del final
nunca baja de 1. BOSSES recoge a mano datos publicados el 2026-12 para la versión 1.0; al cambiar de versión hay que revisarlo:
  https://maxroll.gg/poe2/resources/boss-loot-table-cheat-sheet   https://exilescope.com/bosses/
  https://www.gamesteed.org/guide/path-of-exile-2-all-lineage-support-gems
"""
import re
import sys
import unicodedata
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
# (dónde, lo más raro, lo demás)
BOSSES = [
    ("The Arbiter of Ash · The Burning Monolith, opened with the three Crisis Fragments of the Citadels",
     "Solus Ipse, Prism of Belief, Sacred Flame, Arbiter's Ignition", "Morior Invictus, Ab Aeterno, Sine Aequo"),
    ("The Arbiter of Divinity · The Origin Tower, opened with an Origin Core", "Immaculate Adherence, Her Declaration, Seraph's Heart",
     "Decree of Loyalty, Decree of Acuity, Decree of Flight, Opportunity, The Ordained, Prototype Seventeen, Arbiter's Reach"),
    ("Xesht, We That Are One · Twisted Domain, opened with a Breachstone", "Xoph's Pyre, Tul's Stillness, Esh's Radiance, Uul-Netol's Embrace",
     "Beyond Reach, Choir of the Storm, The Pandemonius, Xoph's Blood, Hand of Wisdom and Action, Skin of the Loyal, Controlled Metamorphosis"),
    ("It That Was Tul and It That Was Esh · Breach, Hive Colony", "Breachlord's Amalgam, Breachlord's Rift, Esh's Prowess", "Nightfall, Tul's Avalanche"),
    ("Vruun, Marshal of Xesht · Stabilised Breach", "", "Vruun's Aftermath, Vruun's Inevitability"),
    ("Olroth, Origin of the Fall · Expedition Logbook", "Olroth's Resolve, Uhtred's Omen, Uhtred's Augury, Uhtred's Exodus",
     "Keeper of the Arc, Olrovasara, Svalinn, Heroic Tragedy"),
    ("The Aberration · Ruins of Kingsmarch, with the Triskelion Reforged from Olroth", "Twisted Empyrean, Emergent Instinct, Emergent Protection, Emergent Vigour, Emergent Possibility",
     "Eyes of the Runefather, Duality, Eventide Petals, The Unleashed, Olroth's Conviction, Olroth's Hubris"),
    ("Uhtred, the Stardrinker · Expedition Logbook", "Runeseeker's Call", "Uhtred's Chalice, Uhtred's Rite, Uhtred's Constellation"),
    ("Styrn, Fallen Knight of Aldur · Tomb of the Fallen Knight, in endgame Expeditions", "", "Styrn's Mountain, Styrn's Ferocity"),
    ("Medved, the Fallen Seer · Expedition Logbook", "Vorana's Siege", ""),
    ("Vorana, Last to Fall · Expedition Logbook", "Medved's Felling", ""),
    ("The Bodach · Caer Tarth, with five Call of the Shadows from Rituals", "Mórrigan's Insight, Catha's Brilliance, Carved Mischief, Carved Majesty, Carved Cunning, Carved Tenacity",
     "Vestige of Darkness, Forgotten Warden, Sylvan's Effigy, Liminal Coil, Periphery"),
    ("The King in the Mists · Crux of Nothingness, with An Audience with the King from Rituals", "Pragmatism", "Ingenuity, The Burden of Shadows, From Nothing"),
    ("Simulacrum · last wave, opened with Simulacrum Splinters from Delirium", "Strugglescream, Megalomaniac, Voices",
     "Assailum, Perfidy, Melting Maelstrom, Collapsing Horizon"),
    ("Tangmazu, the Raven Trickster · The Withered Willow, with a Raven's Reflection from the Simulacrum", "Raven-Touched Shard",
     "Veilpiercer, Sadist's Mercy, The Auspex, Horror's Flight, The Raven's Flock, Split Personality, Tangmazu's Thurible, Trickster's Shard"),
    ("Zarokh, the Temporal · Trial of the Sekhemas, fourth floor, with The Last Flame relic", "Temporalis", ""),
    ("Zarokh, the Temporal · Trial of the Sekhemas, fourth floor, with The Burden of Leadership relic", "Eshtera's Path, Safrin's Resolve, Zaida's Longevity", ""),
    ("Zarokh, the Temporal · Trial of the Sekhemas, fourth floor, with The Changing Seasons relic", "", "Sandstorm Visage"),
    ("Zarokh, the Temporal · Trial of the Sekhemas, fourth floor, with The Desperate Alliance relic", "", "Against the Darkness"),
    ("Zarokh, the Temporal · Trial of the Sekhemas, fourth floor", "", "Grand Spectrum, Zarokh's Revolt"),
    ("Zarokh, the Temporal, or Zahmir in the Sacred Reservoir anomaly map", "", "Zarokh's Refrain, Varashta's Blessing"),
    ("The Trialmaster · Trial of Chaos, ten rooms and the three Fates", "Hateforge, The Adorned", "Glimpse of Chaos, Zerphi's Genesis, Mahuxotl's Machination, Ixchel's Torment"),
    ("Sevira, Sovereign of Silas · Sanguar Sanctuary, with the signets of the three Warlords", "Belmund's Bane, Cradle of Blood, Sable Edge, Pale Sovereign's Demand",
     "Penance, Reins of the Lord, Belmund's Bandolier, Bloodvial of Sevira, Sevira's Devotion, Sevira's Malice, Greatwolf's Bane, Silas' Hunger"),
    ("Laukoto, Warlord of Morukoa · Morukoa Castle", "Hyrri's Draw", "Ngamahu's Fire"),
    ("Rithva, Warlord of Lazarin · Lazarin Castle", "Lundara's Gale", "Bloodvial of Rithva, Solerai's Spite"),
    ("Eldra, Warlord of Rathmire · Rathmire Castle", "", "Bloodvial of Eldra, Darktongue's Reproach, Viridi's Lead"),
    ("Vessel of Kulemak · Well of Souls, with Kulemak's Invitation from the Abyss", "The Master's Reach",
     "Grip of Kulemak, The Unborn Lich, Darkness Enthroned, Undying Hate, Tecrod's Revenge"),
    ("Large Abyssal Trove · Abyssal Depths", "Amanamu's Tithe", "Kurgal's Leash, Kulemak's Dominion"),
    ("Atziri, the Red Queen · Vaal Temple, in the vault after the fight", "Flesh Crucible, Zerphi's Infamy, Atziri's Communion",
     "Atziri's Step, Drillneck, Atziri's Splendour, Atziri's Rule, Atziri's Contempt, Atziri's Impatience"),
    ("Vaal Temple · Vault of Reverence", "", "Guatelitzi's Ablation, Hayoxi's Fulmination"),
    ("The Eater of Flesh · Nexus of Corruption", "The Gnashing Sash", ""),
    ("The Pale Angel · Nexus of Corruption", "Bursting Decay", ""),
    ("The Skittermind · Nexus of Corruption", "Death Articulated", ""),
    ("Manoki, the Chosen · The Jade Isles anomaly map", "Rakiata's Flow", "Kaom's Madness, Tawhoa's Tending, Tasalio's Rhythm"),
    ("Zahmir, the Blade Sovereign · Sacred Reservoir anomaly map", "Garukhan's Resolve, Khatal's Rejuvenation", ""),
    ("Varloch and Avelyne · Derelict Mansion anomaly map", "Rigwald's Ferocity", "Einhar's Beastrite, Ailith's Chimes"),
    ("Maztli and Ytzara · Sealed Vault anomaly map", "Atalui's Bloodletting", "Atziri's Allure, Xibaqua's Rending"),
    ("Maztli and Ytzara in the Sealed Vault anomaly map, or The Bodach", "", "Paquate's Pact"),
]
# Únicos que comparten base con otros corrientes: el filtro no los distingue, pero son de los más caros de la versión 1.0.
CHASE = {"Headhunter": 0, "Mageblood": 0, "Kalandra's Touch": 0, "Rite of Passage": 0, "The Vertex": 1, "The Fallen Formation": 0}
LINEAGE = {"s": 0, "a": 1, "b": 2, "c": 2, "d": 3}
EMOTIONS = {"s": 0, "a": 1, "b": 2, "c": 3, "d": 3}
UNIQUES = {"t1": 0, "sekhemaring": 0, "t2": 1, "multispecialhigh": 2, "multispecial": 2, "t3boss": 2, "earlyleague": 3, "t3": 3, "hideable": 3}


def fold(name):
    return "".join(c for c in unicodedata.normalize("NFD", name) if not unicodedata.combining(c)).casefold()


def read_filter(text, kind, tiers):
    found = {}
    for tier, body in re.findall(rf"\$type->{kind} \$tier->(\w+)[^\n]*\n((?:#?[ \t]+\S[^\n]*\n)+)", text):
        bases = re.search(r"BaseType == ([^\n]*)", body)
        for name in re.findall(r'"([^"]+)"', bases[1]) if bases and tier in tiers else ():
            found[fold(name)] = min(tiers[tier], found.get(fold(name), 9))
    return found


def main(source):
    text = (source / "filter.filter").read_text("utf-8")
    bases, gems = read_filter(text, "uniques", UNIQUES), read_filter(text, "gems->lineage", LINEAGE)
    emotions = read_filter(text, "currency->emotions", EMOTIONS)
    gone = set()
    for file in (source / "Uniques").rglob("*.lua"):
        gone |= {lines.split("\n")[0] for lines in re.findall(r"\[\[\n(.*?)\]\]", file.read_text("utf-8"), re.S) if "\nSource: No longer obtainable" in lines}
    known, places = {}, {}
    for place, rare, rest in BOSSES:
        for tier, names in ((0, rare), (1, rest)):
            for name in filter(None, names.split(", ")):
                assert fold(name) not in places, name
                places[fold(name)] = tier, place
    for line in (ASSETS / "gear.tsv").read_text("utf-8").splitlines():
        name, _, base, *_ = line.split("\t")
        if base:
            known[name] = CHASE.get(name, bases.get(fold(base), 2))
    for line in (ASSETS / "gems.tsv").read_text("utf-8").splitlines():
        _, name, kind, *_ = line.split("\t")
        if kind == "l":
            known[name] = gems.get(fold(name), 2)
    rows, used = [], set()
    for name, tier in sorted(known.items()):
        found = places.get(fold(name))
        used.add(fold(name))
        rows.append((name, found[0] if found else tier, "-" if name in gone else found[1] if found else ""))
    # Los que faltan en gear.tsv y gems.tsv también se guardan: una build puede nombrarlos.
    rows += [(name, tier, place) for place, *lists in BOSSES for tier, names in enumerate(lists) for name in filter(None, names.split(", ")) if fold(name) not in used]
    for name in sorted({name for line in (ASSETS / "anoints.tsv").read_text("utf-8").splitlines() for name in line.split("\t")[1:]}):
        rows.append((name, emotions[fold(name)], "Bosses of Delirious maps" if name.startswith("Potent") else "Delirium in maps, and the Simulacrum"))
    rows.sort()
    (ASSETS / "sources.tsv").write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), "utf-8")
    print(f"sources.tsv: {len(rows)} filas; por tier, {[sum(r[1] == n for r in rows) for n in range(4)]}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
