"""Pasa los tests repartidos entre varios procesos. Si todo va bien, escribe una sola línea; si no, solo los fallos.

Uso: ./scripts/test [test_plan | test_plan.PlanTest | test_plan.PlanTest.test_gear ...]   sin nombres, todos
"""
import os
import sys
import time
import unittest
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATHS = [str(ROOT / folder) for folder in ("src", "scripts", "tests")]
WORKERS = min(8, os.process_cpu_count() or 1)


def prepare():
    sys.path[:0] = PATHS


def names_in(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from names_in(test)
        else:
            yield test.id()


def run(name):
    """(tests ejecutados, omitidos, texto de los fallos) de un test."""
    # Lo que escribe un test solo se ve si falla, y una vez: unittest lo repetiría en la salida normal.
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        result = unittest.TestResult()
        result.buffer = True
        unittest.defaultTestLoader.loadTestsFromName(name).run(result)
    problems = [f"{kind}: {test.id()}\n{text}" for kind, found in (("FAIL", result.failures), ("ERROR", result.errors)) for test, text in found]
    problems += [f"UNEXPECTED SUCCESS: {test.id()}" for test in result.unexpectedSuccesses]
    return result.testsRun, len(result.skipped), problems


def main(wanted):
    prepare()
    started = time.monotonic()
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromNames(wanted) if wanted else loader.discover(str(ROOT / "tests"))
    if loader.errors:
        print(*loader.errors, sep="\n", file=sys.stderr)
        return 1
    names = list(names_in(suite))
    with ProcessPoolExecutor(min(WORKERS, len(names)) or 1, initializer=prepare) as pool:
        results = list(pool.map(run, names))
    problems = [p for _, _, found in results for p in found]
    count, skipped = sum(r[0] for r in results), sum(r[1] for r in results)
    problems = [p.replace(f"{ROOT}/", "") for p in problems]
    print(*problems, sep="\n", end="\n" if problems else "", file=sys.stderr)
    if problems or not names or count != len(names):
        print(f"FAILED: {len(problems)} problems, {count} of {len(names)} tests run", file=sys.stderr)
        return 1
    print(f"OK: {count} tests{f', {skipped} skipped' if skipped else ''}, {time.monotonic() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
