import unittest

from pathcompanion.db import open_database
from pathcompanion.item import parse_item
from pathcompanion.market import NO_KEY, Market, Quote, exchange_types, money, read_prediction, unique_type
from pathcompanion.search import Comparable
from pathcompanion.settings import load_text, save_setting, save_text
from test_item import BOW, RING

CORE = {"items": [], "rates": {"exalted": 300.0, "chaos": 25.0}, "primary": "divine", "secondary": "chaos"}
UNIQUE = "Item Class: Body Armours\nRarity: Unique\nTemporalis\nSilk Robe\n--------\nItem Level: 80\n--------\nx"
ORB = "Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 1,200/20\n--------\nx"
ARMOURS = {"core": CORE, "lines": [
    {"id": 1, "name": "Temporalis", "baseType": "Runemastered Silk Robe", "corrupted": False, "primaryValue": 2800, "listingCount": 1},
    {"id": 2, "name": "Temporalis", "baseType": "Silk Robe", "corrupted": False, "primaryValue": 2565, "listingCount": 36}]}
CURRENCY = {"core": CORE, "items": [{"id": "exalted", "name": "Exalted Orb"}], "lines": [{"id": "exalted", "primaryValue": 0.0033}]}
PREDICTION = {
    "release": {"training_data_as_of": "2026-12-24T10:00:00Z"}, "currency_conversions": {"divine_to_exalt": 300},
    "xgb": {"predictions": {"xgb": 45.4}, "bucket_low": 30, "bucket_high": 600},
    "target_item": {"mods": [{"pattern": "+# to maximum Life", "value": 40}]},
    "knn": {"summary": {"count": 8, "median": 50.0}, "neighbors": [
        {"item_name": "Doom Loop", "price_exalts": 40, "mods": [{"pattern": "+# to maximum Life", "value": 30}]}, {"item_name": "Sin precio", "price_exalts": None}]}}


class FakeClient:
    def __init__(self):
        self.calls, self.status, self.wait = [], 200, 0

    def request(self, url, done, contact="", headers=None, body=None):
        self.calls.append((url, contact, headers, body))
        data = [{"id": "Liga X"}, {"id": "Standard"}] if url.endswith("leagues") else PREDICTION if url.endswith("predict") \
            else ARMOURS if "UniqueArmours" in url else CURRENCY
        done(self.status, data if self.status == 200 else None, self.wait)


