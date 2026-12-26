import unittest

import gi

gi.require_version("Gtk", "4.0")

from build_icons import ICON
from pathcompanion.art import _CLASS_ICONS, _SLOT_ICONS, ICONS, class_icon, gem_icon
from pathcompanion.goalmodel import slot_bases
from pathcompanion.passives import all_gems


class ArtTest(unittest.TestCase):
    def test_variants(self):
        for item_class, name, icon in (
                ("Rings", "Ruby Ring", "pc-ring-ruby"), ("Rings", "Iron Ring", "pc-ring-iron"), ("Rings", "Unknown", "pc-ring"),
                ("Amulets", "Lapis Amulet", "pc-amulet-lapis"), ("Jewels", "Sapphire", "pc-jewel-sapphire"), ("Belts", "Heavy Belt", "pc-belt"),
                ("Body Armours", "Vile Robe", "pc-body-int"), ("Body Armours", "Abyssal Cuirass", "pc-body"), ("Body Armours", "", "pc-body"),
                ("Boots", "Ab Aeterno", class_icon("Boots", "Grand Cuisses")), ("Stackable Currency", "Divine Orb", "pc-orb")):
            self.assertEqual(class_icon(item_class, name), icon)

    def test_every_icon_exists(self):
        files = {file.stem for file in ICONS.iterdir()}
        self.assertEqual(files, {f"pc-{name}" for name in ICON})
        used = {f"pc-{name}" for name in (*_CLASS_ICONS.values(), *_SLOT_ICONS.values())} | {gem_icon(gem.id) for gem in all_gems() if gem.id}
        used |= {class_icon(*base) for slot in ("Ring 1", "Amulet", "Body Armour", "Helmet", "Gloves", "Boots", "Belt", "Charm 1", "Weapon 1", "Weapon 2") for base in slot_bases(slot)}
        self.assertLessEqual(used, files)
        self.assertGreater(len(used), 90)


if __name__ == "__main__":
    unittest.main()
