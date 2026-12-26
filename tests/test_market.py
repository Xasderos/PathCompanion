import unittest
from unittest.mock import patch

from pathcompanion.db import open_database
from pathcompanion.item import parse_item
from pathcompanion.market import Market, Prices, exchange_types, money
from pathcompanion.settings import load_text, save_setting, save_text
from test_item import BOW, RING

CORE = {"items": [], "rates": {"exalted": 300.0, "chaos": 25.0}, "primary": "divine", "secondary": "chaos"}
UNIQUE = "Item Class: Body Armours\nRarity: Unique\nTemporalis\nSilk Robe\n--------\nItem Level: 80\n--------\nx"
ORB = "Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 1,200/20\n--------\nx"
CURRENCY = {"core": CORE, "items": [{"id": "exalted", "name": "Exalted Orb"}], "lines": [{"id": "exalted", "primaryValue": 0.0033}]}


class FakeClient:
    def __init__(self):
        self.calls, self.status, self.wait = [], 200, 0

    def request(self, url, done, contact=""):
        self.calls.append((url, contact))
        data = [{"id": "Liga X"}, {"id": "Standard"}] if url.endswith("leagues") else CURRENCY
        done(self.status, data if self.status == 200 else None, self.wait)


class MarketTest(unittest.TestCase):
    def setUp(self):
        class Shared:  # la base en memoria debe sobrevivir a cada close()
            def __init__(self, db): self.execute = db.execute
            def close(self): pass
        db = open_database(":memory:")
        self.addCleanup(db.close)
        self.db, self.client, self.time = db, FakeClient(), 1_000_000
        self.market = Market(lambda: Shared(db), self.client, lambda: self.time)

    def price(self, text):
        results = []
        asked = self.market.price(parse_item(text), results.append)
        return results[0] if results else asked

    def test_uses_current_league_and_cache(self):
        quote = self.price(ORB)
        self.assertEqual(quote.price, "0.99 ex")
        self.assertIn("poe.ninja, Liga X, just now", quote.details)
        self.assertEqual(len(self.client.calls), 2)
        self.assertIn("league=Liga%20X&type=Currency", self.client.calls[1][0])
        self.time += 3500
        self.assertIn("poe.ninja, Liga X, 58 min ago", self.price(ORB).details)
        self.assertEqual(len(self.client.calls), 2)
        self.time += 200
        self.price(ORB)
        self.assertEqual(len(self.client.calls), 4)

    def test_chosen_league_and_stack(self):
        save_text(self.db, "league", "Standard")
        quote = self.price(ORB)
        self.assertEqual((quote.price, quote.details[0]), ("0.99 ex", "All 1200: 4 div"))
        self.assertEqual(len(self.client.calls), 1)

    def test_errors_pause_and_keep_old_prices(self):
        self.price(ORB)
        self.time += 4000
        self.client.status = 503
        self.assertEqual(self.price(ORB).price, "0.99 ex")
        calls = len(self.client.calls)
        self.price(ORB)
        self.assertEqual(len(self.client.calls), calls)
        self.time += 400
        self.price(ORB)
        self.assertGreater(len(self.client.calls), calls)

    def test_other_items_do_not_connect(self):
        for text in (UNIQUE, RING, BOW, RING.replace("Rarity: Rare", "Rarity: Magic")):
            self.assertIs(self.price(text), False)
        save_setting(self.db, "online", 0)
        self.assertIs(self.price(ORB), False)
        self.assertEqual(self.client.calls, [])

    def test_materials(self):
        self.assertIs(self.market.materials(self.fail), False)  # por defecto manda la rareza, sin conexión
        self.assertEqual(self.client.calls, [])
        save_setting(self.db, "craft_by_price", 1)
        found = []
        with patch("pathcompanion.market.GLib.timeout_add", lambda _, work: work()):
            self.assertTrue(self.market.materials(found.append))
            self.assertEqual(len(self.client.calls), 5)  # las ligas y cuatro listas
            self.market.materials(found.append)
        self.assertEqual(len(self.client.calls), 5)
        self.assertEqual((found[0].text(found[0].of("Exalted Orb")), found[0].of("Exalted Orb", "Unknown")), ("0.99 ex", None))
        self.assertEqual(found[1].text(found[1].base), "1 ex")
        for option in ("craft_by_price", "online"):
            save_setting(self.db, option, 0)
            self.assertIs(self.market.materials(found.append), False)
            save_setting(self.db, option, 1)
        self.assertIsInstance(found[1], Prices)

    def test_materials_without_connection(self):
        found = []
        save_text(self.db, "league", "Standard")
        save_setting(self.db, "craft_by_price", 1)
        self.client.status = 0
        self.market.materials(found.append)
        self.assertEqual(found, ["Could not get prices from poe.ninja."])

    def test_trade_league(self):
        found, failed = [], []
        save_setting(self.db, "online", 0)
        self.market.trade_league(found.append, failed.append)
        self.assertEqual((found, len(failed), self.client.calls), ([], 1, []))
        save_setting(self.db, "online", 1)
        self.market.trade_league(found.append, failed.append)
        save_setting(self.db, "online", 0)
        self.time += 90_000
        self.market.trade_league(found.append, failed.append)  # la última lista descargada
        save_text(self.db, "league", "Standard")
        self.market.trade_league(found.append, failed.append)
        self.assertEqual((found, len(self.client.calls)), (["Liga X", "Liga X", "Standard"], 1))

    def test_kinds_and_money(self):
        item = parse_item(ORB.replace("Exalted Orb", "Omen of Chance"))
        self.assertEqual(exchange_types(item)[:2], ["Ritual", "Currency"])
        self.assertEqual(len(set(exchange_types(item))), 14)
        self.assertEqual(money(0.5, "divine", CORE["rates"]), "150 ex")

    def test_contact_cannot_break_the_header(self):
        save_text(self.db, "contact", " a@b.c)\r\nX: ñ ")
        self.assertEqual(load_text(self.db, "contact"), "a@b.cX: ")
