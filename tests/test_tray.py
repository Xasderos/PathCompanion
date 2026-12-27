import unittest
from types import SimpleNamespace

from gi.repository import GLib

from pathcompanion.tray import TrayMenu


class TrayMenuTest(unittest.TestCase):
    def setUp(self):
        self.pressed = []
        self.menu = TrayMenu([("Builds", lambda: self.pressed.append("builds")), None,
                              ("Quit", lambda: self.pressed.append("quit"))])

    def call(self, method, signature, *arguments):
        replies = []
        invocation = SimpleNamespace(return_value=lambda value: replies.append(value and value.unpack()),
                                     return_dbus_error=lambda name, _text: replies.append(name))
        self.menu.called(None, None, None, None, method, GLib.Variant(signature, arguments), invocation)
        self.assertEqual(len(replies), 1)
        return replies[0]

    def test_layout_lists_every_entry(self):
        _revision, (root, _properties, children) = self.call("GetLayout", "(iias)", 0, -1, [])
        self.assertEqual(root, 0)
        self.assertEqual([(number, item.get("label", item.get("type"))) for number, item, _ in children],
                         [(1, "Builds"), (2, "separator"), (3, "Quit")])

    def test_only_a_click_runs_the_entry(self):
        nothing = GLib.Variant("s", "")
        self.call("Event", "(isvu)", 1, "hovered", nothing, 0)
        self.call("Event", "(isvu)", 2, "clicked", nothing, 0)
        self.assertEqual(self.pressed, [])
        self.call("Event", "(isvu)", 1, "clicked", nothing, 0)
        self.assertEqual(self.call("EventGroup", "(a(isvu))", [(3, "clicked", nothing, 0), (9, "clicked", nothing, 0)]), ([9],))
        self.assertEqual(self.pressed, ["builds", "quit"])

    def test_unknown_items_are_errors(self):
        self.assertIn("InvalidArgs", self.call("GetLayout", "(iias)", 9, -1, []))
        self.assertIn("InvalidArgs", self.call("GetProperty", "(is)", 2, "label"))
