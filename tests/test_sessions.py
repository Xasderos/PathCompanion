import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SessionsTest(unittest.TestCase):
    """Dos worktrees de un repositorio temporal que integran en el mismo main."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        # Dentro de un hook, git exporta GIT_DIR y apuntaría al repositorio real.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        self.env |= {f"GIT_{who}_{what}": "test" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
        self.main = self.dir / "main"
        self.git(self.dir, "init", "-q", "--bare", "-b", "main", "origin.git")
        self.git(self.dir, "init", "-q", "-b", "main", "main")
        shutil.copytree(ROOT / ".githooks", self.main / ".githooks")
        (self.main / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/integrate", self.main / "scripts")
        self.write(self.main, "scripts/test", "#!/bin/sh\ntest ! -e broken\n").chmod(0o755)
        self.write(self.main, "shared", "base\n")
        self.write(self.main, "db/migrations/001_a.sql", "SELECT 1;\n")
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-qm", "base")
        self.git(self.main, "config", "core.hooksPath", ".githooks")
        self.git(self.main, "remote", "add", "origin", str(self.dir / "origin.git"))
        self.git(self.main, "push", "-q", "origin", "main")
        self.a, self.b = self.dir / "a", self.dir / "b"
        for tree in (self.a, self.b):
            self.git(self.main, "worktree", "add", "-q", "--no-track", "-b", tree.name, str(tree), "origin/main")

    def run_in(self, tree, *command):
        return subprocess.run(command, cwd=tree, env=self.env, capture_output=True, text=True, timeout=60)

    def git(self, tree, *args):
        result = self.run_in(tree, "git", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    @staticmethod
    def write(tree, name, text):
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def commit(self, tree, name, text):
        self.write(tree, name, text)
        self.git(tree, "add", "-A")
        self.git(tree, "commit", "-qm", name)
        return self.git(tree, "rev-parse", "HEAD")

    def integrate(self, tree):
        return self.run_in(tree, "./scripts/integrate")

    def published(self):
        return self.git(self.dir / "origin.git", "rev-parse", "main")

    def test_two_sessions_at_once_keep_both_commits(self):
        commits = [self.commit(self.a, "one", "1"), self.commit(self.b, "two", "2")]
        running = [subprocess.Popen("./scripts/integrate", cwd=tree, env=self.env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL) for tree in (self.a, self.b)]
        self.assertEqual([process.wait(60) for process in running], [0, 0])
        for commit in commits:
            self.git(self.dir / "origin.git", "merge-base", "--is-ancestor", commit, "main")
        self.assertEqual(self.git(self.main, "rev-parse", "HEAD"), self.published())
        self.assertTrue((self.main / "one").exists() and (self.main / "two").exists())

    def test_conflict_publishes_nothing_until_resolved(self):
        self.commit(self.a, "shared", "a\n")
        self.commit(self.b, "shared", "b\n")
        self.assertEqual(self.integrate(self.a).returncode, 0)
        before = self.published()
        self.assertIn("conflicts with main", self.integrate(self.b).stderr)
        self.assertIn("commit your changes first", self.integrate(self.b).stderr)
        self.assertEqual(self.published(), before)
        self.commit(self.b, "shared", "a\nb\n")
        self.assertEqual(self.integrate(self.b).returncode, 0)
        self.assertEqual((self.main / "shared").read_text(), "a\nb\n")

    def test_failing_tests_after_the_merge_are_not_published(self):
        self.commit(self.a, "one", "1")
        self.write(self.a, "scripts/test", "#!/bin/sh\ntest ! -e two\n")
        self.commit(self.a, "one", "1")
        self.commit(self.b, "two", "2")
        self.assertEqual(self.integrate(self.a).returncode, 0)
        before = self.published()
        self.assertNotEqual(self.integrate(self.b).returncode, 0)
        self.assertEqual(self.published(), before)

    def test_published_migrations_cannot_change(self):
        before = self.published()
        self.git(self.a, "mv", "db/migrations/001_a.sql", "db/migrations/002_a.sql")
        self.git(self.a, "commit", "-qm", "rename")
        self.commit(self.b, "db/migrations/001_a.sql", "SELECT 2;\n")
        for tree in (self.a, self.b):
            self.assertIn("published migrations", self.integrate(tree).stderr)
        self.assertEqual(self.published(), before)
        self.git(self.b, "revert", "--no-edit", "HEAD")
        self.commit(self.b, "db/migrations/002_b.sql", "SELECT 2;\n")
        self.assertEqual(self.integrate(self.b).returncode, 0)

    def test_changes_in_the_main_checkout_are_kept(self):
        self.write(self.main, "shared", "unsaved\n")
        self.commit(self.a, "shared", "a\n")
        result = self.integrate(self.a)
        self.assertEqual(result.returncode, 0)
        self.assertIn("was not updated", result.stderr)
        self.assertEqual((self.main / "shared").read_text(), "unsaved\n")

    def test_hooks_protect_main(self):
        self.write(self.main, "x", "x")
        self.git(self.main, "add", "x")
        self.assertIn("Do not commit on main", self.run_in(self.main, "git", "commit", "-m", "x").stderr)
        self.commit(self.a, "one", "1")
        self.assertEqual(self.integrate(self.a).returncode, 0)
        self.commit(self.b, "two", "2")
        before = self.published()
        self.assertIn("Refusing to rewrite", self.run_in(self.b, "git", "push", "--force", "origin", "HEAD:main").stderr)
        self.assertIn("Refusing to delete", self.run_in(self.b, "git", "push", "origin", ":main").stderr)
        self.assertEqual(self.published(), before)


if __name__ == "__main__":
    unittest.main()
