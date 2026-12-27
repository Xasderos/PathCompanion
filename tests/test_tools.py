import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run_tests

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = """import unittest


class Sample(unittest.TestCase):
    def test_good(self):
        print("quiet")

    def test_bad(self):
        print("shown")
        self.assertEqual(1, 2)

    def test_error(self):
        raise ValueError("broken")

    @unittest.skip("later")
    def test_skipped(self):
        pass
"""


class RunnerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        Path(temp.name, "sample_for_runner.py").write_text(SAMPLE)
        self.enterContext(mock.patch.object(sys, "path", [temp.name, *sys.path]))
        self.addCleanup(sys.modules.pop, "sample_for_runner", None)

    def test_failures_are_never_lost(self):
        count, _, problems = run_tests.run("sample_for_runner.Sample.test_bad")
        self.assertEqual((count, len(problems)), (1, 1))
        self.assertIn("1 != 2", problems[0])
        self.assertIn("shown", problems[0])
        self.assertIn("broken", run_tests.run("sample_for_runner.Sample.test_error")[2][0])

    def test_good_and_skipped(self):
        self.assertEqual(run_tests.run("sample_for_runner.Sample.test_good"), (1, 0, []))
        self.assertEqual(run_tests.run("sample_for_runner.Sample.test_skipped")[1:], (1, []))

    def test_unknown_names_fail(self):
        result = subprocess.run([sys.executable, ROOT / "scripts/run_tests.py", "test_nope"], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 1)


class OutlineTest(unittest.TestCase):
    def outline(self, *names):
        return subprocess.run([sys.executable, ROOT / "scripts/outline", *names], capture_output=True, text=True, timeout=60)

    def test_every_module_says_what_it_does(self):
        lines = self.outline().stdout.splitlines()
        self.assertTrue(any("plan.py" in line for line in lines))
        self.assertEqual([line for line in lines if line.endswith("): ")], [])

    def test_lists_functions_with_their_lines(self):
        result = self.outline("sync")
        self.assertRegex(result.stdout, r"(?m)^\d+-\d+ refresh\(db, character\)")
        self.assertEqual(self.outline("nope").returncode, 1)

    def test_shows_the_code_of_a_name(self):
        code = self.outline("plan._gold").stdout.splitlines()
        self.assertRegex(code[0], r"^== src/pathcompanion/plan\.py:\d+-\d+$")
        self.assertTrue(code[1].startswith("def _gold("))
        self.assertIn("@dataclass", self.outline("plan.Step").stdout)
        self.assertIn("def _stages(", self.outline("plan._stages").stdout)
        self.assertIn("long class", self.outline("plan._Planner").stdout)
        self.assertEqual(self.outline("plan.nope").returncode, 1)

    def test_design_rules_name_real_modules_and_are_shown(self):
        named = set(re.findall(r"`(\w+)\.py`", (ROOT / "docs/DISENO.md").read_text("utf-8")))
        files = {f.stem for folder in ("src/pathcompanion", "scripts") for f in (ROOT / folder).glob("*.py")}
        self.assertEqual(named - files, set())
        self.assertIn("Outfit.harm", self.outline("upgrades").stdout)
