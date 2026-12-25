import unittest

from check_compliance import check_source

BAD = [
    'cookie = "POESESSID"',
    'url = "https://www.pathofexile.com/api/trade2/search"',
    'open("/proc/1/mem")',
    "import urllib.request",
    "from socket import socket",
    "from gi.repository import Soup",
    "import gi.repository.Soup",
    "from gi.repository import Gio\nGio.SocketClient()",
    "import os\nos.system('x')",
    "from os import system",
    "__import__('socket')",
    "eval('1')",
    "import subprocess",
    "import ctypes",
    'args = ["ydotool", "key"]',
    'args = ["wl-paste", "--watch"]',
    "display.get_clipboard()",
]


class ComplianceTest(unittest.TestCase):
    def test_blocks(self):
        for source in BAD:
            with self.subTest(source):
                self.assertTrue(check_source(source, "new.py"))

    def test_allows_local_code(self):
        self.assertEqual(check_source("import re\nfrom pathcompanion.item import parse_item\nre.compile('x')", "new.py"), [])

    def test_exceptions_are_per_file(self):
        self.assertEqual(check_source("import subprocess", "clipboard.py"), [])
        self.assertTrue(check_source("import subprocess", "overlay.py"))
        self.assertEqual(check_source('import subprocess\nsubprocess.run(["niri", "validate"])', "shortcuts.py"), [])
        self.assertTrue(check_source('import subprocess\nsubprocess.run(["niri", "msg"])', "shortcuts.py"))
        self.assertTrue(check_source('import subprocess\nsubprocess.run(["curl", "x"])', "clipboard.py"))
