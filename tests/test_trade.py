import base64
import gzip
import json
import unittest

from pathcompanion.affixes import find_pool, template, values
from pathcompanion.item import Modifier, parse_item
from pathcompanion.settings import DEFAULTS
from pathcompanion.trade import SITE, build_link, build_query, can_search, make_filter, open_link, prepare, sample
from pathcompanion.upgrades import sample_unique, search_for
from test_affixes import REAL_BOW
from test_item import BOW, RING


def by_name(entries, name):
    return next(e for e in entries if e.modifier.name == name)


class TradeTest(unittest.TestCase):
    def test_searches_from_the_tier_minimum(self):
        entries = prepare(parse_item(REAL_BOW), DEFAULTS)
        physical, = by_name(entries, "Merciless").filters
        self.assertEqual((physical.value, physical.minimum, physical.maximum, physical.high), (175, 170, None, 179))
        self.assertEqual((physical.tier_at(170), physical.tier_at(169), physical.tier_at(1)), (1, 2, None))
        self.assertLess(physical.low, 60)
        added, = by_name(entries, "Burnished").filters
        self.assertEqual((added.value, added.minimum), (9, 7))

    def test_can_search_from_the_item_value(self):
        entries = prepare(parse_item(REAL_BOW), DEFAULTS | {"min_from_value": 1, "min_percent": 90})
        self.assertEqual(by_name(entries, "Merciless").filters[0].minimum, 157.5)

    def test_text_without_ranges_uses_the_value(self):
        found = make_filter("+40 to maximum Life", Modifier(""), None, "Rings", DEFAULTS)
        self.assertEqual((found.minimum, found.low, found.high, found.adjustable), (40, 20, 60, True))

    def test_marks_the_best(self):
        entries = prepare(parse_item(REAL_BOW), DEFAULTS | {"mark_best": 2})
        self.assertEqual([e.active for e in entries], [True, True, False, False])
        entries = prepare(parse_item(RING), DEFAULTS)
        self.assertFalse(entries[-1].active)
        self.assertTrue(prepare(parse_item(RING), DEFAULTS | {"check_others": 1})[-1].active)

    def test_local_variants_depend_on_the_item(self):
        speed = Modifier("Suffix Modifier", lines=["10% increased Attack Speed"])
        weapon, gloves = (make_filter(speed.lines[0], speed, None, c, DEFAULTS).ids for c in ("Bows", "Gloves"))
        self.assertTrue(weapon and gloves)
        self.assertFalse(set(weapon) & set(gloves))

    def test_opposite_wording_changes_the_sign(self):
        line = "20% reduced Attribute Requirements"
        found = make_filter(line, Modifier("Suffix Modifier"), None, "Bows", DEFAULTS)
        self.assertTrue(found.negated)
        entries = prepare(parse_item(REAL_BOW), DEFAULTS)[:1]
        entries[0].filters = [found]
        self.assertEqual(build_query(parse_item(REAL_BOW), entries)["stats"][0]["filters"][0]["value"], {"max": -20})

    def test_unknown_text_cannot_be_searched(self):
        entries = prepare(parse_item(RING.replace("to maximum Life", "to Imaginary Stat")), DEFAULTS)
        life = by_name(entries, "Hale")
        self.assertEqual((life.searchable, life.active, life.filters[0].adjustable), (False, False, False))

    def test_query(self):
        item = parse_item(REAL_BOW)
        entries = prepare(item, DEFAULTS)
        by_name(entries, "Merciless").filters[0].maximum = 175
        query = build_query(item, entries, "securable")
        self.assertEqual(query["status"], {"option": "securable"})
        self.assertEqual(query["filters"]["type_filters"]["filters"],
                         {"category": {"option": "weapon.bow"}, "rarity": {"option": "nonunique"}})
        limits = [f["value"] for f in query["stats"][0]["filters"]]
        self.assertIn({"min": 170, "max": 175}, limits)
        self.assertIn({"min": 7}, limits)

    def test_adds_up_repeated_stats(self):
        item = parse_item(BOW)
        entries = [e for e in prepare(item, DEFAULTS) if e.modifier.name == "Champion's"] * 2
        for entry in entries:
            entry.active = True
        filters = build_query(item, entries)["stats"][0]["filters"]
        self.assertEqual([f["value"]["min"] for f in filters], [90, 196])

    def test_fractured_accepts_either_group(self):
        item = parse_item(BOW)
        entries = [by_name(prepare(item, DEFAULTS), "Flaring")]
        entries[0].active = True
        group = build_query(item, entries)["stats"][1]
        self.assertEqual((group["type"], group["value"]), ("count", {"min": 1}))
        self.assertEqual([f["id"].split(".")[0] for f in group["filters"]], ["fractured", "explicit"])

    def test_uniques_use_the_exact_name_and_their_rolls(self):
        text = ("Item Class: Body Armours\nRarity: Unique\nTest Name\nSilk Robe\n--------\nItem Level: 80\n--------\n"
                "{ Unique Modifier }\n+25(20-40) to maximum Life\n{ Unique Modifier }\n+30(20-30)% to Fire Resistance\n"
                "{ Unique Modifier }\n10% increased Movement Speed\n")
        item = parse_item(text)
        entries = prepare(item, DEFAULTS)
        self.assertEqual([e.active for e in entries], [True, True, False])
        query = build_query(item, entries)
        self.assertEqual((query["name"], query["type"]), ("Test Name", "Silk Robe"))
        self.assertEqual([f["value"] for f in query["stats"][0]["filters"]], [{"min": 30}, {"min": 25}])
        self.assertEqual((entries[1].filters[0].low, entries[1].filters[0].high), (20, 40))
        self.assertEqual(prepare(item, DEFAULTS | {"unique_from_value": 0})[1].filters[0].minimum, 20)

    def test_unidentified_unique_searches_by_base(self):
        item = parse_item("Item Class: Body Armours\nRarity: Unique\nSilk Robe\n--------\nItem Level: 80\n--------\nUnidentified\n")
        self.assertTrue(can_search(item, []))
        query = build_query(item, [])
        self.assertEqual((query.get("name"), query["type"]), (None, "Silk Robe"))
        self.assertEqual(query["filters"]["type_filters"]["filters"], {"rarity": {"option": "unique"}})

    def test_can_ask_for_the_exact_base(self):
        ring = search_for("Rings", "Iron Ring", ["+40 to maximum Life"])
        found = sample(ring, DEFAULTS)
        self.assertEqual((found.base, found.exact_base, [e.active for e in found.entries]), ("Iron Ring", False, [True]))
        self.assertNotIn("type", build_query(ring, found.entries))
        query = build_query(ring, found.entries, base=found.base)
        self.assertEqual((query["type"], query["filters"]["type_filters"]["filters"]["category"]), ("Iron Ring", {"option": "accessory.ring"}))

    def test_sample_can_ask_for_up_to_the_best_tier_of_its_base(self):
        for item_class, base, line in (("Rings", "Iron Ring", "+20 to maximum Life"), ("Rings", "Iron Ring", "Adds 2 to 4 Fire damage to Attacks")):
            item = search_for(item_class, base, [line])
            found, = sample(item, DEFAULTS).entries[0].filters
            best = max(sum(high for _, _, high in numbers) / len(numbers) for tiers in (*find_pool(item).prefix, *find_pool(item).suffix)
                       if template(tiers[0].lines[0]) == template(line) and len(tiers[0].lines) == 1 for numbers in [values(tiers[-1].lines[0])])
            self.assertEqual((found.minimum, found.high, found.tier_at(found.high)), (found.value, best, 1))
            self.assertGreater(found.high, 1.5 * found.value)
        summed, = sample(search_for("Rings", "Iron Ring", ["+400 to maximum Life"]), DEFAULTS).entries[0].filters
        self.assertEqual((summed.minimum, summed.high), (400, 600))
        share, = sample(search_for("Rings", "Iron Ring", ["+40 to maximum Life"]), DEFAULTS | {"min_percent": 90}).entries[0].filters
        self.assertEqual((share.minimum, share.value), (36, 40))

    def test_sample_unique_is_searched_by_name_and_its_rolls_can_be_adjusted(self):
        item = sample_unique("Choir of the Storm", "Amulets", "Lapis Amulet", ["+(50-100)% to Lightning Resistance", "Something nobody can search"])
        found = sample(item, DEFAULTS)
        roll, = found.entries
        self.assertEqual((found.base, roll.active, build_query(item, found.entries)["stats"][0]["filters"]), ("", False, []))
        self.assertEqual((roll.filters[0].minimum, roll.filters[0].low, roll.filters[0].high, roll.filters[0].adjustable), (50, 50, 100, True))

    def test_link_contains_the_query(self):
        query = build_query(parse_item(REAL_BOW), prepare(parse_item(REAL_BOW), DEFAULTS))
        link = build_link(query, "Liga X")
        self.assertTrue(link.startswith(SITE + "Liga%20X/H4sI"))
        packed = link.rsplit("/", 1)[1]
        self.assertNotRegex(packed, r"[^\w-]")
        self.assertEqual(json.loads(gzip.decompress(base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4)))), query)
        with self.assertRaises(ValueError):
            open_link("https://example.com/", None, print)