class MarketTest(unittest.TestCase):
    def setUp(self):
        class Shared:  # la base en memoria debe sobrevivir a cada close()
            def __init__(self, db): self.execute = db.execute
            def close(self): pass
        db = open_database(":memory:")
        self.addCleanup(db.close)
        self.db, self.client, self.time, self.key = db, FakeClient(), 1_000_000, "clave"
        self.market = Market(lambda: Shared(db), self.client, lambda done: done(self.key), lambda: self.time)

    def price(self, text):
        results = []
        asked = self.market.price(parse_item(text), text, results.append)
        return results[0] if results else asked

    def test_unique_uses_base_current_league_and_cache(self):
        quote = self.price(UNIQUE)
        self.assertEqual(quote.price, "2565 div")
        self.assertIn("poe.ninja, Liga X, ahora mismo", quote.details)
        self.assertEqual(len(self.client.calls), 2)
        self.assertIn("league=Liga%20X&type=UniqueArmours", self.client.calls[1][0])
        self.time += 3500
        self.assertIn("poe.ninja, Liga X, hace 58 min", self.price(UNIQUE).details)
        self.assertEqual(len(self.client.calls), 2)
        self.time += 200
        self.price(UNIQUE)
        self.assertEqual(len(self.client.calls), 4)

    def test_chosen_league_and_stack(self):
        save_text(self.db, "league", "Standard")
        quote = self.price(ORB)
        self.assertEqual((quote.price, quote.details[0]), ("0,99 ex", "Los 1200: 4 div"))
        self.assertEqual(len(self.client.calls), 1)

    def test_errors_pause_and_keep_old_prices(self):
        self.price(UNIQUE)
        self.time += 4000
        self.client.status = 503
        self.assertEqual(self.price(UNIQUE).price, "2565 div")
        calls = len(self.client.calls)
        self.price(UNIQUE)
        self.assertEqual(len(self.client.calls), calls)
        self.time += 400
        self.price(UNIQUE)
        self.assertGreater(len(self.client.calls), calls)

    def test_rare_uses_stashsage_once(self):
        text = RING + "--------\nNote: ~b/o 1 divine\n"
        quote = self.price(text)
        self.assertEqual(quote.price, "≈ 45,4 ex")
        self.assertEqual(quote.details[:2], ["Entre 30 ex y 2 div", "Mediana de 8 objetos parecidos: 50 ex"])
        self.assertEqual(quote.comparables, [Comparable("Doom Loop", 40.0, {"# to maximum life": 0.75})])
        self.assertEqual(self.price(text), quote)
        (url, _, headers, body), = self.client.calls
        self.assertEqual(headers, {"X-API-Key": "clave"})
        self.assertNotIn("Note", body["item_text"])
        self.assertNotIn("league", body)

    def test_rare_limits_and_key(self):
        self.client.status, self.client.wait = 429, 90
        self.assertIn("esperar", self.price(BOW))
        self.time += 80
        self.assertIn("esperar", self.price(BOW))
        self.assertEqual(len(self.client.calls), 1)
        self.key = ""
        self.assertEqual(self.price(BOW), NO_KEY)

    def test_offline_and_unpriced_items_do_not_connect(self):
        self.assertIs(self.price(RING.replace("Rarity: Rare", "Rarity: Magic")), False)
        save_setting(self.db, "online", 0)
        for text in (UNIQUE, ORB, RING):
            self.assertIs(self.price(text), False)
        self.assertEqual(self.client.calls, [])

    def test_remembers_seen_prices(self):
        other = RING.replace("Test Grasp", "Otro Anillo").replace("+40(", "+44(") + "--------\nNote: ~b/o 2 divine\n"
        save_setting(self.db, "online", 0)
        self.assertIs(self.price(other), False)  # no se compara consigo mismo
        self.assertEqual(self.price(RING).comparables, [])  # sin cambio de moneda conocido
        save_setting(self.db, "online", 1)
        quote = self.price(RING)
        self.assertEqual([(c.name, c.price, c.seen) for c in quote.comparables], [("Otro Anillo", 600.0, True), ("Doom Loop", 40.0, False)])
        self.assertAlmostEqual(quote.comparables[0].ratios["# to maximum life"], 1.1)
        magic = self.price(RING.replace("Rarity: Rare", "Rarity: Magic"))
        self.assertEqual((magic.price, len(magic.comparables)), ("", 1))
        self.assertIs(self.price(BOW.replace("Rarity: Rare", "Rarity: Magic")), False)
        self.time += 15 * 86400
        self.assertEqual(len(self.price(RING).comparables), 1)

    def test_seen_prices_can_be_disabled_and_deleted(self):
        priced = RING + "Note: ~price 5 exalted\n"
        save_setting(self.db, "remember", 0)
        self.price(priced)
        self.assertEqual(self.market.forget_seen(), 0)
        save_setting(self.db, "remember", 1)
        self.price(priced)
        self.price(priced)
        self.assertEqual(self.market.forget_seen(), 1)

    def test_kinds_and_money(self):
        self.assertEqual([unique_type(c) for c in ("Bows", "Quivers", "Boots", "Rings", "Waystones")],
                         ["UniqueWeapons", "UniqueArmours", "UniqueArmours", "UniqueAccessories", None])
        item = parse_item(ORB.replace("Exalted Orb", "Omen of Chance"))
        self.assertEqual(exchange_types(item)[:2], ["Ritual", "Currency"])
        self.assertEqual(len(set(exchange_types(item))), 14)
        self.assertEqual(money(0.5, "divine", CORE["rates"]), "150 ex")
        with self.assertRaises(KeyError):
            read_prediction({}, item)
        self.assertIsInstance(read_prediction({"xgb": {"predictions": {"xgb": 3}}}, item), Quote)

    def test_contact_cannot_break_the_header(self):
        save_text(self.db, "contact", " a@b.c)\r\nX: ñ ")
        self.assertEqual(load_text(self.db, "contact"), "a@b.cX: ")
