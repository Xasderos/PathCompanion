import unittest
from pathlib import Path

from check_compliance import ALLOWED_PATHS, check_source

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
    'url = "https://poe.ninja/"',
    "from gi.repository import Secret",
    "from gi.repository import Gtk\nGtk.UriLauncher(uri=x)",
    'x = "https://pathofexile2.com/trade/search/poe2/"',
    "import os as o\no.system('x')",
    "import os\ngetattr(os, name)('x')",
    "import os\no = os",
    "x = 'https:/' + '/example.com'",
    "x = 'POES' + 'ESS' + 'ID'",
]


class ComplianceTest(unittest.TestCase):
    def test_blocks(self):
        for source in BAD:
            with self.subTest(source):
                self.assertTrue(check_source(source, "new.py"))

    def test_allows_local_code(self):
        self.assertEqual(check_source("import re\nfrom pathcompanion.item import parse_item\nre.compile('x')", "new.py"), [])

    def test_steam_paths_are_exact_and_limited_to_builds(self):
        for path in ALLOWED_PATHS["builds.py"]:
            self.assertEqual(check_source(f'x = "{path}"', "builds.py"), [])
            self.assertTrue(check_source(f'x = "{path}"', "window.py"))
            self.assertTrue(check_source(f'x = "{path}/otro"', "builds.py"))
        self.assertTrue(check_source('x = "steamapps/common"', "builds.py"))

    def test_network_is_limited_to_net(self):
        self.assertEqual(check_source('from gi.repository import Soup\nx = "https://poe.ninja/poe2/api/economy/"', "net.py"), [])
        self.assertEqual(check_source('x = "https://assets.poe.ninja/poe2/items/"', "net.py"), [])
        self.assertTrue(check_source('x = "https://assets.poe.ninja/poe2/items/"', "pictures.py"))
        for url in ("https://web.poecdn.com/gen/image/", "https://www.pathofexile.com/trade2", "https://poe.ninja/poe2/api/builds", "http://example.com"):
            self.assertTrue(check_source(f'x = "{url}"', "net.py"))
        self.assertTrue(check_source("from gi.repository import Soup", "market.py"))

    def test_browser_is_limited_to_the_trade_page(self):
        source = 'from gi.repository import Gtk\nx = "{}"\nGtk.UriLauncher(uri=x)'
        self.assertEqual(check_source(source.format("https://pathofexile2.com/trade/search/poe2/"), "trade.py"), [])
        for url in ("https://pathofexile2.com/api/trade/search", "https://www.pathofexile.com/trade2", "https://pathofexile2.com/"):
            self.assertTrue(check_source(source.format(url), "trade.py"))

    def test_exceptions_are_per_file(self):
        self.assertEqual(check_source("import subprocess", "clipboard.py"), [])
        self.assertTrue(check_source("import subprocess", "overlay.py"))
        self.assertEqual(check_source("import json", "builds.py"), [])
        self.assertTrue(check_source("import json", "buildsview.py"))
        self.assertEqual(check_source('import subprocess\nsubprocess.run(["niri", "validate"])', "shortcuts.py"), [])
        self.assertTrue(check_source('import subprocess\nsubprocess.run(["niri", "msg"])', "shortcuts.py"))
        self.assertEqual(check_source('import subprocess\nsubprocess.Popen(["rusty-path-of-building", "poe2"])', "sync.py"), [])
        self.assertTrue(check_source('import subprocess\nsubprocess.Popen(["rusty-path-of-building", "poe2", url])', "sync.py"))
        self.assertTrue(check_source('import subprocess\nsubprocess.Popen(["rusty-path-of-building", "poe2"])', "window.py"))
        self.assertTrue(check_source('import subprocess\nsubprocess.run(["curl", "x"])', "clipboard.py"))

    def test_programs_cannot_be_hidden(self):
        order = '["rusty-path-of-building", "poe2"]'
        self.assertEqual(check_source(f"import subprocess\nsubprocess.Popen({order}, stdin=subprocess.DEVNULL)", "sync.py"), [])
        for source in ("import subprocess as sp\nsp.run(['x'])", "from subprocess import run\nrun(['x'])", "import subprocess\nrun = subprocess.run",
                       "import subprocess\ngetattr(subprocess, 'run')(['x'])", f"import subprocess\nsubprocess.Popen({order}, executable='x')",
                       f"import subprocess\nsubprocess.Popen({order}, shell=True)", f"import subprocess\nsubprocess.Popen({order}, -1, 'x')",
                       f"import subprocess\nsubprocess.Popen({order}, **options)"):
            with self.subTest(source):
                self.assertTrue(check_source(source, "sync.py"))

    def test_only_the_approved_programs_run(self):
        root = Path(__file__).resolve().parents[1] / "src" / "pathcompanion"
        for name in ("clipboard.py", "copied.py"):
            source = (root / name).read_text("utf-8")
            self.assertEqual(check_source(source, name), [])
            self.assertTrue(check_source(source, "window.py"))
        watch = (root / "clipboard.py").read_text("utf-8")
        self.assertTrue(check_source(watch.replace("sys.executable", '"cat"'), "clipboard.py"))
        self.assertTrue(check_source('import subprocess\nsubprocess.run(["niri", "msg", "action", "quit"])', "copied.py"))
