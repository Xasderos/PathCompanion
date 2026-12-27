import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pathcompanion.art import LOOK
from pathcompanion.release import release, released


class Fake:
    """Un control de mentira: al desmontarse suelta a los que contiene, como los de GTK."""

    def __init__(self, kind, *children, log):
        self.__gtype__ = SimpleNamespace(name=kind)
        self.children, self.parent, self.log = children, None, log
        self.gesture = SimpleNamespace(run_dispose=lambda: log.append(f"gesture of {kind}"))
        for child in children:
            child.parent = self

    def get_parent(self):
        return self.parent

    def get_first_child(self):
        return self.children[0] if self.children else None

    def get_next_sibling(self):
        found = self.parent.children
        position = found.index(self) + 1
        return found[position] if position < len(found) else None

    def observe_controllers(self):
        return [self.gesture]

    def run_dispose(self):
        self.log.append(self.__gtype__.name)
        for child in self.children:
            child.parent = None


class ReleaseTest(unittest.TestCase):
    def test_takes_apart_from_the_outside_and_leaves_unknown_widgets_alone(self):
        log = []
        inner = Fake("GtkButton", log=log)
        switcher = Fake("AdwViewSwitcher", Fake("AdwViewSwitcherButton", log=log), log=log)  # desmontarlo cierra la aplicación de golpe
        bar = Fake("pathcompanion+rangebar+RangeBar", log=log)
        view = Fake("GtkBox", switcher, bar, inner, log=log)
        with patch("pathcompanion.release.GLib.idle_add") as later:
            release(view)
        self.assertEqual(log, [])  # puede haberlo pedido uno de sus botones: espera a que termine
        self.assertTrue(released(view) and released(inner))
        self.assertFalse(released(switcher))
        later.call_args.args[0]()
        names = ["GtkBox", "pathcompanion+rangebar+RangeBar", "GtkButton"]
        self.assertEqual(log, [text for name in names for text in (name, f"gesture of {name}")])

    def test_nothing_to_release(self):
        with patch("pathcompanion.release.GLib.idle_add") as later:
            release(None)
        later.assert_not_called()


class PanelAnimationTest(unittest.TestCase):
    def test_does_not_change_the_scale(self):
        # Con otra escala en cada fotograma, GTK vuelve a dibujar todas las letras: quintuplicaba el coste de cada panel.
        css = (LOOK / "base.css").read_text("utf-8")
        self.assertNotIn("transform", re.search(r"@keyframes unroll \{.*\}", css).group())
