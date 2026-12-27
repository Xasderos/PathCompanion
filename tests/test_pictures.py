import json
import tempfile
import unittest
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib

from pathcompanion.craft import craft
from pathcompanion.db import open_database
from pathcompanion.market import Market, exchange_kind
from pathcompanion.net import _ART, PICTURES, Client, picture_path
from pathcompanion.passives import all_gems, load_rows
from pathcompanion.pictures import Pictures, _art, art_name
from pathcompanion.settings import save_setting

LISTS = {"core": {"rates": {"exalted": 300.0}, "primary": "divine"}, "lines": [], "items": [
    {"id": "divine", "name": "Divine Orb", "image": PICTURES + "a/divine.webp"},
    {"id": "oisin", "name": "Oisín's Oath", "image": PICTURES + "a/oisin.webp"},
    {"id": "other", "name": "Chaos Orb", "image": "https://web.poecdn.com/gen/image/chaos.png"}]}


class FakeClient:
    def __init__(self):
        self.lists, self.pictures, self.status, self.data = [], [], 200, b"RIFF0000WEBPxxxx"

    def request(self, url, done, contact=""):
        self.lists.append(url)
        done(200, [{"id": "Liga X"}] if url.endswith("leagues") else LISTS, 0)

    def picture(self, path, done, contact=""):
        self.pictures.append(path)
        done(self.status, self.data, 0)


class FakeImage:
    mapped, shown, handler = True, None, None

    def get_mapped(self):
        return self.mapped

    def connect(self, _, handler):
        self.handler = handler

    def disconnect(self, _):
        self.handler = None

    def set_from_paintable(self, texture):
        self.shown = texture


class PicturesTest(unittest.TestCase):
    def setUp(self):
        class Shared:
            def __init__(self, db): self.execute = db.execute
            def close(self): pass
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.client, self.pending = Path(folder.name) / "pictures", FakeClient(), []
        self.open = lambda: Shared(self.db)
        self.pictures = self.create()

    def create(self):
        return Pictures(self.open, Market(self.open, self.client, lambda: 1_000_000), self.client, self.folder,
                        lambda _, work: self.pending.append(work))

    def paint(self, name, pictures=None, **state):
        image = FakeImage()
        for key, value in state.items():
            setattr(image, key, value)
        (pictures or self.pictures).paint(image, name)
        self.run_pending()
        return image

    def run_pending(self):
        while self.pending:
            self.pending.pop(0)()

    def test_downloads_once_and_keeps_the_file(self):
        self.paint("Divine Orb")
        self.paint("Divine Orb")
        self.assertEqual((self.client.pictures, len(self.client.lists)), (["a/divine.webp"], 2))
        self.assertEqual([f.name for f in self.folder.iterdir()], ["a_divine.webp"])

    def test_reads_the_saved_file_without_connection(self):
        self.paint("Divine Orb")
        texture = Gdk.MemoryTexture.new(1, 1, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(b"\xff" * 4), 4)
        (self.folder / "a_divine.webp").write_bytes(texture.save_to_png_bytes().get_data())
        save_setting(self.db, "online", 0)
        calls = len(self.client.lists)
        self.assertIsNotNone(self.paint("Divine Orb", self.create()).shown)
        self.assertEqual((len(self.client.pictures), len(self.client.lists)), (1, calls))

    def test_only_when_visible_and_enabled(self):
        image = self.paint("Divine Orb", mapped=False)
        self.assertEqual(self.client.lists, [])
        image.mapped = True
        image.handler(image)
        self.run_pending()
        self.assertEqual(self.client.pictures, ["a/divine.webp"])
        for key in ("pictures", "online"):
            save_setting(self.db, key, 0)
            self.pictures.reload()
            self.paint("Oisin's Oath")
            save_setting(self.db, key, 1)
        self.assertEqual(self.client.pictures, ["a/divine.webp"])

    def test_never_asks_the_game_servers(self):
        self.assertIsNone(self.paint("Chaos Orb").shown)
        self.assertEqual(self.client.pictures, [])
        for url in ("https://web.poecdn.com/a.webp", PICTURES + "../a.webp", PICTURES + "a/../../b.webp", PICTURES + "a.webp?x=1", PICTURES + "a.png", None):
            self.assertEqual(picture_path(url), "")
        with self.assertRaises(ValueError):
            Client().picture("../x.webp", print)

    def test_gear_and_gems_come_from_repoe_without_price_lists(self):
        self.paint(art_name("", "Ruby Ring"))
        self.paint(art_name("Metadata/Items/Gem/SkillGemAlchemistsBoon"))
        self.assertEqual(self.client.lists, [])
        self.assertEqual([path.rsplit("/", 1)[0] for path in self.client.pictures], ["Art/2DItems/Rings/Basetypes", "Art/2DItems/Gems/New"])
        self.assertEqual((art_name("Abyssus", "Ruby Ring"), art_name("Nothing", ""), art_name("Divine Orb")), ("Abyssus", "", ""))

    def test_the_index_covers_the_catalogue(self):
        self.assertEqual([path for path in _art().values() if not _ART.fullmatch(path)], [])
        self.assertEqual([row[0] for row in load_rows("gear.tsv") if not art_name(row[0])], ["The Master's Reach"])
        self.assertEqual([gem.id for gem in all_gems() if gem.id and not art_name(gem.id)], [])
        for path in ("Art/../x.webp", "Art/a%2e%2e/b.webp", "Art/a.png", "Art//a.webp", "Art/a b.webp"):
            with self.assertRaises(ValueError):
                Client().picture(path, print)

    def test_skips_what_scrolled_away(self):
        image = FakeImage()
        self.pictures.paint(image, "Ruby Ring")
        self.pictures.paint(image, "Abyssus")
        self.run_pending()
        self.assertEqual(self.client.pictures, [_art()["Abyssus"]])

    def test_errors_pause_and_bad_files_are_not_kept(self):
        self.client.status = 503
        self.paint("Divine Orb")
        self.paint("Oisin's Oath")
        self.assertEqual(len(self.client.pictures), 1)
        self.client.status, self.client.data = 200, b"<html>"
        self.paint("Divine Orb", self.create())
        self.assertFalse(self.folder.exists())

    def test_names_and_lists(self):
        self.paint("Oisin's Oath")
        self.assertEqual(self.client.pictures, ["a/oisin.webp"])
        for name, kind in (("Oisin's Oath", "LineageSupportGems"), ("Divine Orb", "Currency"), ("Omen of Sinistral Exaltation", "Ritual"),
                           ("Gnawed Rib", "Abyss"), ("Greater Essence of the Body", "Essences")):
            self.assertEqual(exchange_kind(name), kind)

    def test_old_price_lists_without_pictures(self):
        self.db.execute("INSERT INTO price_cache VALUES ('Liga X/Currency', 999999, ?)", (json.dumps({"primary": "divine", "rates": {}, "entries": []}),))
        self.assertIsNone(self.paint("Divine Orb").shown)

    def test_recipe_materials_match_the_steps(self):
        recipe = craft("Rings", "Ruby Ring", ["+50 to maximum Life", "+30% to Cold Resistance"])
        self.assertEqual(len(recipe.materials), len(recipe.steps))
        self.assertIn(("Divine Orb",), recipe.materials)


if __name__ == "__main__":
    unittest.main()
