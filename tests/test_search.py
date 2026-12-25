import unittest

from pathcompanion.item import Modifier
from pathcompanion.search import Comparable, add_values, normalize, ratios, search

LIFE, FIRE, COLD, RARE = (Modifier("", lines=[line]) for line in (
    "+40(30-50) to maximum Life", "+30% to Fire Resistance", "+20% to Cold Resistance", "+2 to Level of all Skills"))
KEYS = dict(life="# to maximum life", fire="#% to fire resistance", cold="#% to cold resistance", rare="# to level of all skills")


def other(price, **values):
    return Comparable(str(price), price, {KEYS[k]: v for k, v in values.items()})


class SearchTest(unittest.TestCase):
    def test_exact_search_does_not_relax(self):
        found = search([LIFE, FIRE], [other(9, life=1, fire=1.2), other(5, life=1.1, fire=1), other(1, life=0.9, fire=1)], wanted=2)
        self.assertEqual(([c.price for c in found.matches], found.percent, found.dropped, found.price), ([5, 9], 100, [], 7))

    def test_lowers_values_before_dropping_modifiers(self):
        items = [other(5, life=0.85, fire=1), other(6, life=1, fire=1), other(7, life=1)]
        found = search([LIFE, FIRE], items, wanted=2)
        self.assertEqual((found.percent, found.dropped, len(found.matches)), (80, [], 2))

    def test_drops_missing_then_least_important(self):
        items = [other(p, life=1, fire=1) for p in (5, 6, 7)]
        self.assertEqual(search([RARE, LIFE, FIRE], items).dropped, [RARE])
        items = [other(4, life=1, fire=1, cold=1), other(5, life=1, fire=1), other(6, life=1, fire=1)]
        self.assertEqual(search([LIFE, FIRE, COLD], items).dropped, [COLD])

    def test_never_drops_more_than_half(self):
        self.assertIsNone(search([RARE, FIRE, LIFE], [other(5, life=1)]))
        self.assertIsNone(search([], [other(5, life=1)]))
        self.assertIsNone(search([LIFE], []))

    def test_keeps_the_strictest_of_equal_results(self):
        found = search([LIFE, FIRE], [other(5, life=1, fire=1)])
        self.assertEqual((found.percent, found.dropped), (100, []))

    def test_can_be_disabled(self):
        self.assertIsNone(search([LIFE, FIRE], [other(5, life=0.9, fire=1)], adapt=False))
        self.assertEqual(len(search([LIFE, FIRE], [other(5, life=0.9, fire=1)], 90, adapt=False).matches), 1)

    def test_values(self):
        self.assertEqual(normalize("+#% to Fire Resistance"), normalize("+12.5% to Fire Resistance"))
        self.assertEqual(add_values([("+# to X", 2), ("+5 to X", 3), ("Y", None)]), {"# to x": 5.0, "y": None})
        self.assertEqual(ratios({"a": 5, "b": None, "c": -3}, {"a": 10, "b": None, "c": -5, "d": 1}), {"a": 0.5, "b": 1.0, "c": 1.0})
