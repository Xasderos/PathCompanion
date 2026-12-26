import unittest

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from pathcompanion.trade import Filter
from pathcompanion.itemview import range_text, tier_quality
from pathcompanion.rangebar import move_limit, nearest_limit


def life(minimum=None, maximum=None):
    return Filter("+40 to maximum Life", ["x"], value=40, low=10, high=50, steps=[(10, 3), (20, 2), (40, 1)], minimum=minimum, maximum=maximum)


class RangeBarTest(unittest.TestCase):
    def test_limits_stay_inside_the_bar(self):
        found = life(20)
        move_limit(found, "low", -100)
        self.assertEqual((found.minimum, found.maximum), (10, None))
        move_limit(found, "high", 33.4)
        self.assertEqual(found.maximum, 33)
        move_limit(found, "high", 900)
        self.assertIsNone(found.maximum)  # al final, sin límite

    def test_limits_push_each_other(self):
        found = life(20, 30)
        move_limit(found, "low", 35)
        self.assertEqual((found.minimum, found.maximum), (35, 35))
        move_limit(found, "high", 25)
        self.assertEqual((found.minimum, found.maximum), (25, 25))

    def test_picks_the_nearest_limit(self):
        self.assertEqual([nearest_limit(life(20, 40), v) for v in (10, 29, 31, 50)], ["low", "low", "high", "high"])
        # Juntos, se separan hacia el lado pulsado; al final de la barra solo puede moverse el mínimo.
        self.assertEqual([nearest_limit(life(30, 30), v) for v in (29, 31)], ["low", "high"])
        self.assertEqual(nearest_limit(life(50), 50), "low")

    def test_text(self):
        self.assertEqual([range_text(f) for f in (life(), life(20), life(20, 30), life(None, 30))],
                         ["cualquiera", "desde 20 · T2", "20 a 30", "hasta 30"])

    def test_tier_quality(self):
        self.assertEqual([tier_quality(t, 8) for t in (1, 4, 5, 8)], ["top", "good", None, None])
        self.assertIsNone(tier_quality(2, None))
